"""SAMP 标准 MCP（Model Context Protocol）服务端实现。

基于 JSON-RPC 2.0，零外部强制依赖，同时支撑：
1. Stdio 传输（`python -m samp.mcp`，兼容 NDJSON 与 Content-Length 帧，直连 Claude Desktop / Cursor / Antigravity / Codex）；
2. Streamable HTTP 传输（挂载于 SAMP Web `/mcp`，复用同一 Store / Scheduler / FleetAggregator 实例）。

内置：
- 32 个高内聚业务工具（Tools），覆盖采样定义、源库探索、触发采样、历史查询、多格式导出、归档治理、按天运行日志文件治理、模板告警与多节点汇聚；
- 6 个静态资源 + 1 个动态资源模板（Resources）；
- 4 个高频值班运维提示词模板（Prompts）；
- 可选只读模式（`read_only=True`）及与 AuthManager 联动的写操作权限校验。
"""

from __future__ import annotations

import json
import sqlite3
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from .exporters import build_parquet_bytes, build_xlsx_workbook, export_capabilities
from .fleet import FleetAggregator
from .governance import normalize_threshold_rules
from .runtime_log import DailyRuntimeLogger, configure_runtime_logger, get_runtime_logger
from .scheduler import SamplingScheduler
from .store import Store

SUPPORTED_PROTOCOL_VERSIONS = ("2025-03-26", "2024-11-05")
SERVER_INFO = {"name": "samp-mcp", "version": "0.2.0"}


def _compact_json(data: Any, max_chars: int = 48000) -> str:
    """将结构化结果序列化为紧凑 UTF-8 JSON，减小体积、加速传输并防止撑爆 AI 上下文。"""
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    if len(text) <= max_chars:
        return text
    return (
        text[:max_chars]
        + f"\n... [输出已截断，原始长度 {len(text)} 字符；请缩小时间窗、字段或 limit 参数后重试]"
    )


def _tool_def(
    name: str,
    description: str,
    properties: dict[str, Any] | None = None,
    required: list[str] | None = None,
    *,
    read_only: bool = True,
    destructive: bool = False,
    idempotent: bool = False,
) -> dict[str, Any]:
    schema: dict[str, Any] = {
        "type": "object",
        "properties": properties or {},
    }
    if required:
        schema["required"] = required
    risk_level = "destructive" if destructive else ("read_only" if read_only else "write")
    risk_tag = "[高危写操作]" if destructive else ("[只读]" if read_only else "[写操作]")
    tagged_desc = description if description.startswith("[") else f"{risk_tag} {description}"
    return {
        "name": name,
        "description": tagged_desc,
        "inputSchema": schema,
        "annotations": {
            "readOnlyHint": read_only,
            "destructiveHint": destructive,
            "idempotentHint": idempotent,
            "openWorldHint": False,
            "riskLevel": risk_level,
        },
    }


