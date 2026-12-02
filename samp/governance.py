"""SAMP 生产治理核心模块：滚动归档与保留期策略、阈值越限主动推送、轻量访问控制。"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import math
import os
import secrets
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any

from .runtime_store import RuntimeStore
from .store import Store

LOGGER = logging.getLogger("samp.governance")

RETENTION_KEY = "retention_policy"
WEBHOOK_KEY = "webhook_config"
AUTH_KEY = "auth_config"

DEFAULT_RETENTION: dict[str, Any] = {
    "enabled": False,
    "max_age_days": 0,  # 0 表示不按天数自动清理
    "max_total_mb": 0,  # 0 表示不按总容量自动清理
    "protect_current_year": True,  # 默认保护当前年份活跃历史库
    "orphans_only": False,  # 勾选时仅清理孤儿库
    "archive_enabled": False,  # 是否启用定时冷备
    "archive_dir": "",  # 冷备目录（支持相对根目录或共享/绝对目录）
    "archive_mode": "copy",  # copy=冷备保留本地 | move=冷备成功后删除本地老库
    "interval_minutes": 60,  # 自动巡检周期（分钟）
}

DEFAULT_WEBHOOK: dict[str, Any] = {
    "enabled": False,
    "url": "",
    "secret": "",
    "timeout_seconds": 5,
    "custom_headers": {},
}


def normalize_retention_policy(raw: dict[str, Any] | None) -> dict[str, Any]:
    src = dict(DEFAULT_RETENTION)
    if isinstance(raw, dict):
        src.update(raw)
    mode = str(src.get("archive_mode") or "copy").strip().lower()
    if mode not in ("copy", "move"):
        mode = "copy"
    return {
        "enabled": bool(src.get("enabled", False)),
        "max_age_days": max(0, int(src.get("max_age_days") or 0)),
        "max_total_mb": max(0.0, float(src.get("max_total_mb") or 0)),
        "protect_current_year": bool(src.get("protect_current_year", True)),
        "orphans_only": bool(src.get("orphans_only", False)),
        "archive_enabled": bool(src.get("archive_enabled", False)),
        "archive_dir": str(src.get("archive_dir") or "").strip(),
        "archive_mode": mode,
        "interval_minutes": max(1, min(10080, int(src.get("interval_minutes") or 60))),
    }


def normalize_webhook_config(raw: dict[str, Any] | None) -> dict[str, Any]:
    src = dict(DEFAULT_WEBHOOK)
    if isinstance(raw, dict):
        src.update(raw)
    headers_raw = src.get("custom_headers")
    headers: dict[str, str] = {}
    if isinstance(headers_raw, dict):
        for k, v in headers_raw.items():
            ks = str(k).strip()
            if ks:
                headers[ks] = str(v)
    return {
        "enabled": bool(src.get("enabled", False)),
        "url": str(src.get("url") or "").strip(),
        "secret": str(src.get("secret") or "").strip(),
        "timeout_seconds": max(1, min(30, int(src.get("timeout_seconds") or 5))),
        "custom_headers": headers,
    }


def normalize_threshold_rules(raw_rules: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """校验并规范化采样点挂载的阈值越限规则列表。"""
    if not raw_rules:
        return []
    out: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_rules, start=1):
        if not isinstance(item, dict):
            continue
        field = str(item.get("field") or "").strip()
        if not field:
            continue
        min_v = item.get("min_value")
        max_v = item.get("max_value")
        min_num: float | None = None
        max_num: float | None = None
        if min_v is not None and str(min_v).strip() != "":
            min_num = float(min_v)
            if not math.isfinite(min_num):
                raise ValueError(f"阈值规则 #{idx} 下限数值非法")
        if max_v is not None and str(max_v).strip() != "":
            max_num = float(max_v)
            if not math.isfinite(max_num):
                raise ValueError(f"阈值规则 #{idx} 上限数值非法")
        if min_num is None and max_num is None:
            raise ValueError(f"字段 {field} 的阈值规则至少需要填写下限或上限")
        if min_num is not None and max_num is not None and min_num > max_num:
            raise ValueError(f"字段 {field} 的下限({min_num})不能大于上限({max_num})")
        sev = str(item.get("severity") or "warn").strip().lower()
        if sev not in ("warn", "critical"):
            sev = "warn"
        rule_id = str(item.get("rule_id") or f"r{idx}").strip() or f"r{idx}"
        out.append(
            {
                "rule_id": rule_id,
                "table_name": str(item.get("table_name") or "").strip(),
                "field": field,
                "min_value": min_num,
                "max_value": max_num,
                "severity": sev,
                "cooldown_seconds": max(0, int(item.get("cooldown_seconds") if item.get("cooldown_seconds") is not None else 60)),
                "webhook_url": str(item.get("webhook_url") or "").strip(),
                "enabled": bool(item.get("enabled", True)),
            }
        )
    return out


# ===================== 1. 历史数据滚动归档与保留期引擎 =====================


class RetentionManager:
    """负责历史结果库按天数/容量自动清理与在线热冷备（SQLite backup API）。"""

    def __init__(self, store: Store, runtime_store: RuntimeStore):
        self.store = store
        self.runtime_store = runtime_store
        self._lock = threading.Lock()
        self._last_auto_run_ts: int = 0

    def get_policy(self) -> dict[str, Any]:
        return normalize_retention_policy(self.runtime_store.get_setting(RETENTION_KEY, DEFAULT_RETENTION))

    def save_policy(self, raw: dict[str, Any]) -> dict[str, Any]:
        policy = normalize_retention_policy(raw)
        if policy["archive_enabled"] and not policy["archive_dir"]:
            raise ValueError("启用定时冷备时必须填写冷备目标目录")
        if policy["archive_dir"]:
            self._resolve_archive_dir(policy["archive_dir"], create=False)
        self.runtime_store.set_setting(RETENTION_KEY, policy)
        return policy

    def _resolve_archive_dir(self, raw_dir: str, create: bool = True) -> Path:
        text = raw_dir.strip()
        if not text:
            raise ValueError("冷备目标目录不能为空")
        p = Path(text)
        target = p.resolve() if p.is_absolute() else (self.store.root_dir / p).resolve()
        # 禁止将冷备目录设为工程根目录、默认结果目录或任意采样点活跃目标目录，防止递归扫描备份库
        forbidden = {self.store.root_dir.resolve(), self.store.result_dir.resolve()}
        try:
            for d in self.store.list_definitions():
                td = str(d.get("target_dir") or "").strip()
                if td:
                    forbidden.add(self.store.resolve_path(td).resolve())
        except Exception:
            pass
        if target in forbidden:
            raise ValueError("冷备目标目录不能与工程根目录或活跃采样结果目录相同，请指定独立子目录或共享目录")
        if create:
            target.mkdir(parents=True, exist_ok=True)
        return target

    @staticmethod
    def _sqlite_hot_backup(src_path: Path, dst_path: Path) -> int:
        """利用 SQLite 在线备份 API 做一致性热冷备（先写临时文件再原子替换）。"""
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = dst_path.with_suffix(dst_path.suffix + ".tmp")
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        src_conn = sqlite3.connect(f"file:{src_path.as_posix()}?mode=ro", uri=True, timeout=15)
        try:
            dst_conn = sqlite3.connect(str(tmp_path), timeout=15)
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
        finally:
            src_conn.close()
        os.replace(tmp_path, dst_path)
        return int(dst_path.stat().st_size)

    def _is_protected(self, item: dict[str, Any], policy: dict[str, Any], current_year: int) -> bool:
        if policy["orphans_only"] and not bool(item.get("is_orphan", item.get("orphan", False))):
            return True
        if policy["protect_current_year"]:
            yr = item.get("year")
            if yr is not None and int(yr) >= current_year:
                return True
        return False

    def _item_effective_ts(self, item: dict[str, Any], abs_path: Path) -> int:
        max_t = item.get("max_sample_time") or item.get("max_time")
        if max_t is not None and int(max_t) > 0:
            return int(max_t)
        try:
            return int(abs_path.stat().st_mtime)
        except OSError:
            return int(time.time())

    def run_now(
        self,
        *,
        dry_run: bool = False,
        trigger: str = "manual",
        override_policy: dict[str, Any] | None = None,
        now_ts: int | None = None,
    ) -> dict[str, Any]:
        """执行一轮滚动归档与保留期清理，支持 dry_run 试跑预览。"""
        with self._lock:
            policy = normalize_retention_policy(override_policy) if override_policy is not None else self.get_policy()
            now = int(time.time() if now_ts is None else now_ts)
            current_year = datetime.fromtimestamp(now).year
            dbs = self.store.list_result_databases()

            archived: list[dict[str, Any]] = []
            deleted: list[dict[str, Any]] = []
            skipped: list[dict[str, Any]] = []
            errors: list[str] = []
            freed_bytes = 0
            deleted_paths: set[str] = set()

            archive_root: Path | None = None
            if policy["archive_enabled"] and policy["archive_dir"]:
                try:
                    archive_root = self._resolve_archive_dir(policy["archive_dir"], create=not dry_run)
                except Exception as exc:
                    errors.append(f"冷备目录校验失败: {exc}")

            # 1) 定时冷备（copy 或 move）
            if archive_root is not None:
                for item in dbs:
                    rel = str(item.get("path") or item.get("filename") or "")
                    abs_path = Path(str(item.get("full_path") or (self.store.root_dir / rel)))
                    if not abs_path.is_file():
                        continue
                    # 排除已经处于冷备目录里的文件
                    try:
                        abs_path.resolve().relative_to(archive_root.resolve())
                        continue
                    except ValueError:
                        pass
                    dst_path = archive_root / Path(rel)
                    src_size = int(item.get("size_bytes") or abs_path.stat().st_size)
                    src_mtime = int(abs_path.stat().st_mtime)
                    # 若目标已存在且大小一致、且目标更新不早于源文件，跳过重复拷贝
                    if dst_path.is_file():
                        st = dst_path.stat()
                        if st.st_size == src_size and int(st.st_mtime) >= src_mtime:
                            if policy["archive_mode"] != "move":
                                skipped.append({"path": rel, "reason": "冷备已最新"})
                                continue
                    try:
                        if not dry_run:
                            self._sqlite_hot_backup(abs_path, dst_path)
                        archived.append(
                            {
                                "path": rel,
                                "archive_path": str(dst_path),
                                "size_bytes": src_size,
                                "mode": policy["archive_mode"],
                            }
                        )
                        if policy["archive_mode"] == "move":
                            if self._is_protected(item, policy, current_year):
                                skipped.append({"path": rel, "reason": "已冷备，但受当年/非孤儿保护保留本地"})
                            else:
                                if not dry_run:
                                    self.store.delete_result_database(rel)
                                deleted.append({"path": rel, "size_bytes": src_size, "reason": "冷备移动清理"})
                                deleted_paths.add(rel)
                                freed_bytes += src_size
                    except Exception as exc:
                        errors.append(f"冷备 {rel} 失败: {exc}")

            # 2) 按保留天数清理超期老库
            if policy["max_age_days"] > 0:
                cutoff = now - policy["max_age_days"] * 86400
                for item in dbs:
                    rel = str(item.get("path") or item.get("filename") or "")
                    if rel in deleted_paths:
                        continue
                    abs_path = Path(str(item.get("full_path") or (self.store.root_dir / rel)))
                    if not abs_path.is_file():
                        continue
                    eff_ts = self._item_effective_ts(item, abs_path)
                    if eff_ts >= cutoff:
                        continue
                    if self._is_protected(item, policy, current_year):
                        skipped.append({"path": rel, "reason": "已超期但受保护规则跳过"})
                        continue
                    size_b = int(item.get("size_bytes") or abs_path.stat().st_size)
                    try:
                        if not dry_run:
                            self.store.delete_result_database(rel)
                        deleted.append({"path": rel, "size_bytes": size_b, "reason": f"超过 {policy['max_age_days']} 天保留期"})
                        deleted_paths.add(rel)
                        freed_bytes += size_b
                    except Exception as exc:
                        errors.append(f"超期清理 {rel} 失败: {exc}")

            # 3) 按总容量上限清理最旧结果库
            if policy["max_total_mb"] > 0:
                cap_bytes = int(policy["max_total_mb"] * 1024 * 1024)
                remaining: list[tuple[int, dict[str, Any], int]] = []
                total_bytes = 0
                for item in dbs:
                    rel = str(item.get("path") or item.get("filename") or "")
                    if rel in deleted_paths:
                        continue
                    abs_path = Path(str(item.get("full_path") or (self.store.root_dir / rel)))
                    if not abs_path.is_file():
                        continue
                    sz = int(item.get("size_bytes") or abs_path.stat().st_size)
                    total_bytes += sz
                    remaining.append((self._item_effective_ts(item, abs_path), item, sz))
                # 从最旧的库开始尝试释放，直至总容量 <= cap_bytes
                remaining.sort(key=lambda x: x[0])
                for _, item, sz in remaining:
                    if total_bytes <= cap_bytes:
                        break
                    rel = str(item.get("path") or item.get("filename") or "")
                    if self._is_protected(item, policy, current_year):
                        skipped.append({"path": rel, "reason": "超容量但受保护规则跳过"})
                        continue
                    try:
                        if not dry_run:
                            self.store.delete_result_database(rel)
                        deleted.append({"path": rel, "size_bytes": sz, "reason": f"超出 {policy['max_total_mb']} MB 容量上限"})
                        deleted_paths.add(rel)
                        freed_bytes += sz
                        total_bytes -= sz
                    except Exception as exc:
                        errors.append(f"容量清理 {rel} 失败: {exc}")

            status = "error" if errors else "ok"
            detail = {
                "policy": policy,
                "archived": archived,
                "deleted": deleted,
                "skipped": skipped[:50],
                "errors": errors,
            }
            record = self.runtime_store.record_retention_log(
                trigger=trigger,
                dry_run=dry_run,
                archived_count=len(archived),
                deleted_count=len(deleted),
                freed_bytes=freed_bytes,
                status=status,
                detail=detail,
            )
            return record

    def maybe_auto_run(self, now: int | None = None) -> dict[str, Any] | None:
        """供调度器主循环调用：达到巡检周期且已启用策略时自动执行。"""
        ts = int(time.time() if now is None else now)
        policy = self.get_policy()
        if not policy["enabled"]:
            return None
        interval_sec = int(policy["interval_minutes"]) * 60
        if self._last_auto_run_ts and (ts - self._last_auto_run_ts) < interval_sec:
            return None
        self._last_auto_run_ts = ts
        return self.run_now(dry_run=False, trigger="auto", override_policy=policy, now_ts=ts)


# ===================== 2. 阈值越限检测与 Webhook 推送引擎 =====================


class ThresholdEngine:
    """在采样落盘瞬间评估阈值规则、持久化告警并异步推送 Webhook。"""

    def __init__(self, runtime_store: RuntimeStore):
        self.runtime_store = runtime_store
        self._cooldown_lock = threading.Lock()
        self._last_fired: dict[tuple[int, str, str, str], int] = {}
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="samp-webhook")
        self._closed = False

    def shutdown(self) -> None:
        self._closed = True
        try:
            self._pool.shutdown(wait=False, cancel_futures=False)
        except Exception:
            pass

    def get_webhook_config(self) -> dict[str, Any]:
        return normalize_webhook_config(self.runtime_store.get_setting(WEBHOOK_KEY, DEFAULT_WEBHOOK))

    def save_webhook_config(self, raw: dict[str, Any]) -> dict[str, Any]:
        cfg = normalize_webhook_config(raw)
        if cfg["enabled"] and not cfg["url"]:
            raise ValueError("启用 Webhook 推送时必须填写回调 URL")
        if cfg["url"] and not (cfg["url"].startswith("http://") or cfg["url"].startswith("https://")):
            raise ValueError("Webhook URL 必须以 http:// 或 https:// 开头")
        self.runtime_store.set_setting(WEBHOOK_KEY, cfg)
        return cfg

    def get_rules(self, samp_id: int) -> list[dict[str, Any]]:
        return normalize_threshold_rules(self.runtime_store.get_threshold_rules(samp_id))

    def save_rules(self, samp_id: int, raw_rules: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
        rules = normalize_threshold_rules(raw_rules)
        return self.runtime_store.set_threshold_rules(samp_id, rules)

    @staticmethod
    def _to_float(val: Any) -> float | None:
        if val is None or isinstance(val, bool):
            return None
        try:
            num = float(val)
            return num if math.isfinite(num) else None
        except (TypeError, ValueError):
            return None

    def _send_webhook_sync(self, url: str, payload: dict[str, Any], cfg: dict[str, Any]) -> tuple[bool, str]:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "SAMP-Webhook/0.2.0",
        }
        for k, v in (cfg.get("custom_headers") or {}).items():
            headers[k] = v
        secret = str(cfg.get("secret") or "")
        if secret:
            sig = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
            headers["X-SAMP-Signature"] = f"sha256={sig}"
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        timeout = float(cfg.get("timeout_seconds") or 5)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                code = int(getattr(resp, "status", 200))
                resp_text = resp.read(256).decode("utf-8", errors="replace").strip()
                return 200 <= code < 300, f"HTTP {code} {resp_text}".strip()
        except urllib.error.HTTPError as exc:
            err_body = ""
            try:
                err_body = exc.read(200).decode("utf-8", errors="replace").strip()
            except Exception:
                pass
            return False, f"HTTP {exc.code} {err_body}".strip()
        except Exception as exc:
            return False, str(exc)

    def _dispatch_webhook_async(self, alarm_id: int, url: str, payload: dict[str, Any], cfg: dict[str, Any]) -> None:
        def _worker() -> None:
            ok, detail = self._send_webhook_sync(url, payload, cfg)
            self.runtime_store.update_alarm_webhook_status(alarm_id, "ok" if ok else "error", detail)
            if not ok:
                LOGGER.warning("阈值告警 #%s Webhook 推送失败 (%s): %s", alarm_id, url, detail)

        self._pool.submit(_worker)

    def test_webhook(self, override_cfg: dict[str, Any] | None = None) -> dict[str, Any]:
        cfg = normalize_webhook_config(override_cfg) if override_cfg is not None else self.get_webhook_config()
        if not cfg["url"]:
            raise ValueError("请先填写 Webhook 回调 URL")
        payload = {
            "event": "samp.webhook.test",
            "time": int(time.time()),
            "message": "SAMP 阈值越限推送通道连通性测试",
        }
        ok, detail = self._send_webhook_sync(cfg["url"], payload, cfg)
        return {"ok": ok, "url": cfg["url"], "detail": detail}

    def evaluate_and_push(
        self,
        *,
        samp_id: int,
        samp_name: str,
        sampled_at: int,
        written_batches: list[tuple[str, str, list[tuple[str, dict[str, Any]]]]],
    ) -> list[dict[str, Any]]:
        """评估刚落盘的批次行，命中的越限规则即写告警记录并异步推 Webhook。"""
        rules = self.get_rules(samp_id)
        active_rules = [r for r in rules if r.get("enabled", True)]
        if not active_rules or not written_batches:
            return []

        global_wh = self.get_webhook_config()
        triggered: list[dict[str, Any]] = []

        for source_table, target_table, rows in written_batches:
            if not rows:
                continue
            for rule in active_rules:
                r_table = str(rule.get("table_name") or "").strip().lower()
                if r_table and r_table not in (source_table.lower(), target_table.lower()):
                    continue
                field = rule["field"]
                min_v = rule.get("min_value")
                max_v = rule.get("max_value")
                cooldown = int(rule.get("cooldown_seconds") or 0)
                severity = str(rule.get("severity") or "warn")
                target_url = str(rule.get("webhook_url") or "").strip()
                if not target_url and global_wh.get("enabled") and global_wh.get("url"):
                    target_url = str(global_wh["url"])

                for row_key, values in rows:
                    if field not in values:
                        continue
                    val = self._to_float(values.get(field))
                    if val is None:
                        continue
                    direction = ""
                    if max_v is not None and val > max_v:
                        direction = "high"
                    elif min_v is not None and val < min_v:
                        direction = "low"
                    if not direction:
                        continue

                    # 防抖冷却判定（超 4000 键自动淘汰 24h 前旧键防止内存缓慢增长）
                    cool_key = (samp_id, target_table, field, str(row_key))
                    if cooldown > 0:
                        with self._cooldown_lock:
                            last_t = self._last_fired.get(cool_key)
                            if last_t is not None and (sampled_at - last_t) < cooldown:
                                continue
                            self._last_fired[cool_key] = sampled_at
                            if len(self._last_fired) > 4000:
                                expire_before = sampled_at - 86400
                                stale = [k for k, v in self._last_fired.items() if v < expire_before]
                                for k in stale:
                                    self._last_fired.pop(k, None)

                    bound_desc = f"> 上限 {max_v}" if direction == "high" else f"< 下限 {min_v}"
                    msg = f"{samp_name} [{target_table}] row_key={row_key} 字段 {field}={val} ({bound_desc})"
                    alarm = self.runtime_store.record_threshold_alarm(
                        alarm_time=sampled_at,
                        samp_id=samp_id,
                        samp_name=samp_name,
                        table_name=target_table,
                        field=field,
                        row_key=str(row_key),
                        value=val,
                        min_value=min_v,
                        max_value=max_v,
                        direction=direction,
                        severity=severity,
                        message=msg,
                        webhook_status="pending" if target_url else "skip",
                        webhook_detail="" if target_url else "未启用 Webhook",
                    )
                    triggered.append(alarm)

                    if target_url:
                        payload = {
                            "event": "samp.threshold.alarm",
                            "alarm_id": alarm["id"],
                            "time": sampled_at,
                            "samp_id": samp_id,
                            "samp_name": samp_name,
                            "table": target_table,
                            "field": field,
                            "row_key": str(row_key),
                            "value": val,
                            "min_value": min_v,
                            "max_value": max_v,
                            "direction": direction,
                            "severity": severity,
                            "message": msg,
                        }
                        self._dispatch_webhook_async(int(alarm["id"]), target_url, payload, global_wh)

        return triggered


# ===================== 3. 轻量访问控制（只读 / 管理员口令开关） =====================


class AuthManager:
    """可选的轻量只读/管理员口令访问控制（默认关闭，开启后未登录访客只读）。"""

    COOKIE_NAME = "samp_admin_session"
    SESSION_TTL = 12 * 3600

    def __init__(self, runtime_store: RuntimeStore, initial_password: str | None = None):
        self.runtime_store = runtime_store
        self._lock = threading.RLock()
        if initial_password is not None and initial_password.strip():
            self.configure(enabled=True, new_password=initial_password.strip(), read_only_default=True)

    @staticmethod
    def _token_hash(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    @staticmethod
    def _hash_password(password: str, salt: str) -> str:
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
        return dk.hex()

    def _raw_cfg(self) -> dict[str, Any]:
        return self.runtime_store.get_setting(AUTH_KEY, {})

    def is_enabled(self) -> bool:
        cfg = self._raw_cfg()
        return bool(cfg.get("enabled")) and bool(cfg.get("password_hash"))

    def configure(
        self,
        *,
        enabled: bool,
        new_password: str | None = None,
        read_only_default: bool = True,
    ) -> dict[str, Any]:
        with self._lock:
            cur = self._raw_cfg()
            pw_salt = str(cur.get("password_salt") or "")
            pw_hash = str(cur.get("password_hash") or "")
            if new_password is not None and new_password != "":
                if len(new_password) < 4:
                    raise ValueError("管理员口令长度至少 4 位")
                pw_salt = secrets.token_hex(16)
                pw_hash = self._hash_password(new_password, pw_salt)
            if enabled and not pw_hash:
                raise ValueError("首次启用访问控制时必须设置管理员口令")
            saved = {
                "enabled": bool(enabled),
                "read_only_default": bool(read_only_default),
                "password_salt": pw_salt,
                "password_hash": pw_hash,
            }
            self.runtime_store.set_setting(AUTH_KEY, saved)
            if not enabled:
                self.runtime_store.clear_admin_sessions()
            return self.status(token=None)

    def verify_password(self, password: str) -> bool:
        cfg = self._raw_cfg()
        salt = str(cfg.get("password_salt") or "")
        expected = str(cfg.get("password_hash") or "")
        if not salt or not expected:
            return False
        actual = self._hash_password(password or "", salt)
        return hmac.compare_digest(actual, expected)

    def login(self, password: str) -> str | None:
        if not self.is_enabled():
            return None
        if not self.verify_password(password):
            return None
        token = secrets.token_urlsafe(32)
        exp = int(time.time()) + self.SESSION_TTL
        self.runtime_store.save_admin_session(self._token_hash(token), exp)
        return token

    def logout(self, token: str | None) -> None:
        if not token:
            return
        self.runtime_store.delete_admin_session(self._token_hash(token))

    def is_authenticated(self, token: str | None) -> bool:
        if not self.is_enabled():
            return True
        if not token:
            return False
        return self.runtime_store.touch_admin_session(
            self._token_hash(token),
            int(time.time()) + self.SESSION_TTL,
        )

    def status(self, token: str | None) -> dict[str, Any]:
        enabled = self.is_enabled()
        cfg = self._raw_cfg()
        authed = self.is_authenticated(token)
        return {
            "enabled": enabled,
            "has_password": bool(cfg.get("password_hash")),
            "read_only_default": bool(cfg.get("read_only_default", True)),
            "authenticated": authed,
            "read_only": enabled and not authed,
        }
