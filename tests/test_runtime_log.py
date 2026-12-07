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


if __name__ == "__main__":
    unittest.main()
