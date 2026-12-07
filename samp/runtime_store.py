"""跨进程运行态与执行日志持久化存储（samp_runtime.db）。

独立于 samp_define.db，避免污染 RTDB 业务结构表；
支持 Web（含 --no-scheduler）与独立 samp.sampler 共享单点运行态、日志与调度心跳。
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator, TypeVar

T = TypeVar("T")

SQLITE_BUSY_RETRY_COUNT = 4
SQLITE_BUSY_BASE_DELAY = 0.05


def _is_sqlite_busy_error(exc: BaseException) -> bool:
    """判断异常是否为 SQLite 锁繁忙或数据库被锁定错误。"""
    if not isinstance(exc, sqlite3.OperationalError):
        return False
    msg = str(exc).lower()
    return "locked" in msg or "busy" in msg


class RuntimeStore:
    """基于独立 SQLite WAL 库的轻量跨进程状态与执行日志存储。"""

    def __init__(self, db_path: str | Path, max_logs: int = 500):
        self.db_path = str(db_path)
        self.max_logs = max(50, int(max_logs))
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=15, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=15000")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _run_write_with_retry(
        self,
        fn: Callable[[sqlite3.Connection], T],
        *,
        retries: int = SQLITE_BUSY_RETRY_COUNT,
        base_delay: float = SQLITE_BUSY_BASE_DELAY,
    ) -> T:
        """在互斥锁与写事务内执行回调，遇短暂 SQLITE_BUSY/locked 时自动退避重试。"""
        max_attempts = max(1, int(retries) + 1)
        for attempt in range(max_attempts):
            try:
                with self._lock, self._connect() as conn:
                    return fn(conn)
            except sqlite3.OperationalError as exc:
                if _is_sqlite_busy_error(exc) and attempt < max_attempts - 1:
                    time.sleep(min(0.4, base_delay * (2**attempt)))
                    continue
                raise
        raise RuntimeError("运行态写事务重试状态异常")

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS scheduler_heartbeat (
                    id INTEGER PRIMARY KEY CHECK(id=1),
                    pid INTEGER NOT NULL,
                    mode TEXT NOT NULL DEFAULT 'web',
                    align INTEGER NOT NULL DEFAULT 1,
                    workers INTEGER NOT NULL DEFAULT 4,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    last_cycle_at INTEGER,
                    last_success_at INTEGER,
                    last_error TEXT,
                    sampled INTEGER NOT NULL DEFAULT 0,
                    failed INTEGER NOT NULL DEFAULT 0,
                    updated_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS definition_state (
                    samp_id INTEGER PRIMARY KEY,
                    last_run_at INTEGER,
                    last_success_at INTEGER,
                    last_status TEXT NOT NULL DEFAULT 'idle',
                    last_error TEXT,
                    last_rows_written INTEGER,
                    last_duration_ms REAL,
                    success_count INTEGER NOT NULL DEFAULT 0,
                    fail_count INTEGER NOT NULL DEFAULT 0,
                    next_run_at INTEGER,
                    updated_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS run_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    time INTEGER NOT NULL,
                    samp_id INTEGER NOT NULL,
                    samp_name TEXT NOT NULL,
                    trigger TEXT NOT NULL,
                    status TEXT NOT NULL,
                    rows_written INTEGER NOT NULL DEFAULT 0,
                    duration_ms REAL NOT NULL DEFAULT 0,
                    message TEXT NOT NULL DEFAULT ''
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_run_logs_time ON run_logs(id DESC)")
            # 系统治理设置（归档保留期、全局 Webhook、轻量访问控制）
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS system_settings (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at INTEGER NOT NULL
                )
                """
            )
            # 采样点阈值越限规则
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS threshold_rules (
                    samp_id INTEGER PRIMARY KEY,
                    rules_json TEXT NOT NULL,
                    updated_at INTEGER NOT NULL
                )
                """
            )
            # 阈值越限告警记录
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS threshold_alarms (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    time INTEGER NOT NULL,
                    samp_id INTEGER NOT NULL,
                    samp_name TEXT NOT NULL,
                    table_name TEXT NOT NULL DEFAULT '',
                    field TEXT NOT NULL,
                    row_key TEXT NOT NULL DEFAULT '',
                    value REAL NOT NULL,
                    min_value REAL,
                    max_value REAL,
                    direction TEXT NOT NULL,
                    severity TEXT NOT NULL DEFAULT 'warn',
                    message TEXT NOT NULL DEFAULT '',
                    acked INTEGER NOT NULL DEFAULT 0,
                    acked_at INTEGER,
                    webhook_status TEXT NOT NULL DEFAULT 'skip',
                    webhook_detail TEXT NOT NULL DEFAULT ''
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_threshold_alarms_time ON threshold_alarms(id DESC)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_threshold_alarms_acked ON threshold_alarms(acked, id DESC)")
            # 滚动归档与保留期执行审计日志
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS retention_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    time INTEGER NOT NULL,
                    trigger TEXT NOT NULL,
                    dry_run INTEGER NOT NULL DEFAULT 0,
                    archived_count INTEGER NOT NULL DEFAULT 0,
                    deleted_count INTEGER NOT NULL DEFAULT 0,
                    freed_bytes INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'ok',
                    detail_json TEXT NOT NULL DEFAULT '{}'
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_retention_logs_time ON retention_logs(id DESC)")
            # 轻量管理员会话表（仅存 SHA-256 哈希，支持服务重启不断线与多进程共享）
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS admin_sessions (
                    token_hash TEXT PRIMARY KEY,
                    expires_at INTEGER NOT NULL
                )
                """
            )
            # 多节点边缘汇聚：已注册的边缘工控机 SAMP 节点清单
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS edge_nodes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    base_url TEXT NOT NULL,
                    group_name TEXT NOT NULL DEFAULT '默认站区',
                    api_token TEXT NOT NULL DEFAULT '',
                    enabled INTEGER NOT NULL DEFAULT 1,
                    timeout_seconds REAL NOT NULL DEFAULT 3.0,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                )
                """
            )

    def try_claim_scheduler(
        self,
        pid: int,
        mode: str,
        align: bool,
        workers: int,
        lease_seconds: int = 15,
    ) -> tuple[bool, int | None]:
        """尝试获取或续约全局调度器租约，避免 Web 与独立 sampler 双重采样。"""
        now = int(time.time())

        def _tx(conn: sqlite3.Connection) -> tuple[bool, int | None]:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT pid, enabled, updated_at FROM scheduler_heartbeat WHERE id=1").fetchone()
            if row is not None:
                holder_pid = int(row["pid"])
                active = bool(row["enabled"]) and (now - int(row["updated_at"])) < lease_seconds
                if holder_pid != pid and active:
                    return False, holder_pid
            conn.execute(
                """
                INSERT INTO scheduler_heartbeat(id, pid, mode, align, workers, enabled, last_cycle_at, sampled, failed, updated_at)
                VALUES (1, ?, ?, ?, ?, 1, ?, 0, 0, ?)
                ON CONFLICT(id) DO UPDATE SET
                    pid=excluded.pid,
                    mode=excluded.mode,
                    align=excluded.align,
                    workers=excluded.workers,
                    enabled=1,
                    last_cycle_at=excluded.last_cycle_at,
                    updated_at=excluded.updated_at
                """,
                (pid, mode, int(align), int(workers), now, now),
            )
            return True, pid

        return self._run_write_with_retry(_tx)

    def release_scheduler(self, pid: int) -> None:
        now = int(time.time())
        self._run_write_with_retry(
            lambda conn: conn.execute(
                "UPDATE scheduler_heartbeat SET enabled=0, updated_at=? WHERE id=1 AND pid=?",
                (now, pid),
            )
        )

    def update_cycle_error(self, pid: int, error: str) -> None:
        now = int(time.time())
        self._run_write_with_retry(
            lambda conn: conn.execute(
                "UPDATE scheduler_heartbeat SET last_error=?, updated_at=? WHERE id=1 AND pid=?",
                (error, now, pid),
            )
        )

    def record_execution(
        self,
        samp_id: int,
        samp_name: str,
        trigger: str,
        status: str,
        sampled_at: int,
        rows_written: int,
        duration_ms: float,
        message: str,
        error: str | None = None,
        next_run_at: int | None = None,
    ) -> None:
        """持久化单点执行快照、汇总计数与执行日志。"""
        now = int(time.time())
        is_ok = status == "ok"

        def _tx(conn: sqlite3.Connection) -> None:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                INSERT INTO definition_state(
                    samp_id, last_run_at, last_success_at, last_status, last_error,
                    last_rows_written, last_duration_ms, success_count, fail_count, next_run_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(samp_id) DO UPDATE SET
                    last_run_at=excluded.last_run_at,
                    last_success_at=COALESCE(excluded.last_success_at, definition_state.last_success_at),
                    last_status=excluded.last_status,
                    last_error=excluded.last_error,
                    last_rows_written=CASE WHEN excluded.last_status='ok' THEN excluded.last_rows_written ELSE definition_state.last_rows_written END,
                    last_duration_ms=excluded.last_duration_ms,
                    success_count=definition_state.success_count + CASE WHEN excluded.last_status='ok' THEN 1 ELSE 0 END,
                    fail_count=definition_state.fail_count + CASE WHEN excluded.last_status='error' THEN 1 ELSE 0 END,
                    next_run_at=COALESCE(excluded.next_run_at, definition_state.next_run_at),
                    updated_at=excluded.updated_at
                """,
                (
                    samp_id,
                    sampled_at,
                    sampled_at if is_ok else None,
                    status,
                    error,
                    rows_written if is_ok else None,
                    duration_ms,
                    1 if is_ok else 0,
                    0 if is_ok else 1,
                    next_run_at,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO run_logs(time, samp_id, samp_name, trigger, status, rows_written, duration_ms, message)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (sampled_at, samp_id, samp_name, trigger, status, rows_written, duration_ms, message),
            )
            # 定期裁剪日志表，维持上限
            conn.execute(
                "DELETE FROM run_logs WHERE id <= (SELECT id FROM run_logs ORDER BY id DESC LIMIT 1 OFFSET ?)",
                (self.max_logs,),
            )
            # 同步更新全局调度汇总计数
            hb = conn.execute("SELECT 1 FROM scheduler_heartbeat WHERE id=1").fetchone()
            if hb is None:
                conn.execute(
                    """
                    INSERT INTO scheduler_heartbeat(id, pid, mode, align, workers, enabled, last_cycle_at, last_success_at, last_error, sampled, failed, updated_at)
                    VALUES (1, ?, 'manual', 1, 1, 0, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        os.getpid(),
                        now,
                        sampled_at if is_ok else None,
                        f"samp_id={samp_id}: {error}" if error else None,
                        1 if is_ok else 0,
                        0 if is_ok else 1,
                        now,
                    ),
                )
            else:
                if is_ok:
                    conn.execute(
                        "UPDATE scheduler_heartbeat SET sampled=sampled+1, last_success_at=?, updated_at=? WHERE id=1",
                        (sampled_at, now),
                    )
                else:
                    conn.execute(
                        "UPDATE scheduler_heartbeat SET failed=failed+1, last_error=?, updated_at=? WHERE id=1",
                        (f"samp_id={samp_id}: {error}", now),
                    )

        self._run_write_with_retry(_tx)

    def update_next_runs(self, mapping: dict[int, int | None]) -> None:
        if not mapping:
            return
        now = int(time.time())
        rows = [(samp_id, nxt, now) for samp_id, nxt in mapping.items()]
        self._run_write_with_retry(
            lambda conn: conn.executemany(
                """
                INSERT INTO definition_state(samp_id, last_status, success_count, fail_count, next_run_at, updated_at)
                VALUES (?, 'idle', 0, 0, ?, ?)
                ON CONFLICT(samp_id) DO UPDATE SET next_run_at=excluded.next_run_at, updated_at=excluded.updated_at
                """,
                rows,
            )
        )

    def prune_definitions(self, active_ids: set[int]) -> None:
        def _tx(conn: sqlite3.Connection) -> None:
            if not active_ids:
                conn.execute("DELETE FROM definition_state")
                conn.execute("DELETE FROM threshold_rules")
            else:
                placeholders = ",".join("?" for _ in active_ids)
                ids_list = list(active_ids)
                conn.execute(f"DELETE FROM definition_state WHERE samp_id NOT IN ({placeholders})", ids_list)
                conn.execute(f"DELETE FROM threshold_rules WHERE samp_id NOT IN ({placeholders})", ids_list)

        self._run_write_with_retry(_tx)

    def get_heartbeat(self, lease_seconds: int = 15) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM scheduler_heartbeat WHERE id=1").fetchone()
        if row is None:
            return None
        data = dict(row)
        alive = bool(data["enabled"]) and (int(time.time()) - int(data["updated_at"])) < lease_seconds
        data["enabled"] = alive
        data["align"] = bool(data["align"])
        return data

    def get_definition_state(self, samp_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM definition_state WHERE samp_id=?", (samp_id,)).fetchone()
        return dict(row) if row else None

    def get_all_definition_states(self) -> dict[int, dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM definition_state").fetchall()
        return {int(row["samp_id"]): dict(row) for row in rows}

    def get_logs(self, limit: int = 100, status: str = "all") -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), self.max_logs))
        with self._connect() as conn:
            if status in ("ok", "error"):
                rows = conn.execute(
                    "SELECT time, samp_id, samp_name, trigger, status, rows_written, duration_ms, message "
                    "FROM run_logs WHERE status=? ORDER BY id DESC LIMIT ?",
                    (status, safe_limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT time, samp_id, samp_name, trigger, status, rows_written, duration_ms, message "
                    "FROM run_logs ORDER BY id DESC LIMIT ?",
                    (safe_limit,),
                ).fetchall()
        return [dict(row) for row in rows]

    # ===================== 系统设置（归档 / Webhook / 访问控制） =====================

    def get_setting(self, key: str, default: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute("SELECT value_json FROM system_settings WHERE key=?", (key,)).fetchone()
        if row is None:
            return dict(default or {})
        try:
            parsed = json.loads(row["value_json"])
            return parsed if isinstance(parsed, dict) else dict(default or {})
        except Exception:
            return dict(default or {})

    def set_setting(self, key: str, value: dict[str, Any]) -> dict[str, Any]:
        now = int(time.time())
        payload = json.dumps(value, ensure_ascii=False)
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO system_settings(key, value_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json, updated_at=excluded.updated_at
                """,
                (key, payload, now),
            )
        return dict(value)

    # ===================== 采样点阈值规则与越限告警 =====================

    def get_threshold_rules(self, samp_id: int) -> list[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT rules_json FROM threshold_rules WHERE samp_id=?", (int(samp_id),)).fetchone()
        if row is None:
            return []
        try:
            parsed = json.loads(row["rules_json"])
            return parsed if isinstance(parsed, list) else []
        except Exception:
            return []

    def get_all_threshold_rules(self) -> dict[int, list[dict[str, Any]]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT samp_id, rules_json FROM threshold_rules").fetchall()
        out: dict[int, list[dict[str, Any]]] = {}
        for row in rows:
            try:
                parsed = json.loads(row["rules_json"])
                if isinstance(parsed, list):
                    out[int(row["samp_id"])] = parsed
            except Exception:
                continue
        return out

    def set_threshold_rules(self, samp_id: int, rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
        now = int(time.time())
        payload = json.dumps(rules, ensure_ascii=False)
        with self._lock, self._connect() as conn:
            if not rules:
                conn.execute("DELETE FROM threshold_rules WHERE samp_id=?", (int(samp_id),))
            else:
                conn.execute(
                    """
                    INSERT INTO threshold_rules(samp_id, rules_json, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(samp_id) DO UPDATE SET rules_json=excluded.rules_json, updated_at=excluded.updated_at
                    """,
                    (int(samp_id), payload, now),
                )
        return list(rules)

    def delete_threshold_rules(self, samp_id: int) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM threshold_rules WHERE samp_id=?", (int(samp_id),))

    def record_threshold_alarm(
        self,
        *,
        alarm_time: int,
        samp_id: int,
        samp_name: str,
        table_name: str,
        field: str,
        row_key: str,
        value: float,
        min_value: float | None,
        max_value: float | None,
        direction: str,
        severity: str,
        message: str,
        webhook_status: str = "skip",
        webhook_detail: str = "",
    ) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO threshold_alarms(
                    time, samp_id, samp_name, table_name, field, row_key,
                    value, min_value, max_value, direction, severity, message,
                    acked, webhook_status, webhook_detail
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (
                    int(alarm_time),
                    int(samp_id),
                    samp_name,
                    table_name,
                    field,
                    row_key,
                    float(value),
                    min_value,
                    max_value,
                    direction,
                    severity,
                    message,
                    webhook_status,
                    webhook_detail,
                ),
            )
            alarm_id = int(cur.lastrowid)
            # 保持告警表有界（保留最近 2000 条）
            conn.execute(
                "DELETE FROM threshold_alarms WHERE id <= (SELECT id FROM threshold_alarms ORDER BY id DESC LIMIT 1 OFFSET 2000)"
            )
            row = conn.execute("SELECT * FROM threshold_alarms WHERE id=?", (alarm_id,)).fetchone()
        return dict(row) if row else {"id": alarm_id}

    def update_alarm_webhook_status(self, alarm_id: int, status: str, detail: str = "") -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE threshold_alarms SET webhook_status=?, webhook_detail=? WHERE id=?",
                (status, detail[:500], int(alarm_id)),
            )

    def list_threshold_alarms(
        self,
        limit: int = 100,
        only_unacked: bool = False,
        samp_id: int | None = None,
    ) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 500))
        clauses: list[str] = []
        params: list[Any] = []
        if only_unacked:
            clauses.append("acked=0")
        if samp_id is not None:
            clauses.append("samp_id=?")
            params.append(int(samp_id))
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM threshold_alarms {where_sql} ORDER BY id DESC LIMIT ?",
                (*params, safe_limit),
            ).fetchall()
        out = []
        for row in rows:
            d = dict(row)
            d["acked"] = bool(d["acked"])
            out.append(d)
        return out

    def count_unacked_threshold_alarms(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS c FROM threshold_alarms WHERE acked=0").fetchone()
        return int(row["c"]) if row else 0

    def ack_threshold_alarm(self, alarm_id: int) -> bool:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE threshold_alarms SET acked=1, acked_at=? WHERE id=?",
                (now, int(alarm_id)),
            )
        return cur.rowcount > 0

    def ack_all_threshold_alarms(self, samp_id: int | None = None) -> int:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            if samp_id is not None:
                cur = conn.execute(
                    "UPDATE threshold_alarms SET acked=1, acked_at=? WHERE acked=0 AND samp_id=?",
                    (now, int(samp_id)),
                )
            else:
                cur = conn.execute(
                    "UPDATE threshold_alarms SET acked=1, acked_at=? WHERE acked=0",
                    (now,),
                )
        return int(cur.rowcount)

    # ===================== 滚动归档与保留期审计日志 =====================

    def record_retention_log(
        self,
        *,
        trigger: str,
        dry_run: bool,
        archived_count: int,
        deleted_count: int,
        freed_bytes: int,
        status: str,
        detail: dict[str, Any],
    ) -> dict[str, Any]:
        now = int(time.time())
        payload = json.dumps(detail, ensure_ascii=False)
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO retention_logs(time, trigger, dry_run, archived_count, deleted_count, freed_bytes, status, detail_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (now, trigger, int(dry_run), int(archived_count), int(deleted_count), int(freed_bytes), status, payload),
            )
            log_id = int(cur.lastrowid)
            conn.execute(
                "DELETE FROM retention_logs WHERE id <= (SELECT id FROM retention_logs ORDER BY id DESC LIMIT 1 OFFSET 200)"
            )
        return {
            "id": log_id,
            "time": now,
            "trigger": trigger,
            "dry_run": bool(dry_run),
            "archived_count": int(archived_count),
            "deleted_count": int(deleted_count),
            "freed_bytes": int(freed_bytes),
            "status": status,
            "detail": detail,
        }

    def list_retention_logs(self, limit: int = 50) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 200))
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM retention_logs ORDER BY id DESC LIMIT ?",
                (safe_limit,),
            ).fetchall()
        out = []
        for row in rows:
            d = dict(row)
            d["dry_run"] = bool(d["dry_run"])
            try:
                d["detail"] = json.loads(d.pop("detail_json", "{}") or "{}")
            except Exception:
                d["detail"] = {}
            out.append(d)
        return out

    # ===================== 管理员会话持久化（仅存哈希） =====================

    def save_admin_session(self, token_hash: str, expires_at: int) -> None:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM admin_sessions WHERE expires_at <= ?", (now,))
            conn.execute(
                """
                INSERT INTO admin_sessions(token_hash, expires_at) VALUES (?, ?)
                ON CONFLICT(token_hash) DO UPDATE SET expires_at=excluded.expires_at
                """,
                (token_hash, int(expires_at)),
            )

    def touch_admin_session(self, token_hash: str, new_expires_at: int) -> bool:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT expires_at FROM admin_sessions WHERE token_hash=?", (token_hash,)).fetchone()
            if row is None or int(row["expires_at"]) <= now:
                if row is not None:
                    conn.execute("DELETE FROM admin_sessions WHERE token_hash=?", (token_hash,))
                return False
            conn.execute("UPDATE admin_sessions SET expires_at=? WHERE token_hash=?", (int(new_expires_at), token_hash))
            return True

    def delete_admin_session(self, token_hash: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM admin_sessions WHERE token_hash=?", (token_hash,))

    def clear_admin_sessions(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM admin_sessions")

    # ===================== 多节点边缘汇聚节点管理 =====================

    @staticmethod
    def _row_to_edge_node(row: sqlite3.Row, include_secret: bool = False) -> dict[str, Any]:
        d = dict(row)
        token = str(d.pop("api_token", "") or "")
        d["enabled"] = bool(d.get("enabled", 1))
        d["timeout_seconds"] = float(d.get("timeout_seconds") or 3.0)
        d["has_token"] = bool(token)
        if include_secret:
            d["api_token"] = token
        return d

    def list_edge_nodes(self, include_secret: bool = False) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM edge_nodes ORDER BY group_name, id").fetchall()
        return [self._row_to_edge_node(r, include_secret=include_secret) for r in rows]

    def get_edge_node(self, node_id: int, include_secret: bool = False) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM edge_nodes WHERE id=?", (int(node_id),)).fetchone()
        return self._row_to_edge_node(row, include_secret=include_secret) if row else None

    def upsert_edge_node(
        self,
        *,
        name: str,
        base_url: str,
        group_name: str = "默认站区",
        api_token: str | None = None,
        enabled: bool = True,
        timeout_seconds: float = 3.0,
        node_id: int | None = None,
    ) -> dict[str, Any]:
        now = int(time.time())
        clean_name = name.strip()
        clean_url = base_url.strip().rstrip("/")
        clean_group = group_name.strip() or "默认站区"
        safe_timeout = max(1.0, min(15.0, float(timeout_seconds or 3.0)))
        if not clean_name:
            raise ValueError("边缘节点名称不能为空")
        if not (clean_url.startswith("http://") or clean_url.startswith("https://")):
            raise ValueError("边缘节点地址必须以 http:// 或 https:// 开头")

        with self._lock, self._connect() as conn:
            if node_id is None:
                cur = conn.execute(
                    """
                    INSERT INTO edge_nodes(name, base_url, group_name, api_token, enabled, timeout_seconds, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (clean_name, clean_url, clean_group, str(api_token or ""), int(bool(enabled)), safe_timeout, now, now),
                )
                saved_id = int(cur.lastrowid)
            else:
                existing = conn.execute("SELECT api_token FROM edge_nodes WHERE id=?", (int(node_id),)).fetchone()
                if existing is None:
                    raise KeyError(f"边缘节点 #{node_id} 不存在")
                eff_token = str(existing["api_token"] or "") if api_token is None else str(api_token)
                conn.execute(
                    """
                    UPDATE edge_nodes
                    SET name=?, base_url=?, group_name=?, api_token=?, enabled=?, timeout_seconds=?, updated_at=?
                    WHERE id=?
                    """,
                    (clean_name, clean_url, clean_group, eff_token, int(bool(enabled)), safe_timeout, now, int(node_id)),
                )
                saved_id = int(node_id)
        node = self.get_edge_node(saved_id)
        assert node is not None
        return node

    def delete_edge_node(self, node_id: int) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM edge_nodes WHERE id=?", (int(node_id),))
            return cur.rowcount > 0
