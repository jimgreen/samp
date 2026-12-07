"""SAMP MCP 服务命令行入口（默认 Streamable HTTP，同时兼容 Stdio）。

示例：
1. 启动独立 Streamable HTTP MCP 服务（默认监听地址与端口读取根目录 config.py，如 PORTS["mcp"]）：
   python -m samp.mcp
2. 启动只读模式 Stdio MCP 服务（供本地管道直连）：
   python -m samp.mcp --transport stdio --read-only
3. 打印客户端接入配置 JSON：
   python -m samp.mcp --print-config
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import sys

from .store import DEFAULT_DEFINITION_DB, DEFAULT_RESULT_DIR, DEFAULT_SOURCE_DB


def _load_web_daemon():
    """动态加载公共后台脱离助手 D:\\codex\\web_daemon.py，缺失时安全降级。"""
    candidates = [
        Path(__file__).resolve().parents[2] / "web_daemon.py",
        Path(r"D:\codex\web_daemon.py"),
    ]
    for candidate in candidates:
        try:
            if candidate.is_file():
                resolved = candidate.resolve()
                existing = sys.modules.get("_codex_web_daemon")
                if existing is not None and getattr(existing, "__file__", None):
                    if Path(existing.__file__).resolve() == resolved:
                        return existing
                spec = importlib.util.spec_from_file_location("_codex_web_daemon", resolved)
                if spec is not None and spec.loader is not None:
                    mod = importlib.util.module_from_spec(spec)
                    sys.modules[spec.name] = mod
                    spec.loader.exec_module(mod)
                    return mod
        except Exception:
            continue
    return None


def _maybe_daemonize_http(
    service_name: str,
    *,
    module: str,
    argv: list[str] | None,
    cwd: Path,
    url_hint: str,
) -> bool:
    """仅对 HTTP 模式按需转入脱离终端的后台进程（Stdio 模式绝不调用）。"""
    mod = _load_web_daemon()
    if mod is None or not hasattr(mod, "maybe_daemonize"):
        return False
    daemonized, _ = mod.maybe_daemonize(
        service_name,
        module=module,
        argv=list(sys.argv[1:] if argv is None else argv),
        cwd=cwd,
        log_dir=cwd / "logs",
        url_hint=url_hint,
    )
    return bool(daemonized)


def _build_client_config(
    host: str,
    port: int,
    root_dir: str,
    read_only: bool,
    *,
    tls_enabled: bool = False,
) -> dict:
    connect_host = "127.0.0.1" if host in ("0.0.0.0", "::", "[::]", "") else host
    host_part = f"[{connect_host}]" if ":" in connect_host and not connect_host.startswith("[") else connect_host
    scheme = "https" if tls_enabled else "http"
    base = f"{scheme}://{host_part}:{port}"
    stdio_args = ["-m", "samp.mcp", "--transport", "stdio", "--root-dir", root_dir]
    if read_only:
        stdio_args.append("--read-only")
    return {
        "streamable_http_recommended": {
            "mcpServers": {
                "samp": {
                    "type": "streamable-http",
                    "url": f"{base}/mcp",
                    "headers": {
                        "X-Admin-Token": "<开启口令保护并需写操作时填写，只读巡检可省略>"
                    },
                }
            }
        },
        "streamable_http_api_alias": {
            "mcpServers": {
                "samp": {
                    "type": "streamable-http",
                    "url": f"{base}/api/mcp",
                }
            }
        },
        "stdio_fallback": {
            "mcpServers": {
                "samp": {
                    "command": sys.executable,
                    "args": stdio_args,
                }
            }
        },
    }


def main(argv: list[str] | None = None) -> None:
    from . import config as app_config
    from .web_tls import add_tls_arguments, resolve_cli_tls

    raw_argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(description="启动 SAMP MCP 服务（支持 Streamable HTTP 与 Stdio）")
    app_config.add_config_arguments(parser, service="mcp")
    parser.add_argument(
        "--transport",
        choices=("http", "stdio"),
        default="http",
        help="传输协议：http=Streamable HTTP（推荐，默认）| stdio=标准输入输出管道",
    )
    parser.add_argument("--root-dir", default=None, help="兼容旧参数：工作根目录（未指定时由 workspace/runtime/scene 推导）")
    parser.add_argument("--db", default=str(DEFAULT_DEFINITION_DB), help="采样定义库路径（相对根目录）")
    parser.add_argument("--source-db", default=str(DEFAULT_SOURCE_DB), help="默认源库路径（相对根目录）")
    parser.add_argument("--result-dir", default=str(DEFAULT_RESULT_DIR), help="结果库目录（相对根目录）")
    parser.add_argument("--tool-prefix", default="samp_", help="工具名前缀（默认 samp_，便于多系统适配层统一命名）")
    parser.add_argument("--read-only", action="store_true", help="强制只读模式：隐藏并禁止全部写/高危工具")
    parser.add_argument(
        "--admin-password",
        default=os.environ.get("SAMP_ADMIN_PASSWORD", ""),
        help="HTTP 模式可选管理员口令（设置后 MCP 写工具需携带 X-Admin-Token / Bearer Token）",
    )
    parser.add_argument("--print-config", action="store_true", help="打印主流 AI 客户端接入配置 JSON 并退出")
    parser.add_argument("--daemon", "--background", dest="daemon", action="store_true", help="HTTP 模式下强制转入脱离终端的后台守护运行")
    parser.add_argument("--foreground", action="store_true", help="HTTP 模式下强制留在当前终端前台运行")
    add_tls_arguments(parser)
    args = parser.parse_args(raw_argv)
    # 兼容 port=0 绑定系统随机空闲端口（不进入 normalize_port 1..65535 校验）
    is_ephemeral_port = args.port == 0 and not isinstance(args.port, bool)
    cfg = app_config.configure(
        workspace=args.workspace,
        runtime=args.runtime,
        scene=args.scene,
        host=args.host,
        port=None if is_ephemeral_port else args.port,
        service="mcp",
    )
    effective_root = args.root_dir if args.root_dir else str(cfg.scene_dir)
    mcp_host = cfg.host
    mcp_port = 0 if is_ephemeral_port else cfg.get_port("mcp")
    project_root = Path(__file__).resolve().parent.parent

    tls_paths = resolve_cli_tls(args, project_root=project_root)
    if args.print_config:
        print(
            json.dumps(
                _build_client_config(
                    mcp_host,
                    mcp_port,
                    effective_root,
                    args.read_only,
                    tls_enabled=tls_paths is not None,
                ),
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    # Stdio MCP 依赖父进程标准输入输出管道，绝不可转入后台！
    if args.transport == "stdio":
        from .fleet import FleetAggregator
        from .mcp_server import SampMcpServer, run_stdio_server
        from .scheduler import SamplingScheduler
        from .store import Store

        store = Store(args.db, args.source_db, args.result_dir, root_dir=effective_root)
        scheduler = SamplingScheduler(store, workers=2, align=True)
        scheduler.mark_disabled()
        fleet = FleetAggregator(store, scheduler, scheduler.runtime_store)
        server = SampMcpServer(
            store,
            scheduler,
            fleet,
            read_only=bool(args.read_only),
            tool_prefix=args.tool_prefix,
        )
        try:
            run_stdio_server(server)
        finally:
            scheduler.threshold_engine.shutdown()
        return

    scheme = "https" if tls_paths is not None else "http"
    hint_host = "127.0.0.1" if mcp_host in ("0.0.0.0", "::", "") else mcp_host
    if _maybe_daemonize_http(
        "samp-mcp",
        module="samp.mcp",
        argv=raw_argv,
        cwd=project_root,
        url_hint=f"{scheme}://{hint_host}:{mcp_port}/mcp",
    ):
        return

    import uvicorn
    from .app import create_app

    app = create_app(
        definition_db=args.db,
        source_db=args.source_db,
        result_dir=args.result_dir,
        enable_scheduler=False,
        root_dir=effective_root,
        admin_password=args.admin_password or None,
        mcp_read_only=bool(args.read_only),
        mcp_tool_prefix=args.tool_prefix,
    )
    uvicorn_kwargs: dict = {"host": mcp_host, "port": mcp_port}
    if tls_paths is not None:
        uvicorn_kwargs["ssl_certfile"] = str(tls_paths[0])
        uvicorn_kwargs["ssl_keyfile"] = str(tls_paths[1])
    uvicorn.run(app, **uvicorn_kwargs)


if __name__ == "__main__":
    main()
