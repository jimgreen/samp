"""SAMP DeepSeek + MCP Agent Harness 核心引擎。

将 SAMP 内置的 29 个标准化 MCP 工具（samp_*）直接挂载至 Agent Harness 循环，
为全站 Web 浮动/停靠 AI 助手弹窗提供：
1. 原生 DeepSeek V3 (`deepseek-chat`) / DeepSeek R1 (`deepseek-reasoner`)、OpenAI 兼容接口与 Ollama 的真流式 ReAct 多轮工具调用；
2. 标准 SSE 实时事件流：`status` / `reasoning` / `tool_start` / `tool_result` / `approval_required` / `delta` / `done` / `error`；
3. Human-in-the-Loop 高危安全审批护栏：拦截高危删除与清理工具（自动剥离模型可见 schema 中的 `confirm` 字段），生成审批单待前端用户显式确认或拒绝；
4. 轻量访问控制联动：只读态自动下发 `allow_write=False`，允许巡检/排障/查数但不允许修改生产配置；
5. 实用化离线 Harness 降级：未配置外部 API Key 或外部模型超时失败时，依然走同一套 MCP 工具执行闭环并产出实时轨迹与 UI 联动动作。
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any, Iterator

from .mcp_server import SampMcpServer
from .runtime_store import RuntimeStore

AI_CONFIG_SETTING_KEY = "ai_assistant"

DEFAULT_DEEPSEEK_URL = "https://api.deepseek.com/chat/completions"
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434/v1/chat/completions"

PROVIDER_PRESETS: dict[str, dict[str, Any]] = {
    "deepseek": {
        "api_url": DEFAULT_DEEPSEEK_URL,
        "default_model": "deepseek-chat",
        "models": ["deepseek-chat", "deepseek-reasoner"],
    },
    "openai_compatible": {
        "api_url": "https://api.openai.com/v1/chat/completions",
        "default_model": "gpt-4o-mini",
        "models": ["gpt-4o-mini", "gpt-4.1-mini", "deepseek-chat"],
    },
    "ollama": {
        "api_url": DEFAULT_OLLAMA_URL,
        "default_model": "qwen2.5:14b",
        "models": ["qwen2.5:14b", "deepseek-r1:14b", "llama3.1:8b"],
    },
    "offline": {
        "api_url": "",
        "default_model": "offline-samp-harness",
        "models": ["offline-samp-harness"],
    },
}

_SECRET_FIELD_RE = re.compile(r"(key|token|secret|password|passwd|auth)", re.IGNORECASE)


def _mask_api_key(key: str) -> str:
    raw = str(key or "").strip()
    if not raw:
        return ""
    if len(raw) <= 8:
        return "*" * len(raw)
    return f"{raw[:4]}****{raw[-4:]}"


def _mask_secrets(obj: Any) -> Any:
    """递归脱敏工具参数中的口令/令牌/密钥字段，供前端轨迹展示。"""
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            if _SECRET_FIELD_RE.search(str(k)) and isinstance(v, str) and v:
                out[k] = _mask_api_key(v)
            else:
                out[k] = _mask_secrets(v)
        return out
    if isinstance(obj, list):
        return [_mask_secrets(item) for item in obj]
    return obj


def _validate_api_url(url: str, *, provider: str) -> str:
    cleaned = str(url or "").strip()
    if provider == "offline":
        return ""
    if not cleaned:
        raise ValueError("AI 接口地址不能为空")
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("AI 接口地址必须为合法的 http:// 或 https:// URL")
    return cleaned


def _summarize_json(data: Any, max_len: int = 320) -> str:
    try:
        text = json.dumps(data, ensure_ascii=False, default=str)
    except Exception:
        text = str(data)
    if len(text) <= max_len:
        return text
    return text[:max_len] + f"…(共 {len(text)} 字符)"


def _parse_mcp_tool_output(resp: dict[str, Any]) -> tuple[bool, Any]:
    """从 SampMcpServer JSON-RPC 响应中解包业务结果与是否出错。"""
    if "error" in resp:
        err = resp["error"]
        msg = err.get("message") if isinstance(err, dict) else str(err)
        return False, {"error": msg}
    result = resp.get("result") or {}
    is_err = bool(result.get("isError"))
    sc = result.get("structuredContent")
    if sc is not None:
        return (not is_err), sc
    content = result.get("content") or []
    texts = [str(c.get("text") or "") for c in content if isinstance(c, dict)]
    joined = "\n".join(texts).strip()
    if joined:
        try:
            parsed = json.loads(joined)
            return (not is_err), parsed
        except Exception:
            return (not is_err), {"text": joined} if not is_err else {"error": joined}
    return (not is_err), result


@dataclass
class _ActiveRun:
    """单个运行中的 AI Harness 并发任务（严格按 client_id / session_id / run_id 隔离）。"""

    run_id: str
    client_id: str
    session_id: str
    started_at: float = field(default_factory=time.time)
    cancel_event: threading.Event = field(default_factory=threading.Event)
    steer_lock: threading.Lock = field(default_factory=threading.Lock)
    steer_queue: list[str] = field(default_factory=list)
    steers_applied: list[str] = field(default_factory=list)

    def push_steer(self, text: str) -> None:
        with self.steer_lock:
            self.steer_queue.append(text)

    def drain_steers(self) -> list[str]:
        with self.steer_lock:
            if not self.steer_queue:
                return []
            items = list(self.steer_queue)
            self.steer_queue.clear()
            self.steers_applied.extend(items)
            return items


def _norm_client_id(client_id: str | None) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]", "", str(client_id or "").strip())[:64]
    return cleaned or "default"


class _HarnessMemory:
    """线程安全多用户隔离对话记忆、活跃任务并发池与高危操作审批挂起池（支持 50+ 人独立并发）。"""

    def __init__(self, max_sessions: int = 2048, approval_ttl_sec: int = 900) -> None:
        self._lock = threading.Lock()
        self._max_sessions = max_sessions
        self._approval_ttl = approval_ttl_sec
        self._sessions: dict[str, dict[str, Any]] = {}
        self._approvals: dict[str, dict[str, Any]] = {}
        self._active_runs: dict[str, _ActiveRun] = {}

    @staticmethod
    def _ns_key(session_id: str, client_id: str = "") -> str:
        cid = _norm_client_id(client_id)
        return f"{cid}:{session_id}"

    def get_history(self, session_id: str, client_id: str = "") -> list[dict[str, Any]]:
        key = self._ns_key(session_id, client_id)
        with self._lock:
            s = self._sessions.get(key)
            if not s:
                return []
            s["ts"] = time.time()
            return list(s.get("messages") or [])

    def append_turn(self, session_id: str, user_msg: str, assistant_msg: str, client_id: str = "") -> None:
        key = self._ns_key(session_id, client_id)
        with self._lock:
            now = time.time()
            s = self._sessions.setdefault(key, {"ts": now, "messages": []})
            s["ts"] = now
            msgs: list[dict[str, Any]] = s["messages"]
            if user_msg:
                msgs.append({"role": "user", "content": user_msg})
            if assistant_msg:
                msgs.append({"role": "assistant", "content": assistant_msg})
            if len(msgs) > 24:
                s["messages"] = msgs[-24:]
            if len(self._sessions) > self._max_sessions:
                oldest = sorted(self._sessions.items(), key=lambda kv: kv[1]["ts"])[:32]
                for k, _ in oldest:
                    self._sessions.pop(k, None)

    def clear_session(self, session_id: str, client_id: str = "") -> bool:
        key = self._ns_key(session_id, client_id)
        with self._lock:
            removed = self._sessions.pop(key, None) is not None
            if not removed and not client_id:
                # 兼容仅传 session_id 的清理调用
                for k in [k for k in self._sessions if k.endswith(f":{session_id}")]:
                    self._sessions.pop(k, None)
                    removed = True
            return removed

    # ---------- 多人并发活跃任务管理（Steer / Cancel 严格按 client_id 隔离） ----------

    def register_run(self, *, client_id: str, session_id: str, run_id: str = "") -> _ActiveRun:
        cid = _norm_client_id(client_id)
        rid = (run_id or "").strip() or f"run_{uuid.uuid4().hex[:12]}"
        run = _ActiveRun(run_id=rid, client_id=cid, session_id=session_id)
        with self._lock:
            self._active_runs[rid] = run
        return run

    def unregister_run(self, run_id: str) -> None:
        with self._lock:
            self._active_runs.pop(run_id, None)

    def _find_client_runs(self, *, client_id: str, run_id: str = "", session_id: str = "") -> list[_ActiveRun]:
        cid = _norm_client_id(client_id)
        with self._lock:
            if run_id:
                r = self._active_runs.get(run_id)
                if r and r.client_id == cid:
                    return [r]
                return []
            matched = [r for r in self._active_runs.values() if r.client_id == cid and (not session_id or r.session_id == session_id)]
            matched.sort(key=lambda x: x.started_at, reverse=True)
            return matched

    def steer_run(self, text: str, *, client_id: str, run_id: str = "", session_id: str = "") -> dict[str, Any]:
        clean = str(text or "").strip()
        if not clean:
            return {"ok": False, "injected": False, "error": "补充指令不能为空"}
        runs = self._find_client_runs(client_id=client_id, run_id=run_id, session_id=session_id)
        if not runs:
            return {"ok": True, "injected": False, "reason": "no_active_run"}
        target = runs[0]
        target.push_steer(clean)
        return {"ok": True, "injected": True, "run_id": target.run_id, "session_id": target.session_id, "text": clean}

    def cancel_run(self, *, client_id: str, run_id: str = "", session_id: str = "") -> dict[str, Any]:
        runs = self._find_client_runs(client_id=client_id, run_id=run_id, session_id=session_id)
        cancelled: list[str] = []
        for r in runs:
            r.cancel_event.set()
            cancelled.append(r.run_id)
        return {"ok": True, "cancelled_run_ids": cancelled, "count": len(cancelled)}

    def concurrency_stats(self) -> dict[str, int]:
        with self._lock:
            runs = list(self._active_runs.values())
            clients = {r.client_id for r in runs}
            return {
                "active_runs": len(runs),
                "active_clients": len(clients),
                "sessions_cached": len(self._sessions),
            }

    def create_approval(
        self,
        *,
        client_id: str,
        session_id: str,
        tool_name: str,
        risk_level: str,
        arguments: dict[str, Any],
        summary: str,
    ) -> dict[str, Any]:
        aid = f"apr_{uuid.uuid4().hex[:12]}"
        item = {
            "approval_id": aid,
            "client_id": _norm_client_id(client_id),
            "session_id": session_id,
            "tool_name": tool_name,
            "risk_level": risk_level,
            "arguments": dict(arguments),
            "masked_arguments": _mask_secrets(arguments),
            "summary": summary,
            "status": "pending",
            "created_at": time.time(),
        }
        with self._lock:
            now = time.time()
            expired = [k for k, v in self._approvals.items() if now - v["created_at"] > self._approval_ttl]
            for k in expired:
                self._approvals.pop(k, None)
            self._approvals[aid] = item
        return {k: v for k, v in item.items() if k != "arguments"}

    def pop_approval(self, approval_id: str, *, client_id: str = "") -> dict[str, Any] | None:
        with self._lock:
            item = self._approvals.get(approval_id)
            if not item:
                return None
            if time.time() - item["created_at"] > self._approval_ttl:
                self._approvals.pop(approval_id, None)
                return None
            if client_id and item.get("client_id") and item["client_id"] != _norm_client_id(client_id):
                return None
            return self._approvals.pop(approval_id, None)


class SampAiHarness:
    """绑定到单个 SAMP 应用实例的多人并发 DeepSeek + MCP Agent Harness。"""

    def __init__(self, mcp_server: SampMcpServer, runtime_store: RuntimeStore) -> None:
        self.mcp = mcp_server
        self.runtime_store = runtime_store
        self.memory = _HarnessMemory()
        self.max_concurrency = max(64, int(os.environ.get("SAMP_AI_MAX_CONCURRENCY", "64")))
        self.executor = ThreadPoolExecutor(max_workers=self.max_concurrency, thread_name_prefix="samp-ai")

    def shutdown(self) -> None:
        try:
            self.executor.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass

    # ===================== 配置读取、保存与连通测试 =====================

    def get_config(self, *, mask_key: bool = True) -> dict[str, Any]:
        saved = self.runtime_store.get_setting(AI_CONFIG_SETTING_KEY, {})
        env_key = (os.environ.get("DEEPSEEK_API_KEY") or os.environ.get("SAMP_AI_API_KEY") or "").strip()
        env_url = (os.environ.get("DEEPSEEK_API_URL") or os.environ.get("DEEPSEEK_BASE_URL") or "").strip()
        if env_url and not env_url.rstrip("/").endswith("/chat/completions"):
            env_url = env_url.rstrip("/") + "/chat/completions"
        env_model = (os.environ.get("DEEPSEEK_MODEL") or "").strip()

        raw_provider = str(saved.get("provider") or "").strip().lower()
        if not raw_provider:
            raw_provider = "deepseek" if env_key else "deepseek"
        if raw_provider not in PROVIDER_PRESETS:
            raw_provider = "deepseek"

        preset = PROVIDER_PRESETS[raw_provider]
        api_url = str(saved.get("api_url") if saved.get("api_url") is not None else (env_url or preset["api_url"])).strip()
        if not api_url and raw_provider != "offline":
            api_url = str(preset["api_url"])

        stored_key = str(saved.get("api_key") or "").strip()
        effective_key = stored_key or (env_key if raw_provider in ("deepseek", "openai_compatible") else "")
        key_source = "saved" if stored_key else ("env" if effective_key else "none")

        model = str(saved.get("model") or env_model or preset["default_model"]).strip() or str(preset["default_model"])
        temperature = float(saved.get("temperature") if saved.get("temperature") is not None else 0.2)
        temperature = max(0.0, min(1.5, temperature))
        max_tokens = max(256, min(8192, int(saved.get("max_tokens") or 2048)))
        max_steps = max(1, min(12, int(saved.get("max_steps") or 8)))
        timeout_sec = max(5.0, min(180.0, float(saved.get("timeout_sec") or 60.0)))
        system_prompt = str(saved.get("system_prompt") or "").strip()

        cfg: dict[str, Any] = {
            "provider": raw_provider,
            "api_url": api_url,
            "model": model,
            "has_api_key": bool(effective_key),
            "key_source": key_source,
            "api_key_masked": _mask_api_key(effective_key),
            "temperature": temperature,
            "max_tokens": max_tokens,
            "max_steps": max_steps,
            "timeout_sec": timeout_sec,
            "system_prompt": system_prompt,
            "presets": PROVIDER_PRESETS,
        }
        if not mask_key:
            cfg["api_key"] = effective_key
        return cfg

    def save_config(self, payload: dict[str, Any]) -> dict[str, Any]:
        prev = self.runtime_store.get_setting(AI_CONFIG_SETTING_KEY, {})
        provider = str(payload.get("provider") or prev.get("provider") or "deepseek").strip().lower()
        if provider not in PROVIDER_PRESETS:
            raise ValueError(f"不支持的模型提供商: {provider}")
        preset = PROVIDER_PRESETS[provider]

        raw_url = payload.get("api_url")
        api_url = str(raw_url if raw_url is not None else (prev.get("api_url") or preset["api_url"])).strip()
        if provider != "offline":
            api_url = _validate_api_url(api_url or str(preset["api_url"]), provider=provider)
        else:
            api_url = ""

        model = str(payload.get("model") or prev.get("model") or preset["default_model"]).strip()
        if not model:
            model = str(preset["default_model"])

        clear_key = bool(payload.get("clear_api_key"))
        incoming_key = payload.get("api_key")
        if clear_key:
            api_key = ""
        elif incoming_key is not None and str(incoming_key).strip():
            api_key = str(incoming_key).strip()
        else:
            api_key = str(prev.get("api_key") or "").strip()

        temperature = max(0.0, min(1.5, float(payload.get("temperature") if payload.get("temperature") is not None else (prev.get("temperature") if prev.get("temperature") is not None else 0.2))))
        max_tokens = max(256, min(8192, int(payload.get("max_tokens") or prev.get("max_tokens") or 2048)))
        max_steps = max(1, min(12, int(payload.get("max_steps") or prev.get("max_steps") or 8)))
        timeout_sec = max(5.0, min(180.0, float(payload.get("timeout_sec") or prev.get("timeout_sec") or 60.0)))
        system_prompt = str(payload.get("system_prompt") if payload.get("system_prompt") is not None else (prev.get("system_prompt") or "")).strip()[:2000]

        to_store = {
            "provider": provider,
            "api_url": api_url,
            "api_key": api_key,
            "model": model,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "max_steps": max_steps,
            "timeout_sec": timeout_sec,
            "system_prompt": system_prompt,
        }
        self.runtime_store.set_setting(AI_CONFIG_SETTING_KEY, to_store)
        return self.get_config(mask_key=True)

    def get_status(self, *, allow_write: bool = True) -> dict[str, Any]:
        cfg = self.get_config(mask_key=True)
        provider = cfg["provider"]
        has_key = bool(cfg["has_api_key"])
        api_url = cfg["api_url"]
        model = cfg["model"]
        live_llm = provider != "offline" and bool(api_url) and (has_key or provider == "ollama")
        if live_llm and "deepseek" in (provider + model).lower():
            mode = "deepseek_harness"
        elif live_llm:
            mode = "llm_harness"
        else:
            mode = "offline_harness"
        summary = self.mcp.tool_summary()
        cstats = self.memory.concurrency_stats()
        return {
            "ok": True,
            "mode": mode,
            "provider": provider,
            "model": model if live_llm else "offline-samp-harness",
            "configured_model": model,
            "live_llm": live_llm,
            "has_api_key": has_key,
            "key_source": cfg["key_source"],
            "supports_reasoning": ("reasoner" in model.lower() or "r1" in model.lower()) and live_llm,
            "allow_write": bool(allow_write) and (not self.mcp.read_only),
            "tool_count": summary["total"],
            "read_only_count": len(summary["read_only"]),
            "write_count": len(summary["write"]),
            "destructive_count": len(summary["destructive"]),
            "max_concurrency": self.max_concurrency,
            **cstats,
        }

    def test_connection(self, override: dict[str, Any] | None = None) -> dict[str, Any]:
        cfg = self.get_config(mask_key=False)
        if override:
            provider = str(override.get("provider") or cfg["provider"]).strip().lower()
            preset = PROVIDER_PRESETS.get(provider, PROVIDER_PRESETS["deepseek"])
            api_url = str(override.get("api_url") or cfg["api_url"] or preset["api_url"]).strip()
            api_key = str(override.get("api_key") or "").strip() or str(cfg.get("api_key") or "")
            model = str(override.get("model") or cfg["model"] or preset["default_model"]).strip()
            timeout_sec = float(override.get("timeout_sec") or cfg["timeout_sec"] or 25.0)
        else:
            provider = cfg["provider"]
            api_url = cfg["api_url"]
            api_key = str(cfg.get("api_key") or "")
            model = cfg["model"]
            timeout_sec = min(25.0, float(cfg["timeout_sec"]))

        if provider == "offline":
            return {"ok": True, "mode": "offline_harness", "model": "offline-samp-harness", "elapsed_ms": 0, "reply": "本地离线 Harness 就绪（29 个 MCP 工具可用）"}

        api_url = _validate_api_url(api_url, provider=provider)
        if provider != "ollama" and not api_key:
            return {"ok": False, "error": "未配置 API Key，请填入 DeepSeek API Key 或设置环境变量 DEEPSEEK_API_KEY"}

        t0 = time.perf_counter()
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        body: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": "请仅回复 OK"}],
            "stream": False,
            "max_tokens": 16,
        }
        req = urllib.request.Request(
            api_url,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=min(25.0, timeout_sec)) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            parsed = json.loads(raw)
            msg = (((parsed.get("choices") or [{}])[0]).get("message") or {}).get("content") or "OK"
            return {"ok": True, "provider": provider, "model": model, "elapsed_ms": elapsed_ms, "reply": str(msg).strip()[:120]}
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")[:260]
            return {"ok": False, "error": f"HTTP {exc.code}: {detail}"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # ===================== MCP 工具适配与安全审批 =====================

    def _openai_tools(self, *, allow_write: bool) -> list[dict[str, Any]]:
        tools: list[dict[str, Any]] = []
        for meta in self.mcp.list_tool_schemas():
            ann = meta.get("annotations") or {}
            is_write = not bool(ann.get("readOnlyHint", True))
            if is_write and not allow_write:
                continue
            schema = json.loads(json.dumps(meta.get("inputSchema") or {"type": "object", "properties": {}}))
            # 高危工具的 confirm 字段由 Harness 人类审批流统一注入，严禁模型自行填 confirm=true 绕过
            if ann.get("destructiveHint") and isinstance(schema.get("properties"), dict):
                schema["properties"].pop("confirm", None)
                if isinstance(schema.get("required"), list):
                    schema["required"] = [r for r in schema["required"] if r != "confirm"]
            tools.append(
                {
                    "type": "function",
                    "function": {
                        "name": meta["name"],
                        "description": str(meta.get("description") or meta["name"])[:320],
                        "parameters": schema,
                    },
                }
            )
        return tools

    def _tool_meta(self, tool_name: str) -> dict[str, Any] | None:
        entry = self.mcp._tools.get(tool_name)
        return entry[0] if entry else None

    def _needs_human_approval(self, tool_name: str, arguments: dict[str, Any]) -> bool:
        meta = self._tool_meta(tool_name)
        if not meta:
            return False
        if not bool((meta.get("annotations") or {}).get("destructiveHint")):
            return False
        # 保留期试跑（dry_run）或保存策略（save）与结果库压缩（vacuum）无破坏性，直接放行；真正删除或清理才挂起审批
        base = tool_name[len(self.mcp.tool_prefix):] if tool_name.startswith(self.mcp.tool_prefix) else tool_name
        if base == "manage_retention":
            action = str(arguments.get("action") or "save").lower()
            if action in ("dry_run", "save"):
                return False
        if base == "maintain_result_database":
            action = str(arguments.get("action") or "").lower()
            if action == "vacuum":
                return False
        return True

    def _execute_tool(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        session_id: str,
        client_id: str = "default",
        allow_write: bool,
        approved: bool = False,
    ) -> tuple[str, dict[str, Any]]:
        meta = self._tool_meta(tool_name)
        if not meta:
            return "error", {"error": f"未知工具: {tool_name}"}

        ann = meta.get("annotations") or {}
        risk_level = str(ann.get("riskLevel") or "read_only")
        is_write = not bool(ann.get("readOnlyHint", True))

        if is_write and (not allow_write or self.mcp.read_only):
            return "error", {"error": "当前处于只读模式，写操作需先点击顶栏锁按钮以管理员口令登录"}

        call_args = dict(arguments or {})
        if self._needs_human_approval(tool_name, call_args) and not approved:
            call_args.pop("confirm", None)
            summary = f"{tool_name}({json.dumps(_mask_secrets(call_args), ensure_ascii=False)})"
            apr = self.memory.create_approval(
                client_id=client_id,
                session_id=session_id,
                tool_name=tool_name,
                risk_level=risk_level,
                arguments=call_args,
                summary=summary[:240],
            )
            return "approval_required", apr

        if approved and bool(ann.get("destructiveHint")):
            call_args["confirm"] = True

        t0 = time.perf_counter()
        resp = self.mcp.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": f"h_{uuid.uuid4().hex[:8]}",
                "method": "tools/call",
                "params": {"name": tool_name, "arguments": call_args},
            },
            allow_write=allow_write,
        ) or {}
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        ok, payload = _parse_mcp_tool_output(resp)
        if ok:
            return "ok", {"result": payload, "elapsed_ms": elapsed_ms, "risk_level": risk_level, "is_write": is_write}
        err_msg = payload.get("error") if isinstance(payload, dict) else str(payload)
        return "error", {"error": str(err_msg or "执行失败"), "elapsed_ms": elapsed_ms, "risk_level": risk_level, "is_write": is_write}

    def resolve_approval(
        self,
        approval_id: str,
        *,
        approved: bool,
        allow_write: bool,
        session_id: str = "",
        client_id: str = "",
    ) -> dict[str, Any]:
        apr = self.memory.pop_approval(approval_id, client_id=client_id)
        if not apr:
            return {"ok": False, "error": "该审批单不存在、不属于当前终端或已过期，请重新发起指令。"}
        sid = session_id or apr["session_id"]
        cid = client_id or apr.get("client_id") or "default"
        if not approved:
            msg = f"已取消高危操作 `{apr['tool_name']}`，未产生任何变更。"
            self.memory.append_turn(sid, "", msg, client_id=cid)
            return {"ok": True, "approved": False, "tool_name": apr["tool_name"], "reply": msg, "actions": [], "mutated": False}

        st, payload = self._execute_tool(
            apr["tool_name"],
            apr["arguments"],
            session_id=sid,
            client_id=cid,
            allow_write=allow_write,
            approved=True,
        )
        if st == "ok":
            res = payload["result"]
            actions = self._extract_ui_actions(apr["tool_name"], apr["arguments"], res)
            msg = f"已确认并执行 `{apr['tool_name']}`（耗时 {payload.get('elapsed_ms', 0)}ms）。\n结果：{_summarize_json(res, 260)}"
            self.memory.append_turn(sid, "", msg, client_id=cid)
            return {
                "ok": True,
                "approved": True,
                "tool_name": apr["tool_name"],
                "result": res,
                "reply": msg,
                "actions": actions,
                "mutated": True,
            }
        err_msg = str(payload.get("error") or "执行失败")
        return {"ok": False, "approved": True, "tool_name": apr["tool_name"], "error": err_msg, "reply": f"执行失败：{err_msg}", "actions": [], "mutated": False}

    def steer_run(self, text: str, *, client_id: str, run_id: str = "", session_id: str = "") -> dict[str, Any]:
        return self.memory.steer_run(text, client_id=client_id, run_id=run_id, session_id=session_id)

    def cancel_run(self, *, client_id: str, run_id: str = "", session_id: str = "") -> dict[str, Any]:
        return self.memory.cancel_run(client_id=client_id, run_id=run_id, session_id=session_id)

    # ===================== UI 联动动作提取 =====================

    def _extract_ui_actions(self, tool_name: str, arguments: dict[str, Any], result: Any) -> list[dict[str, Any]]:
        actions: list[dict[str, Any]] = []
        base = tool_name[len(self.mcp.tool_prefix):] if tool_name.startswith(self.mcp.tool_prefix) else tool_name
        data = result if isinstance(result, dict) else {}

        if base in ("upsert_definition", "toggle_definition"):
            sid = data.get("id") or arguments.get("samp_id")
            name = data.get("samp_name") or data.get("name") or (f"#{sid}" if sid else "")
            if sid:
                actions.append({"type": "navigate", "label": f"编辑定义 {name}", "url": f"/definitions?edit={sid}"})
                actions.append({"type": "navigate", "label": f"查看曲线 {name}", "url": f"/query?id={sid}&range=day"})
            actions.append({"type": "refresh", "label": "刷新当前页"})
        elif base == "batch_table_sample":
            actions.append({"type": "navigate", "label": "查看采样定义", "url": "/definitions"})
            actions.append({"type": "refresh", "label": "刷新当前页"})
        elif base == "trigger_sample":
            ids_arg = arguments.get("ids") if isinstance(arguments.get("ids"), list) else []
            sid = data.get("definition_id") or arguments.get("samp_id") or (ids_arg[0] if ids_arg else None)
            if sid:
                actions.append({"type": "navigate", "label": f"查最新曲线 #{sid}", "url": f"/query?id={sid}&range=hour"})
            actions.append({"type": "refresh", "label": "刷新当前页"})
        elif base in ("query_samples", "query_series", "query_times_and_keys"):
            sid = arguments.get("samp_id") or data.get("definition_id")
            if sid:
                actions.append({"type": "navigate", "label": f"打开趋势分析 #{sid}", "url": f"/query?id={sid}&range=day"})
        elif base == "list_threshold_alarms":
            actions.append({"type": "navigate", "label": "打开越限告警", "url": "/runtime#alarms"})
            items = data.get("items") or []
            if items and isinstance(items[0], dict) and items[0].get("samp_id"):
                a0 = items[0]
                fld = urllib.parse.quote(str(a0.get("field") or ""))
                actions.append({"type": "navigate", "label": f"复盘告警点 #{a0['samp_id']}", "url": f"/query?id={a0['samp_id']}&field={fld}&range=hour"})
        elif base == "ack_threshold_alarms":
            actions.append({"type": "refresh", "label": "刷新告警列表"})
        elif base in ("get_runtime_logs",):
            actions.append({"type": "navigate", "label": "打开运行日志", "url": "/runtime#logs"})
        elif base in ("list_result_databases", "inspect_result_database", "get_retention_status", "maintain_result_database", "manage_retention"):
            actions.append({"type": "navigate", "label": "打开结果库管理", "url": "/runtime#storage"})
            if base in ("maintain_result_database", "manage_retention"):
                actions.append({"type": "refresh", "label": "刷新存储视图"})
        elif base in ("fleet_overview", "fleet_manage_node"):
            actions.append({"type": "navigate", "label": "打开多节点中心", "url": "/fleet"})
            if base == "fleet_manage_node":
                actions.append({"type": "refresh", "label": "刷新节点视图"})
        elif base == "delete_definition":
            actions.append({"type": "refresh", "label": "刷新定义列表"})
        elif base == "list_definitions":
            defs = data.get("definitions") or []
            if defs and isinstance(defs[0], dict) and defs[0].get("id"):
                d0 = defs[0]
                actions.append({"type": "navigate", "label": f"查看曲线 #{d0['id']}", "url": f"/query?id={d0['id']}&range=day"})
        return actions

    # ===================== DeepSeek / OpenAI 兼容流式请求 =====================

    def _build_system_prompt(self, context: dict[str, Any], cfg: dict[str, Any], *, allow_write: bool) -> str:
        page = str(context.get("page") or "dashboard")
        samp_id = context.get("samp_id")
        extra = str(context.get("summary") or "").strip()
        custom = str(cfg.get("system_prompt") or "").strip()
        perm_note = (
            "当前会话具备读写权限，可直接调用采样触发、定义修改、消警等工具；高危删除/清理直接调用即可，系统 Harness 会自动向用户弹出二次确认卡片。"
            if allow_write
            else "当前会话处于只读模式，仅可调用只读工具（巡检、查日志、查源库、查历史曲线、查告警与多节点状态）。"
        )
        return (
            f"{custom or '你是 SAMP（SQLite 实时库智能采样与监控平台）的实用型 AI 运维助手。'}\n"
            "工作原则：\n"
            "1. 始终使用简洁、准确、工程师风格的简体中文，直奔主题，严禁空泛套话；用表格或要点呈现关键数值、异常原因与下一步操作。\n"
            "2. 严禁编造采样点 ID、表名、字段名、告警或历史数值——必须优先调用提供的 `samp_*` 工具获取真实数据后再作答。\n"
            "3. 当用户提到「当前点」「这个点」且上下文给出了 `samp_id` 时，直接使用该 `samp_id`；不确定 ID 时先调用 `samp_list_definitions` 查询。\n"
            "4. 排查故障时串联 `samp_get_status` + `samp_get_runtime_logs(status='error')` + `samp_list_threshold_alarms` 给出根因与可执行修复建议。\n"
            f"5. {perm_note}\n"
            f"当前页面上下文：页面=`{page}`，选中采样点ID=`{samp_id if samp_id is not None else '无'}`"
            + (f"，页面摘要=`{extra[:240]}`" if extra else "")
            + "。"
        )

    def _stream_llm_round(
        self,
        *,
        api_url: str,
        api_key: str,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        temperature: float,
        max_tokens: int,
        timeout_sec: float,
        cancel_event: threading.Event | None = None,
    ) -> Iterator[tuple[str, Any]]:
        """发起单轮 DeepSeek / OpenAI 兼容流式请求（纯标准库 urllib，零额外依赖，支持中途立即中止）。"""
        headers = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        is_reasoner = "reasoner" in model.lower() or "r1" in model.lower()
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": True,
            "max_tokens": max_tokens,
        }
        if not is_reasoner:
            body["temperature"] = temperature
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"

        req = urllib.request.Request(
            api_url,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )

        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        tool_calls_acc: dict[int, dict[str, Any]] = {}

        try:
            resp = urllib.request.urlopen(req, timeout=timeout_sec)
        except urllib.error.HTTPError as exc:
            err_txt = exc.read().decode("utf-8", errors="ignore")[:320]
            raise RuntimeError(f"LLM HTTP {exc.code}: {err_txt}") from exc

        with resp:
            for raw_bytes in resp:
                if cancel_event is not None and cancel_event.is_set():
                    yield ("cancelled", {})
                    return
                line = raw_bytes.decode("utf-8", errors="replace").strip()
                if not line or not line.startswith("data:"):
                    continue
                data_s = line[5:].strip()
                if data_s == "[DONE]":
                    break
                try:
                    chunk = json.loads(data_s)
                except Exception:
                    continue
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}

                rc = delta.get("reasoning_content")
                if rc:
                    reasoning_parts.append(str(rc))
                    yield ("reasoning", str(rc))

                ct = delta.get("content")
                if ct:
                    content_parts.append(str(ct))
                    yield ("delta", str(ct))

                for tc in (delta.get("tool_calls") or []):
                    idx = int(tc.get("index", 0))
                    acc = tool_calls_acc.setdefault(
                        idx,
                        {
                            "id": tc.get("id") or f"call_{idx}_{uuid.uuid4().hex[:6]}",
                            "type": "function",
                            "function": {"name": "", "arguments": ""},
                        },
                    )
                    if tc.get("id"):
                        acc["id"] = tc["id"]
                    fn = tc.get("function") or {}
                    if fn.get("name"):
                        acc["function"]["name"] += str(fn["name"])
                    if fn.get("arguments"):
                        acc["function"]["arguments"] += str(fn["arguments"])

        ordered_calls = [
            tool_calls_acc[i]
            for i in sorted(tool_calls_acc.keys())
            if tool_calls_acc[i]["function"]["name"]
        ]
        yield (
            "turn_end",
            {
                "content": "".join(content_parts),
                "reasoning": "".join(reasoning_parts),
                "tool_calls": ordered_calls,
            },
        )

    # ===================== 离线实用 Harness（零 Key 真实工具闭环） =====================

    def _prefixed(self, base: str) -> str:
        return f"{self.mcp.tool_prefix}{base}"

    def _run_offline_harness(
        self,
        *,
        prompt: str,
        context: dict[str, Any],
        session_id: str,
        client_id: str = "default",
        active_run: _ActiveRun | None = None,
        allow_write: bool,
        fallback_reason: str = "",
    ) -> Iterator[tuple[str, dict[str, Any]]]:
        text = prompt.strip()
        low = text.lower()
        tool_trace: list[dict[str, Any]] = []
        ui_actions: list[dict[str, Any]] = []
        suggested: list[str] = []
        mutated = False

        def call_step(base_name: str, args: dict[str, Any]) -> tuple[str, dict[str, Any]]:
            nonlocal mutated
            tname = self._prefixed(base_name)
            meta = self._tool_meta(tname) or {}
            risk = str((meta.get("annotations") or {}).get("riskLevel") or "read_only")
            yield_start = {"tool": tname, "risk_level": risk, "arguments": _mask_secrets(args)}
            return tname, yield_start

        def _extract_id(default_id: Any = None) -> int | None:
            m = re.search(r"(?:#|id\s*[=:：]?\s*|采样点\s*#?)(\d+)", text, re.IGNORECASE)
            if m:
                return int(m.group(1))
            if default_id is not None and str(default_id).isdigit():
                return int(default_id)
            return None

        def _finish(reply: str, pending_approval: dict[str, Any] | None = None) -> Iterator[tuple[str, dict[str, Any]]]:
            if active_run is not None:
                if active_run.cancel_event.is_set():
                    yield ("cancelled", {"run_id": active_run.run_id, "session_id": session_id, "client_id": client_id, "message": "已中止当前指令"})
                    return
                new_steers = active_run.drain_steers()
                for st_txt in new_steers:
                    yield ("steer_applied", {"run_id": active_run.run_id, "text": st_txt})
                if active_run.steers_applied:
                    reply += "\n\n**已附带补充/修正指令**：" + "；".join(f"`{s}`" for s in active_run.steers_applied)
            if fallback_reason:
                reply = f"> 外部模型暂不可用（`{fallback_reason[:120]}`），已自动切换本地 Harness 完成执行。\n\n{reply}"
            self.memory.append_turn(session_id, text, reply, client_id=client_id)
            for i in range(0, len(reply), 48):
                if active_run is not None and active_run.cancel_event.is_set():
                    yield ("cancelled", {"run_id": active_run.run_id, "session_id": session_id, "client_id": client_id, "message": "已中止当前指令"})
                    return
                yield ("delta", {"text": reply[i : i + 48]})
            dedup: list[dict[str, Any]] = []
            seen: set[str] = set()
            for a in ui_actions:
                k = f"{a.get('type')}:{a.get('url') or a.get('label')}"
                if k not in seen:
                    seen.add(k)
                    dedup.append(a)
            yield (
                "done",
                {
                    "ok": True,
                    "run_id": active_run.run_id if active_run else "",
                    "client_id": client_id,
                    "session_id": session_id,
                    "mode": "offline_harness",
                    "model": "offline-samp-harness",
                    "reply": reply,
                    "tool_trace": tool_trace,
                    "actions": dedup,
                    "suggested_prompts": suggested[:4],
                    "pending_approval": pending_approval,
                    "steers": list(active_run.steers_applied) if active_run else [],
                    "mutated": mutated,
                },
            )

        # 1. 高危删除采样点（真实 Human-in-the-Loop 审批）
        if any(k in text for k in ("删除采样点", "删掉采样点", "删除定义")) or re.search(r"delete\s+def", low):
            sid = _extract_id(context.get("samp_id"))
            if sid is None:
                yield from _finish("请指明要删除的采样点 ID，例如：`删除采样点 #3`。")
                return
            tname, ev = call_step("delete_definition", {"samp_id": sid})
            yield ("tool_start", ev)
            st, pl = self._execute_tool(tname, {"samp_id": sid}, session_id=session_id, client_id=client_id, allow_write=allow_write)
            if st == "approval_required":
                yield ("approval_required", pl)
                tool_trace.append({"tool": tname, "risk_level": "destructive", "status": "pending_approval", "summary": "等待人工二次确认"})
                yield from _finish(f"检测到高危操作 `{tname}`（删除采样点 `#{sid}`），已暂停并在下方弹出确认单，请确认或取消。", pending_approval=pl)
                return
            err = str(pl.get("error") or "拦截")
            tool_trace.append({"tool": tname, "risk_level": "destructive", "status": "error", "summary": err})
            yield ("tool_result", tool_trace[-1])
            yield from _finish(f"无法执行删除：{err}")
            return

        # 2. 多节点边缘汇聚巡检
        if any(k in text for k in ("多节点", "边缘节点", "跨站", "工控机", "fleet")):
            tname, ev = call_step("fleet_overview", {"include_local": True})
            yield ("status", {"stage": "tool", "message": "正在聚合多节点边缘运行态…"})
            yield ("tool_start", ev)
            st, pl = self._execute_tool(tname, {"include_local": True}, session_id=session_id, allow_write=allow_write)
            if st == "ok":
                res = pl["result"]
                tool_trace.append({"tool": tname, "risk_level": "read_only", "status": "ok", "elapsed_ms": pl["elapsed_ms"], "summary": f"节点 {len(res.get('nodes') or [])} 台"})
                yield ("tool_result", tool_trace[-1])
                ui_actions.extend(self._extract_ui_actions(tname, {}, res))
                s = res.get("summary") or {}
                lines = [
                    f"### 多节点边缘汇聚概览",
                    f"- 节点在线：**{s.get('online_nodes', 0)} / {s.get('total_nodes', 0)}** · 故障采样点：**{s.get('failed_definitions', 0)}** · 未确认越限告警：**{s.get('unacked_alarms', 0)}**",
                ]
                for nd in (res.get("nodes") or [])[:8]:
                    state = "在线" if nd.get("online") else f"离线({nd.get('error') or '不可达'})"
                    lines.append(f"- **{nd.get('name')}**（`{nd.get('zone') or '默认区'}`）：{state} · 延迟 `{nd.get('latency_ms', '-')}ms` · 未消警 `{nd.get('unacked_alarms', 0)}`")
                suggested = ["每日值班巡检", "查看未确认越限告警"]
                yield from _finish("\n".join(lines))
                return

        # 2.5 全面值班巡检（优先于单一告警/日志关键词，串联 status + alarms + storage）
        if any(k in text for k in ("巡检", "值班", "概览", "健康", "运行状态", "状态汇总")) and not any(
            k in text for k in ("多节点", "边缘节点", "跨站", "工控机", "fleet")
        ):
            yield ("status", {"stage": "tool", "message": "正在执行 SAMP 全量值班巡检…"})
            t1, ev1 = call_step("get_status", {"include_logs": True, "log_limit": 15})
            yield ("tool_start", ev1)
            st1, pl1 = self._execute_tool(t1, {"include_logs": True, "log_limit": 15}, session_id=session_id, allow_write=allow_write)
            t2, ev2 = call_step("list_threshold_alarms", {"only_unacked": True, "limit": 10})
            yield ("tool_start", ev2)
            st2, pl2 = self._execute_tool(t2, {"only_unacked": True, "limit": 10}, session_id=session_id, allow_write=allow_write)
            t3, ev3 = call_step("list_result_databases", {})
            yield ("tool_start", ev3)
            st3, pl3 = self._execute_tool(t3, {}, session_id=session_id, allow_write=allow_write)

            lines = ["### SAMP 值班巡检简报"]
            if st1 == "ok":
                res1 = pl1["result"]
                tool_trace.append({"tool": t1, "risk_level": "read_only", "status": "ok", "elapsed_ms": pl1["elapsed_ms"], "summary": "运行态获取成功"})
                yield ("tool_result", tool_trace[-1])
                sched = res1.get("scheduler") or {}
                items = res1.get("items") or res1.get("definitions") or []
                failed_pts = [x for x in items if x.get("last_status") == "error"]
                enabled_cnt = sum(1 for x in items if x.get("enabled"))
                recent_logs = res1.get("recent_logs") or res1.get("logs") or []
                fail_logs = [lg for lg in recent_logs if lg.get("status") == "error"]
                lines.append(
                    f"- 调度器：**{'运行中' if sched.get('enabled') else '已禁用'}** · 采样点：**{enabled_cnt} / {len(items)}** 启用 · 故障点：**{len(failed_pts)}** 个 · 近 {len(recent_logs)} 次失败 **{len(fail_logs)}** 次"
                )
                for fp in failed_pts[:5]:
                    fname = fp.get("name") or fp.get("samp_name") or f"采样点#{fp.get('id')}"
                    lines.append(f"  - 异常点 `#{fp.get('id')}` **{fname}**：`{fp.get('last_error') or '采集失败'}`")
                if fail_logs and not failed_pts:
                    lines.append(f"  - 最近失败：`{fail_logs[0].get('samp_name')}` — `{fail_logs[0].get('message') or '未知错误'}`")
                if failed_pts or fail_logs:
                    ui_actions.append({"type": "navigate", "label": "排查运行日志", "url": "/runtime#logs"})
            if st2 == "ok":
                alarms = pl2["result"].get("items") or []
                tool_trace.append({"tool": t2, "risk_level": "read_only", "status": "ok", "elapsed_ms": pl2["elapsed_ms"], "summary": f"未确认告警 {len(alarms)} 条"})
                yield ("tool_result", tool_trace[-1])
                lines.append(f"- 未确认越限告警：**{len(alarms)}** 条")
                if alarms:
                    ui_actions.extend(self._extract_ui_actions(t2, {}, pl2["result"]))
            if st3 == "ok":
                dbs = pl3["result"].get("items") or pl3["result"].get("databases") or []
                total_mb = sum(int(d.get("size_bytes") or 0) for d in dbs) / (1024 * 1024)
                orphans = sum(1 for d in dbs if d.get("is_orphan"))
                tool_trace.append({"tool": t3, "risk_level": "read_only", "status": "ok", "elapsed_ms": pl3["elapsed_ms"], "summary": f"{len(dbs)} 库 / {total_mb:.2f}MB"})
                yield ("tool_result", tool_trace[-1])
                lines.append(f"- 结果库：**{len(dbs)}** 个 · 占用 **{total_mb:.2f} MB** · 孤儿库 **{orphans}** 个")
                ui_actions.append({"type": "navigate", "label": "打开结果库管理", "url": "/runtime#storage"})
            suggested = ["排查近期失败日志", "列出全部采样点", "查看多节点边缘状态"]
            yield from _finish("\n".join(lines))
            return

        # 3. 确认/消警全部越限告警
        if any(k in text for k in ("确认全部告警", "一键消警", "全部消警", "确认越限")):
            tname, ev = call_step("ack_threshold_alarms", {"ack_all": True})
            yield ("tool_start", ev)
            st, pl = self._execute_tool(tname, {"ack_all": True}, session_id=session_id, allow_write=allow_write)
            if st == "ok":
                mutated = True
                res = pl["result"]
                tool_trace.append({"tool": tname, "risk_level": "write", "status": "ok", "elapsed_ms": pl["elapsed_ms"], "summary": _summarize_json(res, 120)})
                yield ("tool_result", tool_trace[-1])
                ui_actions.extend(self._extract_ui_actions(tname, {}, res))
                yield from _finish(f"已批量确认全部未消警越限告警（影响条数：`{res.get('acked', res.get('updated', 0))}`）。")
                return
            err = str(pl.get("error") or "执行失败")
            tool_trace.append({"tool": tname, "risk_level": "write", "status": "error", "summary": err})
            yield ("tool_result", tool_trace[-1])
            yield from _finish(f"消警失败：{err}")
            return

        # 4. 查看越限告警
        if any(k in text for k in ("越限", "告警", "alarm")):
            tname, ev = call_step("list_threshold_alarms", {"only_unacked": True, "limit": 20})
            yield ("tool_start", ev)
            st, pl = self._execute_tool(tname, {"only_unacked": True, "limit": 20}, session_id=session_id, allow_write=allow_write)
            if st == "ok":
                res = pl["result"]
                items = res.get("items") or []
                tool_trace.append({"tool": tname, "risk_level": "read_only", "status": "ok", "elapsed_ms": pl["elapsed_ms"], "summary": f"未确认告警 {len(items)} 条"})
                yield ("tool_result", tool_trace[-1])
                ui_actions.extend(self._extract_ui_actions(tname, {}, res))
                if not items:
                    suggested = ["每日值班巡检", "排查失败日志"]
                    yield from _finish("当前无未确认阈值越限告警，各监测字段处于正常范围。")
                    return
                lines = [f"### 当前未确认越限告警（{len(items)} 条）"]
                for a in items[:10]:
                    lines.append(
                        f"- `#{a.get('id')}` **{a.get('samp_name')}** · `{a.get('field')}` = `{a.get('value')}`（阈值 `{a.get('min_value')} ~ {a.get('max_value')}` · {a.get('severity')}）"
                    )
                suggested = ["一键消警全部越限告警", "排查失败日志"]
                yield from _finish("\n".join(lines))
                return

        # 5. 立即触发采样
        if any(k in text for k in ("全部采样", "触发采样", "立即采样", "手动采样", "采一次")):
            sid = None if "全部" in text else _extract_id(context.get("samp_id"))
            targs: dict[str, Any] = {"all_enabled": True, "blocking": True} if sid is None else {"ids": [sid], "blocking": True}
            tname, ev = call_step("trigger_sample", targs)
            yield ("status", {"stage": "tool", "message": "正在触发实时采样…"})
            yield ("tool_start", ev)
            st, pl = self._execute_tool(tname, targs, session_id=session_id, allow_write=allow_write)
            if st == "ok":
                mutated = True
                res = pl["result"]
                tool_trace.append({"tool": tname, "risk_level": "write", "status": "ok", "elapsed_ms": pl["elapsed_ms"], "summary": _summarize_json(res, 160)})
                yield ("tool_result", tool_trace[-1])
                ui_actions.extend(self._extract_ui_actions(tname, targs, res))
                results_arr = res.get("results") if isinstance(res.get("results"), list) else []
                first_r = results_arr[0] if results_arr and isinstance(results_arr[0], dict) else res
                if sid is None:
                    yield from _finish(f"已触发全部已启用采样点：成功 `{res.get('succeeded', res.get('ok', len(results_arr)))}` / 失败 `{res.get('failed', 0)}`。")
                else:
                    yield from _finish(f"采样点 `#{sid}` 已完成即时采样：写入 `{first_r.get('rows_written', 0)}` 行，落盘 `{first_r.get('relative_path') or first_r.get('database') or '-'}`。")
                return
            err = str(pl.get("error") or "执行失败")
            tool_trace.append({"tool": tname, "risk_level": "write", "status": "error", "summary": err})
            yield ("tool_result", tool_trace[-1])
            yield from _finish(f"触发采样失败：{err}")
            return

        # 6. 排查失败日志
        if any(k in text for k in ("失败", "日志", "排障", "故障", "报错", "异常", "error", "log")):
            tname, ev = call_step("get_runtime_logs", {"status": "error", "limit": 20})
            yield ("tool_start", ev)
            st, pl = self._execute_tool(tname, {"status": "error", "limit": 20}, session_id=session_id, allow_write=allow_write)
            if st == "ok":
                res = pl["result"]
                logs = res.get("logs") or []
                tool_trace.append({"tool": tname, "risk_level": "read_only", "status": "ok", "elapsed_ms": pl["elapsed_ms"], "summary": f"失败日志 {len(logs)} 条"})
                yield ("tool_result", tool_trace[-1])
                ui_actions.extend(self._extract_ui_actions(tname, {}, res))
                if not logs:
                    suggested = ["每日值班巡检", "查看未确认越限告警"]
                    yield from _finish("近期执行日志中 **无失败记录**，全部采样任务运行正常。")
                    return
                lines = [f"### 近期失败日志（{len(logs)} 条）"]
                for lg in logs[:10]:
                    lines.append(f"- **{lg.get('samp_name')}** (`#{lg.get('samp_id')}`, `{lg.get('trigger')}`): `{lg.get('message') or '未知错误'}`")
                suggested = ["查看采样点定义列表", "检查结果库存储占用"]
                yield from _finish("\n".join(lines))
                return

        # 7. 探索源库 / 源表
        if any(k in text for k in ("源库", "源表", "数据库列表", "source")):
            t1, ev1 = call_step("list_source_databases", {})
            yield ("tool_start", ev1)
            st1, pl1 = self._execute_tool(t1, {}, session_id=session_id, allow_write=allow_write)
            if st1 == "ok":
                res1 = pl1["result"]
                dbs = res1.get("databases") or []
                tool_trace.append({"tool": t1, "risk_level": "read_only", "status": "ok", "elapsed_ms": pl1["elapsed_ms"], "summary": f"源库 {len(dbs)} 个"})
                yield ("tool_result", tool_trace[-1])
                lines = [f"### 发现 {len(dbs)} 个 SQLite 源数据库", ""]
                for d in dbs[:12]:
                    lines.append(f"- `{d}`")
                if dbs:
                    t2, ev2 = call_step("list_source_tables", {"source_database": dbs[0]})
                    yield ("tool_start", ev2)
                    st2, pl2 = self._execute_tool(t2, {"source_database": dbs[0]}, session_id=session_id, allow_write=allow_write)
                    if st2 == "ok":
                        tbls = (pl2["result"].get("tables") or [])
                        tool_trace.append({"tool": t2, "risk_level": "read_only", "status": "ok", "elapsed_ms": pl2["elapsed_ms"], "summary": f"首库 {len(tbls)} 张表"})
                        yield ("tool_result", tool_trace[-1])
                        lines.append(f"\n**首库 `{dbs[0]}` 包含 {len(tbls)} 张表**：")
                        for tb in tbls[:10]:
                            lines.append(f"- `{tb.get('name')}`（{tb.get('row_count', 0)} 行，{len(tb.get('columns') or [])} 列）")
                ui_actions.append({"type": "navigate", "label": "打开采样定义", "url": "/definitions"})
                suggested = ["列出全部采样点", "每日值班巡检"]
                yield from _finish("\n".join(lines))
                return

        # 8. 存储空间 / 孤儿库 / 归档策略
        if any(k in text for k in ("存储", "结果库", "孤儿", "磁盘", "空间", "归档", "保留期", "storage", "retention")):
            t1, ev1 = call_step("list_result_databases", {})
            yield ("tool_start", ev1)
            st1, pl1 = self._execute_tool(t1, {}, session_id=session_id, allow_write=allow_write)
            t2, ev2 = call_step("get_retention_status", {})
            yield ("tool_start", ev2)
            st2, pl2 = self._execute_tool(t2, {}, session_id=session_id, allow_write=allow_write)
            lines = ["### 结果库存储与滚动归档态势"]
            if st1 == "ok":
                dbs = pl1["result"].get("items") or pl1["result"].get("databases") or []
                total_mb = sum(int(d.get("size_bytes") or 0) for d in dbs) / (1024 * 1024)
                orphans = [d for d in dbs if d.get("is_orphan")]
                tool_trace.append({"tool": t1, "risk_level": "read_only", "status": "ok", "elapsed_ms": pl1["elapsed_ms"], "summary": f"{len(dbs)} 库 / {total_mb:.2f}MB"})
                yield ("tool_result", tool_trace[-1])
                ui_actions.extend(self._extract_ui_actions(t1, {}, pl1["result"]))
                lines.append(f"- 结果库总数：**{len(dbs)}** 个 · 总占用：**{total_mb:.2f} MB** · 孤儿库：**{len(orphans)}** 个")
                for d in sorted(dbs, key=lambda x: int(x.get("size_bytes") or 0), reverse=True)[:6]:
                    mb = int(d.get("size_bytes") or 0) / (1024 * 1024)
                    tag = " [孤儿]" if d.get("is_orphan") else ""
                    db_label = d.get("file") or d.get("relative_path") or d.get("filename") or d.get("path") or "-"
                    lines.append(f"- `{db_label}`：{mb:.2f} MB{tag}")
            if st2 == "ok":
                ret = pl2["result"].get("policy") or pl2["result"]
                tool_trace.append({"tool": t2, "risk_level": "read_only", "status": "ok", "elapsed_ms": pl2["elapsed_ms"], "summary": f"enabled={ret.get('enabled')}"})
                yield ("tool_result", tool_trace[-1])
                lines.append(f"- 滚动归档：**{'已启用' if ret.get('enabled') else '未启用'}** · 保留天数 `{ret.get('max_age_days', '-')}` 天 · 容量上限 `{ret.get('max_total_mb', '-')}` MB")
            suggested = ["每日值班巡检", "列出全部采样点"]
            yield from _finish("\n".join(lines))
            return

        # 9. 历史趋势 / 最近数据分析
        if any(k in text for k in ("趋势", "曲线", "历史", "统计", "分析", "最近数据", "trend", "query")):
            sid = _extract_id(context.get("samp_id"))
            if sid is None:
                # 自动取第一个采样点
                t_d, ev_d = call_step("list_definitions", {})
                yield ("tool_start", ev_d)
                st_d, pl_d = self._execute_tool(t_d, {}, session_id=session_id, allow_write=allow_write)
                if st_d == "ok":
                    defs = pl_d["result"].get("definitions") or []
                    tool_trace.append({"tool": t_d, "risk_level": "read_only", "status": "ok", "elapsed_ms": pl_d["elapsed_ms"], "summary": f"{len(defs)} 个采样点"})
                    yield ("tool_result", tool_trace[-1])
                    if defs:
                        sid = int(defs[0]["id"])
            if sid is not None:
                now = int(time.time())
                targs = {"samp_id": sid, "start": now - 86400, "end": now, "agg": "avg", "max_points": 120}
                tname, ev = call_step("query_series", targs)
                yield ("tool_start", ev)
                st, pl = self._execute_tool(tname, targs, session_id=session_id, allow_write=allow_write)
                if st == "ok":
                    res = pl["result"]
                    series = res.get("series") or []
                    tool_trace.append({"tool": tname, "risk_level": "read_only", "status": "ok", "elapsed_ms": pl["elapsed_ms"], "summary": f"曲线 {len(series)} 条"})
                    yield ("tool_result", tool_trace[-1])
                    ui_actions.extend(self._extract_ui_actions(tname, targs, res))
                    lines = [f"### 采样点 `#{sid}` 近 24 小时趋势统计（共 {len(series)} 条序列）"]
                    for s in series[:8]:
                        st_obj = s.get("stats") or {}
                        lines.append(
                            f"- `{s.get('row_key')}.{s.get('field')}`：最新 `{st_obj.get('last', '-')}` · 均值 `{st_obj.get('avg', '-')}` · 最小 `{st_obj.get('min', '-')}` · 最大 `{st_obj.get('max', '-')}`"
                        )
                    if not series:
                        lines.append("- 最近 24 小时暂无数值记录，可点击触发一次即时采样。")
                    suggested = [f"立即触发采样 #{sid}", "查看未确认越限告警"]
                    yield from _finish("\n".join(lines))
                    return

        # 10. 列出全部采样点
        if any(k in text for k in ("采样点", "定义", "列表", "有哪些点", "definitions")):
            tname, ev = call_step("list_definitions", {})
            yield ("tool_start", ev)
            st, pl = self._execute_tool(tname, {}, session_id=session_id, allow_write=allow_write)
            if st == "ok":
                defs = pl["result"].get("definitions") or []
                tool_trace.append({"tool": tname, "risk_level": "read_only", "status": "ok", "elapsed_ms": pl["elapsed_ms"], "summary": f"共 {len(defs)} 个定义"})
                yield ("tool_result", tool_trace[-1])
                ui_actions.extend(self._extract_ui_actions(tname, {}, pl["result"]))
                lines = [f"### 采样点定义清单（共 {len(defs)} 个）"]
                for d in defs[:12]:
                    en = "启用" if d.get("enabled") else "停用"
                    mode = d.get("start_mode") or "periodic"
                    lines.append(f"- `#{d.get('id')}` **{d.get('samp_name')}**（{en} · `{mode}` · `{d.get('interval_seconds', 0)}s` · 表 `{d.get('source_table')}`）")
                if not defs:
                    lines.append("- 当前尚未配置采样点，可先探索源库后创建。")
                suggested = ["探索源库与源表", "每日值班巡检"]
                yield from _finish("\n".join(lines))
                return

        # 11. 默认：全面值班巡检简报（串联 status + alarms + storage）
        yield ("status", {"stage": "tool", "message": "正在执行 SAMP 值班巡检…"})
        t1, ev1 = call_step("get_status", {"include_logs": True, "log_limit": 10})
        yield ("tool_start", ev1)
        st1, pl1 = self._execute_tool(t1, {"include_logs": True, "log_limit": 10}, session_id=session_id, allow_write=allow_write)
        t2, ev2 = call_step("list_threshold_alarms", {"only_unacked": True, "limit": 10})
        yield ("tool_start", ev2)
        st2, pl2 = self._execute_tool(t2, {"only_unacked": True, "limit": 10}, session_id=session_id, allow_write=allow_write)

        lines = ["### SAMP 值班巡检简报"]
        if st1 == "ok":
            res1 = pl1["result"]
            tool_trace.append({"tool": t1, "risk_level": "read_only", "status": "ok", "elapsed_ms": pl1["elapsed_ms"], "summary": "运行态获取成功"})
            yield ("tool_result", tool_trace[-1])
            sched = res1.get("scheduler") or {}
            items = res1.get("items") or res1.get("definitions") or []
            failed_pts = [x for x in items if x.get("last_status") == "error"]
            enabled_cnt = sum(1 for x in items if x.get("enabled"))
            lines.append(f"- 调度器：**{'运行中' if sched.get('enabled') else '已禁用'}** · 采样点：**{enabled_cnt} / {len(items)}** 启用 · 异常点：**{len(failed_pts)}** 个")
            if failed_pts:
                for fp in failed_pts[:5]:
                    fname = fp.get("name") or fp.get("samp_name") or f"采样点#{fp.get('id')}"
                    lines.append(f"  - 故障点 `#{fp.get('id')}` **{fname}**：`{fp.get('last_error') or '采集失败'}`")
        if st2 == "ok":
            alarms = pl2["result"].get("items") or []
            tool_trace.append({"tool": t2, "risk_level": "read_only", "status": "ok", "elapsed_ms": pl2["elapsed_ms"], "summary": f"未确认告警 {len(alarms)} 条"})
            yield ("tool_result", tool_trace[-1])
            lines.append(f"- 未确认越限告警：**{len(alarms)}** 条")
            if alarms:
                ui_actions.extend(self._extract_ui_actions(t2, {}, pl2["result"]))

        lines.append("\n> 当前为本地离线 Harness 模式。点击右上角齿轮填入 **DeepSeek API Key** 后，可解锁 `deepseek-chat` / `deepseek-reasoner` 自由多轮推理与全部 29 个 MCP 工具自动编排。")
        ui_actions.append({"type": "navigate", "label": "打开监控大屏", "url": "/dashboard"})
        suggested = ["排查近期失败日志", "列出全部采样点", "检查结果库存储与归档", "查看多节点边缘状态"]
        yield from _finish("\n".join(lines))

    # ===================== 统一对外流式 ReAct 入口 =====================

    def run_stream(
        self,
        *,
        prompt: str,
        context: dict[str, Any] | None = None,
        history: list[dict[str, Any]] | None = None,
        session_id: str = "",
        client_id: str = "",
        run_id: str = "",
        allow_write: bool = True,
    ) -> Iterator[tuple[str, dict[str, Any]]]:
        """DeepSeek + MCP Agent Harness 多人并发隔离流式生成器（支持实时 Steer 与 Cancel）。"""
        cid = _norm_client_id(client_id)
        sid = (session_id or "").strip() or f"s_{uuid.uuid4().hex[:10]}"
        ctx = dict(context or {})
        cfg = self.get_config(mask_key=False)
        provider = cfg["provider"]
        api_url = cfg["api_url"]
        api_key = str(cfg.get("api_key") or "")
        model = cfg["model"]
        temperature = float(cfg["temperature"])
        max_tokens = int(cfg["max_tokens"])
        max_steps = int(cfg["max_steps"])
        timeout_sec = float(cfg["timeout_sec"])
        effective_write = bool(allow_write) and (not self.mcp.read_only)

        active_run = self.memory.register_run(client_id=cid, session_id=sid, run_id=run_id)
        yield ("run_started", {"run_id": active_run.run_id, "client_id": cid, "session_id": sid})

        try:
            live_llm = provider != "offline" and bool(api_url) and (bool(api_key) or provider == "ollama")
            if not live_llm:
                yield from self._run_offline_harness(
                    prompt=prompt,
                    context=ctx,
                    session_id=sid,
                    client_id=cid,
                    active_run=active_run,
                    allow_write=effective_write,
                )
                return

            try:
                _validate_api_url(api_url, provider=provider)
            except Exception as exc:
                yield ("error", {"error": f"AI 接口地址无效：{exc}"})
                return

            mode_name = "deepseek_harness" if "deepseek" in (provider + model).lower() else "llm_harness"
            yield ("status", {"stage": "thinking", "message": f"正在连接 {model}（Agent Harness）…"})

            messages: list[dict[str, Any]] = [
                {"role": "system", "content": self._build_system_prompt(ctx, cfg, allow_write=effective_write)}
            ]
            saved_hist = self.memory.get_history(sid, client_id=cid)
            if saved_hist:
                messages.extend(saved_hist[-12:])
            elif history:
                for h in history[-6:]:
                    if isinstance(h, dict) and h.get("role") in ("user", "assistant") and h.get("content"):
                        messages.append({"role": h["role"], "content": str(h["content"])})
            messages.append({"role": "user", "content": prompt})

            tools = self._openai_tools(allow_write=effective_write)
            tool_trace: list[dict[str, Any]] = []
            ui_actions: list[dict[str, Any]] = []
            all_reasoning: list[str] = []
            final_reply = ""
            pending_approval: dict[str, Any] | None = None
            mutated = False

            def _apply_pending_steers() -> list[str]:
                new_steers = active_run.drain_steers()
                for st_txt in new_steers:
                    messages.append(
                        {
                            "role": "user",
                            "content": f"【用户执行中实时补充/修正指令】：{st_txt}\n请结合此前已获取的数据优先按本补充指令调整并落实最终输出。",
                        }
                    )
                return new_steers

            for step_idx in range(1, max_steps + 1):
                if active_run.cancel_event.is_set():
                    yield ("cancelled", {"run_id": active_run.run_id, "client_id": cid, "session_id": sid, "message": "已中止当前指令"})
                    return

                for st_txt in _apply_pending_steers():
                    yield ("steer_applied", {"run_id": active_run.run_id, "text": st_txt})

                turn_content = ""
                turn_reasoning = ""
                turn_tool_calls: list[dict[str, Any]] = []
                was_cancelled = False
                try:
                    for ev_type, ev_val in self._stream_llm_round(
                        api_url=api_url,
                        api_key=api_key,
                        model=model,
                        messages=messages,
                        tools=tools,
                        temperature=temperature,
                        max_tokens=max_tokens,
                        timeout_sec=timeout_sec,
                        cancel_event=active_run.cancel_event,
                    ):
                        if ev_type == "cancelled":
                            was_cancelled = True
                            break
                        if ev_type == "reasoning":
                            yield ("reasoning", {"text": ev_val})
                        elif ev_type == "delta":
                            yield ("delta", {"text": ev_val})
                        elif ev_type == "turn_end":
                            turn_content = ev_val["content"]
                            turn_reasoning = ev_val["reasoning"]
                            turn_tool_calls = ev_val["tool_calls"]
                except Exception as exc:
                    if step_idx == 1:
                        yield ("status", {"stage": "fallback", "message": f"{model} 调用异常，自动降级至本地 Harness…"})
                        yield from self._run_offline_harness(
                            prompt=prompt,
                            context=ctx,
                            session_id=sid,
                            client_id=cid,
                            active_run=active_run,
                            allow_write=effective_write,
                            fallback_reason=str(exc),
                        )
                        return
                    yield ("error", {"error": f"{model} 请求失败：{exc}"})
                    return

                if was_cancelled or active_run.cancel_event.is_set():
                    yield ("cancelled", {"run_id": active_run.run_id, "client_id": cid, "session_id": sid, "message": "已中止当前指令"})
                    return

                if turn_reasoning:
                    all_reasoning.append(turn_reasoning)

                if not turn_tool_calls:
                    # 如果模型刚结束本轮回答时恰好有新的实时补充指令到达，再进一轮落实补充指令
                    extra_steers = _apply_pending_steers()
                    if extra_steers and step_idx < max_steps:
                        messages.insert(-len(extra_steers), {"role": "assistant", "content": turn_content or ""})
                        for st_txt in extra_steers:
                            yield ("steer_applied", {"run_id": active_run.run_id, "text": st_txt})
                        yield ("delta", {"text": "\n\n---\n\n"})
                        continue
                    final_reply = turn_content or "已完成。"
                    break

                assistant_msg: dict[str, Any] = {
                    "role": "assistant",
                    "content": turn_content or "",
                    "tool_calls": turn_tool_calls,
                }
                if turn_reasoning and ("reasoner" in model.lower() or "r1" in model.lower()):
                    assistant_msg["reasoning_content"] = turn_reasoning
                messages.append(assistant_msg)

                for tc in turn_tool_calls:
                    if active_run.cancel_event.is_set():
                        yield ("cancelled", {"run_id": active_run.run_id, "client_id": cid, "session_id": sid, "message": "已中止当前指令"})
                        return
                    tname = tc["function"]["name"]
                    raw_arg_s = tc["function"].get("arguments") or "{}"
                    try:
                        targs = json.loads(raw_arg_s) if isinstance(raw_arg_s, str) else dict(raw_arg_s)
                    except Exception:
                        targs = {}
                    meta = self._tool_meta(tname) or {}
                    risk = str((meta.get("annotations") or {}).get("riskLevel") or "read_only")

                    yield ("status", {"stage": "tool", "message": f"第 {step_idx} 步：执行 `{tname}`…"})
                    yield ("tool_start", {"tool": tname, "risk_level": risk, "arguments": _mask_secrets(targs)})

                    st, payload = self._execute_tool(
                        tname,
                        targs,
                        session_id=sid,
                        client_id=cid,
                        allow_write=effective_write,
                        approved=False,
                    )
                    if st == "approval_required":
                        pending_approval = payload
                        yield ("approval_required", payload)
                        tool_trace.append({"tool": tname, "risk_level": risk, "status": "pending_approval", "summary": "等待人工二次确认"})
                        final_reply = f"操作 `{tname}` 属于高危变更，已暂停并生成确认单，请在下方点击「确认执行」或「取消」。"
                        yield ("delta", {"text": final_reply})
                        break

                    if st == "ok":
                        res = payload["result"]
                        if payload.get("is_write"):
                            mutated = True
                        ui_actions.extend(self._extract_ui_actions(tname, targs, res))
                        trace_item = {
                            "tool": tname,
                            "risk_level": risk,
                            "status": "ok",
                            "elapsed_ms": payload.get("elapsed_ms", 0),
                            "summary": _summarize_json(res, 220),
                        }
                        tool_trace.append(trace_item)
                        yield ("tool_result", trace_item)
                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": tc["id"],
                                "content": _summarize_json(res, 3600),
                            }
                        )
                    else:
                        err_s = str(payload.get("error") or "执行失败")
                        trace_item = {
                            "tool": tname,
                            "risk_level": risk,
                            "status": "error",
                            "elapsed_ms": payload.get("elapsed_ms", 0),
                            "summary": err_s,
                        }
                        tool_trace.append(trace_item)
                        yield ("tool_result", trace_item)
                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": tc["id"],
                                "content": json.dumps({"error": err_s}, ensure_ascii=False),
                            }
                        )

                if pending_approval is not None:
                    break
            else:
                if not final_reply:
                    final_reply = "已达到单轮最大工具执行步数上限，请查看上方工具执行轨迹或继续追问。"
                    yield ("delta", {"text": final_reply})

            self.memory.append_turn(sid, prompt, final_reply, client_id=cid)
            dedup_actions: list[dict[str, Any]] = []
            seen_act: set[str] = set()
            for a in ui_actions:
                key = f"{a.get('type')}:{a.get('url') or a.get('label')}"
                if key not in seen_act:
                    seen_act.add(key)
                    dedup_actions.append(a)

            yield (
                "done",
                {
                    "ok": True,
                    "run_id": active_run.run_id,
                    "client_id": cid,
                    "session_id": sid,
                    "mode": mode_name,
                    "model": model,
                    "reply": final_reply,
                    "reasoning": "\n".join(all_reasoning),
                    "tool_trace": tool_trace,
                    "actions": dedup_actions,
                    "pending_approval": pending_approval,
                    "steers": list(active_run.steers_applied),
                    "mutated": mutated,
                },
            )
        finally:
            self.memory.unregister_run(active_run.run_id)
