from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import sqlite3
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config as app_config
from .ai_harness import SampAiHarness
from .exporters import build_parquet_bytes, build_xlsx_workbook, export_capabilities
from .fleet import FleetAggregator
from .governance import AuthManager
from .manual import ensure_manual_pdf_bytes, render_manual_download_html, render_manual_online_html
from .mcp_server import SERVER_INFO, SUPPORTED_PROTOCOL_VERSIONS, SampMcpServer
from .scheduler import SamplingScheduler
from .store import DEFAULT_DEFINITION_DB, DEFAULT_RESULT_DIR, DEFAULT_SOURCE_DB, Store
from .web_export import ExportError, create_export_dir, list_export_dirs, save_export_file

LOGGER = logging.getLogger("samp")
WEB_DIR = Path(__file__).with_name("web")


class SampleItemIn(BaseModel):
    item_id: str = ""
    source_database: str = ""
    source_table: str
    target_table: str = ""
    fields: list[str] = Field(min_length=1)
    filter: str = ""


class DefinitionIn(BaseModel):
    name: str
    source_database: str = ""
    source_table: str = ""
    target_dir: str = ""
    target_name: str = ""
    fields: list[str] = Field(default_factory=list)
    items: list[SampleItemIn] | None = None
    start_mode: str = "periodic"  # periodic | fixed | trigger
    schedule_config: dict[str, Any] = Field(default_factory=dict)
    interval_seconds: int = Field(default=60, ge=0)
    filter: str = ""
    enabled: bool = True
    rename_results: bool = False
    threshold_rules: list[dict[str, Any]] | None = None


class RetentionPolicyIn(BaseModel):
    enabled: bool = False
    max_age_days: int = Field(default=0, ge=0)
    max_total_mb: float = Field(default=0, ge=0)
    protect_current_year: bool = True
    orphans_only: bool = False
    archive_enabled: bool = False
    archive_dir: str = ""
    archive_mode: str = "copy"  # copy | move
    interval_minutes: int = Field(default=60, ge=1, le=10080)


class RetentionRunIn(BaseModel):
    dry_run: bool = False
    policy: dict[str, Any] | None = None


class WebhookConfigIn(BaseModel):
    enabled: bool = False
    template: str = "generic"  # generic | wecom | dingtalk | feishu | email
    title_prefix: str = "[SAMP告警]"
    url: str = ""
    secret: str = ""
    timeout_seconds: int = Field(default=5, ge=1, le=30)
    custom_headers: dict[str, str] = Field(default_factory=dict)
    smtp_host: str = ""
    smtp_port: int = Field(default=465, ge=1, le=65535)
    smtp_tls: bool = True
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_to: str = ""


class AiConfigIn(BaseModel):
    provider: str = "deepseek"
    api_url: str | None = None
    api_key: str | None = None
    clear_api_key: bool = False
    model: str | None = None
    temperature: float | None = Field(default=None, ge=0.0, le=1.5)
    max_tokens: int | None = Field(default=None, ge=256, le=8192)
    max_steps: int | None = Field(default=None, ge=1, le=12)
    timeout_sec: float | None = Field(default=None, ge=5.0, le=180.0)
    system_prompt: str | None = None


class AiConfigTestIn(BaseModel):
    provider: str | None = None
    api_url: str | None = None
    api_key: str | None = None
    model: str | None = None
    timeout_sec: float | None = None


class AiChatIn(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=4000)
    client_id: str = ""
    session_id: str = ""
    run_id: str = ""
    context: dict[str, Any] = Field(default_factory=dict)
    history: list[dict[str, Any]] = Field(default_factory=list)


class AiSteerIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)
    client_id: str = ""
    session_id: str = ""
    run_id: str = ""


class AiCancelIn(BaseModel):
    client_id: str = ""
    session_id: str = ""
    run_id: str = ""


class AiApprovalIn(BaseModel):
    approved: bool = True
    client_id: str = ""
    session_id: str = ""


class WebhookTestIn(BaseModel):
    template: str = "generic"
    title_prefix: str = "[SAMP告警]"
    url: str = ""
    secret: str = ""
    timeout_seconds: int = Field(default=5, ge=1, le=30)
    custom_headers: dict[str, str] = Field(default_factory=dict)
    smtp_host: str = ""
    smtp_port: int = Field(default=465, ge=1, le=65535)
    smtp_tls: bool = True
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_to: str = ""


class EdgeNodeIn(BaseModel):
    name: str
    base_url: str
    group_name: str = "默认站区"
    api_token: str | None = None
    enabled: bool = True
    timeout_seconds: float = Field(default=3.0, ge=1.0, le=15.0)


class AuthLoginIn(BaseModel):
    password: str = ""


class AuthConfigIn(BaseModel):
    enabled: bool = False
    new_password: str | None = None
    current_password: str | None = None
    read_only_default: bool = True


class ImportDefinitionsIn(BaseModel):
    items: list[dict[str, Any]] = Field(default_factory=list)
    mode: str = "skip"


class BatchEnableIn(BaseModel):
    ids: list[int] = Field(min_length=1)
    enabled: bool


class BatchIdsIn(BaseModel):
    ids: list[int] = Field(min_length=1)


class StoragePathIn(BaseModel):
    path: str = Field(min_length=1)


class TriggerSingleIn(BaseModel):
    blocking: bool = True
    sampled_at: int | None = None
    mode: str = "direct"  # direct | flag


class TriggerBatchIn(BaseModel):
    ids: list[int] = Field(default_factory=list)
    names: list[str] = Field(default_factory=list)
    blocking: bool = True
    sampled_at: int | None = None
    mode: str = "direct"  # direct | flag


class TableSampleEntryIn(BaseModel):
    source_table: str
    name: str = ""
    target_table: str = ""
    fields: list[str] = Field(default_factory=lambda: ["*"])
    filter: str = ""
    start_mode: str = "periodic"
    schedule_config: dict[str, Any] = Field(default_factory=dict)
    interval_seconds: int = Field(default=60, ge=0)
    enabled: bool = True


class TableSampleBatchIn(BaseModel):
    source_database: str
    target_dir: str = ""
    target_mode: str = "per_table"  # per_table | single_db
    bundle_name: str = ""
    target_name: str = ""
    conflict_mode: str = "overwrite"  # overwrite | skip
    sample_now: bool = False
    tables: list[TableSampleEntryIn] = Field(min_length=1)


class SourceRowsIn(BaseModel):
    source_database: str = ""
    source_table: str
    rows: list[dict[str, Any]]


def _split_csv_param(raw: str) -> list[str] | None:
    items = [item.strip() for item in (raw or "").split(",") if item.strip()]
    return items or None


