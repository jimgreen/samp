"""独立自动采样后台进程。

在不启用 Web 内嵌调度器时通过 ``python -m samp.sampler`` 启动，
复用统一的 Store 与 SamplingScheduler。
"""

from __future__ import annotations

import argparse
import logging
import time
from pathlib import Path

from . import config as app_config
from .scheduler import SamplingScheduler
from .store import DEFAULT_DEFINITION_DB, DEFAULT_RESULT_DIR, DEFAULT_SOURCE_DB, Store

LOGGER = logging.getLogger("samp.sampler")


def run(
    db: str | Path = DEFAULT_DEFINITION_DB,
    source_db: str | Path = DEFAULT_SOURCE_DB,
    result_dir: str | Path = DEFAULT_RESULT_DIR,
    once: bool = False,
    workers: int = 4,
    align: bool = True,
    root_dir: str | Path | None = None,
    *,
    workspace: str | Path | None = None,
    runtime: str | Path | None = None,
    scene: str | Path | None = None,
) -> None:
    effective_root = root_dir
    if effective_root is None and (workspace is not None or runtime is not None or scene is not None):
        effective_root = app_config.get_scene_dir(workspace=workspace, runtime=runtime, scene=scene)
    store = Store(db, source_db, result_dir, root_dir=effective_root)
    scheduler = SamplingScheduler(store, workers=workers, align=align, mode="standalone")
    if once:
        scheduler.tick(force_once=True)
        return
    scheduler.start()
    try:
        while True:
            time.sleep(1.0)
    except KeyboardInterrupt:
        LOGGER.info("收到退出信号，正在停止独立采样进程…")
    finally:
        scheduler.stop()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="SAMP 独立自动采样进程")
    app_config.add_config_arguments(parser, include_server=False)
    parser.add_argument("--root-dir", default=None, help="兼容旧参数：工作根目录（未指定时由 workspace/runtime/scene 推导）")
    parser.add_argument("--db", default=str(DEFAULT_DEFINITION_DB), help="采样定义库路径（默认相对根目录）")
    parser.add_argument("--source-db", default=str(DEFAULT_SOURCE_DB), help="默认源库路径（默认相对根目录）")
    parser.add_argument("--result-dir", default=str(DEFAULT_RESULT_DIR), help="年度结果库存储目录（默认相对根目录）")
    parser.add_argument("--once", action="store_true", help="仅执行一次并退出")
    parser.add_argument("--workers", type=int, default=4, help="并行采样线程数")
    parser.add_argument("--no-align", action="store_true", help="禁用整周期时间对齐")
    args = parser.parse_args(argv)
    cfg = app_config.configure(
        workspace=args.workspace,
        runtime=args.runtime,
        scene=args.scene,
    )
    effective_root = args.root_dir if args.root_dir else str(cfg.scene_dir)
    run(args.db, args.source_db, args.result_dir, args.once, args.workers, align=not args.no_align, root_dir=effective_root)


if __name__ == "__main__":
    main()
