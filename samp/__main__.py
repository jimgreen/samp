"""SAMP Web 服务命令行入口。"""

from __future__ import annotations

import argparse
import importlib.util
import os
import sys

from pathlib import Path
from . import config as app_config
from .store import DEFAULT_DEFINITION_DB, DEFAULT_RESULT_DIR, DEFAULT_SOURCE_DB
from .web_tls import add_tls_arguments, resolve_cli_tls


def _load_web_daemon():
    """动态加载公共后台脱离助手 D:\\codex\\web_daemon.py，缺失时提供安全降级实现。"""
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


def _maybe_daemonize_web(
    service_name: str,
    *,
    module: str,
    argv: list[str] | None,
    cwd: Path,
    url_hint: str,
) -> bool:
    """按需将 Web 服务转入脱离终端的后台守护进程。"""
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


def main(argv: list[str] | None = None) -> None:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(description="启动 SAMP 采样 Web 服务")
    app_config.add_config_arguments(parser, service="web")
    parser.add_argument("--root-dir", default=None, help="兼容旧参数：工作根目录（未指定时由 workspace/runtime/scene 推导）")
    parser.add_argument("--db", default=str(DEFAULT_DEFINITION_DB), help="采样定义库路径（默认相对根目录）")
    parser.add_argument("--source-db", default=str(DEFAULT_SOURCE_DB), help="默认源库路径（默认相对根目录）")
    parser.add_argument("--result-dir", default=str(DEFAULT_RESULT_DIR), help="年度结果库目录（默认相对根目录）")
    parser.add_argument("--workers", type=int, default=4, help="后台自动采样并发线程数")
    parser.add_argument("--no-scheduler", action="store_true", help="禁用 Web 进程内嵌调度器（搭配独立 samp.sampler 使用）")
    parser.add_argument("--no-align", action="store_true", help="禁用整周期时间对齐")
    parser.add_argument(
        "--admin-password",
        default=os.environ.get("SAMP_ADMIN_PASSWORD", ""),
        help="可选管理员口令；设置后未登录访客默认只读，需口令登录才能修改配置或执行写操作（也可通过 SAMP_ADMIN_PASSWORD 指定）",
    )
    parser.add_argument("--mcp-read-only", action="store_true", help="将内置 /mcp 端点锁定为只读模式（仅暴露只读工具）")
    parser.add_argument("--mcp-tool-prefix", default="samp_", help="内置 /mcp 端点的工具名前缀（默认 samp_）")
    parser.add_argument("--daemon", "--background", dest="daemon", action="store_true", help="强制转入脱离终端窗口的后台守护运行")
    parser.add_argument("--foreground", action="store_true", help="强制留在当前终端前台运行（便于调试）")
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
        service="web",
    )
    bind_host = cfg.host
    bind_port = 0 if is_ephemeral_port else cfg.get_port("web")
    project_root = Path(__file__).resolve().parent.parent
    tls_paths = resolve_cli_tls(args, project_root=project_root)
    scheme = "https" if tls_paths is not None else "http"
    hint_host = "127.0.0.1" if bind_host in ("0.0.0.0", "::", "") else bind_host
    if _maybe_daemonize_web(
        "samp-web",
        module="samp",
        argv=raw_argv,
        cwd=project_root,
        url_hint=f"{scheme}://{hint_host}:{bind_port}",
    ):
        return

    effective_root = args.root_dir if args.root_dir else str(cfg.scene_dir)
    import uvicorn
    from .app import create_app

    app = create_app(
        definition_db=args.db,
        source_db=args.source_db,
        result_dir=args.result_dir,
        enable_scheduler=not args.no_scheduler,
        workers=args.workers,
        align=not args.no_align,
        root_dir=effective_root,
        admin_password=args.admin_password or None,
        mcp_read_only=bool(args.mcp_read_only),
        mcp_tool_prefix=args.mcp_tool_prefix,
    )
    uvicorn_kwargs: dict = {"host": bind_host, "port": bind_port}
    if tls_paths is not None:
        uvicorn_kwargs["ssl_certfile"] = str(tls_paths[0])
        uvicorn_kwargs["ssl_keyfile"] = str(tls_paths[1])
    uvicorn.run(app, **uvicorn_kwargs)


if __name__ == "__main__":
    main()
