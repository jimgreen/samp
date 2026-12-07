"""SAMP Web 服务命令行入口。"""

from __future__ import annotations

import argparse
import os

from pathlib import Path
from . import config as app_config
from .store import DEFAULT_DEFINITION_DB, DEFAULT_RESULT_DIR, DEFAULT_SOURCE_DB
from .web_tls import add_tls_arguments, resolve_cli_tls


def main(argv: list[str] | None = None) -> None:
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
    add_tls_arguments(parser)
    args = parser.parse_args(argv)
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
    tls_paths = resolve_cli_tls(args, project_root=Path(__file__).resolve().parent.parent)
    uvicorn_kwargs: dict = {"host": bind_host, "port": bind_port}
    if tls_paths is not None:
        uvicorn_kwargs["ssl_certfile"] = str(tls_paths[0])
        uvicorn_kwargs["ssl_keyfile"] = str(tls_paths[1])
    uvicorn.run(app, **uvicorn_kwargs)


if __name__ == "__main__":
    main()