class SampMcpServer:
    """SAMP MCP 协议核心分发器（Streamable HTTP 首选，同时兼容 Stdio）。"""

    def __init__(
        self,
        store: Store,
        scheduler: SamplingScheduler,
        fleet: FleetAggregator | None = None,
        *,
        read_only: bool = False,
        tool_prefix: str = "samp_",
    ) -> None:
        self.store = store
        self.scheduler = scheduler
        self.fleet = fleet or FleetAggregator(store, scheduler, scheduler.runtime_store)
        self.read_only = bool(read_only)
        self.tool_prefix = str(tool_prefix if tool_prefix is not None else "samp_")
        self._sessions: dict[str, float] = {}
        self._tools: dict[str, tuple[dict[str, Any], Callable[[dict[str, Any]], Any], bool]] = {}
        self._register_all_tools()

    # ===================== 会话与权限辅助 =====================

    def create_session(self) -> str:
        sid = uuid.uuid4().hex
        now = time.time()
        self._sessions[sid] = now
        # 清理 24 小时不活跃会话
        if len(self._sessions) > 256:
            cutoff = now - 86400
            for k in [k for k, ts in self._sessions.items() if ts < cutoff]:
                self._sessions.pop(k, None)
        return sid

    def close_session(self, session_id: str | None) -> bool:
        if not session_id:
            return False
        return self._sessions.pop(session_id, None) is not None

    def is_write_tool(self, tool_name: str) -> bool:
        entry = self._tools.get(tool_name)
        return bool(entry and entry[2])

    def list_tool_schemas(self) -> list[dict[str, Any]]:
        if self.read_only:
            return [meta for meta, _, is_write in self._tools.values() if not is_write]
        return [meta for meta, _, _ in self._tools.values()]

    def _register(
        self,
        meta: dict[str, Any],
        handler: Callable[[dict[str, Any]], Any],
    ) -> None:
        raw_name = str(meta["name"])
        if self.tool_prefix != "samp_" and raw_name.startswith("samp_"):
            meta = {**meta, "name": f"{self.tool_prefix}{raw_name[5:]}"}
        is_write = not bool(meta.get("annotations", {}).get("readOnlyHint", True))
        self._tools[meta["name"]] = (meta, handler, is_write)

    def tool_summary(self) -> dict[str, Any]:
        """按安全级别汇总当前暴露的工具清单（供 /api/mcp/info 与运维审计使用）。"""
        schemas = self.list_tool_schemas()
        ro = [t["name"] for t in schemas if t.get("annotations", {}).get("riskLevel") == "read_only"]
        wr = [t["name"] for t in schemas if t.get("annotations", {}).get("riskLevel") == "write"]
        ds = [t["name"] for t in schemas if t.get("annotations", {}).get("riskLevel") == "destructive"]
        return {
            "total": len(schemas),
            "read_only": ro,
            "write": wr,
            "destructive": ds,
        }

    # ===================== 注册全部 32 个业务工具 =====================

    def _register_all_tools(self) -> None:
        # ---------- 1. 系统与运行监控 ----------
        self._register(
            _tool_def(
                "samp_get_health",
                "获取 SAMP 服务健康探针、采样点计数、结果库占用及调度器运行摘要。",
                read_only=True,
                idempotent=True,
            ),
            self._tool_get_health,
        )
        self._register(
            _tool_def(
                "samp_get_status",
                "获取全部采样点运行状态（最新采样时间、总行数、体积、失败原因、下次触发时间）、近期日志与未确认越限告警汇总。",
                properties={
                    "include_logs": {"type": "boolean", "description": "是否包含近期执行日志（默认 true）", "default": True},
                    "log_limit": {"type": "integer", "description": "近期日志条数上限（1-100，默认 20）", "default": 20},
                },
                read_only=True,
                idempotent=True,
            ),
            self._tool_get_status,
        )
        self._register(
            _tool_def(
                "samp_get_runtime_logs",
                "按状态筛选采样执行历史流水日志（支持只看失败记录用于故障定位）。",
                properties={
                    "status": {
                        "type": "string",
                        "enum": ["all", "ok", "error"],
                        "description": "日志状态过滤：all=全部，ok=仅成功，error=仅失败",
                        "default": "all",
                    },
                    "limit": {"type": "integer", "description": "返回条数上限（1-200，默认 50）", "default": 50},
                },
                read_only=True,
                idempotent=True,
            ),
            self._tool_get_runtime_logs,
        )
        self._register(
            _tool_def(
                "samp_list_runtime_log_files",
                "列出按天滚动存储的运行日志文件（.log），支持按日期与文件名关键词过滤。",
                properties={
                    "date": {"type": "string", "description": "可选日期过滤（格式 YYYY-MM-DD）", "default": ""},
                    "filename": {"type": "string", "description": "可选文件名关键词过滤", "default": ""},
                },
                read_only=True,
                idempotent=True,
            ),
            self._tool_list_runtime_log_files,
        )
        self._register(
            _tool_def(
                "samp_query_runtime_log_content",
                "查询按天运行日志文件（.log）明细内容，支持按日期、文件名、关键字、级别与条数上限筛选。",
                properties={
                    "date": {"type": "string", "description": "可选日期过滤（格式 YYYY-MM-DD）", "default": ""},
                    "filename": {"type": "string", "description": "可选日志文件名（精确 .log 文件名或文件名关键词）", "default": ""},
                    "keyword": {"type": "string", "description": "可选日志内容关键字过滤", "default": ""},
                    "level": {
                        "type": "string",
                        "enum": ["", "INFO", "WARNING", "ERROR", "DEBUG"],
                        "description": "可选日志级别过滤：INFO / WARNING / ERROR / DEBUG",
                        "default": "",
                    },
                    "log_type": {"type": "string", "description": "可选日志分类过滤（如 threshold / fleet / scheduler）", "default": ""},
                    "limit": {"type": "integer", "description": "返回条数上限（1-5000，默认 200）", "default": 200},
                    "order": {
                        "type": "string",
                        "enum": ["desc", "asc"],
                        "description": "排序方向：desc=最新在前（默认），asc=时间正序",
                        "default": "desc",
                    },
                },
                read_only=True,
                idempotent=True,
            ),
            self._tool_query_runtime_log_content,
        )
        self._register(
            _tool_def(
                "samp_get_runtime_log_retention",
                "获取按天运行日志文件的当前保留天数策略与日志目录配置。",
                read_only=True,
                idempotent=True,
            ),
            self._tool_get_runtime_log_retention,
        )
        self._register(
            _tool_def(
                "samp_set_runtime_log_retention",
                "设置按天运行日志文件保留天数（1..3650）并立即清理过期日志文件。",
                properties={
                    "retention_days": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 3650,
                        "description": "运行日志保留天数（1 到 3650 之间的整数）",
                    },
                },
                required=["retention_days"],
                read_only=False,
                idempotent=True,
            ),
            self._tool_set_runtime_log_retention,
        )

        # ---------- 2. 源数据库探索 ----------
        self._register(
            _tool_def(
                "samp_list_source_databases",
                "扫描工作目录下全部可用 SQLite 源数据库文件及子目录列表。",
                properties={
                    "refresh": {"type": "boolean", "description": "是否强制刷新磁盘目录缓存（默认 false）", "default": False},
                },
                read_only=True,
                idempotent=True,
            ),
            self._tool_list_source_databases,
        )
        self._register(
            _tool_def(
                "samp_list_source_tables",
                "查看指定源数据库中的全部业务表、行数、字段类型、数值列、RTDB 中文表名及已有采样点引用。",
                properties={
                    "source_database": {"type": "string", "description": "源库相对路径（留空则使用默认源库）"},
                },
                read_only=True,
                idempotent=True,
            ),
            self._tool_list_source_tables,
        )
        self._register(
            _tool_def(
                "samp_inspect_source_table",
                "预览指定源表的字段类型、中文名、样本值、总行数及样例数据；传入 filter 表达式可在线试跑过滤验证命中行数。",
                properties={
                    "source_database": {"type": "string", "description": "源库相对路径（留空使用默认源库）"},
                    "source_table": {"type": "string", "description": "源表名"},
                    "filter": {"type": "string", "description": "可选过滤表达式，如 status=1 and voltage>=210", "default": ""},
                    "limit": {"type": "integer", "description": "样例返回行数（1-50，默认 10）", "default": 10},
                },
                required=["source_table"],
                read_only=True,
                idempotent=True,
            ),
            self._tool_inspect_source_table,
        )

        # ---------- 3. 采样定义配置 ----------
        self._register(
            _tool_def(
                "samp_list_definitions",
                "列出全部已配置的采样点定义（含多采集项、启动模式、调度配置、过滤条件与阈值告警规则）。",
                read_only=True,
                idempotent=True,
            ),
            self._tool_list_definitions,
        )
        self._register(
            _tool_def(
                "samp_upsert_definition",
                "新建或修改采样点定义（支持单表或多采集项一库多表、周期/定点/触发模式、'*' 全表自动补列及阈值告警规则）。传 samp_id 时为修改，省略时为新建。",
                properties={
                    "samp_id": {"type": "integer", "description": "已有采样点 ID（省略则新建）"},
                    "name": {"type": "string", "description": "采样点名称（唯一）"},
                    "source_database": {"type": "string", "description": "源库相对路径（单采集项时使用）"},
                    "source_table": {"type": "string", "description": "源表名（单采集项时使用）"},
                    "fields": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "采样字段列表，如 ['voltage','current'] 或 ['*']（全表自动跟随）",
                    },
                    "items": {
                        "type": "array",
                        "description": "多采集项列表（一库多表），每项含 source_database/source_table/target_table/fields/filter",
                        "items": {"type": "object"},
                    },
                    "target_dir": {"type": "string", "description": "可选目标目录相对路径，留空使用默认 samp/", "default": ""},
                    "target_name": {"type": "string", "description": "可选目标库名/前缀/{year}模板/单库.db", "default": ""},
                    "start_mode": {
                        "type": "string",
                        "enum": ["periodic", "fixed", "trigger"],
                        "description": "启动方式：periodic=周期，fixed=定点，trigger=触发",
                        "default": "periodic",
                    },
                    "schedule_config": {"type": "object", "description": "定点或触发调度参数对象"},
                    "interval_seconds": {"type": "integer", "description": "周期采样秒数（0 表示仅手动/接口触发）", "default": 60},
                    "filter": {"type": "string", "description": "安全过滤条件表达式", "default": ""},
                    "enabled": {"type": "boolean", "description": "是否启用自动采样", "default": True},
                    "rename_results": {"type": "boolean", "description": "修改名称/路径时是否同步迁移已有历史库", "default": False},
                    "threshold_rules": {
                        "type": "array",
                        "description": "可选阈值告警规则数组，每条含 field/min_value/max_value/severity/cooldown_seconds/table_name/webhook_url",
                        "items": {"type": "object"},
                    },
                },
                required=["name"],
                read_only=False,
            ),
            self._tool_upsert_definition,
        )
        self._register(
            _tool_def(
                "samp_toggle_definition",
                "批量或单个启用/停用采样点自动采样。",
                properties={
                    "ids": {"type": "array", "items": {"type": "integer"}, "description": "采样点 ID 列表"},
                    "enabled": {"type": "boolean", "description": "true=启用，false=停用"},
                },
                required=["ids", "enabled"],
                read_only=False,
                idempotent=True,
            ),
            self._tool_toggle_definition,
        )
        self._register(
            _tool_def(
                "samp_delete_definition",
                "删除指定采样点定义（同步清理其阈值规则，保留磁盘上已有的历史结果库文件；需显式传 confirm=true 确认执行）。",
                properties={
                    "samp_id": {"type": "integer", "description": "要删除的采样点 ID"},
                    "confirm": {"type": "boolean", "description": "高危操作二次确认开关，必须传 true 才会执行删除", "default": False},
                },
                required=["samp_id", "confirm"],
                read_only=False,
                destructive=True,
            ),
            self._tool_delete_definition,
        )
        self._register(
            _tool_def(
                "samp_batch_table_sample",
                "整表批量建点：将同一源库中的多张表一次性建为独立采样点（per_table）或合并为一库多表（single_db），可选立即首采。",
                properties={
                    "source_database": {"type": "string", "description": "源数据库相对路径"},
                    "tables": {
                        "type": "array",
                        "description": "待建表清单，每项至少含 source_table，可选 name/target_table/fields/filter/interval_seconds",
                        "items": {"type": "object"},
                    },
                    "target_dir": {"type": "string", "description": "目标目录（默认空）", "default": ""},
                    "target_mode": {
                        "type": "string",
                        "enum": ["per_table", "single_db"],
                        "description": "per_table=每表独立点，single_db=合并一库多表",
                        "default": "per_table",
                    },
                    "bundle_name": {"type": "string", "description": "single_db 模式下的采样点名称", "default": ""},
                    "target_name": {"type": "string", "description": "single_db 模式下的目标库名", "default": ""},
                    "conflict_mode": {
                        "type": "string",
                        "enum": ["overwrite", "skip"],
                        "description": "同名冲突策略",
                        "default": "overwrite",
                    },
                    "sample_now": {"type": "boolean", "description": "建点后是否立即采样一次", "default": False},
                },
                required=["source_database", "tables"],
                read_only=False,
            ),
            self._tool_batch_table_sample,
        )
        self._register(
            _tool_def(
                "samp_export_definitions",
                "导出全部采样点配置 JSON（含多采集项、调度配置与阈值规则），可用于备份或跨机迁移。",
                read_only=True,
                idempotent=True,
            ),
            self._tool_export_definitions,
        )

        # ---------- 4. 即时采样与触发 ----------
        self._register(
            _tool_def(
                "samp_trigger_sample",
                "立即触发单点、多点或全部已启用采样点执行一次采样（支持按 ID/名称、阻塞同步、异步作业或标志位置位）。",
                properties={
                    "ids": {"type": "array", "items": {"type": "integer"}, "description": "采样点 ID 列表"},
                    "names": {"type": "array", "items": {"type": "string"}, "description": "采样点名称列表"},
                    "all_enabled": {"type": "boolean", "description": "设为 true 时触发全部已启用采样点", "default": False},
                    "blocking": {"type": "boolean", "description": "true=阻塞等待落盘返回结果，false=异步返回 job_id", "default": True},
                    "mode": {
                        "type": "string",
                        "enum": ["direct", "flag"],
                        "description": "direct=直接采样，flag=仅置位 trigger_flag=1 交由后台进程消费",
                        "default": "direct",
                    },
                    "sampled_at": {"type": "integer", "description": "可选自定义采样时间戳（Unix 秒）"},
                },
                read_only=False,
            ),
            self._tool_trigger_sample,
        )
        self._register(
            _tool_def(
                "samp_get_trigger_job",
                "查询异步触发采样作业的执行进度、完成清单或失败原因。",
                properties={
                    "job_id": {"type": "string", "description": "异步触发返回的 job_id（省略则列出最近 20 条作业）"},
                },
                read_only=True,
                idempotent=True,
            ),
            self._tool_get_trigger_job,
        )

        # ---------- 5. 历史数据查询与多格式导出 ----------
        self._register(
            _tool_def(
                "samp_query_samples",
                "分页查询指定采样点在时间范围内的历史采样明细记录（支持子表 item_id、字段筛选、row_key 筛选与升/降序）。",
                properties={
                    "samp_id": {"type": "integer", "description": "采样点 ID"},
                    "start": {"type": "integer", "description": "起始 Unix 秒时间戳（省略默认当前时间前 1 小时）"},
                    "end": {"type": "integer", "description": "结束 Unix 秒时间戳（省略默认当前时间）"},
                    "fields": {"type": "array", "items": {"type": "string"}, "description": "可选字段列表"},
                    "row_keys": {"type": "array", "items": {"type": "string"}, "description": "可选 row_key 列表"},
                    "item_id": {"type": "string", "description": "多采集项子表 ID（可选）"},
                    "order": {"type": "string", "enum": ["desc", "asc"], "default": "desc"},
                    "limit": {"type": "integer", "description": "返回行数上限（1-200，默认 50）", "default": 50},
                    "offset": {"type": "integer", "description": "分页偏移量（默认 0）", "default": 0},
                },
                required=["samp_id"],
                read_only=True,
                idempotent=True,
            ),
            self._tool_query_samples,
        )
        self._register(
            _tool_def(
                "samp_query_series",
                "查询历史时序聚合曲线与极值统计（min/max/avg/latest），自动限制最大系列数防上下文溢出。",
                properties={
                    "samp_id": {"type": "integer", "description": "采样点 ID"},
                    "start": {"type": "integer", "description": "起始 Unix 秒时间戳（省略默认前 1 小时）"},
                    "end": {"type": "integer", "description": "结束 Unix 秒时间戳（省略默认当前时间）"},
                    "fields": {"type": "array", "items": {"type": "string"}, "description": "可选字段列表"},
                    "row_keys": {"type": "array", "items": {"type": "string"}, "description": "可选 row_key 列表"},
                    "agg": {"type": "string", "enum": ["avg", "raw", "max", "min", "last"], "default": "avg"},
                    "bucket_seconds": {"type": "integer", "description": "自定义分桶秒数（0 表示自动）", "default": 0},
                    "max_points": {"type": "integer", "description": "每系列最大点数（50-500，默认 120）", "default": 120},
                    "max_series": {"type": "integer", "description": "最多返回多少个 row_key 系列（1-50，默认 10）", "default": 10},
                    "item_id": {"type": "string", "description": "多采集项子表 ID（可选）"},
                    "stats_only": {"type": "boolean", "description": "设为 true 时仅返回各字段统计极值（min/max/avg/latest），不返回明细数组，最省 Token", "default": False},
                },
                required=["samp_id"],
                read_only=True,
                idempotent=True,
            ),
            self._tool_query_series,
        )
        self._register(
            _tool_def(
                "samp_query_times_and_keys",
                "快速获取指定时间窗内的已落盘采样时刻列表（主键跳跃扫描）和去重 row_key 候选清单。",
                properties={
                    "samp_id": {"type": "integer", "description": "采样点 ID"},
                    "start": {"type": "integer", "description": "起始 Unix 秒时间戳（省略默认前 24 小时）"},
                    "end": {"type": "integer", "description": "结束 Unix 秒时间戳（省略默认当前时间）"},
                    "item_id": {"type": "string", "description": "多采集项子表 ID（可选）"},
                    "limit": {"type": "integer", "description": "最大返回条数（默认 100）", "default": 100},
                },
                required=["samp_id"],
                read_only=True,
                idempotent=True,
            ),
            self._tool_query_times_and_keys,
        )
        self._register(
            _tool_def(
                "samp_export_samples",
                "将指定时间窗历史数据导出为 CSV、Excel 多工作表（.xlsx）或 Apache Parquet（.parquet）文件保存到工作目录 exports/，返回文件路径与行数。",
                properties={
                    "samp_id": {"type": "integer", "description": "采样点 ID"},
                    "format": {"type": "string", "enum": ["csv", "xlsx", "parquet"], "default": "xlsx"},
                    "start": {"type": "integer", "description": "起始 Unix 秒时间戳（省略默认前 24 小时）"},
                    "end": {"type": "integer", "description": "结束 Unix 秒时间戳（省略默认当前时间）"},
                    "fields": {"type": "array", "items": {"type": "string"}, "description": "可选导出字段列表"},
                    "row_keys": {"type": "array", "items": {"type": "string"}, "description": "可选 row_key 筛选"},
                    "item_id": {"type": "string", "description": "多采集项子表 ID（可选）"},
                    "all_items": {"type": "boolean", "description": "xlsx 模式下是否导出全部采集项为多个工作表（默认 true）", "default": True},
                    "output_path": {"type": "string", "description": "可选相对根目录保存路径（默认自动存入 exports/）"},
                },
                required=["samp_id"],
                read_only=False,
            ),
            self._tool_export_samples,
        )
        self._register(
            _tool_def(
                "samp_list_export_formats",
                "查看当前环境支持的数据交换导出格式（CSV / Excel / Parquet）与底层引擎信息。",
                read_only=True,
                idempotent=True,
            ),
            lambda _: {"formats": export_capabilities()},
        )

        # ---------- 6. 结果库运维与滚动归档 ----------
        self._register(
            _tool_def(
                "samp_list_result_databases",
                "列出全部历史结果库文件、对应采样点、年份、行数、体积、时间跨度、RTDB 登记状态及孤儿标记。",
                read_only=True,
                idempotent=True,
            ),
            self._tool_list_result_databases,
        )
        self._register(
            _tool_def(
                "samp_inspect_result_database",
                "在线透视指定历史结果库文件内的业务表、列类型及最新样本行。",
                properties={
                    "path": {"type": "string", "description": "结果库相对路径或文件名"},
                    "table": {"type": "string", "description": "可选表名（省略默认首个业务表）", "default": ""},
                    "limit": {"type": "integer", "description": "返回最新行数（1-50，默认 10）", "default": 10},
                },
                required=["path"],
                read_only=True,
                idempotent=True,
            ),
            self._tool_inspect_result_database,
        )
        self._register(
            _tool_def(
                "samp_get_retention_status",
                "读取当前历史数据滚动归档与保留期策略配置，以及最近执行审计日志。",
                properties={
                    "log_limit": {"type": "integer", "description": "返回审计日志条数（默认 10）", "default": 10},
                },
                read_only=True,
                idempotent=True,
            ),
            self._tool_get_retention_status,
        )
        self._register(
            _tool_def(
                "samp_manage_retention",
                "保存滚动归档与保留期策略，或执行试跑（dry_run）/立即归档清理（action='run' 正式清理老库时必须传 confirm=true）。",
                properties={
                    "action": {
                        "type": "string",
                        "enum": ["save", "dry_run", "run"],
                        "description": "save=保存策略，dry_run=试跑预览不删文件，run=正式执行归档/清理（需 confirm=true）",
                    },
                    "policy": {
                        "type": "object",
                        "description": "策略配置对象（enabled/max_age_days/max_total_mb/protect_current_year/orphans_only/archive_enabled/archive_dir/archive_mode/interval_minutes）",
                    },
                    "confirm": {"type": "boolean", "description": "action='run' 时必须传 true 确认正式清理/归档", "default": False},
                },
                required=["action"],
                read_only=False,
                destructive=True,
            ),
            self._tool_manage_retention,
        )
        self._register(
            _tool_def(
                "samp_maintain_result_database",
                "对指定历史结果库执行 VACUUM 磁盘压缩或永久物理删除（仅允许操作已登记结果库；action='delete' 必须传 confirm=true）。",
                properties={
                    "action": {"type": "string", "enum": ["vacuum", "delete"], "description": "vacuum=碎片压缩，delete=永久删除物理文件（需 confirm=true）"},
                    "path": {"type": "string", "description": "结果库相对路径或文件名"},
                    "confirm": {"type": "boolean", "description": "action='delete' 时必须传 true 确认物理删除", "default": False},
                },
                required=["action", "path"],
                read_only=False,
                destructive=True,
            ),
            self._tool_maintain_result_database,
        )

        # ---------- 7. 阈值越限告警与模板通知 ----------
        self._register(
            _tool_def(
                "samp_list_threshold_alarms",
                "查询阈值越限告警记录（支持仅看未确认、按采样点 ID 筛选）。",
                properties={
                    "only_unacked": {"type": "boolean", "description": "是否仅返回未确认告警（默认 false）", "default": False},
                    "samp_id": {"type": "integer", "description": "可选采样点 ID 筛选"},
                    "limit": {"type": "integer", "description": "返回条数上限（1-200，默认 50）", "default": 50},
                },
                read_only=True,
                idempotent=True,
            ),
            self._tool_list_threshold_alarms,
        )
        self._register(
            _tool_def(
                "samp_ack_threshold_alarms",
                "确认单条越限告警或批量确认全部未确认越限告警。",
                properties={
                    "alarm_id": {"type": "integer", "description": "单条告警 ID（与 ack_all 二选一）"},
                    "ack_all": {"type": "boolean", "description": "设为 true 时批量确认全部告警", "default": False},
                    "samp_id": {"type": "integer", "description": "ack_all=true 时可选按采样点 ID 限定范围"},
                },
                read_only=False,
                idempotent=True,
            ),
            self._tool_ack_threshold_alarms,
        )
        self._register(
            _tool_def(
                "samp_manage_alert_channel",
                "查看、保存或测试告警通知通道（支持 generic 通用 JSON / wecom 企业微信 / dingtalk 钉钉加签 / feishu 飞书卡片 / email 邮件 SMTP）。",
                properties={
                    "action": {"type": "string", "enum": ["get", "save", "test"], "default": "get"},
                    "config": {
                        "type": "object",
                        "description": "通道配置（enabled/template/title_prefix/url/secret/smtp_host/smtp_port/smtp_tls/smtp_user/smtp_password/smtp_from/smtp_to）",
                    },
                },
                read_only=False,
            ),
            self._tool_manage_alert_channel,
        )

        # ---------- 8. 多节点边缘汇聚 ----------
        self._register(
            _tool_def(
                "samp_fleet_overview",
                "并发巡检并聚合本机与全部已注册远程边缘工控机的 SAMP 运行态、延迟、离线状态、采样故障与跨站未确认越限告警。",
                properties={
                    "include_local": {"type": "boolean", "description": "是否包含本机节点（默认 true）", "default": True},
                },
                read_only=True,
                idempotent=True,
            ),
            lambda args: self.fleet.overview(include_local=bool(args.get("include_local", True))),
        )
        self._register(
            _tool_def(
                "samp_fleet_manage_node",
                "管理边缘汇聚节点（列出/新增/编辑/测通/删除节点，或跨站远程确认指定节点的越限告警）。",
                properties={
                    "action": {
                        "type": "string",
                        "enum": ["list", "upsert", "test", "delete", "ack_alarm"],
                        "description": "操作类型",
                    },
                    "node_id": {"type": "integer", "description": "节点 ID（编辑/测通/删除/ack_alarm 时必填；0 代表本机）"},
                    "alarm_id": {"type": "integer", "description": "action=ack_alarm 时的告警 ID"},
                    "name": {"type": "string", "description": "节点名称"},
                    "base_url": {"type": "string", "description": "边缘节点 SAMP 地址，如 http://192.168.1.21:8877"},
                    "group_name": {"type": "string", "description": "站区分组名", "default": "默认站区"},
                    "api_token": {"type": "string", "description": "可选远端管理员 Token"},
                    "enabled": {"type": "boolean", "description": "是否参与巡检", "default": True},
                    "timeout_seconds": {"type": "number", "description": "单节点超时秒数（1-15）", "default": 3.0},
                },
                required=["action"],
                read_only=False,
            ),
            self._tool_fleet_manage_node,
        )

    # ===================== 工具具体实现 =====================

    def _tool_get_health(self, _: dict[str, Any]) -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "samp",
            **self.store.summary(),
            "scheduler": self.scheduler.snapshot_summary(),
        }

    def _tool_get_status(self, args: dict[str, Any]) -> dict[str, Any]:
        value = self.store.status()
        snaps = self.scheduler.snapshot_all_definitions(value["items"])
        rules_map = self.scheduler.runtime_store.get_all_threshold_rules()
        for item in value["items"]:
            item.update(snaps.get(item["id"], {}))
            item["threshold_rule_count"] = len(rules_map.get(int(item["id"]), []))
        value["scheduler"] = self.scheduler.snapshot_summary()
        if args.get("include_logs", True):
            lim = max(1, min(100, int(args.get("log_limit") or 20)))
            value["recent_logs"] = self.scheduler.get_logs(limit=lim)
        value["threshold_alarms_unacked"] = self.scheduler.runtime_store.count_unacked_threshold_alarms()
        value["threshold_alarms_recent"] = self.scheduler.runtime_store.list_threshold_alarms(limit=20, only_unacked=True)
        value["retention"] = self.scheduler.retention_manager.get_policy()
        return value

    def _tool_get_runtime_logs(self, args: dict[str, Any]) -> dict[str, Any]:
        status = str(args.get("status") or "all")
        limit = max(1, min(200, int(args.get("limit") or 50)))
        return {"logs": self.scheduler.get_logs(limit=limit, status=status)}

    def _get_file_logger(self) -> DailyRuntimeLogger:
        """获取按天运行日志文件引擎；在独立 Stdio MCP 或未挂载 Web 时自动按默认路径初始化。"""
        rlog = get_runtime_logger()
        if rlog is not None:
            return rlog
        rt_db_path = getattr(self.scheduler.runtime_store, "db_path", None)
        rlog_dir = (
            (Path(str(rt_db_path)).resolve().parent / "logs")
            if rt_db_path
            else (Path(self.store.result_dir).resolve() / "logs")
        )
        return configure_runtime_logger(rlog_dir, module="samp", env_prefix="SAMP")

    def _tool_list_runtime_log_files(self, args: dict[str, Any]) -> dict[str, Any]:
        rlog = self._get_file_logger()
        return rlog.list_files(
            date_str=str(args.get("date") or ""),
            name_filter=str(args.get("filename") or ""),
        )

    def _tool_query_runtime_log_content(self, args: dict[str, Any]) -> dict[str, Any]:
        rlog = self._get_file_logger()
        raw_filename = str(args.get("filename") or "").strip()
        is_exact_file = raw_filename.lower().endswith(".log")
        limit = max(1, min(5000, int(args.get("limit") or 200)))
        return rlog.read_logs(
            file_name=raw_filename if is_exact_file else "",
            date_str=str(args.get("date") or ""),
            name_filter="" if is_exact_file else raw_filename,
            level=str(args.get("level") or ""),
            log_type=str(args.get("log_type") or ""),
            keyword=str(args.get("keyword") or ""),
            limit=limit,
            order=str(args.get("order") or "desc"),
        )

    def _tool_get_runtime_log_retention(self, _: dict[str, Any]) -> dict[str, Any]:
        rlog = self._get_file_logger()
        return rlog.get_config()

    def _tool_set_runtime_log_retention(self, args: dict[str, Any]) -> dict[str, Any]:
        if "retention_days" not in args:
            raise ValueError("缺少必填参数 retention_days")
        rlog = self._get_file_logger()
        saved = rlog.set_retention_days(args["retention_days"])
        cleanup = rlog.cleanup_expired(force=True)
        return {
            **saved,
            "removed_files": cleanup.get("removed_files", 0),
            "freed_bytes": cleanup.get("freed_bytes", 0),
            "cleanup": cleanup,
        }

    def _tool_list_source_databases(self, args: dict[str, Any]) -> dict[str, Any]:
        refresh = bool(args.get("refresh", False))
        return {
            "root_dir": self.store.root_dir.as_posix(),
            "default": self.store.to_relative_path(self.store.default_source_db),
            "directories": self.store.list_directories(refresh=refresh),
            "databases": self.store.list_source_databases(refresh=refresh),
        }

    def _tool_list_source_tables(self, args: dict[str, Any]) -> dict[str, Any]:
        return self.store.source_tables_summary(args.get("source_database") or None)

    def _tool_inspect_source_table(self, args: dict[str, Any]) -> dict[str, Any]:
        limit = max(1, min(50, int(args.get("limit") or 10)))
        return self.store.inspect_source(
            args.get("source_database") or None,
            str(args["source_table"]),
            limit=limit,
            filter_expr=str(args.get("filter") or ""),
        )

    def _tool_list_definitions(self, _: dict[str, Any]) -> dict[str, Any]:
        items = self.store.list_definitions()
        rules_map = self.scheduler.runtime_store.get_all_threshold_rules()
        for it in items:
            it["threshold_rules"] = rules_map.get(int(it["id"]), [])
        return {"count": len(items), "definitions": items}

    def _tool_upsert_definition(self, args: dict[str, Any]) -> dict[str, Any]:
        samp_id = args.get("samp_id")
        if samp_id is not None:
            samp_id = int(samp_id)
            if not self.store.get_definition(samp_id):
                raise ValueError(f"采样定义 #{samp_id} 不存在")
        raw_rules = args.get("threshold_rules")
        normalized_rules = normalize_threshold_rules(raw_rules) if raw_rules is not None else None
        payload = {
            "name": str(args["name"]),
            "source_database": str(args.get("source_database") or ""),
            "source_table": str(args.get("source_table") or ""),
            "target_dir": str(args.get("target_dir") or ""),
            "target_name": str(args.get("target_name") or ""),
            "fields": list(args.get("fields") or []),
            "items": args.get("items"),
            "start_mode": str(args.get("start_mode") or "periodic"),
            "schedule_config": dict(args.get("schedule_config") or {}),
            "interval_seconds": int(args.get("interval_seconds") if args.get("interval_seconds") is not None else 60),
            "filter": str(args.get("filter") or ""),
            "enabled": bool(args.get("enabled", True)),
        }
        saved = self.store.upsert_definition(
            payload,
            samp_id=samp_id,
            rename_results=bool(args.get("rename_results", False)),
        )
        sid = int(saved["id"])
        if normalized_rules is not None:
            saved["threshold_rules"] = self.scheduler.threshold_engine.save_rules(sid, normalized_rules)
        else:
            saved["threshold_rules"] = self.scheduler.threshold_engine.get_rules(sid)
        return saved

    def _tool_toggle_definition(self, args: dict[str, Any]) -> dict[str, Any]:
        ids = [int(i) for i in (args.get("ids") or [])]
        if not ids:
            raise ValueError("ids 不能为空")
        enabled = bool(args["enabled"])
        updated = self.store.set_enabled_batch(ids, enabled)
        return {"updated": updated, "enabled": enabled}

    def _tool_delete_definition(self, args: dict[str, Any]) -> dict[str, Any]:
        if not bool(args.get("confirm", False)):
            raise ValueError("删除采样定义属于高危操作，请向用户确认后显式传入 confirm=true")
        sid = int(args["samp_id"])
        ok = self.store.delete_definition(sid)
        if not ok:
            raise ValueError(f"采样定义 #{sid} 不存在")
        self.scheduler.runtime_store.delete_threshold_rules(sid)
        return {"ok": True, "deleted_id": sid}

    def _tool_batch_table_sample(self, args: dict[str, Any]) -> dict[str, Any]:
        src_db = str(args["source_database"])
        tables = list(args.get("tables") or [])
        if not tables:
            raise ValueError("tables 列表不能为空")
        target_mode = str(args.get("target_mode") or "per_table").strip().lower()
        conflict_mode = str(args.get("conflict_mode") or "overwrite").strip().lower()
        target_dir = str(args.get("target_dir") or "")
        existing_by_name = {d["samp_name"]: int(d["id"]) for d in self.store.list_definitions()}
        created, updated, skipped, errors, saved_defs = 0, 0, 0, [], []

        if target_mode == "single_db":
            bundle_name = str(args.get("bundle_name") or Path(src_db).stem).strip()
            items = [
                {
                    "source_database": src_db,
                    "source_table": str(tb["source_table"]),
                    "target_table": str(tb.get("target_table") or tb["source_table"]),
                    "fields": list(tb.get("fields") or ["*"]),
                    "filter": str(tb.get("filter") or ""),
                }
                for tb in tables
            ]
            first = tables[0]
            ex_id = existing_by_name.get(bundle_name)
            if ex_id is not None and conflict_mode == "skip":
                skipped = 1
            else:
                saved = self.store.upsert_definition(
                    {
                        "name": bundle_name,
                        "target_dir": target_dir,
                        "target_name": str(args.get("target_name") or ""),
                        "items": items,
                        "start_mode": str(first.get("start_mode") or "periodic"),
                        "schedule_config": dict(first.get("schedule_config") or {}),
                        "interval_seconds": int(first.get("interval_seconds") if first.get("interval_seconds") is not None else 60),
                        "enabled": bool(first.get("enabled", True)),
                    },
                    samp_id=ex_id,
                )
                saved_defs.append(saved)
                updated += 1 if ex_id is not None else 0
                created += 0 if ex_id is not None else 1
        else:
            for tb in tables:
                pt_name = str(tb.get("name") or tb["source_table"]).strip()
                ex_id = existing_by_name.get(pt_name)
                if ex_id is not None and conflict_mode == "skip":
                    skipped += 1
                    continue
                try:
                    saved = self.store.upsert_definition(
                        {
                            "name": pt_name,
                            "source_database": src_db,
                            "source_table": str(tb["source_table"]),
                            "target_dir": target_dir,
                            "fields": list(tb.get("fields") or ["*"]),
                            "filter": str(tb.get("filter") or ""),
                            "start_mode": str(tb.get("start_mode") or "periodic"),
                            "schedule_config": dict(tb.get("schedule_config") or {}),
                            "interval_seconds": int(tb.get("interval_seconds") if tb.get("interval_seconds") is not None else 60),
                            "enabled": bool(tb.get("enabled", True)),
                        },
                        samp_id=ex_id,
                    )
                    saved_defs.append(saved)
                    existing_by_name[saved["samp_name"]] = int(saved["id"])
                    if ex_id is not None:
                        updated += 1
                    else:
                        created += 1
                except (ValueError, sqlite3.Error) as exc:
                    errors.append({"table": tb.get("source_table"), "error": str(exc)})

        sampled, sample_errors = [], []
        if bool(args.get("sample_now", False)) and saved_defs:
            for d in saved_defs:
                try:
                    sampled.append(self.scheduler.execute_sample(int(d["id"]), trigger="batch"))
                except Exception as exc:
                    sample_errors.append({"id": int(d["id"]), "name": d["samp_name"], "error": str(exc)})

        return {
            "created": created,
            "updated": updated,
            "skipped": skipped,
            "errors": errors,
            "sampled_count": len(sampled),
            "sample_errors": sample_errors,
            "definition_ids": [int(d["id"]) for d in saved_defs],
        }

    def _tool_export_definitions(self, _: dict[str, Any]) -> dict[str, Any]:
        exported = self.store.export_definitions()
        rules_map = self.scheduler.runtime_store.get_all_threshold_rules()
        name_to_id = {(d.get("samp_name") or d.get("name")): int(d["id"]) for d in self.store.list_definitions()}
        for it in exported.get("items", []):
            sid = name_to_id.get(it.get("name") or it.get("samp_name"))
            if sid is not None and rules_map.get(sid):
                it["threshold_rules"] = rules_map[sid]
        return exported

    def _tool_trigger_sample(self, args: dict[str, Any]) -> dict[str, Any]:
        mode = str(args.get("mode") or "direct").strip().lower()
        blocking = bool(args.get("blocking", True))
        sampled_at = int(args["sampled_at"]) if args.get("sampled_at") is not None else None
        if bool(args.get("all_enabled", False)):
            targets = [d for d in self.store.list_definitions() if d.get("enabled")]
        else:
            ids = [int(i) for i in (args.get("ids") or [])]
            names = [str(n) for n in (args.get("names") or [])]
            if not ids and not names:
                raise ValueError("请指定 ids、names 或设置 all_enabled=true")
            targets = self.store.resolve_definition_targets(ids=ids, names=names)
        if not targets:
            return {"status": "empty", "requested": 0, "completed": [], "failed": []}
        if mode == "flag":
            flagged = []
            for d in targets:
                self.store.set_trigger_flag(int(d["id"]), 1)
                flagged.append({"id": int(d["id"]), "name": d["samp_name"], "trigger_flag": 1})
            return {"status": "flagged", "requested": len(flagged), "items": flagged}
        if not blocking:
            return self.scheduler.submit_async_trigger(targets, sampled_at=sampled_at, trigger="api")

        completed, failed = [], []
        for d in targets:
            try:
                completed.append(self.scheduler.execute_sample(int(d["id"]), sampled_at=sampled_at, trigger="api"))
            except Exception as exc:
                failed.append({"id": int(d["id"]), "name": d["samp_name"], "error": str(exc)})
        status_text = "done" if not failed else ("failed" if not completed else "partial")
        return {"status": status_text, "requested": len(targets), "completed": completed, "failed": failed}

    def _tool_get_trigger_job(self, args: dict[str, Any]) -> dict[str, Any]:
        job_id = str(args.get("job_id") or "").strip()
        if not job_id:
            return {"jobs": self.scheduler.list_trigger_jobs(limit=20)}
        job = self.scheduler.get_trigger_job(job_id)
        if job is None:
            raise ValueError(f"触发作业不存在: {job_id}")
        return job

    def _tool_query_samples(self, args: dict[str, Any]) -> dict[str, Any]:
        now = int(time.time())
        end = int(args["end"]) if args.get("end") is not None else now
        start = int(args["start"]) if args.get("start") is not None else (end - 3600)
        limit = max(1, min(200, int(args.get("limit") or 50)))
        offset = max(0, int(args.get("offset") or 0))
        res = self.store.query_samples(
            int(args["samp_id"]),
            start,
            end,
            fields=args.get("fields") or None,
            limit=limit,
            offset=offset,
            row_keys=args.get("row_keys") or None,
            order=str(args.get("order") or "desc"),
            item_id=args.get("item_id") or None,
            include_total=False,
        )
        # 精简 definition 冗余键节省 AI Token
        res["definition"] = {"id": res["definition"]["id"], "samp_name": res["definition"]["samp_name"]}
        return res

    def _tool_query_series(self, args: dict[str, Any]) -> dict[str, Any]:
        now = int(time.time())
        end = int(args["end"]) if args.get("end") is not None else now
        start = int(args["start"]) if args.get("start") is not None else (end - 3600)
        max_points = max(50, min(500, int(args.get("max_points") or 120)))
        max_series = max(1, min(50, int(args.get("max_series") or 10)))
        res = self.store.query_series(
            int(args["samp_id"]),
            start,
            end,
            fields=args.get("fields") or None,
            row_keys=args.get("row_keys") or None,
            bucket_seconds=int(args.get("bucket_seconds") or 0),
            agg=str(args.get("agg") or "avg"),
            max_points=max_points,
            max_raw_points=5000,
            item_id=args.get("item_id") or None,
            max_series=max_series,
        )
        res["definition"] = {"id": res["definition"]["id"], "samp_name": res["definition"]["samp_name"]}
        if bool(args.get("stats_only", False)):
            res["series"] = [{"row_key": s["row_key"], "points": len(s["times"]), "stats": s["stats"]} for s in res["series"]]
        return res

    def _tool_query_times_and_keys(self, args: dict[str, Any]) -> dict[str, Any]:
        now = int(time.time())
        end = int(args["end"]) if args.get("end") is not None else now
        start = int(args["start"]) if args.get("start") is not None else (end - 86400)
        limit = max(1, min(500, int(args.get("limit") or 100)))
        sid = int(args["samp_id"])
        item_id = args.get("item_id") or None
        times = self.store.query_sample_times(sid, start, end, limit=limit, item_id=item_id)
        keys = self.store.query_keys(sid, start, end, limit=limit, item_id=item_id)
        return {"samp_id": sid, "item_id": times["item_id"], "times": times["times"], "keys": keys["keys"]}

    def _tool_export_samples(self, args: dict[str, Any]) -> dict[str, Any]:
        import csv
        import io

        sid = int(args["samp_id"])
        fmt = str(args.get("format") or "xlsx").strip().lower()
        if fmt not in ("csv", "xlsx", "parquet"):
            raise ValueError("format 仅支持 csv / xlsx / parquet")
        now = int(time.time())
        end = int(args["end"]) if args.get("end") is not None else now
        start = int(args["start"]) if args.get("start") is not None else (end - 86400)
        sel_fields = args.get("fields") or None
        sel_keys = args.get("row_keys") or None
        item_id = args.get("item_id") or None
        all_items = bool(args.get("all_items", True))

        definition = self.store.get_definition(sid)
        if not definition:
            raise ValueError(f"采样定义 #{sid} 不存在")

        out_rel = str(args.get("output_path") or "").strip()
        if out_rel:
            dst = self.store.resolve_path(out_rel)
            try:
                dst.relative_to(self.store.root_dir)
            except ValueError as exc:
                raise ValueError("output_path 必须位于工作根目录内") from exc
        else:
            ts_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
            dst = self.store.root_dir / "exports" / f"{definition['samp_name']}_{ts_tag}.{fmt}"
        dst.parent.mkdir(parents=True, exist_ok=True)

        total_rows = 0
        sheets_info: list[str] = []
        if fmt == "xlsx":
            items = definition.get("items") or [{"item_id": "i1", "source_table": definition.get("source_table") or "", "target_table": ""}]
            targets = items
            if not all_items and item_id:
                matched = [it for it in items if it.get("item_id") == item_id]
                if matched:
                    targets = matched
            sheets = []
            for it in targets:
                it_id = it.get("item_id")
                use_fields = sel_fields if (item_id and it_id == item_id) or len(targets) == 1 else None
                _, cols, it_rows = self.store.iter_query_rows(sid, start, end, use_fields, sel_keys, "asc", item_id=it_id)
                rlist = list(it_rows)
                total_rows += len(rlist)
                title = str(it.get("target_table") or it.get("source_table") or it_id or "data")
                sheets.append((title, cols, rlist))
                sheets_info.append(f"{title} ({len(rlist)}行)")
            summary_rows = [
                ("采样点", definition["samp_name"]),
                ("时间范围", f"{datetime.fromtimestamp(start):%Y-%m-%d %H:%M:%S} ~ {datetime.fromtimestamp(end):%Y-%m-%d %H:%M:%S}"),
                ("工作表", ", ".join(sheets_info)),
                ("总行数", total_rows),
            ]
            raw_bytes = build_xlsx_workbook(sheets, summary_rows=summary_rows)
            dst.write_bytes(raw_bytes)
        elif fmt == "parquet":
            _, cols, it_rows = self.store.iter_query_rows(sid, start, end, sel_fields, sel_keys, "asc", item_id=item_id)
            rlist = list(it_rows)
            total_rows = len(rlist)
            try:
                ftypes = self.store.resolve_definition_fields(sid, item_id=item_id).get("field_types") or {}
            except Exception:
                ftypes = {}
            raw_bytes = build_parquet_bytes(cols, rlist, field_types=ftypes)
            dst.write_bytes(raw_bytes)
        else:
            _, cols, it_rows = self.store.iter_query_rows(sid, start, end, sel_fields, sel_keys, "asc", item_id=item_id)
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(cols)
            for r in it_rows:
                writer.writerow([r.get(c, "") for c in cols])
                total_rows += 1
            dst.write_bytes(("\ufeff" + buf.getvalue()).encode("utf-8"))

        return {
            "ok": True,
            "format": fmt,
            "relative_path": self.store.to_relative_path(dst),
            "full_path": str(dst),
            "size_bytes": dst.stat().st_size,
            "rows_exported": total_rows,
            "sheets": sheets_info,
        }

    def _tool_list_result_databases(self, _: dict[str, Any]) -> dict[str, Any]:
        items = self.store.list_result_databases()
        return {
            "total": len(items),
            "orphans": sum(1 for it in items if it.get("is_orphan")),
            "total_size_bytes": sum(int(it.get("size_bytes") or 0) for it in items),
            "items": items,
        }

    def _tool_inspect_result_database(self, args: dict[str, Any]) -> dict[str, Any]:
        limit = max(1, min(50, int(args.get("limit") or 10)))
        return self.store.inspect_result_database(
            str(args["path"]),
            str(args.get("table") or "") or None,
            limit=limit,
        )

    def _tool_get_retention_status(self, args: dict[str, Any]) -> dict[str, Any]:
        lim = max(1, min(50, int(args.get("log_limit") or 10)))
        return {
            "policy": self.scheduler.retention_manager.get_policy(),
            "recent_logs": self.scheduler.runtime_store.list_retention_logs(limit=lim),
        }

    def _tool_manage_retention(self, args: dict[str, Any]) -> dict[str, Any]:
        action = str(args["action"]).strip().lower()
        policy = args.get("policy")
        if action == "save":
            if not isinstance(policy, dict):
                raise ValueError("action=save 时必须提供 policy 对象")
            return {"ok": True, "policy": self.scheduler.retention_manager.save_policy(policy)}
        if action in ("dry_run", "run"):
            if action == "run" and not bool(args.get("confirm", False)):
                raise ValueError("正式执行归档清理可能删除超期历史库，请先运行 dry_run 预览并在确认后传入 confirm=true")
            return self.scheduler.retention_manager.run_now(
                dry_run=(action == "dry_run"),
                trigger="mcp",
                override_policy=policy if isinstance(policy, dict) else None,
            )
        raise ValueError("action 仅支持 save / dry_run / run")

    def _tool_maintain_result_database(self, args: dict[str, Any]) -> dict[str, Any]:
        action = str(args["action"]).strip().lower()
        path = str(args["path"])
        if action == "vacuum":
            return self.store.vacuum_result_database(path)
        if action == "delete":
            if not bool(args.get("confirm", False)):
                raise ValueError("物理删除历史结果库不可逆，请确认目标文件后显式传入 confirm=true")
            removed = self.store.delete_result_database(path)
            if not removed:
                raise ValueError(f"结果库不存在: {path}")
            return {"ok": True, "deleted": path}
        raise ValueError("action 仅支持 vacuum 或 delete")

    def _tool_list_threshold_alarms(self, args: dict[str, Any]) -> dict[str, Any]:
        limit = max(1, min(200, int(args.get("limit") or 50)))
        only_unacked = bool(args.get("only_unacked", False))
        samp_id = int(args["samp_id"]) if args.get("samp_id") is not None else None
        return {
            "unacked": self.scheduler.runtime_store.count_unacked_threshold_alarms(),
            "items": self.scheduler.runtime_store.list_threshold_alarms(
                limit=limit,
                only_unacked=only_unacked,
                samp_id=samp_id,
            ),
        }

    def _tool_ack_threshold_alarms(self, args: dict[str, Any]) -> dict[str, Any]:
        if bool(args.get("ack_all", False)):
            sid = int(args["samp_id"]) if args.get("samp_id") is not None else None
            count = self.scheduler.runtime_store.ack_all_threshold_alarms(samp_id=sid)
            return {"ok": True, "acked": count, "unacked": self.scheduler.runtime_store.count_unacked_threshold_alarms()}
        aid = args.get("alarm_id")
        if aid is None:
            raise ValueError("请提供 alarm_id 或设置 ack_all=true")
        if not self.scheduler.runtime_store.ack_threshold_alarm(int(aid)):
            raise ValueError(f"告警记录 #{aid} 不存在")
        return {"ok": True, "alarm_id": int(aid), "unacked": self.scheduler.runtime_store.count_unacked_threshold_alarms()}

    def _tool_manage_alert_channel(self, args: dict[str, Any]) -> dict[str, Any]:
        action = str(args.get("action") or "get").strip().lower()
        cfg = args.get("config")
        if action == "get":
            cur = self.scheduler.threshold_engine.get_webhook_config()
            # 脱敏口令与密钥
            masked = dict(cur)
            if masked.get("secret"):
                masked["secret"] = "***"
            if masked.get("smtp_password"):
                masked["smtp_password"] = "***"
            return masked
        if action == "save":
            if not isinstance(cfg, dict):
                raise ValueError("action=save 时必须提供 config 对象")
            saved = self.scheduler.threshold_engine.save_webhook_config(cfg)
            return {"ok": True, "template": saved["template"], "enabled": saved["enabled"]}
        if action == "test":
            return self.scheduler.threshold_engine.test_webhook(cfg if isinstance(cfg, dict) else None)
        raise ValueError("action 仅支持 get / save / test")

    def _tool_fleet_manage_node(self, args: dict[str, Any]) -> dict[str, Any]:
        action = str(args["action"]).strip().lower()
        if action == "list":
            return {"nodes": self.scheduler.runtime_store.list_edge_nodes(include_secret=False)}
        if action == "upsert":
            nid = int(args["node_id"]) if args.get("node_id") is not None else None
            return self.scheduler.runtime_store.upsert_edge_node(
                node_id=nid,
                name=str(args["name"]),
                base_url=str(args["base_url"]),
                group_name=str(args.get("group_name") or "默认站区"),
                api_token=args.get("api_token"),
                enabled=bool(args.get("enabled", True)),
                timeout_seconds=float(args.get("timeout_seconds") or 3.0),
            )
        if action == "test":
            return self.fleet.test_node(int(args["node_id"]))
        if action == "delete":
            nid = int(args["node_id"])
            if not self.scheduler.runtime_store.delete_edge_node(nid):
                raise ValueError(f"边缘节点 #{nid} 不存在")
            return {"ok": True, "deleted_id": nid}
        if action == "ack_alarm":
            return self.fleet.ack_node_alarm(int(args["node_id"]), int(args["alarm_id"]))
        raise ValueError("action 仅支持 list / upsert / test / delete / ack_alarm")

    # ===================== MCP Resources =====================

    def list_resources(self) -> list[dict[str, Any]]:
        return [
            {
                "uri": "samp://status",
                "name": "SAMP 运行状态快照",
                "description": "当前调度器状态、各采样点运行统计与近期异常汇总",
                "mimeType": "application/json",
            },
            {
                "uri": "samp://definitions",
                "name": "SAMP 采样点定义清单",
                "description": "全部采样点配置、多采集项、过滤条件与阈值告警规则",
                "mimeType": "application/json",
            },
            {
                "uri": "samp://alarms/unacked",
                "name": "未确认越限告警清单",
                "description": "当前尚未确认消警的阈值越限事件列表",
                "mimeType": "application/json",
            },
            {
                "uri": "samp://storage/databases",
                "name": "历史结果库存储清单",
                "description": "全部年度/单库结果文件、体积、行数、时间跨度与孤儿标记",
                "mimeType": "application/json",
            },
            {
                "uri": "samp://fleet/overview",
                "name": "多节点边缘汇聚快照",
                "description": "本机与全部已注册边缘工控机的在线状态、延迟与跨站告警",
                "mimeType": "application/json",
            },
            {
                "uri": "samp://manual/summary",
                "name": "SAMP 服务能力与工具速查",
                "description": "面向 AI 助手的 SAMP 核心概念、数据模型与调用建议",
                "mimeType": "text/markdown",
            },
        ]

    def list_resource_templates(self) -> list[dict[str, Any]]:
        return [
            {
                "uriTemplate": "samp://definitions/{samp_id}",
                "name": "单个采样点详细定义",
                "description": "按采样点 ID 读取其完整配置、采集项与阈值规则",
                "mimeType": "application/json",
            }
        ]

    def read_resource(self, uri: str) -> dict[str, Any]:
        if uri == "samp://status":
            return {"uri": uri, "mimeType": "application/json", "text": _compact_json(self._tool_get_status({"include_logs": True, "log_limit": 20}))}
        if uri == "samp://definitions":
            return {"uri": uri, "mimeType": "application/json", "text": _compact_json(self._tool_list_definitions({}))}
        if uri == "samp://alarms/unacked":
            return {"uri": uri, "mimeType": "application/json", "text": _compact_json(self._tool_list_threshold_alarms({"only_unacked": True, "limit": 100}))}
        if uri == "samp://storage/databases":
            return {"uri": uri, "mimeType": "application/json", "text": _compact_json(self._tool_list_result_databases({}))}
        if uri == "samp://fleet/overview":
            return {"uri": uri, "mimeType": "application/json", "text": _compact_json(self.fleet.overview(include_local=True))}
        if uri == "samp://manual/summary":
            text = (
                "# SAMP 智能采样服务 MCP 速查\n\n"
                "- **配置与采集**：先调 `samp_list_source_databases` → `samp_list_source_tables` → `samp_inspect_source_table` 验证过滤条件，再调 `samp_upsert_definition` 或 `samp_batch_table_sample`。\n"
                "- **即时采样**：调 `samp_trigger_sample` 支持按 ID/名称、阻塞/异步或置位触发。\n"
                "- **历史查询与导出**：推荐先调 `samp_query_series(stats_only=true)` 看极值与趋势，再按需查明细 `samp_query_samples` 或导出 `samp_export_samples(format='xlsx'|'parquet'|'csv')`。\n"
                "- **跨站值班与告警**：调 `samp_fleet_overview` 聚合多边缘节点状态与跨站告警，调 `samp_ack_threshold_alarms` 或 `samp_fleet_manage_node(action='ack_alarm')` 消警。\n"
            )
            return {"uri": uri, "mimeType": "text/markdown", "text": text}
        if uri.startswith("samp://definitions/"):
            raw_id = uri[len("samp://definitions/") :].strip()
            if not raw_id.isdigit():
                raise ValueError(f"非法采样点 URI: {uri}")
            sid = int(raw_id)
            defn = self.store.get_definition(sid)
            if not defn:
                raise KeyError(f"采样点 #{sid} 不存在")
            defn["threshold_rules"] = self.scheduler.threshold_engine.get_rules(sid)
            return {"uri": uri, "mimeType": "application/json", "text": _compact_json(defn)}
        raise KeyError(f"未知资源 URI: {uri}")

    # ===================== MCP Prompts =====================

    def list_prompts(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "samp_daily_inspection",
                "description": "生成 SAMP 每日值班巡检报告（覆盖本机与多边缘节点健康、失败点、越限告警与磁盘占用）",
                "arguments": [],
            },
            {
                "name": "samp_diagnose_fault",
                "description": "排查指定采样点失败或阈值越限根因，给出可执行修复建议",
                "arguments": [
                    {"name": "target", "description": "采样点名称或 ID", "required": True},
                ],
            },
            {
                "name": "samp_setup_sampling_point",
                "description": "向导式探索源数据库并配置新的采样点及阈值告警规则",
                "arguments": [
                    {"name": "source_hint", "description": "目标源库或设备表关键词", "required": False},
                ],
            },
            {
                "name": "samp_analyze_trend",
                "description": "对指定采样点近期历史趋势、极值波动和越限情况做数据分析并按需导出报表",
                "arguments": [
                    {"name": "samp_id", "description": "采样点 ID", "required": True},
                    {"name": "hours", "description": "分析回溯小时数（默认 24）", "required": False},
                ],
            },
        ]

    def get_prompt(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        args = arguments or {}
        if name == "samp_daily_inspection":
            return {
                "description": "SAMP 每日值班巡检提示词",
                "messages": [
                    {
                        "role": "user",
                        "content": {
                            "type": "text",
                            "text": (
                                "请对当前 SAMP 采样系统做一次全面值班巡检，依次调用 `samp_get_status`、"
                                "`samp_list_threshold_alarms(only_unacked=true)`、`samp_list_result_databases` "
                                "与 `samp_fleet_overview`，最后按「总体结论 / 故障与越限清单 / 存储与孤儿库风险 / 建议动作」"
                                "四个小节输出简洁中文巡检报告。"
                            ),
                        },
                    }
                ],
            }
        if name == "samp_diagnose_fault":
            target = str(args.get("target") or "异常采样点")
            return {
                "description": f"排查采样点 {target}",
                "messages": [
                    {
                        "role": "user",
                        "content": {
                            "type": "text",
                            "text": (
                                f"请帮我排查采样点「{target}」的运行异常或越限原因：先通过 `samp_get_status` 和 "
                                "`samp_get_runtime_logs(status='error')` 查最近报错，再用 `samp_inspect_source_table` "
                                "核对源表结构与过滤条件，必要时调用 `samp_query_series(stats_only=true)` 复盘指标极值，"
                                "最后给出明确的根因定位和修复建议。"
                            ),
                        },
                    }
                ],
            }
        if name == "samp_setup_sampling_point":
            hint = str(args.get("source_hint") or "")
            return {
                "description": "向导式新建采样点",
                "messages": [
                    {
                        "role": "user",
                        "content": {
                            "type": "text",
                            "text": (
                                f"请帮我配置新的 SAMP 采样点（目标线索：{hint or '请先扫描工作区源库'}）。"
                                "先调用 `samp_list_source_databases` 与 `samp_list_source_tables` 列出候选表，"
                                "再用 `samp_inspect_source_table` 检查字段类型和样例数据；确认过滤条件、周期和阈值上下限后，"
                                "调用 `samp_upsert_definition` 创建并触发一次首采验证。"
                            ),
                        },
                    }
                ],
            }
        if name == "samp_analyze_trend":
            sid = str(args.get("samp_id") or "1")
            hours = str(args.get("hours") or "24")
            return {
                "description": f"分析采样点 #{sid} 近 {hours} 小时趋势",
                "messages": [
                    {
                        "role": "user",
                        "content": {
                            "type": "text",
                            "text": (
                                f"请分析采样点 #{sid} 最近 {hours} 小时的历史采集趋势：先调用 `samp_query_series` "
                                "（可先用 stats_only=true 了解数值极值）和 `samp_list_threshold_alarms` 检查越限记录，"
                                "总结关键指标变化特征；如需要离线交付报表，可再调用 `samp_export_samples(format='xlsx')`。"
                            ),
                        },
                    }
                ],
            }
        raise KeyError(f"未知 Prompt: {name}")

    # ===================== JSON-RPC 2.0 请求统一处理 =====================

    @staticmethod
    def _ok_resp(req_id: Any, result: Any) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    @staticmethod
    def _err_resp(req_id: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
        err: dict[str, Any] = {"code": code, "message": message}
        if data is not None:
            err["data"] = data
        return {"jsonrpc": "2.0", "id": req_id, "error": err}

    def handle_jsonrpc(
        self,
        message: dict[str, Any],
        *,
        allow_write: bool = True,
    ) -> dict[str, Any] | None:
        """处理单条 MCP JSON-RPC 2.0 消息；通知类消息（无 id）返回 None。"""
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return self._err_resp(None, -32600, "Invalid JSON-RPC 2.0 request")

        req_id = message.get("id")
        method = str(message.get("method") or "")
        params = message.get("params") or {}
        is_notification = "id" not in message

        if method == "notifications/initialized" or method.startswith("notifications/"):
            return None

        if method == "ping":
            return None if is_notification else self._ok_resp(req_id, {})

        if method == "initialize":
            client_ver = str(params.get("protocolVersion") or SUPPORTED_PROTOCOL_VERSIONS[0])
            negotiated = client_ver if client_ver in SUPPORTED_PROTOCOL_VERSIONS else SUPPORTED_PROTOCOL_VERSIONS[0]
            result = {
                "protocolVersion": negotiated,
                "capabilities": {
                    "tools": {"listChanged": False},
                    "resources": {"subscribe": False, "listChanged": False},
                    "prompts": {"listChanged": False},
                },
                "serverInfo": SERVER_INFO,
                "instructions": (
                    "SAMP 智能采样服务 MCP 接口：支持源库探索、采样定义与整表建点、同步/异步/标志触发采样、"
                    "历史时序查询与 CSV/Excel/Parquet 导出、滚动归档治理、企微/钉钉/飞书/邮件告警通知及多节点边缘汇聚。"
                ),
            }
            return None if is_notification else self._ok_resp(req_id, result)

        if method == "tools/list":
            return None if is_notification else self._ok_resp(req_id, {"tools": self.list_tool_schemas()})

        if method == "tools/call":
            tool_name = str(params.get("name") or "")
            tool_args = params.get("arguments") or {}
            entry = self._tools.get(tool_name)
            if not entry:
                return self._err_resp(req_id, -32602, f"未知工具: {tool_name}")
            _, handler, is_write = entry
            if is_write and (self.read_only or not allow_write):
                if self.read_only:
                    return self._ok_resp(
                        req_id,
                        {
                            "isError": True,
                            "content": [{"type": "text", "text": f"当前 MCP 服务运行于只读模式，禁止调用写工具: {tool_name}"}],
                        },
                    )
                return self._err_resp(
                    req_id,
                    -32001,
                    f"写工具 {tool_name} 需要管理员权限，请在请求头提供 X-Admin-Token 或 Authorization: Bearer <token>",
                )
            try:
                out = handler(tool_args if isinstance(tool_args, dict) else {})
                return self._ok_resp(
                    req_id,
                    {
                        "content": [{"type": "text", "text": _compact_json(out)}],
                        "structuredContent": out if isinstance(out, dict) else {"result": out},
                        "isError": False,
                    },
                )
            except Exception as exc:
                return self._ok_resp(
                    req_id,
                    {
                        "isError": True,
                        "content": [{"type": "text", "text": f"工具执行失败 ({tool_name}): {exc}"}],
                    },
                )

        if method == "resources/list":
            return None if is_notification else self._ok_resp(req_id, {"resources": self.list_resources()})

        if method == "resources/templates/list":
            return None if is_notification else self._ok_resp(req_id, {"resourceTemplates": self.list_resource_templates()})

        if method == "resources/read":
            uri = str(params.get("uri") or "")
            try:
                content = self.read_resource(uri)
                return self._ok_resp(req_id, {"contents": [content]})
            except KeyError as exc:
                return self._err_resp(req_id, -32002, str(exc))
            except Exception as exc:
                return self._err_resp(req_id, -32602, str(exc))

        if method == "prompts/list":
            return None if is_notification else self._ok_resp(req_id, {"prompts": self.list_prompts()})

        if method == "prompts/get":
            p_name = str(params.get("name") or "")
            p_args = params.get("arguments") or {}
            try:
                return self._ok_resp(req_id, self.get_prompt(p_name, p_args))
            except KeyError as exc:
                return self._err_resp(req_id, -32602, str(exc))

        if is_notification:
            return None
        return self._err_resp(req_id, -32601, f"Method not found: {method}")


# ===================== Stdio 传输循环（兼容 NDJSON 与 Content-Length 帧） =====================


def run_stdio_server(server: SampMcpServer) -> None:
    """运行标准 MCP stdio 服务循环（绝不向 stdout 打印任何非协议日志）。"""
    stdin_buf = sys.stdin.buffer
    stdout_buf = sys.stdout.buffer
    use_content_length = False

    def _send(payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if use_content_length:
            header = f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii")
            stdout_buf.write(header + raw)
        else:
            stdout_buf.write(raw + b"\n")
        stdout_buf.flush()

    while True:
        line = stdin_buf.readline()
        if not line:
            break
        stripped = line.strip()
        if not stripped:
            continue

        # 自动兼容 LSP 风格 Content-Length 帧与标准 MCP NDJSON 帧
        if stripped.lower().startswith(b"content-length:"):
            use_content_length = True
            try:
                length = int(stripped.split(b":", 1)[1].strip())
            except ValueError:
                continue
            while True:
                hdr_line = stdin_buf.readline()
                if not hdr_line or hdr_line in (b"\r\n", b"\n"):
                    break
            body = stdin_buf.read(length)
            if not body:
                break
        else:
            body = stripped

        try:
            msg = json.loads(body.decode("utf-8"))
        except Exception as exc:
            _send(server._err_resp(None, -32700, f"Parse error: {exc}"))
            continue

        if isinstance(msg, list):
            responses = [r for item in msg if (r := server.handle_jsonrpc(item)) is not None]
            for r in responses:
                _send(r)
        else:
            resp = server.handle_jsonrpc(msg)
            if resp is not None:
                _send(resp)
