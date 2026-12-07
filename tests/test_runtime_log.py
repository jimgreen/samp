"""SAMP 按天运行日志文件、90 天清理与检索回归测试。"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import unittest

from samp.runtime_log import configure_runtime_logger, render_runtime_log_viewer_html


class SampRuntimeLogTests(unittest.TestCase):
    def test_daily_log_and_90d_cleanup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_dir = Path(tmp) / "logs"
            rlog = configure_runtime_logger(log_dir)
            self.assertEqual(rlog.get_retention_days(), 90)
            rlog.log("ERROR", "threshold", "evaluate_failed", "阈值评估异常")
            rlog.log("WARNING", "fleet", "node_offline", "边缘节点离线")

            old_day = (datetime.now() - timedelta(days=95)).strftime("%Y%m%d")
            old_file = log_dir / f"samp-runtime-{old_day}.log"
            old_file.write_text("2025-01-01 00:00:00.000 [ERROR] [threshold] [old] expired\n", encoding="utf-8")

            res = rlog.read_logs(log_type="threshold", keyword="阈值")
            self.assertEqual(res["matched_lines"], 1)
            self.assertEqual(res["items"][0]["level"], "ERROR")

            cleaned = rlog.cleanup_expired(force=True)
            self.assertEqual(cleaned["removed_files"], 1)
            self.assertFalse(old_file.exists())

            html_doc = render_runtime_log_viewer_html(module_title="SAMP 运行日志", api_prefix="/api/runtime/file-logs")
            self.assertIn("/api/runtime/file-logs", html_doc)

    def test_mcp_daily_runtime_log_tools(self) -> None:
        """验证 SAMP MCP 4 个按天运行日志文件工具的列表、查询、策略读取与设置清理能力。"""
        import sqlite3
        from samp.mcp_server import SampMcpServer
        from samp.scheduler import SamplingScheduler
        from samp.store import Store

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir(parents=True)
            conn = sqlite3.connect(root / "src" / "m.db")
            try:
                conn.execute("CREATE TABLE m (id INTEGER PRIMARY KEY, v REAL)")
                conn.execute("INSERT INTO m VALUES (1, 10.0)")
                conn.commit()
            finally:
                conn.close()

            log_dir = root / "logs"
            rlog = configure_runtime_logger(log_dir, module="samp", env_prefix="SAMP")
            rlog.log("INFO", "scheduler", "tick", "定时采样启动成功")
            rlog.log("WARNING", "fleet", "node_slow", "边缘节点响应较慢")
            rlog.log("ERROR", "threshold", "eval_failed", "越限告警评估失败")

            today_iso = datetime.now().strftime("%Y-%m-%d")
            today_compact = datetime.now().strftime("%Y%m%d")
            today_file = f"samp-runtime-{today_compact}.log"

            old_day = (datetime.now() - timedelta(days=45)).strftime("%Y%m%d")
            old_file = log_dir / f"samp-runtime-{old_day}.log"
            old_file.write_text("2025-01-01 00:00:00.000 [ERROR] [threshold] [old] expired\n", encoding="utf-8")

            store = Store("samp/samp_define.db", "src/m.db", "samp", root_dir=root)
            scheduler = SamplingScheduler(store, workers=1, align=False)
            scheduler.mark_disabled()
            try:
                server = SampMcpServer(store, scheduler)
                tool_names = {t["name"] for t in server.list_tool_schemas()}
                expected_new = {
                    "samp_list_runtime_log_files",
                    "samp_query_runtime_log_content",
                    "samp_get_runtime_log_retention",
                    "samp_set_runtime_log_retention",
                }
                self.assertTrue(expected_new.issubset(tool_names))
                self.assertIn("samp_get_runtime_logs", tool_names)

                def call(name: str, arguments: dict | None = None) -> dict:
                    resp = server.handle_jsonrpc(
                        {
                            "jsonrpc": "2.0",
                            "id": 1,
                            "method": "tools/call",
                            "params": {"name": name, "arguments": arguments or {}},
                        }
                    )
                    assert resp is not None
                    return resp["result"]

                # 1. 列出日志文件（含 date 与 filename 过滤）
                listed = call("samp_list_runtime_log_files", {"date": today_iso, "filename": "runtime"})
                self.assertFalse(listed["isError"])
                sc_list = listed["structuredContent"]
                self.assertEqual(len(sc_list["files"]), 1)
                self.assertEqual(sc_list["files"][0]["name"], today_file)

                # 2. 查询日志内容（按 filename / level / keyword / limit 过滤）
                queried = call(
                    "samp_query_runtime_log_content",
                    {
                        "date": today_iso,
                        "filename": today_file,
                        "level": "ERROR",
                        "keyword": "越限",
                        "limit": 10,
                    },
                )
                self.assertFalse(queried["isError"])
                sc_q = queried["structuredContent"]
                self.assertEqual(sc_q["matched_lines"], 1)
                self.assertEqual(sc_q["items"][0]["level"], "ERROR")
                self.assertIn("越限告警评估失败", sc_q["items"][0]["message"])

                # 3. 获取保留策略
                cfg = call("samp_get_runtime_log_retention")
                self.assertFalse(cfg["isError"])
                self.assertEqual(cfg["structuredContent"]["retention_days"], 90)

                # 4. 非法保留天数被拒（0 / 3651）
                bad_low = call("samp_set_runtime_log_retention", {"retention_days": 0})
                self.assertTrue(bad_low["isError"])
                bad_high = call("samp_set_runtime_log_retention", {"retention_days": 3651})
                self.assertTrue(bad_high["isError"])

                # 5. 设置保留天数为 30 天并立即清理 45 天前的过期日志
                updated = call("samp_set_runtime_log_retention", {"retention_days": 30})
                self.assertFalse(updated["isError"])
                sc_up = updated["structuredContent"]
                self.assertEqual(sc_up["retention_days"], 30)
                self.assertEqual(sc_up["removed_files"], 1)
                self.assertFalse(old_file.exists())

                # 6. 只读模式下隐藏并拒绝写工具
                ro_server = SampMcpServer(store, scheduler, read_only=True)
                ro_names = {t["name"] for t in ro_server.list_tool_schemas()}
                self.assertIn("samp_list_runtime_log_files", ro_names)
                self.assertIn("samp_query_runtime_log_content", ro_names)
                self.assertIn("samp_get_runtime_log_retention", ro_names)
                self.assertNotIn("samp_set_runtime_log_retention", ro_names)
                ro_deny = ro_server.handle_jsonrpc(
                    {
                        "jsonrpc": "2.0",
                        "id": 2,
                        "method": "tools/call",
                        "params": {"name": "samp_set_runtime_log_retention", "arguments": {"retention_days": 60}},
                    }
                )
                assert ro_deny is not None
                self.assertTrue(ro_deny["result"]["isError"])
            finally:
                scheduler.threshold_engine.shutdown()


if __name__ == "__main__":
    unittest.main()
