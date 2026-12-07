"""SAMP 生产治理核心模块：滚动归档与保留期策略、阈值越限主动推送、轻量访问控制。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import math
import os
import secrets
import smtplib
import sqlite3
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from email.message import EmailMessage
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

ALERT_TEMPLATES = ("generic", "wecom", "dingtalk", "feishu", "email")

DEFAULT_WEBHOOK: dict[str, Any] = {
    "enabled": False,
    "template": "generic",  # generic | wecom | dingtalk | feishu | email
    "title_prefix": "[SAMP告警]",
    "url": "",
    "secret": "",
    "timeout_seconds": 5,
    "custom_headers": {},
    "smtp_host": "",
    "smtp_port": 465,
    "smtp_tls": True,
    "smtp_user": "",
    "smtp_password": "",
    "smtp_from": "",
    "smtp_to": "",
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
    tmpl = str(src.get("template") or "generic").strip().lower()
    if tmpl not in ALERT_TEMPLATES:
        tmpl = "generic"
    headers_raw = src.get("custom_headers")
    headers: dict[str, str] = {}
    if isinstance(headers_raw, dict):
        for k, v in headers_raw.items():
            ks = str(k).strip()
            if ks:
                headers[ks] = str(v)
    return {
        "enabled": bool(src.get("enabled", False)),
        "template": tmpl,
        "title_prefix": str(src.get("title_prefix") or "[SAMP告警]").strip() or "[SAMP告警]",
        "url": str(src.get("url") or "").strip(),
        "secret": str(src.get("secret") or "").strip(),
        "timeout_seconds": max(1, min(30, int(src.get("timeout_seconds") or 5))),
        "custom_headers": headers,
        "smtp_host": str(src.get("smtp_host") or "").strip(),
        "smtp_port": max(1, min(65535, int(src.get("smtp_port") or 465))),
        "smtp_tls": bool(src.get("smtp_tls", True)),
        "smtp_user": str(src.get("smtp_user") or "").strip(),
        "smtp_password": str(src.get("smtp_password") or ""),
        "smtp_from": str(src.get("smtp_from") or "").strip(),
        "smtp_to": str(src.get("smtp_to") or "").strip(),
    }


def detect_template_from_url(url: str, fallback: str = "generic") -> str:
    """根据 Webhook URL 域名自动识别通道模板（用于单规则专属 Webhook 场景）。"""
    low = (url or "").lower()
    if "qyapi.weixin.qq.com" in low:
        return "wecom"
    if "oapi.dingtalk.com" in low:
        return "dingtalk"
    if "open.feishu.cn" in low or "open.larksuite.com" in low:
        return "feishu"
    return fallback if fallback in ("generic", "wecom", "dingtalk", "feishu") else "generic"


def render_notification_payload(
    template: str,
    payload: dict[str, Any],
    cfg: dict[str, Any],
    *,
    now_ts: int | None = None,
) -> tuple[str, dict[str, Any]]:
    """按选定通道模板渲染 Webhook 请求体与目标 URL（含钉钉/飞书官方加签）。"""
    tmpl = template if template in ALERT_TEMPLATES else "generic"
    url = str(cfg.get("url") or "")
    secret = str(cfg.get("secret") or "")
    prefix = str(cfg.get("title_prefix") or "[SAMP告警]")
    event = str(payload.get("event") or "samp.threshold.alarm")
    ts = int(payload.get("time") or (time.time() if now_ts is None else now_ts))
    ts_str = datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
    sev = str(payload.get("severity") or "warn").lower()
    sev_cn = "严重" if sev == "critical" else "告警"
    is_test = event == "samp.webhook.test"

    if is_test:
        title = f"{prefix} 通道连通性测试"
        md_lines = [
            f"### {title}",
            f"- **模板通道**: `{tmpl}`",
            f"- **测试时间**: `{ts_str}`",
            f"- **说明**: {payload.get('message') or 'SAMP 推送通道连通性测试'}",
        ]
    else:
        samp_name = payload.get("samp_name") or "-"
        table = payload.get("table") or "-"
        field = payload.get("field") or "-"
        row_key = payload.get("row_key") or "-"
        val = payload.get("value")
        direction = payload.get("direction") or ""
        bound = (
            f"> 上限 {payload.get('max_value')}"
            if direction == "high"
            else f"< 下限 {payload.get('min_value')}"
        )
        title = f"{prefix} [{sev_cn}] {samp_name}.{field} 越限"
        md_lines = [
            f"### {title}",
            f"- **级别**: `{sev_cn}`",
            f"- **采样点 / 表**: `{samp_name}` / `{table}`",
            f"- **对象 (row_key)**: `{row_key}`",
            f"- **指标实测**: `{field} = {val}` ({bound})",
            f"- **触发时间**: `{ts_str}`",
        ]

    if tmpl == "wecom":
        color = "warning" if sev == "critical" else "info"
        wecom_md = "\n".join(
            [
                f"## <font color=\"{color}\">{title}</font>",
                *[f"> {ln[2:]}" if ln.startswith("- ") else ln for ln in md_lines[1:]],
            ]
        )
        return url, {"msgtype": "markdown", "markdown": {"content": wecom_md}}

    if tmpl == "dingtalk":
        target_url = url
        if secret and target_url:
            ts_ms = str(int((now_ts if now_ts is not None else time.time()) * 1000))
            sign_raw = f"{ts_ms}\n{secret}".encode("utf-8")
            sign_b64 = base64.b64encode(hmac.new(secret.encode("utf-8"), sign_raw, hashlib.sha256).digest()).decode(
                "ascii"
            )
            sep = "&" if "?" in target_url else "?"
            target_url = f"{target_url}{sep}timestamp={ts_ms}&sign={urllib.parse.quote_plus(sign_b64)}"
        return target_url, {"msgtype": "markdown", "markdown": {"title": title, "text": "\n\n".join(md_lines)}}

    if tmpl == "feishu":
        card_body = {
            "msg_type": "interactive",
            "card": {
                "header": {
                    "template": "red" if sev == "critical" else ("blue" if is_test else "orange"),
                    "title": {"tag": "plain_text", "content": title},
                },
                "elements": [
                    {
                        "tag": "markdown",
                        "content": "\n".join(md_lines[1:]),
                    }
                ],
            },
        }
        if secret:
            ts_s = str(int(now_ts if now_ts is not None else time.time()))
            string_to_sign = f"{ts_s}\n{secret}".encode("utf-8")
            sign_b64 = base64.b64encode(hmac.new(string_to_sign, b"", hashlib.sha256).digest()).decode("ascii")
            card_body["timestamp"] = ts_s
            card_body["sign"] = sign_b64
        return url, card_body

    return url, dict(payload)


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
            if errors:
                from .runtime_log import get_runtime_logger
                rlog = get_runtime_logger()
                if rlog is not None:
                    rlog.log("ERROR", "retention", "retention_errors", f"数据保留期归档/清理存在 {len(errors)} 项错误：{' ; '.join(errors[:3])}")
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
        if cfg["template"] == "email":
            if cfg["enabled"]:
                if not cfg["smtp_host"]:
                    raise ValueError("启用邮件通知时必须填写 SMTP 服务器地址")
                if not cfg["smtp_to"]:
                    raise ValueError("启用邮件通知时必须填写收件人邮箱")
        else:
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

    def _send_email_sync(self, payload: dict[str, Any], cfg: dict[str, Any]) -> tuple[bool, str]:
        host = str(cfg.get("smtp_host") or "").strip()
        port = int(cfg.get("smtp_port") or 465)
        use_tls = bool(cfg.get("smtp_tls", True))
        user = str(cfg.get("smtp_user") or "").strip()
        password = str(cfg.get("smtp_password") or "")
        sender = str(cfg.get("smtp_from") or user or "samp@localhost").strip()
        recipients = [r.strip() for r in str(cfg.get("smtp_to") or "").replace(";", ",").split(",") if r.strip()]
        if not host or not recipients:
            return False, "SMTP 服务器或收件人未配置"

        prefix = str(cfg.get("title_prefix") or "[SAMP告警]")
        is_test = payload.get("event") == "samp.webhook.test"
        ts = int(payload.get("time") or time.time())
        ts_str = datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
        sev = str(payload.get("severity") or "warn").lower()
        sev_cn = "严重" if sev == "critical" else "告警"
        subject = (
            f"{prefix} 邮件通知连通性测试"
            if is_test
            else f"{prefix} [{sev_cn}] {payload.get('samp_name', '')}.{payload.get('field', '')} 越限"
        )
        text_body = (
            f"{subject}\n时间: {ts_str}\n详情: {payload.get('message', '')}\n"
            if is_test
            else (
                f"{subject}\n"
                f"时间: {ts_str}\n"
                f"采样点: {payload.get('samp_name')} ({payload.get('table')})\n"
                f"对象(row_key): {payload.get('row_key')}\n"
                f"实测值: {payload.get('field')} = {payload.get('value')}\n"
                f"阈值: min={payload.get('min_value')} / max={payload.get('max_value')}\n"
                f"详情: {payload.get('message')}\n"
            )
        )
        accent = "#DC2626" if sev == "critical" else ("#2563EB" if is_test else "#D97706")
        html_body = (
            f"<html><body style='font-family:Microsoft YaHei,sans-serif;font-size:13px;color:#0F172A'>"
            f"<div style='border-left:4px solid {accent};padding:10px 14px;background:#F8FAFC;border-radius:6px'>"
            f"<h3 style='margin:0 0 8px;color:{accent}'>{subject}</h3>"
            f"<p style='margin:4px 0'><strong>时间：</strong>{ts_str}</p>"
            f"<p style='margin:4px 0'><strong>详情：</strong>{payload.get('message', '')}</p>"
            f"</div></body></html>"
        )

        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = sender
        msg["To"] = ", ".join(recipients)
        msg.set_content(text_body)
        msg.add_alternative(html_body, subtype="html")

        timeout = float(cfg.get("timeout_seconds") or 5)
        try:
            if use_tls and port == 465:
                ctx = ssl.create_default_context()
                with smtplib.SMTP_SSL(host, port, timeout=timeout, context=ctx) as server:
                    if user:
                        server.login(user, password)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(host, port, timeout=timeout) as server:
                    if use_tls:
                        server.starttls(context=ssl.create_default_context())
                    if user:
                        server.login(user, password)
                    server.send_message(msg)
            return True, f"SMTP OK -> {','.join(recipients)}"
        except Exception as exc:
            return False, f"SMTP 失败: {exc}"

    def _send_webhook_sync(self, url: str, payload: dict[str, Any], cfg: dict[str, Any]) -> tuple[bool, str]:
        tmpl = str(cfg.get("template") or "generic").lower()
        if tmpl == "email" and not url:
            return self._send_email_sync(payload, cfg)
        eff_tmpl = detect_template_from_url(url, fallback=tmpl) if url != cfg.get("url") else tmpl
        eff_cfg = {**cfg, "url": url}
        target_url, rendered = render_notification_payload(eff_tmpl, payload, eff_cfg)
        body = json.dumps(rendered, ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "SAMP-Webhook/0.2.0",
        }
        for k, v in (cfg.get("custom_headers") or {}).items():
            headers[k] = v
        secret = str(cfg.get("secret") or "")
        if secret and eff_tmpl == "generic":
            sig = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
            headers["X-SAMP-Signature"] = f"sha256={sig}"
        req = urllib.request.Request(target_url, data=body, headers=headers, method="POST")
        timeout = float(cfg.get("timeout_seconds") or 5)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                code = int(getattr(resp, "status", 200))
                resp_text = resp.read(256).decode("utf-8", errors="replace").strip()
                return 200 <= code < 300, f"[{eff_tmpl}] HTTP {code} {resp_text}".strip()
        except urllib.error.HTTPError as exc:
            err_body = ""
            try:
                err_body = exc.read(200).decode("utf-8", errors="replace").strip()
            except Exception:
                pass
            return False, f"[{eff_tmpl}] HTTP {exc.code} {err_body}".strip()
        except Exception as exc:
            return False, f"[{eff_tmpl}] {exc}"

    def _dispatch_webhook_async(self, alarm_id: int, url: str, payload: dict[str, Any], cfg: dict[str, Any]) -> None:
        def _worker() -> None:
            try:
                ok, detail = self._send_webhook_sync(url, payload, cfg)
                self.runtime_store.update_alarm_webhook_status(alarm_id, "ok" if ok else "error", detail)
                if not ok:
                    LOGGER.warning("阈值告警 #%s 推送失败 (%s): %s", alarm_id, url or cfg.get("template"), detail)
                    from .runtime_log import get_runtime_logger
                    rlog = get_runtime_logger()
                    if rlog is not None:
                        rlog.log_throttled(f"samp:webhook:{url or cfg.get('template')}", "ERROR", "webhook", "push_failed", f"阈值告警 #{alarm_id} 推送失败：{detail}", cooldown_sec=60.0)
            except Exception as exc:
                LOGGER.warning("阈值告警 #%s 异步推送线程异常: %s", alarm_id, exc)
                from .runtime_log import get_runtime_logger
                rlog = get_runtime_logger()
                if rlog is not None:
                    rlog.log_throttled("samp:webhook:worker", "ERROR", "webhook", "worker_crash", f"阈值告警 #{alarm_id} 异步推送线程异常", cooldown_sec=60.0, exc=exc)

        if not getattr(self, "_closed", False):
            self._pool.submit(_worker)

    def test_webhook(self, override_cfg: dict[str, Any] | None = None) -> dict[str, Any]:
        cfg = normalize_webhook_config(override_cfg) if override_cfg is not None else self.get_webhook_config()
        payload = {
            "event": "samp.webhook.test",
            "time": int(time.time()),
            "message": "SAMP 阈值越限推送通道连通性测试",
        }
        if cfg["template"] == "email":
            if not cfg["smtp_host"] or not cfg["smtp_to"]:
                raise ValueError("请先填写 SMTP 服务器和收件人邮箱")
            ok, detail = self._send_email_sync(payload, cfg)
            return {"ok": ok, "template": "email", "target": cfg["smtp_to"], "detail": detail}
        if not cfg["url"]:
            raise ValueError("请先填写 Webhook 回调 URL")
        ok, detail = self._send_webhook_sync(cfg["url"], payload, cfg)
        return {"ok": ok, "template": cfg["template"], "url": cfg["url"], "detail": detail}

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
                use_email = False
                if not target_url and global_wh.get("enabled"):
                    if global_wh.get("template") == "email" and global_wh.get("smtp_host") and global_wh.get("smtp_to"):
                        use_email = True
                    elif global_wh.get("url"):
                        target_url = str(global_wh["url"])
                will_notify = bool(target_url or use_email)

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
                        webhook_status="pending" if will_notify else "skip",
                        webhook_detail="" if will_notify else "未启用通知通道",
                    )
                    triggered.append(alarm)

                    if will_notify:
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
                        self._dispatch_webhook_async(
                            int(alarm["id"]),
                            "" if use_email else target_url,
                            payload,
                            global_wh,
                        )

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