def create_app(
    definition_db: str | Path = DEFAULT_DEFINITION_DB,
    source_db: str | Path = DEFAULT_SOURCE_DB,
    result_dir: str | Path = DEFAULT_RESULT_DIR,
    enable_scheduler: bool = True,
    workers: int = 4,
    align: bool = True,
    root_dir: str | Path | None = None,
    admin_password: str | None = None,
    mcp_read_only: bool = False,
    mcp_tool_prefix: str = "samp_",
    *,
    workspace: str | Path | None = None,
    runtime: str | Path | None = None,
    scene: str | Path | None = None,
) -> FastAPI:
    """构建 SAMP FastAPI 应用，统一托管配置、调度、查询、存储治理、访问控制与 Streamable HTTP MCP 接口。"""
    effective_root = root_dir
    if effective_root is None and (workspace is not None or runtime is not None or scene is not None):
        effective_root = app_config.get_scene_dir(workspace=workspace, runtime=runtime, scene=scene)
    store = Store(definition_db, source_db, result_dir, root_dir=effective_root)
    scheduler = SamplingScheduler(store, workers=workers, align=align)
    from .runtime_log import configure_runtime_logger, render_runtime_log_viewer_html
    rt_db_path = getattr(scheduler.runtime_store, "db_path", None)
    rlog_dir = (Path(str(rt_db_path)).resolve().parent / "logs") if rt_db_path else (Path(store.result_dir).resolve() / "logs")
    runtime_file_logger = configure_runtime_logger(rlog_dir, module="samp", env_prefix="SAMP")
    auth_manager = AuthManager(scheduler.runtime_store, initial_password=admin_password)
    fleet_aggregator = FleetAggregator(store, scheduler, scheduler.runtime_store)
    mcp_server = SampMcpServer(
        store,
        scheduler,
        fleet_aggregator,
        read_only=mcp_read_only,
        tool_prefix=mcp_tool_prefix,
    )
    if not enable_scheduler:
        scheduler.mark_disabled()

    def _extract_token(request: Request) -> str | None:
        tok = request.headers.get("X-Admin-Token", "").strip()
        if tok:
            return tok
        auth_hdr = request.headers.get("Authorization", "").strip()
        if auth_hdr.lower().startswith("bearer "):
            return auth_hdr[7:].strip() or None
        return request.cookies.get(AuthManager.COOKIE_NAME)

    async def execute_sample(samp_id: int, sampled_at: int | None = None, trigger: str = "manual") -> dict[str, Any]:
        return await asyncio.to_thread(scheduler.execute_sample, samp_id, sampled_at, trigger)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if enable_scheduler:
            scheduler.start()
        try:
            yield
        finally:
            if getattr(app.state, "ai_harness", None) is not None:
                app.state.ai_harness.shutdown()
            if enable_scheduler:
                scheduler.stop()
            else:
                scheduler.threshold_engine.shutdown()

    app = FastAPI(title="SAMP 采样服务", version="0.2.0", lifespan=lifespan)
    app.state.store = store
    app.state.scheduler = scheduler
    app.state.auth = auth_manager
    app.state.fleet = fleet_aggregator
    app.state.mcp = mcp_server
    ai_harness = SampAiHarness(mcp_server, scheduler.runtime_store)
    app.state.ai_harness = ai_harness
    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")

    @app.get("/api/export/dirs")
    def api_export_dirs(dir: str = Query(default="")):
        try:
            return list_export_dirs(store.root_dir, dir)
        except ExportError as exc:
            return JSONResponse(status_code=exc.status, content={"error": {"code": exc.code, "message": exc.message}})

    @app.post("/api/export/mkdir")
    def api_export_mkdir(payload: dict[str, Any] = Body(...)):
        try:
            return JSONResponse(
                status_code=201,
                content=create_export_dir(store.root_dir, payload.get("dir", ""), payload.get("name", "")),
            )
        except ExportError as exc:
            return JSONResponse(status_code=exc.status, content={"error": {"code": exc.code, "message": exc.message}})

    @app.post("/api/export/save")
    def api_export_save(payload: dict[str, Any] = Body(...)):
        try:
            return save_export_file(
                store.root_dir,
                rel_dir=payload.get("dir", ""),
                filename=payload.get("filename", ""),
                content=payload.get("content", ""),
                encoding=payload.get("encoding", "utf-8"),
                overwrite=bool(payload.get("overwrite", False)),
            )
        except ExportError as exc:
            return JSONResponse(status_code=exc.status, content={"error": {"code": exc.code, "message": exc.message}})

    @app.get("/api/config")
    def config(request: Request, refresh: bool = False):
        return {
            "root_dir": store.root_dir.as_posix(),
            "default_source_db": store.to_relative_path(store.default_source_db),
            "sqlite_dir": store.to_relative_path(store.result_dir),
            "scheduler_enabled": bool(enable_scheduler),
            "align": bool(align),
            "workers": int(workers),
            "directories": store.list_directories(refresh=refresh),
            "source_databases": store.list_source_databases(refresh=refresh),
            "target_dirs": store.list_target_dirs(refresh=refresh),
            "auth": auth_manager.status(_extract_token(request)),
        }

    @app.get("/api/definitions")
    def definitions():
        items = store.list_definitions()
        rules_map = scheduler.runtime_store.get_all_threshold_rules()
        for it in items:
            it["threshold_rules"] = rules_map.get(int(it["id"]), [])
        return items

    @app.post("/api/definitions")
    def create_definition(payload: DefinitionIn):
        try:
            data = payload.model_dump()
            raw_rules = data.pop("threshold_rules", None)
            if raw_rules is not None:
                from .governance import normalize_threshold_rules
                normalized_rules = normalize_threshold_rules(raw_rules)
            else:
                normalized_rules = None
            created = store.upsert_definition(data)
            if normalized_rules is not None:
                created["threshold_rules"] = scheduler.threshold_engine.save_rules(int(created["id"]), normalized_rules)
            else:
                created["threshold_rules"] = scheduler.threshold_engine.get_rules(int(created["id"]))
            return created
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, f"采样点名已存在: {exc}")

    @app.get("/api/definitions/export")
    def export_definitions():
        exported = store.export_definitions()
        rules_map = scheduler.runtime_store.get_all_threshold_rules()
        name_to_id = {(d.get("samp_name") or d.get("name")): int(d["id"]) for d in store.list_definitions()}
        for it in exported.get("items", []):
            sid = name_to_id.get(it.get("name") or it.get("samp_name"))
            if sid is not None and rules_map.get(sid):
                it["threshold_rules"] = rules_map[sid]
        return exported

    @app.post("/api/definitions/import")
    def import_definitions(payload: ImportDefinitionsIn):
        try:
            res = store.import_definitions(payload.items, payload.mode)
            name_to_id = {(d.get("samp_name") or d.get("name")): int(d["id"]) for d in store.list_definitions()}
            for raw in payload.items:
                rules = raw.get("threshold_rules")
                sid = name_to_id.get(raw.get("name") or raw.get("samp_name"))
                if sid is not None and isinstance(rules, list):
                    try:
                        scheduler.threshold_engine.save_rules(sid, rules)
                    except ValueError:
                        pass
            return res
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.put("/api/definitions/{samp_id}")
    def update_definition(samp_id: int, payload: DefinitionIn, rename_results: bool = False):
        if not store.get_definition(samp_id):
            raise HTTPException(404, "采样定义不存在")
        try:
            data = payload.model_dump()
            raw_rules = data.pop("threshold_rules", None)
            if raw_rules is not None:
                from .governance import normalize_threshold_rules
                normalized_rules = normalize_threshold_rules(raw_rules)
            else:
                normalized_rules = None
            updated = store.upsert_definition(
                data,
                samp_id,
                rename_results=bool(rename_results or payload.rename_results),
            )
            if normalized_rules is not None:
                updated["threshold_rules"] = scheduler.threshold_engine.save_rules(samp_id, normalized_rules)
            else:
                updated["threshold_rules"] = scheduler.threshold_engine.get_rules(samp_id)
            return updated
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, f"采样点名已存在: {exc}")

    @app.delete("/api/definitions/{samp_id}")
    def delete_definition(samp_id: int):
        if not store.delete_definition(samp_id):
            raise HTTPException(404, "采样定义不存在")
        scheduler.runtime_store.delete_threshold_rules(samp_id)
        return {"ok": True}

    @app.post("/api/definitions/{samp_id}/items")
    def add_definition_item(samp_id: int, payload: SampleItemIn):
        try:
            return store.add_definition_item(samp_id, payload.model_dump())
        except KeyError as exc:
            raise HTTPException(404, str(exc))
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.put("/api/definitions/{samp_id}/items/{item_id}")
    def update_definition_item(samp_id: int, item_id: str, payload: SampleItemIn):
        try:
            return store.update_definition_item(samp_id, item_id, payload.model_dump())
        except KeyError as exc:
            raise HTTPException(404, str(exc))
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.delete("/api/definitions/{samp_id}/items/{item_id}")
    def delete_definition_item(samp_id: int, item_id: str):
        try:
            return store.delete_definition_item(samp_id, item_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc))
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.post("/api/definitions/batch-enable")
    def batch_enable_definitions(payload: BatchEnableIn):
        updated = store.set_enabled_batch(payload.ids, payload.enabled)
        return {"updated": updated, "enabled": payload.enabled}

    @app.post("/api/definitions/batch-delete")
    def batch_delete_definitions(payload: BatchIdsIn):
        deleted = store.delete_definitions_batch(payload.ids)
        for sid in payload.ids:
            scheduler.runtime_store.delete_threshold_rules(int(sid))
        return {"deleted": deleted}

    @app.post("/api/definitions/{samp_id}/enable")
    def enable_definition(samp_id: int, enabled: bool = True):
        value = store.set_enabled(samp_id, enabled)
        if not value:
            raise HTTPException(404, "采样定义不存在")
        return value

    @app.post("/api/sample/batch")
    async def sample_batch(payload: BatchIdsIn):
        unique_ids = list(dict.fromkeys(int(i) for i in payload.ids))
        results = await asyncio.gather(
            *(execute_sample(sid, trigger="batch") for sid in unique_ids),
            return_exceptions=True,
        )
        completed, failed = [], []
        for sid, result in zip(unique_ids, results):
            if isinstance(result, Exception):
                failed.append({"id": sid, "error": str(result)})
            else:
                completed.append(result)
        return {"requested": len(unique_ids), "completed": completed, "failed": failed}

    @app.post("/api/sample/all")
    async def sample_all():
        defs = [item for item in store.list_definitions() if item.get("enabled")]
        results = await asyncio.gather(
            *(execute_sample(item["id"], trigger="batch") for item in defs),
            return_exceptions=True,
        )
        completed, failed = [], []
        for item, result in zip(defs, results):
            if isinstance(result, Exception):
                failed.append({"id": item["id"], "name": item["samp_name"], "error": str(result)})
            else:
                completed.append(result)
        return {"requested": len(defs), "completed": completed, "failed": failed}

    @app.post("/api/sample/{samp_id}")
    async def sample_now(samp_id: int):
        try:
            return await execute_sample(samp_id, trigger="manual")
        except KeyError as exc:
            raise HTTPException(404, str(exc))
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.get("/api/definitions/{samp_id}/fields")
    def definition_fields(samp_id: int, item_id: str | None = None):
        try:
            return store.resolve_definition_fields(samp_id, item_id=item_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc))
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.post("/api/table-sample")
    async def table_sample(payload: TableSampleBatchIn):
        """整表采样批量创建/更新接口：支持按表独立建点或合并至同一结果库，并可选立即执行采样。"""
        mode = (payload.target_mode or "per_table").lower()
        conflict = (payload.conflict_mode or "overwrite").lower()
        if mode not in ("per_table", "single_db"):
            raise HTTPException(400, "target_mode 仅支持 per_table 或 single_db")
        if conflict not in ("overwrite", "skip"):
            raise HTTPException(400, "conflict_mode 仅支持 overwrite 或 skip")

        existing = {d["samp_name"]: d["id"] for d in store.list_definitions()}
        saved_defs: list[dict[str, Any]] = []
        created, updated, skipped = 0, 0, 0
        errors: list[dict[str, Any]] = []

        if mode == "single_db":
            bundle_name = (payload.bundle_name or "").strip()
            if not bundle_name:
                raise HTTPException(400, "合并到同一结果库时必须指定采样点名")
            items_payload = []
            for idx, entry in enumerate(payload.tables):
                tgt = (entry.target_table or "").strip()
                if not tgt and idx > 0:
                    tgt = entry.source_table
                items_payload.append(
                    {
                        "source_database": payload.source_database,
                        "source_table": entry.source_table,
                        "target_table": tgt,
                        "fields": entry.fields or ["*"],
                        "filter": entry.filter or "",
                    }
                )
            first = payload.tables[0]
            def_payload = {
                "name": bundle_name,
                "target_dir": payload.target_dir,
                "target_name": payload.target_name,
                "start_mode": first.start_mode,
                "schedule_config": first.schedule_config,
                "interval_seconds": first.interval_seconds,
                "enabled": first.enabled,
                "items": items_payload,
            }
            try:
                if bundle_name in existing:
                    if conflict == "skip":
                        skipped += 1
                    else:
                        saved = store.upsert_definition(def_payload, existing[bundle_name])
                        saved_defs.append(saved)
                        updated += 1
                else:
                    saved = store.upsert_definition(def_payload)
                    saved_defs.append(saved)
                    created += 1
            except (ValueError, sqlite3.Error) as exc:
                raise HTTPException(400, str(exc))
        else:
            for idx, entry in enumerate(payload.tables):
                pt_name = (entry.name or entry.source_table).strip()
                def_payload = {
                    "name": pt_name,
                    "source_database": payload.source_database,
                    "source_table": entry.source_table,
                    "target_dir": payload.target_dir,
                    "target_name": "",
                    "fields": entry.fields or ["*"],
                    "filter": entry.filter or "",
                    "start_mode": entry.start_mode,
                    "schedule_config": entry.schedule_config,
                    "interval_seconds": entry.interval_seconds,
                    "enabled": entry.enabled,
                }
                try:
                    if pt_name in existing:
                        if conflict == "skip":
                            skipped += 1
                            continue
                        saved = store.upsert_definition(def_payload, existing[pt_name])
                        saved_defs.append(saved)
                        updated += 1
                    else:
                        saved = store.upsert_definition(def_payload)
                        existing[saved["samp_name"]] = saved["id"]
                        saved_defs.append(saved)
                        created += 1
                except (ValueError, sqlite3.Error) as exc:
                    errors.append({"index": idx, "table": entry.source_table, "name": pt_name, "error": str(exc)})

        sampled: list[dict[str, Any]] = []
        sample_errors: list[dict[str, Any]] = []
        if payload.sample_now and saved_defs:
            results = await asyncio.gather(
                *(execute_sample(d["id"], trigger="manual") for d in saved_defs),
                return_exceptions=True,
            )
            for d, res in zip(saved_defs, results):
                if isinstance(res, Exception):
                    sample_errors.append({"id": d["id"], "name": d["samp_name"], "error": str(res)})
                else:
                    sampled.append(res)

        return {
            "created": created,
            "updated": updated,
            "skipped": skipped,
            "errors": errors,
            "definitions": saved_defs,
            "sampled": sampled,
            "sample_errors": sample_errors,
            "rows_written": sum(int(r.get("rows_written", 0)) for r in sampled),
        }

    @app.get("/api/definitions/{samp_id}/runtime")
    def definition_runtime(samp_id: int):
        try:
            item = store.runtime_status(samp_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc))
        item.update(
            scheduler.snapshot_definition(
                samp_id,
                item["interval_seconds"],
                item["enabled"],
                start_mode=item.get("start_mode", "periodic"),
                schedule_config=item.get("schedule_config") or {},
            )
        )
        return item

    # ===================== 外部应用触发采样 API（支持单点/批量、阻塞/非阻塞、直调/标志置位） =====================

    async def _run_trigger_targets(
        targets: list[dict[str, Any]],
        blocking: bool,
        sampled_at: int | None,
        mode: str,
        single: bool = False,
    ):
        norm_mode = (mode or "direct").strip().lower()
        if norm_mode not in ("direct", "flag"):
            raise HTTPException(400, "mode 仅支持 direct 或 flag")
        if norm_mode == "flag":
            flagged = []
            for d in targets:
                store.set_trigger_flag(int(d["id"]), 1)
                flagged.append({"id": int(d["id"]), "name": str(d["samp_name"]), "trigger_flag": 1})
            return JSONResponse(
                status_code=202,
                content={"status": "flagged", "mode": "flag", "requested": len(flagged), "items": flagged},
            )
        if not blocking:
            job = scheduler.submit_async_trigger(targets, sampled_at=sampled_at, trigger="api")
            return JSONResponse(status_code=202, content=job)

        started = time.perf_counter()
        if single:
            target = targets[0]
            try:
                res = await execute_sample(int(target["id"]), sampled_at=sampled_at, trigger="api")
            except KeyError as exc:
                raise HTTPException(404, str(exc))
            except ValueError as exc:
                raise HTTPException(400, str(exc))
            return {"status": "done", "blocking": True, **res}

        results = await asyncio.gather(
            *(execute_sample(int(d["id"]), sampled_at=sampled_at, trigger="api") for d in targets),
            return_exceptions=True,
        )
        completed, failed = [], []
        for d, r in zip(targets, results):
            if isinstance(r, Exception):
                failed.append({"id": int(d["id"]), "name": str(d["samp_name"]), "error": str(r)})
            else:
                completed.append(r)
        status_text = "done" if not failed else ("failed" if not completed else "partial")
        return {
            "status": status_text,
            "blocking": True,
            "requested": len(targets),
            "completed": completed,
            "failed": failed,
            "duration_ms": round((time.perf_counter() - started) * 1000.0, 2),
        }

    @app.get("/api/trigger/jobs")
    def list_trigger_jobs(limit: int = Query(50, ge=1, le=200)):
        return {"jobs": scheduler.list_trigger_jobs(limit=limit)}

    @app.get("/api/trigger/jobs/{job_id}")
    def get_trigger_job(job_id: str):
        job = scheduler.get_trigger_job(job_id)
        if job is None:
            raise HTTPException(404, "触发作业不存在")
        return job

    @app.post("/api/trigger")
    async def trigger_batch_api(payload: TriggerBatchIn):
        """批量（或单点）API 触发采样：支持按 ids / names 定位，支持 blocking=true 阻塞与 blocking=false 非阻塞。"""
        if not payload.ids and not payload.names:
            raise HTTPException(400, "ids 或 names 至少需提供一项")
        try:
            targets = store.resolve_definition_targets(ids=payload.ids, names=payload.names)
        except KeyError as exc:
            raise HTTPException(404, str(exc))
        if not targets:
            raise HTTPException(400, "未匹配到有效采样定义")
        return await _run_trigger_targets(
            targets,
            blocking=payload.blocking,
            sampled_at=payload.sampled_at,
            mode=payload.mode,
            single=False,
        )

    @app.post("/api/trigger/{target}")
    async def trigger_single_api(
        target: str,
        blocking: bool | None = None,
        sampled_at: int | None = None,
        mode: str | None = None,
        payload: TriggerSingleIn | None = Body(default=None),
    ):
        """单点 API 触发采样：target 支持数字 ID 或采样点名称，支持阻塞/非阻塞及标志置位模式。"""
        eff_blocking = blocking if blocking is not None else (payload.blocking if payload is not None else True)
        eff_ts = sampled_at if sampled_at is not None else (payload.sampled_at if payload is not None else None)
        eff_mode = mode if mode is not None else (payload.mode if payload is not None else "direct")
        try:
            if target.isdigit():
                targets = store.resolve_definition_targets(ids=[int(target)])
            else:
                targets = store.resolve_definition_targets(names=[target])
        except KeyError as exc:
            raise HTTPException(404, str(exc))
        return await _run_trigger_targets(
            targets,
            blocking=eff_blocking,
            sampled_at=eff_ts,
            mode=eff_mode,
            single=True,
        )

    @app.post("/api/definitions/{samp_id}/trigger")
    async def trigger_definition_alias(
        samp_id: int,
        blocking: bool | None = None,
        sampled_at: int | None = None,
        mode: str | None = None,
        payload: TriggerSingleIn | None = Body(default=None),
    ):
        """采样定义单点触发快捷接口（同 /api/trigger/{id}）。"""
        return await trigger_single_api(
            str(samp_id),
            blocking=blocking,
            sampled_at=sampled_at,
            mode=mode,
            payload=payload,
        )

    @app.get("/api/query/{samp_id}/times")
    def query_times(
        samp_id: int,
        start: int = Query(...),
        end: int = Query(...),
        limit: int = Query(200, ge=1, le=2000),
        item_id: str | None = None,
    ):
        if end < start:
            raise HTTPException(400, "end 不能早于 start")
        try:
            return store.query_sample_times(samp_id, start, end, limit, item_id=item_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc))
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.get("/api/query/{samp_id}/keys")
    def query_keys(
        samp_id: int,
        start: int = Query(...),
        end: int = Query(...),
        limit: int = Query(500, ge=1, le=5000),
        item_id: str | None = None,
    ):
        if end < start:
            raise HTTPException(400, "end 不能早于 start")
        try:
            return store.query_keys(samp_id, start, end, limit, item_id=item_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc))
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.get("/api/query/{samp_id}/series")
    def query_series(
        samp_id: int,
        start: int = Query(...),
        end: int = Query(...),
        fields: str = "",
        row_keys: str = "",
        bucket_seconds: int = Query(0, ge=0),
        agg: str = Query("avg"),
        max_points: int = Query(600, ge=50, le=5000),
        max_raw_points: int = Query(20000, ge=100, le=200000),
        max_series: int = Query(24, ge=1, le=200),
        item_id: str | None = None,
    ):
        if end < start:
            raise HTTPException(400, "end 不能早于 start")
        try:
            return store.query_series(
                samp_id,
                start,
                end,
                _split_csv_param(fields),
                _split_csv_param(row_keys),
                bucket_seconds,
                agg,
                max_points,
                max_raw_points,
                item_id=item_id,
                max_series=max_series,
            )
        except KeyError as exc:
            raise HTTPException(404, str(exc))
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.get("/api/export/formats")
    def list_export_formats():
        return {"formats": export_capabilities()}

    @app.get("/api/query/{samp_id}/export")
    def export_query(
        samp_id: int,
        start: int = Query(...),
        end: int = Query(...),
        fields: str = "",
        row_keys: str = "",
        order: str = Query("asc"),
        item_id: str | None = None,
        format: str = Query("csv"),
        all_items: bool = Query(True),
    ):
        if end < start:
            raise HTTPException(400, "end 不能早于 start")
        fmt = (format or "csv").strip().lower()
        if fmt not in ("csv", "xlsx", "parquet"):
            raise HTTPException(400, "format 仅支持 csv / xlsx / parquet")

        sel_fields = _split_csv_param(fields)
        sel_keys = _split_csv_param(row_keys)

        if fmt == "xlsx":
            definition = store.get_definition(samp_id)
            if not definition:
                raise HTTPException(404, f"采样定义 #{samp_id} 不存在")
            items = definition.get("items") or [
                {
                    "item_id": "i1",
                    "source_table": definition.get("source_table") or "",
                    "target_table": "",
                }
            ]
            # 多采集项默认整点多 Sheet 导出；传 all_items=false 且指定 item_id 时仅导出单工作表
            target_items = items
            if not all_items and item_id:
                matched = [it for it in items if it.get("item_id") == item_id]
                if matched:
                    target_items = matched

            sheets: list[tuple[str, list[str], list[dict[str, Any]]]] = []
            sheet_stats: list[str] = []
            total_exported = 0
            try:
                for it in target_items:
                    it_id = it.get("item_id")
                    use_fields = sel_fields if (item_id and it_id == item_id) or len(target_items) == 1 else None
                    _, cols, it_rows = store.iter_query_rows(
                        samp_id,
                        start,
                        end,
                        use_fields,
                        sel_keys,
                        order,
                        item_id=it_id,
                    )
                    row_list = list(it_rows)
                    total_exported += len(row_list)
                    sheet_title = str(it.get("target_table") or it.get("source_table") or it_id or "data")
                    sheets.append((sheet_title, cols, row_list))
                    sheet_stats.append(f"{sheet_title} ({len(row_list)} 行)")
            except KeyError as exc:
                raise HTTPException(404, str(exc))
            except ValueError as exc:
                raise HTTPException(400, str(exc))

            from datetime import datetime as _dt

            summary_rows = [
                ("采样点名称", definition["samp_name"]),
                ("采样点 ID", samp_id),
                ("时间范围", f"{_dt.fromtimestamp(start):%Y-%m-%d %H:%M:%S} ~ {_dt.fromtimestamp(end):%Y-%m-%d %H:%M:%S}"),
                ("排序方式", order),
                ("包含工作表", ", ".join(sheet_stats)),
                ("导出总行数", total_exported),
                ("导出时间", f"{_dt.now():%Y-%m-%d %H:%M:%S}"),
            ]
            payload = build_xlsx_workbook(sheets, summary_rows=summary_rows)
            suffix = f"_{item_id}" if (not all_items and item_id) else ""
            filename = f"{definition['samp_name']}{suffix}_samples.xlsx"
            return Response(
                content=payload,
                media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                headers={
                    "Content-Disposition": f"attachment; filename=\"samples.xlsx\"; filename*=UTF-8''{quote(filename)}"
                },
            )

        try:
            definition, columns, iterator = store.iter_query_rows(
                samp_id,
                start,
                end,
                sel_fields,
                sel_keys,
                order,
                item_id=item_id,
            )
        except KeyError as exc:
            raise HTTPException(404, str(exc))
        except ValueError as exc:
            raise HTTPException(400, str(exc))

        if fmt == "parquet":
            try:
                schema_info = store.definition_fields_schema(samp_id, item_id=item_id)
                field_types = schema_info.get("field_types") or {}
            except Exception:
                field_types = {}
            payload = build_parquet_bytes(columns, iterator, field_types=field_types)
            suffix = f"_{item_id}" if item_id else ""
            filename = f"{definition['samp_name']}{suffix}_samples.parquet"
            return Response(
                content=payload,
                media_type="application/octet-stream",
                headers={
                    "Content-Disposition": f"attachment; filename=\"samples.parquet\"; filename*=UTF-8''{quote(filename)}"
                },
            )

        def csv_stream():
            buf = io.StringIO()
            writer = csv.writer(buf)
            # 写入 UTF-8 BOM，确保 Excel 直接打开中文不乱码
            yield "\ufeff"
            writer.writerow(columns)
            yield buf.getvalue()
            buf.seek(0)
            buf.truncate(0)
            for row in iterator:
                writer.writerow([row.get(col, "") for col in columns])
                yield buf.getvalue()
                buf.seek(0)
                buf.truncate(0)

        suffix = f"_{item_id}" if item_id else ""
        filename = f"{definition['samp_name']}{suffix}_samples.csv"
        headers = {
            "Content-Disposition": f"attachment; filename=\"samples.csv\"; filename*=UTF-8''{quote(filename)}"
        }
        return StreamingResponse(csv_stream(), media_type="text/csv; charset=utf-8", headers=headers)

    @app.get("/api/query/{samp_id}")
    def query(
        samp_id: int,
        start: int = Query(...),
        end: int = Query(...),
        fields: str = "",
        row_keys: str = "",
        order: str = Query("asc"),
        limit: int = Query(1000, ge=1, le=10000),
        offset: int = Query(0, ge=0),
        item_id: str | None = None,
    ):
        if end < start:
            raise HTTPException(400, "end 不能早于 start")
        try:
            return store.query_samples(
                samp_id,
                start,
                end,
                _split_csv_param(fields),
                limit,
                offset,
                _split_csv_param(row_keys),
                order,
                item_id=item_id,
            )
        except KeyError as exc:
            raise HTTPException(404, str(exc))
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.get("/api/source/databases")
    def source_databases(refresh: bool = False):
        return {
            "root_dir": store.root_dir.as_posix(),
            "directories": store.list_directories(refresh=refresh),
            "databases": store.list_source_databases(refresh=refresh),
            "default": store.to_relative_path(store.default_source_db),
        }

    @app.get("/api/source/tables/summary")
    def source_tables_summary(source_database: str | None = None):
        try:
            return store.source_tables_summary(source_database)
        except (ValueError, sqlite3.Error) as exc:
            raise HTTPException(400, str(exc))

    @app.get("/api/source/tables")
    def source_tables(source_database: str | None = None):
        try:
            return {"tables": store.source_tables(source_database)}
        except (ValueError, sqlite3.Error) as exc:
            raise HTTPException(400, str(exc))

    @app.get("/api/source/{source_table}/fields")
    def source_fields(source_table: str, source_database: str | None = None):
        try:
            return {"fields": store.source_fields(source_database, source_table)}
        except (ValueError, sqlite3.Error) as exc:
            raise HTTPException(400, str(exc))

    @app.get("/api/source/inspect")
    def source_inspect(source_database: str, source_table: str, limit: int = 20, filter: str = ""):
        try:
            return store.inspect_source(source_database, source_table, limit, filter)
        except (ValueError, sqlite3.Error) as exc:
            raise HTTPException(400, str(exc))

    @app.post("/api/source/rows")
    def source_rows(payload: SourceRowsIn):
        try:
            return {"written": store.replace_source_rows(payload.source_table, payload.rows, payload.source_database)}
        except (ValueError, sqlite3.Error) as exc:
            raise HTTPException(400, str(exc))

    @app.get("/api/storage/databases")
    def storage_databases():
        items = store.list_result_databases()
        return {
            "root_dir": store.root_dir.as_posix(),
            "result_dir": store.to_relative_path(store.result_dir),
            "total": len(items),
            "orphans": sum(1 for item in items if item["is_orphan"]),
            "total_size_bytes": sum(item["size_bytes"] for item in items),
            "items": items,
        }

    @app.get("/api/storage/inspect")
    def inspect_storage_database(
        path: str = Query(...),
        table: str = "",
        limit: int = Query(20, ge=1, le=200),
    ):
        try:
            return store.inspect_result_database(path, table or None, limit)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc))
        except sqlite3.Error as exc:
            raise HTTPException(400, str(exc))

    @app.post("/api/storage/vacuum")
    def vacuum_storage_database(payload: StoragePathIn):
        try:
            return store.vacuum_result_database(payload.path)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc))
        except sqlite3.Error as exc:
            raise HTTPException(400, str(exc))

    @app.delete("/api/storage/databases/{filename:path}")
    def delete_storage_database(filename: str):
        try:
            removed = store.delete_result_database(filename)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        if not removed:
            raise HTTPException(404, "结果库文件不存在")
        return {"ok": True, "filename": filename}

    @app.get("/runtime-logs", response_class=HTMLResponse)
    def runtime_logs_viewer():
        return HTMLResponse(
            render_runtime_log_viewer_html(
                module_title="SAMP 运行日志文件 (.log)",
                api_prefix="/api/runtime/file-logs",
                back_url="/runtime",
            )
        )

    @app.get("/api/runtime/file-logs/files")
    def runtime_file_log_list(date: str = "", name: str = ""):
        return runtime_file_logger.list_files(date_str=date, name_filter=name)

    @app.get("/api/runtime/file-logs/read")
    def runtime_file_log_read(
        file: str = "",
        date: str = "",
        name: str = "",
        level: str = "",
        type: str = "",
        keyword: str = "",
        limit: int = Query(500, ge=1, le=5000),
        order: str = "desc",
    ):
        try:
            return runtime_file_logger.read_logs(
                file_name=file,
                date_str=date,
                name_filter=name,
                level=level,
                log_type=type,
                keyword=keyword,
                limit=limit,
                order=order,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc))

    @app.get("/api/runtime/file-logs/download")
    def runtime_file_log_download(file: str = ""):
        try:
            fpath = runtime_file_logger.resolve_file_path(file)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc))
        return Response(
            content=fpath.read_bytes(),
            media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{fpath.name}"'},
        )

    @app.get("/api/runtime/file-logs/config")
    def runtime_file_log_config():
        return runtime_file_logger.get_config()

    @app.put("/api/runtime/file-logs/config")
    def runtime_file_log_set_config(payload: dict[str, Any] = Body(...)):
        if "retention_days" not in payload:
            raise HTTPException(400, "缺少 retention_days 参数")
        try:
            return runtime_file_logger.set_retention_days(payload["retention_days"])
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.post("/api/runtime/file-logs/cleanup")
    def runtime_file_log_cleanup():
        return runtime_file_logger.cleanup_expired(force=True)

    @app.get("/api/runtime/logs")
    def runtime_logs(limit: int = Query(100, ge=1, le=200), status: str = Query("all")):
        return {"logs": scheduler.get_logs(limit=limit, status=status)}

    @app.get("/api/status")
    def status(request: Request):
        value = store.status()
        snaps = scheduler.snapshot_all_definitions(value["items"])
        rules_map = scheduler.runtime_store.get_all_threshold_rules()
        for item in value["items"]:
            item.update(snaps.get(item["id"], {}))
            item["threshold_rule_count"] = len(rules_map.get(int(item["id"]), []))
        value["scheduler"] = scheduler.snapshot_summary()
        value["recent_logs"] = scheduler.get_logs(limit=50)
        value["threshold_alarms_unacked"] = scheduler.runtime_store.count_unacked_threshold_alarms()
        value["threshold_alarms_recent"] = scheduler.runtime_store.list_threshold_alarms(limit=20, only_unacked=True)
        value["retention"] = scheduler.retention_manager.get_policy()
        value["auth"] = auth_manager.status(_extract_token(request))
        return value

    # ===================== 1. 历史数据滚动归档与保留期 API =====================

    @app.get("/api/settings/retention")
    def get_retention_policy():
        return {
            "policy": scheduler.retention_manager.get_policy(),
            "recent_logs": scheduler.runtime_store.list_retention_logs(limit=20),
        }

    @app.put("/api/settings/retention")
    def save_retention_policy(payload: RetentionPolicyIn):
        try:
            saved = scheduler.retention_manager.save_policy(payload.model_dump())
            return {"ok": True, "policy": saved}
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.post("/api/retention/run")
    async def run_retention(payload: RetentionRunIn = Body(default_factory=RetentionRunIn)):
        try:
            return await asyncio.to_thread(
                scheduler.retention_manager.run_now,
                dry_run=payload.dry_run,
                trigger="manual",
                override_policy=payload.policy,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.get("/api/retention/logs")
    def retention_logs(limit: int = Query(50, ge=1, le=200)):
        return {"logs": scheduler.runtime_store.list_retention_logs(limit=limit)}

    # ===================== 2. 阈值越限告警与 Webhook 推送 API =====================

    @app.get("/api/settings/webhook")
    def get_webhook_config():
        return scheduler.threshold_engine.get_webhook_config()

    @app.put("/api/settings/webhook")
    def save_webhook_config(payload: WebhookConfigIn):
        try:
            saved = scheduler.threshold_engine.save_webhook_config(payload.model_dump())
            return {"ok": True, "config": saved}
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.post("/api/settings/webhook/test")
    async def test_webhook(payload: WebhookTestIn = Body(default_factory=WebhookTestIn)):
        try:
            has_override = bool(payload.url or (payload.template == "email" and payload.smtp_host))
            override = payload.model_dump() if has_override else None
            return await asyncio.to_thread(scheduler.threshold_engine.test_webhook, override)
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.get("/api/alarms/thresholds")
    def list_threshold_alarms(
        limit: int = Query(100, ge=1, le=500),
        only_unacked: bool = False,
        samp_id: int | None = None,
    ):
        return {
            "unacked": scheduler.runtime_store.count_unacked_threshold_alarms(),
            "items": scheduler.runtime_store.list_threshold_alarms(
                limit=limit,
                only_unacked=only_unacked,
                samp_id=samp_id,
            ),
        }

    @app.post("/api/alarms/thresholds/{alarm_id}/ack")
    def ack_threshold_alarm(alarm_id: int):
        if not scheduler.runtime_store.ack_threshold_alarm(alarm_id):
            raise HTTPException(404, "告警记录不存在")
        return {"ok": True, "unacked": scheduler.runtime_store.count_unacked_threshold_alarms()}

    @app.post("/api/alarms/thresholds/ack-all")
    def ack_all_threshold_alarms(samp_id: int | None = None):
        count = scheduler.runtime_store.ack_all_threshold_alarms(samp_id=samp_id)
        return {"ok": True, "acked": count, "unacked": scheduler.runtime_store.count_unacked_threshold_alarms()}

    # ===================== 3. 轻量访问控制（只读 / 管理员口令）API =====================

    @app.get("/api/auth/status")
    def auth_status(request: Request):
        return auth_manager.status(_extract_token(request))

    @app.post("/api/auth/login")
    def auth_login(payload: AuthLoginIn, response: Response):
        if not auth_manager.is_enabled():
            return {"ok": True, **auth_manager.status(None)}
        token = auth_manager.login(payload.password)
        if not token:
            raise HTTPException(401, "管理员口令错误")
        response.set_cookie(
            key=AuthManager.COOKIE_NAME,
            value=token,
            max_age=AuthManager.SESSION_TTL,
            httponly=True,
            samesite="lax",
        )
        return {"ok": True, "token": token, **auth_manager.status(token)}

    @app.post("/api/auth/logout")
    def auth_logout(request: Request, response: Response):
        auth_manager.logout(_extract_token(request))
        response.delete_cookie(AuthManager.COOKIE_NAME)
        return {"ok": True, **auth_manager.status(None)}

    @app.put("/api/auth/config")
    def auth_config(payload: AuthConfigIn, request: Request, response: Response):
        # 已启用口令保护时，除已登录外，若传入 current_password 也支持校验
        if auth_manager.is_enabled() and not auth_manager.is_authenticated(_extract_token(request)):
            if not (payload.current_password and auth_manager.verify_password(payload.current_password)):
                raise HTTPException(401, "请先使用管理员口令登录后再修改访问控制设置")
        try:
            st = auth_manager.configure(
                enabled=payload.enabled,
                new_password=payload.new_password,
                read_only_default=payload.read_only_default,
            )
            # 启用口令时为当前操作者自动签发会话，避免配置完立刻把自己锁在门外
            if payload.enabled and payload.new_password:
                tok = auth_manager.login(payload.new_password)
                if tok:
                    response.set_cookie(
                        key=AuthManager.COOKIE_NAME,
                        value=tok,
                        max_age=AuthManager.SESSION_TTL,
                        httponly=True,
                        samesite="lax",
                    )
                    st = auth_manager.status(tok)
                    return {"ok": True, "token": tok, **st}
            return {"ok": True, **st}
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    # ===================== 4. 多节点边缘汇聚 API =====================

    @app.get("/api/fleet/nodes")
    def list_fleet_nodes():
        return {"nodes": scheduler.runtime_store.list_edge_nodes(include_secret=False)}

    @app.post("/api/fleet/nodes")
    def create_fleet_node(payload: EdgeNodeIn):
        try:
            return scheduler.runtime_store.upsert_edge_node(
                name=payload.name,
                base_url=payload.base_url,
                group_name=payload.group_name,
                api_token=payload.api_token or "",
                enabled=payload.enabled,
                timeout_seconds=payload.timeout_seconds,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, f"边缘节点名称已存在: {exc}")

    @app.put("/api/fleet/nodes/{node_id}")
    def update_fleet_node(node_id: int, payload: EdgeNodeIn):
        try:
            return scheduler.runtime_store.upsert_edge_node(
                node_id=node_id,
                name=payload.name,
                base_url=payload.base_url,
                group_name=payload.group_name,
                api_token=payload.api_token,
                enabled=payload.enabled,
                timeout_seconds=payload.timeout_seconds,
            )
        except KeyError as exc:
            raise HTTPException(404, str(exc))
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, f"边缘节点名称已存在: {exc}")

    @app.delete("/api/fleet/nodes/{node_id}")
    def delete_fleet_node(node_id: int):
        if not scheduler.runtime_store.delete_edge_node(node_id):
            raise HTTPException(404, "边缘节点不存在")
        return {"ok": True, "id": node_id}

    @app.post("/api/fleet/nodes/{node_id}/test")
    async def test_fleet_node(node_id: int):
        try:
            return await asyncio.to_thread(fleet_aggregator.test_node, node_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc))

    @app.get("/api/fleet/overview")
    async def fleet_overview(include_local: bool = True):
        return await asyncio.to_thread(fleet_aggregator.overview, include_local)

    @app.post("/api/fleet/nodes/{node_id}/alarms/{alarm_id}/ack")
    async def fleet_ack_alarm(node_id: int, alarm_id: int):
        try:
            return await asyncio.to_thread(fleet_aggregator.ack_node_alarm, node_id, alarm_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc))
        except RuntimeError as exc:
            raise HTTPException(502, str(exc))

    # ===================== 5. Streamable HTTP MCP 服务端点（POST /mcp 与 POST /api/mcp） =====================

    async def _handle_mcp_post(request: Request) -> Response:
        try:
            body = await request.json()
        except Exception as exc:
            return JSONResponse(
                status_code=400,
                content=mcp_server._err_resp(None, -32700, f"JSON 解析失败: {exc}"),
            )

        # 若启用了轻量访问控制，仅已认证会话允许执行 MCP 写/高危工具；只读工具与握手始终放行
        allow_write = (not auth_manager.is_enabled()) or auth_manager.is_authenticated(_extract_token(request))
        session_id = request.headers.get("Mcp-Session-Id", "").strip()
        extra_headers: dict[str, str] = {"MCP-Protocol-Version": SUPPORTED_PROTOCOL_VERSIONS[0]}

        if isinstance(body, list):
            if not body:
                return JSONResponse(
                    status_code=400,
                    content=mcp_server._err_resp(None, -32600, "空的 JSON-RPC 批量请求"),
                )
            responses: list[dict[str, Any]] = []
            for item in body:
                if isinstance(item, dict) and item.get("method") == "initialize" and not session_id:
                    session_id = mcp_server.create_session()
                res = await asyncio.to_thread(mcp_server.handle_jsonrpc, item, allow_write=allow_write)
                if res is not None:
                    responses.append(res)
            if session_id:
                extra_headers["Mcp-Session-Id"] = session_id
            if not responses:
                return Response(status_code=202, headers=extra_headers)
            return JSONResponse(content=responses, headers=extra_headers)

        if not isinstance(body, dict):
            return JSONResponse(
                status_code=400,
                content=mcp_server._err_resp(None, -32600, "请求体必须是 JSON-RPC 对象或数组"),
            )

        if body.get("method") == "initialize" and not session_id:
            session_id = mcp_server.create_session()
        result = await asyncio.to_thread(mcp_server.handle_jsonrpc, body, allow_write=allow_write)
        if session_id:
            extra_headers["Mcp-Session-Id"] = session_id
        if result is None:
            return Response(status_code=202, headers=extra_headers)
        return JSONResponse(content=result, headers=extra_headers)

    def _mcp_info_payload(request: Request) -> dict[str, Any]:
        base = str(request.base_url).rstrip("/")
        return {
            "server": SERVER_INFO,
            "transport": "streamable-http",
            "endpoints": {
                "primary": f"{base}/mcp",
                "alias": f"{base}/api/mcp",
            },
            "protocol_versions": list(SUPPORTED_PROTOCOL_VERSIONS),
            "read_only": mcp_server.read_only,
            "tool_prefix": mcp_server.tool_prefix,
            "auth_required_for_write": auth_manager.is_enabled(),
            "tools": mcp_server.tool_summary(),
            "resources_count": len(mcp_server.list_resources()),
            "prompts_count": len(mcp_server.list_prompts()),
            "client_config": {
                "mcpServers": {
                    "samp": {
                        "type": "streamable-http",
                        "url": f"{base}/mcp",
                    }
                }
            },
        }

    @app.get("/api/mcp/info")
    def mcp_info(request: Request):
        return _mcp_info_payload(request)

    @app.post("/mcp")
    async def mcp_http_post(request: Request):
        return await _handle_mcp_post(request)

    @app.post("/api/mcp")
    async def mcp_api_post(request: Request):
        return await _handle_mcp_post(request)

    @app.get("/mcp")
    def mcp_http_get(request: Request):
        return _mcp_info_payload(request)

    @app.get("/api/mcp")
    def mcp_api_get(request: Request):
        return _mcp_info_payload(request)

    @app.delete("/mcp")
    def mcp_http_delete(request: Request):
        sid = request.headers.get("Mcp-Session-Id", "").strip()
        return {"ok": True, "closed": mcp_server.close_session(sid)}

    @app.delete("/api/mcp")
    def mcp_api_delete(request: Request):
        sid = request.headers.get("Mcp-Session-Id", "").strip()
        return {"ok": True, "closed": mcp_server.close_session(sid)}

    # ===================== 6. DeepSeek + MCP AI 助手 Harness 端点 =====================

    def _can_ai_write(request: Request) -> bool:
        return (not auth_manager.is_enabled()) or auth_manager.is_authenticated(_extract_token(request))

    @app.get("/api/ai/status")
    def ai_status(request: Request):
        return ai_harness.get_status(allow_write=_can_ai_write(request))

    @app.get("/api/ai/config")
    def ai_get_config():
        return ai_harness.get_config(mask_key=True)

    @app.put("/api/ai/config")
    def ai_save_config(payload: AiConfigIn):
        try:
            return ai_harness.save_config(payload.model_dump(exclude_none=True))
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.post("/api/ai/config/test")
    async def ai_test_config(payload: AiConfigTestIn | None = None):
        override = payload.model_dump(exclude_none=True) if payload else None
        try:
            return await asyncio.to_thread(ai_harness.test_connection, override)
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.post("/api/ai/chat/stream")
    async def ai_chat_stream(payload: AiChatIn, request: Request):
        allow_write = _can_ai_write(request)
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()
        run_id_holder = [payload.run_id or f"run_{int(time.time() * 1000)}_{id(request) & 0xFFFF:x}"]
        finished = [False]

        def _producer() -> None:
            try:
                for ev_name, ev_data in ai_harness.run_stream(
                    prompt=payload.prompt,
                    context=payload.context,
                    history=payload.history,
                    session_id=payload.session_id,
                    client_id=payload.client_id,
                    run_id=run_id_holder[0],
                    allow_write=allow_write,
                ):
                    loop.call_soon_threadsafe(queue.put_nowait, (ev_name, ev_data))
            except Exception as exc:
                loop.call_soon_threadsafe(queue.put_nowait, ("error", {"error": str(exc)}))
            finally:
                finished[0] = True
                loop.call_soon_threadsafe(queue.put_nowait, None)

        loop.run_in_executor(ai_harness.executor, _producer)

        async def _sse_gen():
            try:
                while True:
                    item = await queue.get()
                    if item is None:
                        break
                    ev_name, ev_data = item
                    encoded = json.dumps(ev_data, ensure_ascii=False, default=str)
                    yield f"event: {ev_name}\ndata: {encoded}\n\n"
            finally:
                # 若客户端异常断开或关闭页面，立刻置位取消释放并发线程，防止 50+ 人场景线程泄漏
                if not finished[0]:
                    ai_harness.cancel_run(
                        client_id=payload.client_id,
                        run_id=run_id_holder[0],
                        session_id=payload.session_id,
                    )

        return StreamingResponse(
            _sse_gen(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @app.post("/api/ai/steer")
    def ai_steer_run(payload: AiSteerIn):
        return ai_harness.steer_run(
            payload.text,
            client_id=payload.client_id,
            run_id=payload.run_id,
            session_id=payload.session_id,
        )

    @app.post("/api/ai/cancel")
    def ai_cancel_run(payload: AiCancelIn):
        return ai_harness.cancel_run(
            client_id=payload.client_id,
            run_id=payload.run_id,
            session_id=payload.session_id,
        )

    @app.post("/api/ai/approval/{approval_id}")
    async def ai_resolve_approval(approval_id: str, payload: AiApprovalIn, request: Request):
        allow_write = _can_ai_write(request)
        return await asyncio.to_thread(
            ai_harness.resolve_approval,
            approval_id,
            approved=payload.approved,
            allow_write=allow_write,
            session_id=payload.session_id,
            client_id=payload.client_id,
        )

    @app.delete("/api/ai/session/{session_id}")
    def ai_clear_session(session_id: str, client_id: str = ""):
        return {"ok": True, "cleared": ai_harness.memory.clear_session(session_id, client_id=client_id)}

    @app.get("/api/health")
    def health():
        return {"status": "ok", "service": "samp", **store.summary(), "scheduler": scheduler.snapshot_summary()}

    @app.middleware("http")
    async def auth_and_cache_middleware(request: Request, call_next):
        path = request.url.path
        method = request.method.upper()
        # 启用访问控制时，拦截全部未认证的写操作（放行登录/退出、只读查询以及内部自带读写鉴权的 MCP / AI 对话流端点）
        if (
            auth_manager.is_enabled()
            and path.startswith("/api/")
            and method not in ("GET", "HEAD", "OPTIONS")
            and path not in ("/api/auth/login", "/api/auth/logout", "/api/mcp", "/api/ai/chat/stream", "/api/ai/steer", "/api/ai/cancel")
            and not path.startswith("/api/ai/session/")
        ):
            if not auth_manager.is_authenticated(_extract_token(request)):
                return JSONResponse(
                    status_code=401,
                    content={
                        "detail": "当前处于只读模式，请先使用管理员口令登录",
                        "code": "ADMIN_AUTH_REQUIRED",
                    },
                )
        response = await call_next(request)
        if path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    _page_ver_cache: list[Any] = [0.0, 0]

    def render_page(filename: str) -> str:
        now_m = time.monotonic()
        if now_m - _page_ver_cache[0] > 3.0 or not _page_ver_cache[1]:
            _page_ver_cache[1] = int(max((p.stat().st_mtime for p in WEB_DIR.iterdir() if p.is_file()), default=0))
            _page_ver_cache[0] = now_m
        ver = _page_ver_cache[1]
        html = (WEB_DIR / filename).read_text(encoding="utf-8")
        return html.replace('.css"', f'.css?v={ver}"').replace('.js"', f'.js?v={ver}"')

    @app.get("/", include_in_schema=False)
    def home():
        return RedirectResponse("/dashboard")

    @app.get("/dashboard", response_class=HTMLResponse, include_in_schema=False)
    def dashboard_page():
        return render_page("dashboard.html")

    @app.get("/fleet", response_class=HTMLResponse, include_in_schema=False)
    def fleet_page():
        return render_page("fleet.html")

    @app.get("/definitions", response_class=HTMLResponse, include_in_schema=False)
    def definitions_page():
        return render_page("definitions.html")

    @app.get("/runtime", response_class=HTMLResponse, include_in_schema=False)
    def runtime_page():
        return render_page("runtime.html")

    @app.get("/storage", include_in_schema=False)
    def storage_page():
        return RedirectResponse("/runtime#storage")

    @app.get("/query", response_class=HTMLResponse, include_in_schema=False)
    def query_page():
        return render_page("query.html")

    @app.get("/manual", response_class=HTMLResponse, include_in_schema=False)
    def manual_page():
        try:
            return HTMLResponse(
                content=render_manual_online_html(),
                headers={"Cache-Control": "no-cache"},
            )
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc))

    @app.get("/manual/download/html", include_in_schema=False)
    def manual_download_html():
        try:
            payload = render_manual_download_html()
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc))
        encoded_name = quote("SAMP软件说明书.html")
        return Response(
            content=payload,
            media_type="text/html; charset=utf-8",
            headers={
                "Content-Disposition": f"attachment; filename=\"SAMP_Manual.html\"; filename*=UTF-8''{encoded_name}",
                "Cache-Control": "no-cache",
            },
        )

    @app.get("/manual/download/pdf", include_in_schema=False)
    async def manual_download_pdf():
        try:
            payload = await asyncio.to_thread(ensure_manual_pdf_bytes)
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc))
        except RuntimeError as exc:
            raise HTTPException(500, str(exc))
        encoded_name = quote("SAMP软件说明书.pdf")
        return Response(
            content=payload,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f"attachment; filename=\"SAMP_Manual.pdf\"; filename*=UTF-8''{encoded_name}",
                "Cache-Control": "no-cache",
            },
        )

    @app.get("/favicon.ico")
    def favicon():
        return Response(status_code=204)

    return app


_default_app: FastAPI | None = None


def __getattr__(name: str) -> Any:
    """按需懒加载默认 ASGI app，避免 `from samp.app import create_app` 重复初始化 Store。"""
    global _default_app
    if name == "app":
        if _default_app is None:
            _default_app = create_app()
        return _default_app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
