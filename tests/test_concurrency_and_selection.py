"""SAMP SQLite 并发忙等待/重试、外部触发安全复位及前端勾选契约回归测试。"""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from samp.runtime_store import RuntimeStore
from samp.store import Store


class SampConcurrencyAndSelectionTests(unittest.TestCase):
    def test_sqlite_busy_timeout_matches_connection_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = Store(
                definition_db=root / "samp_def.db",
                source_db=root / "src.db",
                result_dir=root / "out",
                root_dir=root,
            )
            with store._connect(store.definition_db) as conn:
                self.assertEqual(conn.execute("PRAGMA busy_timeout").fetchone()[0], 30000)
            with store._connect_readonly(store.definition_db) as ro_conn:
                self.assertEqual(ro_conn.execute("PRAGMA busy_timeout").fetchone()[0], 30000)

            rt = RuntimeStore(root / "samp_runtime.db")
            with rt._connect() as rt_conn:
                self.assertEqual(rt_conn.execute("PRAGMA busy_timeout").fetchone()[0], 15000)

    def test_store_and_runtime_store_retry_on_transient_sqlite_busy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src_db = root / "src.db"
            with closing(sqlite3.connect(src_db)) as conn:
                conn.execute("CREATE TABLE meter (id INTEGER PRIMARY KEY, kw REAL)")
                conn.execute("INSERT INTO meter VALUES (1, 10.5)")
                conn.commit()

            store = Store(
                definition_db=root / "samp_def.db",
                source_db=src_db,
                result_dir=root / "out",
                root_dir=root,
            )
            created = store.upsert_definition(
                {
                    "name": "retry_pt",
                    "source_database": "src.db",
                    "source_table": "meter",
                    "fields": ["kw"],
                    "enabled": True,
                }
            )
            sid = created["id"]

            # 模拟 Store.set_enabled 前两次遇到 database is locked
            attempts = {"count": 0}
            real_connect = Store._connect

            def flaky_store_connect(path, *, enable_wal=True):
                attempts["count"] += 1
                if attempts["count"] <= 2:
                    raise sqlite3.OperationalError("database is locked")
                return real_connect(path, enable_wal=enable_wal)

            with mock.patch.object(Store, "_connect", side_effect=flaky_store_connect), mock.patch(
                "samp.store.time.sleep", return_value=None
            ) as sleep_mock:
                updated = store.set_enabled(sid, False)

            self.assertIsNotNone(updated)
            self.assertFalse(updated["enabled"])
            # 2 次锁失败 + 1 次写入成功 + 1 次 get_definition 读取 = 4 次连接
            self.assertEqual(attempts["count"], 4)
            self.assertEqual(sleep_mock.call_count, 2)

            # 模拟 RuntimeStore.record_execution 前两次遇到 database is locked
            rt = RuntimeStore(root / "samp_runtime.db")
            rt_attempts = {"count": 0}
            real_rt_connect = rt._connect

            def flaky_rt_connect():
                rt_attempts["count"] += 1
                if rt_attempts["count"] <= 2:
                    raise sqlite3.OperationalError("database is busy")
                return real_rt_connect()

            with mock.patch.object(rt, "_connect", side_effect=flaky_rt_connect), mock.patch(
                "samp.runtime_store.time.sleep", return_value=None
            ) as rt_sleep:
                rt.record_execution(
                    samp_id=sid,
                    samp_name="retry_pt",
                    trigger="manual",
                    status="ok",
                    sampled_at=1700000000,
                    rows_written=1,
                    duration_ms=1.2,
                    message="ok",
                )

            self.assertEqual(rt_attempts["count"], 3)
            self.assertEqual(rt_sleep.call_count, 2)
            self.assertEqual(rt.get_definition_state(sid)["success_count"], 1)

    def test_reset_external_trigger_preserves_journal_mode_and_guards_empty_filter(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ext_multi = root / "ext_multi.db"
            ext_single = root / "ext_single.db"

            with closing(sqlite3.connect(ext_multi)) as conn:
                conn.execute("PRAGMA journal_mode=DELETE")
                conn.execute("CREATE TABLE flags (code TEXT PRIMARY KEY, flag INTEGER)")
                conn.execute("INSERT INTO flags VALUES ('a', 1), ('b', 1)")
                conn.commit()
            with closing(sqlite3.connect(ext_single)) as conn:
                conn.execute("PRAGMA journal_mode=DELETE")
                conn.execute("CREATE TABLE single_flag (flag INTEGER)")
                conn.execute("INSERT INTO single_flag VALUES (1)")
                conn.commit()

            store = Store(
                definition_db=root / "samp_def.db",
                source_db=ext_multi,
                result_dir=root / "out",
                root_dir=root,
            )

            # 1. 多行表未配置 filter 时必须拒绝全表覆写，且不修改外部库数据与 journal_mode
            with self.assertRaises(ValueError):
                store.reset_external_trigger(
                    {"database": "ext_multi.db", "table": "flags", "column": "flag", "filter": "", "reset_value": "0"},
                    sampled_at=1700000100,
                )
            with closing(sqlite3.connect(ext_multi)) as conn:
                mode = str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower()
                vals = dict(conn.execute("SELECT code, flag FROM flags").fetchall())
            self.assertEqual(mode, "delete")
            self.assertEqual(vals, {"a": 1, "b": 1})

            # 2. 多行表配置 filter 时仅复位匹配行，且不把外部库切换为 WAL
            store.reset_external_trigger(
                {
                    "database": "ext_multi.db",
                    "table": "flags",
                    "column": "flag",
                    "filter": "code='a'",
                    "reset_value": "0",
                },
                sampled_at=1700000101,
            )
            with closing(sqlite3.connect(ext_multi)) as conn:
                mode = str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower()
                vals = dict(conn.execute("SELECT code, flag FROM flags").fetchall())
            self.assertEqual(mode, "delete")
            self.assertEqual(vals, {"a": 0, "b": 1})

            # 3. 单行控制表空 filter 允许正常复位，且不切为 WAL
            store.reset_external_trigger(
                {"database": "ext_single.db", "table": "single_flag", "column": "flag", "filter": "", "reset_value": "0"},
                sampled_at=1700000102,
            )
            with closing(sqlite3.connect(ext_single)) as conn:
                mode = str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower()
                val = conn.execute("SELECT flag FROM single_flag").fetchone()[0]
            self.assertEqual(mode, "delete")
            self.assertEqual(val, 0)

    def test_scheduler_e2e_trigger_and_external_reset_no_wal(self):
        from samp.scheduler import SamplingScheduler

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "rt" / "plant.db"
            flg = root / "rt" / "ctrl.db"
            src.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(src)) as conn:
                conn.execute("CREATE TABLE meter (id INTEGER PRIMARY KEY, kw REAL)")
                conn.execute("INSERT INTO meter VALUES (1, 123.4)")
                conn.commit()
            with closing(sqlite3.connect(flg)) as conn:
                conn.execute("PRAGMA journal_mode=DELETE")
                conn.execute("CREATE TABLE flags (code TEXT PRIMARY KEY, flag INTEGER)")
                conn.execute("INSERT INTO flags VALUES ('snap_a', 0), ('snap_edge', 0)")
                conn.commit()

            store = Store(root / "samp" / "samp_def.db", src, root / "samp", root_dir=root)
            sched = SamplingScheduler(store, runtime_db=root / "samp" / "samp_runtime.db")

            d_builtin = store.upsert_definition(
                {
                    "name": "trig_builtin",
                    "source_database": "rt/plant.db",
                    "source_table": "meter",
                    "fields": ["kw"],
                    "start_mode": "trigger",
                    "schedule_config": {"source": "builtin", "trigger_value": "1", "reset_value": "0", "auto_reset": True},
                    "enabled": True,
                }
            )
            d_ext = store.upsert_definition(
                {
                    "name": "trig_ext",
                    "source_database": "rt/plant.db",
                    "source_table": "meter",
                    "fields": ["kw"],
                    "start_mode": "trigger",
                    "schedule_config": {
                        "source": "external",
                        "database": "rt/ctrl.db",
                        "table": "flags",
                        "column": "flag",
                        "filter": "code='snap_a'",
                        "trigger_value": "1",
                        "reset_value": "0",
                        "auto_reset": True,
                    },
                    "enabled": True,
                }
            )

            with closing(sqlite3.connect(store.definition_db)) as conn:
                conn.execute("UPDATE samp_define SET trigger_flag=1 WHERE samp_name='trig_builtin'")
                conn.commit()
            with closing(sqlite3.connect(flg)) as conn:
                conn.execute("UPDATE flags SET flag=1 WHERE code IN ('snap_a', 'snap_edge')")
                conn.commit()

            sched.tick(force_once=False, now_override=1700000120)
            self.assertEqual(store.query_samples(d_builtin["id"], 1700000000, 1700000500)["total_rows"], 1)
            self.assertEqual(store.query_samples(d_ext["id"], 1700000000, 1700000500)["total_rows"], 1)
            self.assertEqual(store.read_builtin_trigger_flags([d_builtin["id"]])[d_builtin["id"]], 0)

            with closing(sqlite3.connect(flg)) as conn:
                vals = dict(conn.execute("SELECT code, flag FROM flags").fetchall())
                mode = str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower()
            self.assertEqual(vals, {"snap_a": 0, "snap_edge": 1})
            self.assertEqual(mode, "delete")

    def test_frontend_definitions_selection_contract(self):
        js = (Path(__file__).resolve().parents[1] / "samp" / "web" / "definitions.js").read_text(encoding="utf-8")
        self.assertIn("function pruneSelectedToVisible(", js)
        self.assertIn("function syncCheckAllState(", js)
        # 空表提前返回分支必须同步刷新批量按钮与全选框
        render_idx = js.index("function renderTable()")
        render_head = js[render_idx : render_idx + 450]
        self.assertIn("pruneSelectedToVisible(rows);", render_head)
        self.assertIn("syncCheckAllState(rows);", render_head)
        self.assertIn("updateBatchButtons();", render_head)
        # batchSample 完成后必须清空 selectedIds
        bs_idx = js.index("async function batchSample()")
        bs_block = js[bs_idx : bs_idx + 600]
        self.assertIn("state.selectedIds.clear();", bs_block)
        # 搜索和状态筛选事件必须裁剪/清理选中状态
        search_idx = js.index('$("def-search").addEventListener("input"')
        search_block = js[search_idx : search_idx + 350]
        self.assertEqual(search_block.count("pruneSelectedToVisible();"), 2)


if __name__ == "__main__":
    unittest.main()
