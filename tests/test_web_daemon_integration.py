"""SAMP Web / MCP 后台脱离启动集成回归测试。"""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import samp.__main__ as samp_web_main
import samp.mcp as samp_mcp_main


class TestSampWebDaemonIntegration(unittest.TestCase):
    def test_help_contains_daemon_and_foreground_flags(self) -> None:
        for mod in ("samp", "samp.mcp"):
            proc = subprocess.run(
                [sys.executable, "-m", mod, "--help"],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                timeout=15,
                check=True,
            )
            out = proc.stdout + proc.stderr
            self.assertIn("--daemon", out, f"{mod} 缺少 --daemon 参数")
            self.assertIn("--foreground", out, f"{mod} 缺少 --foreground 参数")

    def test_web_main_exits_early_when_daemonized(self) -> None:
        with mock.patch.object(samp_web_main, "_maybe_daemonize_web", return_value=True) as mocked:
            samp_web_main.main(["--host", "127.0.0.1", "--port", "0", "--daemon"])
            mocked.assert_called_once()
            _, kwargs = mocked.call_args
            self.assertEqual(kwargs["module"], "samp")
            self.assertIn("--daemon", kwargs["argv"])

    def test_mcp_stdio_never_daemonizes_even_with_daemon_flag(self) -> None:
        with (
            mock.patch.object(samp_mcp_main, "_maybe_daemonize_http", return_value=True) as daemon_mock,
            mock.patch("samp.mcp_server.run_stdio_server") as stdio_mock,
            mock.patch("samp.scheduler.SamplingScheduler.mark_disabled"),
            mock.patch("samp.scheduler.SamplingScheduler.__init__", return_value=None),
            mock.patch("samp.store.Store.__init__", return_value=None),
            mock.patch("samp.fleet.FleetAggregator.__init__", return_value=None),
            mock.patch("samp.mcp_server.SampMcpServer.__init__", return_value=None),
        ):
            # 补齐 finally 所需属性
            with mock.patch.object(samp_mcp_main, "main", wraps=samp_mcp_main.main):
                import samp.scheduler as sched_mod

                fake_sched = mock.MagicMock()
                with mock.patch.object(sched_mod, "SamplingScheduler", return_value=fake_sched):
                    samp_mcp_main.main(["--transport", "stdio", "--daemon"])
            daemon_mock.assert_not_called()
            stdio_mock.assert_called_once()

    def test_mcp_http_exits_early_when_daemonized(self) -> None:
        with mock.patch.object(samp_mcp_main, "_maybe_daemonize_http", return_value=True) as daemon_mock:
            samp_mcp_main.main(["--transport", "http", "--host", "127.0.0.1", "--port", "0", "--daemon"])
            daemon_mock.assert_called_once()

    def test_start_ps1_supports_daemon_and_foreground(self) -> None:
        ps1 = (ROOT / "start.ps1").read_text(encoding="utf-8")
        self.assertIn("[switch]$Foreground", ps1)
        self.assertIn("--daemon", ps1)
        self.assertIn("--foreground", ps1)


if __name__ == "__main__":
    unittest.main()
