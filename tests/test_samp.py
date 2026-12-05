from __future__ import annotations

import sqlite3
import calendar
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from samp.app import create_app
from samp.rtdb_schema import REGISTRY_TABLES
from samp.store import Store


def test_definition_and_yearly_result_layout(tmp_path):
    definition_db = tmp_path / "samp_define.db"
    source_db = tmp_path / "rtdb.db"
    store = Store(definition_db, source_db, tmp_path / "results")
    store.replace_source_rows("meter", [{"row_key": "A", "values": {"voltage": 220.5, "current": 3.2}}], source_db)
    definition = store.upsert_definition({"name": "电表A", "source_database": str(source_db), "source_table": "meter", "fields": ["voltage", "current"], "interval_seconds": 60})
    assert set(definition) >= {"id", "samp_name", "source_database", "source_table", "fields", "interval_seconds"}
    result = store.run_sample(definition["id"], calendar.timegm((2026, 1, 2, 0, 0, 0)))
    assert result["table"] == "samp_电表A_2026"
    with closing(sqlite3.connect(result["database"])) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert tables == {"samp_电表A_2026", *REGISTRY_TABLES}
        assert db.execute("SELECT storage_format FROM rtdb_schema_database").fetchone() == ("native",)
        assert embedded_columns(db, result["table"]) == [
            ("sample_time", "int", 1), ("row_key", "str", 1),
            ("voltage", "double", 0), ("current", "double", 0),
        ]
    rows = store.query_samples(definition["id"], result["sampled_at"] - 1, result["sampled_at"] + 1)
    assert rows["rows"][0]["voltage"] == 220.5
    assert store.source_tables(source_db) == ["meter"]


def embedded_columns(db, table):
    return db.execute(
        "SELECT eng_name,data_type,primary_key FROM rtdb_schema_columns WHERE table_name=? ORDER BY ordinal",
        (table,),
    ).fetchall()


def test_legacy_definition_and_result_databases_are_registered_in_place(tmp_path):
    definition_db = tmp_path / "samp_define.db"
    result_db = tmp_path / "samp_meter_2025.db"
    with closing(sqlite3.connect(definition_db)) as db, db:
        db.execute("CREATE TABLE samp_define(id INTEGER PRIMARY KEY, samp_name TEXT NOT NULL)")
        db.execute("INSERT INTO samp_define VALUES (7, 'meter')")
    with closing(sqlite3.connect(result_db)) as db, db:
        db.execute("CREATE TABLE samp_meter_2025(sample_time INTEGER, row_key TEXT, voltage REAL, PRIMARY KEY(sample_time,row_key))")
        db.execute("INSERT INTO samp_meter_2025 VALUES (1735689600, 'A', 220.5)")

    Store(definition_db, tmp_path / "missing.db", tmp_path)
    Store(definition_db, tmp_path / "missing.db", tmp_path)
    with closing(sqlite3.connect(definition_db)) as db:
        assert embedded_columns(db, "samp_define") == [
            ("id", "int", 1), ("samp_name", "str", 0), ("source_database", "str", 0),
        ]
        assert db.execute("SELECT * FROM samp_define").fetchall() == [(7, "meter", "")]
    with closing(sqlite3.connect(result_db)) as db:
        assert embedded_columns(db, "samp_meter_2025")[-1] == ("voltage", "double", 0)
        assert db.execute("SELECT * FROM samp_meter_2025").fetchall() == [(1735689600, "A", 220.5)]
    assert not (tmp_path / "missing.db").exists()


def test_added_fields_sync_schema_and_preserve_old_years(tmp_path):
    source = tmp_path / "source.db"
    store = Store(tmp_path / "samp_define.db", source, tmp_path)
    store.replace_source_rows("meter", [{"row_key": "A", "values": {"voltage": 220.5}}])
    payload = {"name": "电表", "source_table": "meter", "fields": ["voltage"], "interval_seconds": 0}
    definition = store.upsert_definition(payload)
    old_time = calendar.timegm((2025, 12, 31, 23, 59, 59))
    new_time = old_time + 1
    store.run_sample(definition["id"], old_time)
    current = store.run_sample(definition["id"], new_time)

    store.replace_source_rows("meter", [{"row_key": "A", "values": {"电流": 1.5, "voltage": 221}}])
    store.upsert_definition({**payload, "fields": ["电流"]}, definition["id"])
    store.run_sample(definition["id"], new_time)

    with closing(sqlite3.connect(source)) as db:
        assert embedded_columns(db, "meter")[-1] == ("电流", "double", 0)
    with closing(sqlite3.connect(current["database"])) as db:
        assert embedded_columns(db, current["table"])[-2:] == [
            ("voltage", "double", 0), ("电流", "double", 0),
        ]
        assert db.execute(f'SELECT voltage, 电流 FROM "{current["table"]}"').fetchall() == [(220.5, 1.5)]
    rows = store.query_samples(definition["id"], old_time, new_time)["rows"]
    assert [row["电流"] for row in rows] == [None, 1.5]


def test_source_import_rolls_back_schema_and_registry_on_failed_write(tmp_path):
    source = tmp_path / "source.db"
    store = Store(tmp_path / "samp_define.db", source, tmp_path)
    store.replace_source_rows("meter", [{"row_key": "A", "values": {"voltage": 220.5}}])
    with closing(sqlite3.connect(source)) as db, db:
        db.execute("CREATE TRIGGER reject_import BEFORE INSERT ON meter BEGIN SELECT RAISE(ABORT, 'rejected'); END")

    with pytest.raises(sqlite3.IntegrityError, match="rejected"):
        store.replace_source_rows("meter", [{"row_key": "A", "values": {"電流": 1.5}}])

    with closing(sqlite3.connect(source)) as db:
        assert [row[1] for row in db.execute("PRAGMA table_info(meter)")] == ["row_key", "voltage"]
        assert embedded_columns(db, "meter") == [("row_key", "str", 1), ("voltage", "double", 0)]


def test_primary_key_filter_and_selected_columns(tmp_path):
    definition_db = tmp_path / "samp_define.db"
    source_db = tmp_path / "source.db"
    with sqlite3.connect(source_db) as conn:
        conn.execute("CREATE TABLE meter (id INTEGER PRIMARY KEY, voltage REAL, status INTEGER, note TEXT)")
        conn.executemany("INSERT INTO meter(id,voltage,status,note) VALUES(?,?,?,?)", [(7, 220.1, 1, "keep"), (8, 221.2, 0, "skip")])
    store = Store(definition_db, source_db, tmp_path / "results")
    definition = store.upsert_definition({"name": "meter_primary", "source_database": str(source_db), "source_table": "meter", "fields": ["voltage"], "filter": "status=1", "interval_seconds": 0})
    result = store.run_sample(definition["id"], calendar.timegm((2026, 2, 1, 0, 0, 0)))
    assert result["rows_written"] == 1
    rows = store.query_samples(definition["id"], result["sampled_at"] - 1, result["sampled_at"] + 1)
    assert rows["rows"] == [{"sample_time": result["sampled_at"], "row_key": "7", "voltage": 220.1}]


def test_query_crosses_year_and_rejects_unknown_field(tmp_path):
    source_db = tmp_path / "source.db"
    store = Store(tmp_path / "samp_define.db", source_db, tmp_path / "results")
    store.replace_source_rows("meter", [{"row_key": "A", "values": {"voltage": 220.5}}], source_db)
    definition = store.upsert_definition({"name": "cross_year", "source_database": str(source_db), "source_table": "meter", "fields": ["voltage"], "interval_seconds": 0})
    first = store.run_sample(definition["id"], calendar.timegm((2025, 12, 31, 23, 59, 59)))
    second = store.run_sample(definition["id"], calendar.timegm((2026, 1, 1, 0, 0, 1)))
    result = store.query_samples(definition["id"], first["sampled_at"], second["sampled_at"])
    assert len(result["rows"]) == 2
    assert set(result["tables"]) == {"samp_cross_year_2025", "samp_cross_year_2026"}
    with pytest.raises(ValueError, match="查询字段"):
        store.query_samples(definition["id"], first["sampled_at"], second["sampled_at"], ["unknown"])


def test_query_pagination_crosses_year_without_stalling(tmp_path):
    source_db = tmp_path / "source.db"
    store = Store(tmp_path / "samp_define.db", source_db, tmp_path / "results")
    store.replace_source_rows("meter", [{"row_key": "A", "values": {"voltage": 220.5}}], source_db)
    definition = store.upsert_definition({"name": "paged", "source_database": str(source_db), "source_table": "meter", "fields": ["voltage"], "interval_seconds": 0})
    for sampled_at in (
        calendar.timegm((2025, 12, 31, 23, 59, 58)),
        calendar.timegm((2025, 12, 31, 23, 59, 59)),
        calendar.timegm((2026, 1, 1, 0, 0, 0)),
    ):
        store.run_sample(definition["id"], sampled_at)
    start = calendar.timegm((2025, 1, 1, 0, 0, 0))
    end = calendar.timegm((2026, 12, 31, 23, 59, 59))
    first = store.query_samples(definition["id"], start, end, ["voltage"], limit=2, offset=0)
    second = store.query_samples(definition["id"], start, end, ["voltage"], limit=2, offset=2)
    assert first["total_rows"] == 3
    assert len(first["rows"]) == 2
    assert len(second["rows"]) == 1
    assert second["rows"][0]["sample_time"] == calendar.timegm((2026, 1, 1, 0, 0, 0))


def test_status_counts_only_result_databases(tmp_path):
    root = tmp_path / "sqlite"
    root.mkdir()
    store = Store(root / "samp_define.db", root / "source.db", root)
    assert store.status()["result_databases"] == 0
    (root / "samp_point_2026.db").touch()
    assert store.status()["result_databases"] == 1


def test_composite_primary_key_is_preserved(tmp_path):
    source_db = tmp_path / "source.db"
    with sqlite3.connect(source_db) as conn:
        conn.execute("CREATE TABLE meter (site TEXT, channel INTEGER, value REAL, PRIMARY KEY(site, channel)) WITHOUT ROWID")
        conn.executemany("INSERT INTO meter VALUES(?,?,?)", [("north", 1, 10.0), ("north", 2, 20.0)])
    store = Store(tmp_path / "samp_define.db", source_db, tmp_path / "results")
    definition = store.upsert_definition({"name": "composite", "source_database": str(source_db), "source_table": "meter", "fields": ["value"], "interval_seconds": 0})
    result = store.run_sample(definition["id"], calendar.timegm((2026, 3, 1, 0, 0, 0)))
    rows = store.query_samples(definition["id"], result["sampled_at"], result["sampled_at"])
    assert [row["row_key"] for row in rows["rows"]] == ["north|1", "north|2"]


def test_web_api_definition_sample_and_query_flow(tmp_path):
    source_db = tmp_path / "source.db"
    with sqlite3.connect(source_db) as conn:
        conn.execute("CREATE TABLE meter (id INTEGER PRIMARY KEY, voltage REAL)")
        conn.execute("INSERT INTO meter VALUES(1, 220.5)")
    app = create_app(tmp_path / "samp_define.db", source_db, tmp_path / "results")
    with TestClient(app) as client:
        inspect = client.get("/api/source/inspect", params={"source_database": str(source_db), "source_table": "meter"})
        assert inspect.status_code == 200
        definition = client.post("/api/definitions", json={"name": "api_meter", "source_database": str(source_db), "source_table": "meter", "fields": ["voltage"], "interval_seconds": 0}).json()
        sampled = client.post(f"/api/sample/{definition['id']}").json()
        query = client.get(f"/api/query/{definition['id']}", params={"start": sampled["sampled_at"] - 1, "end": sampled["sampled_at"] + 1, "fields": "voltage"})
        assert query.status_code == 200
        assert query.json()["rows"][0]["voltage"] == 220.5
        assert client.get("/api/health").json()["result_databases"] == 1
        assert client.get(f"/api/query/{definition['id']}", params={"start": 0, "end": 1, "fields": "missing"}).status_code == 400


def test_web_api_query_pagination_metadata(tmp_path):
    source_db = tmp_path / "source.db"
    with sqlite3.connect(source_db) as conn:
        conn.execute("CREATE TABLE meter (id INTEGER PRIMARY KEY, voltage REAL)")
        conn.executemany("INSERT INTO meter VALUES (?, ?)", [(1, 220.1), (2, 220.2), (3, 220.3)])
    app = create_app(tmp_path / "samp_define.db", source_db, tmp_path / "results")
    with TestClient(app) as client:
        definition = client.post("/api/definitions", json={"name": "api_paged", "source_database": str(source_db), "source_table": "meter", "fields": ["voltage"], "interval_seconds": 0}).json()
        sampled = client.post(f"/api/sample/{definition['id']}").json()
        result = client.get(f"/api/query/{definition['id']}", params={"start": sampled["sampled_at"], "end": sampled["sampled_at"], "fields": "voltage", "limit": 2, "offset": 1})
        assert result.status_code == 200
        body = result.json()
        assert body["total_rows"] == 3
        assert body["limit"] == 2 and body["offset"] == 1
        assert len(body["rows"]) == 2


def test_web_api_batch_sample_enabled_definitions(tmp_path):
    source_db = tmp_path / "source.db"
    with sqlite3.connect(source_db) as conn:
        conn.execute("CREATE TABLE meter (id INTEGER PRIMARY KEY, voltage REAL)")
        conn.execute("INSERT INTO meter VALUES (1, 220.5)")
    app = create_app(tmp_path / "samp_define.db", source_db, tmp_path / "results")
    with TestClient(app) as client:
        enabled = client.post("/api/definitions", json={"name": "enabled_point", "source_database": str(source_db), "source_table": "meter", "fields": ["voltage"], "interval_seconds": 0, "enabled": True}).json()
        client.post("/api/definitions", json={"name": "disabled_point", "source_database": str(source_db), "source_table": "meter", "fields": ["voltage"], "interval_seconds": 0, "enabled": False})
        result = client.post("/api/sample/all")
        assert result.status_code == 200
        body = result.json()
        assert body["requested"] == 1
        assert [item["samp_id"] for item in body["completed"]] == [enabled["id"]]
        assert body["failed"] == []


def test_web_pages_are_separated(tmp_path):
    app = create_app(tmp_path / "samp_define.db", tmp_path / "source.db", tmp_path / "results")
    with TestClient(app) as client:
        root = client.get("/", follow_redirects=False)
        assert root.status_code == 307
        assert root.headers["location"] == "/dashboard"
        assert client.get("/storage", follow_redirects=False).headers["location"] == "/runtime#storage"
        assert "SAMP 智能采样监控大屏" in client.get("/dashboard").text
        assert "采样定义" in client.get("/definitions").text
        assert "运行监控" in client.get("/runtime").text
        assert "采样查询" in client.get("/query").text
        for asset in (
            "/static/samp.css",
            "/static/dashboard.css",
            "/static/i18n.js",
            "/static/common.js",
            "/static/chart.js",
            "/static/dashboard.js",
            "/static/definitions.js",
            "/static/runtime.js",
            "/static/query.js",
        ):
            assert client.get(asset).status_code == 200


def test_source_column_types_and_extended_filters_are_preserved(tmp_path):
    source_db = tmp_path / "source.db"
    with sqlite3.connect(source_db) as conn:
        conn.execute(
            "CREATE TABLE device (id INTEGER PRIMARY KEY, voltage REAL, status REAL, code INTEGER, label TEXT)"
        )
        conn.executemany(
            "INSERT INTO device VALUES (?,?,?,?,?)",
            [
                (1, 220.5, 1.0, 10, "ok"),
                (2, 185.0, 1.0, 20, "low"),
                (3, 230.0, 0.0, 30, "off"),
            ],
        )
    store = Store(tmp_path / "samp_define.db", source_db, tmp_path / "results")
    # 过滤条件测试 REAL 值 1.0 与整数写法 status=1 的兼容性，以及 >= 和 IN
    preview = store.inspect_source(source_db, "device", filter_expr="status=1 and voltage>=200 and code in (10, 20)")
    assert preview["total_rows"] == 3
    assert preview["matched_rows"] == 1
    assert preview["field_types"]["code"] == "INTEGER"
    assert preview["field_types"]["label"] == "TEXT"

    definition = store.upsert_definition(
        {
            "name": "typed_dev",
            "source_database": str(source_db),
            "source_table": "device",
            "fields": ["voltage", "code", "label"],
            "filter": "status=1 and voltage>=200 and label != 'off'",
            "interval_seconds": 0,
        }
    )
    sampled = store.run_sample(definition["id"], calendar.timegm((2026, 5, 1, 0, 0, 0)))
    assert sampled["rows_written"] == 1
    with closing(sqlite3.connect(sampled["database"])) as db:
        assert embedded_columns(db, sampled["table"]) == [
            ("sample_time", "int", 1),
            ("row_key", "str", 1),
            ("voltage", "double", 0),
            ("code", "int", 0),
            ("label", "str", 0),
        ]


def test_query_keys_series_desc_order_and_storage_cleanup(tmp_path):
    source_db = tmp_path / "source.db"
    result_dir = tmp_path / "results"
    store = Store(tmp_path / "samp_define.db", source_db, result_dir)
    definition = store.upsert_definition(
        {"name": "bus_a", "source_database": str(source_db), "source_table": "meter", "fields": ["voltage"], "interval_seconds": 0}
    )
    base = calendar.timegm((2026, 6, 1, 0, 0, 0))
    for i in range(4):
        store.replace_source_rows(
            "meter",
            [
                {"row_key": "K1", "values": {"voltage": 220.0 + i}},
                {"row_key": "K2", "values": {"voltage": 210.0 + i * 2}},
            ],
            source_db,
        )
        store.run_sample(definition["id"], base + i * 60)

    # 非结果库命名的备份文件不应计入 result_databases
    (result_dir / "samp_define_bak.db").touch()
    assert store.summary()["result_databases"] == 1

    keys = store.query_keys(definition["id"], base, base + 300)
    assert keys["keys"] == ["K1", "K2"]

    desc_res = store.query_samples(definition["id"], base, base + 300, ["voltage"], limit=2, offset=0, row_keys=["K1"], order="desc")
    assert desc_res["total_rows"] == 4
    assert [row["voltage"] for row in desc_res["rows"]] == [223.0, 222.0]

    series = store.query_series(definition["id"], base, base + 300, ["voltage"], row_keys=["K1"], bucket_seconds=120, agg="avg")
    assert len(series["series"]) == 1
    assert series["series"][0]["row_key"] == "K1"
    assert series["series"][0]["stats"]["voltage"]["max"] >= 222.0

    # 删除定义后，结果库应识别为孤儿库并可安全删除
    store.delete_definition(definition["id"])
    dbs = store.list_result_databases()
    assert len(dbs) == 1
    assert dbs[0]["is_orphan"] is True
    assert dbs[0]["row_count"] == 8
    assert store.delete_result_database(dbs[0]["filename"]) is True
    assert store.list_result_databases() == []
    with pytest.raises(ValueError):
        store.delete_result_database("../samp_define.db")


def test_web_api_new_endpoints_series_export_batch_and_storage(tmp_path):
    source_db = tmp_path / "source.db"
    result_dir = tmp_path / "results"
    with sqlite3.connect(source_db) as conn:
        conn.execute("CREATE TABLE meter (id INTEGER PRIMARY KEY, voltage REAL, status INTEGER)")
        conn.executemany("INSERT INTO meter VALUES (?,?,?)", [(1, 220.5, 1), (2, 225.0, 1)])
    app = create_app(tmp_path / "samp_define.db", source_db, result_dir, enable_scheduler=False)
    with TestClient(app) as client:
        cfg = client.get("/api/config")
        assert cfg.status_code == 200
        assert cfg.json()["scheduler_enabled"] is False
        assert client.get("/api/source/databases").status_code == 200

        d1 = client.post(
            "/api/definitions",
            json={"name": "p1", "source_database": str(source_db), "source_table": "meter", "fields": ["voltage"], "interval_seconds": 60, "enabled": True},
        ).json()
        d2 = client.post(
            "/api/definitions",
            json={"name": "p2", "source_database": str(source_db), "source_table": "meter", "fields": ["voltage"], "interval_seconds": 0, "enabled": False},
        ).json()

        batch = client.post("/api/definitions/batch-enable", json={"ids": [d1["id"], d2["id"]], "enabled": True})
        assert batch.status_code == 200 and batch.json()["updated"] == 2

        sampled = client.post(f"/api/sample/{d1['id']}").json()
        ts = sampled["sampled_at"]

        assert client.get(f"/api/query/{d1['id']}/keys", params={"start": ts - 1, "end": ts + 1}).json()["keys"] == ["1", "2"]
        series_resp = client.get(f"/api/query/{d1['id']}/series", params={"start": ts - 1, "end": ts + 1, "fields": "voltage", "agg": "raw"})
        assert series_resp.status_code == 200 and len(series_resp.json()["series"]) == 2

        csv_resp = client.get(f"/api/query/{d1['id']}/export", params={"start": ts - 1, "end": ts + 1, "fields": "voltage"})
        assert csv_resp.status_code == 200
        assert "sample_time,row_key,voltage" in csv_resp.text

        status_resp = client.get("/api/status").json()
        p1_item = next(item for item in status_resp["items"] if item["id"] == d1["id"])
        assert p1_item["last_status"] == "ok"
        assert p1_item["last_rows_written"] == 2
        assert len(client.get("/api/runtime/logs").json()["logs"]) >= 1

        storage = client.get("/api/storage/databases").json()
        assert storage["total"] == 1
        del_resp = client.delete(f"/api/storage/databases/{storage['items'][0]['filename']}")
        assert del_resp.status_code == 200 and del_resp.json()["ok"] is True


def test_series_last_in_sql_raw_truncation_and_meta_cache(tmp_path):
    source_db = tmp_path / "source.db"
    result_dir = tmp_path / "results"
    store = Store(tmp_path / "samp_define.db", source_db, result_dir)
    definition = store.upsert_definition(
        {"name": "series_dev", "source_database": str(source_db), "source_table": "meter", "fields": ["voltage"], "interval_seconds": 0}
    )
    base = calendar.timegm((2026, 7, 1, 0, 0, 0))
    for i in range(120):
        store.replace_source_rows("meter", [{"row_key": "A", "values": {"voltage": 200.0 + i}}], source_db)
        store.run_sample(definition["id"], base + i * 10)

    # 库内 GROUP BY last 模式应准确拿到桶内最后一条记录
    last_res = store.query_series(definition["id"], base, base + 1200, ["voltage"], bucket_seconds=600, agg="last")
    assert last_res["truncated"] is False
    assert len(last_res["series"]) == 1
    assert last_res["series"][0]["values"]["voltage"][-1] == 319.0

    # raw 模式触发 max_raw_points 保护并标记 truncated=True
    raw_res = store.query_series(definition["id"], base, base + 1200, ["voltage"], agg="raw", max_raw_points=100)
    assert raw_res["truncated"] is True
    assert len(raw_res["series"][0]["times"]) == 100

    # 元数据缓存命中验证
    first_meta = store.runtime_status(definition["id"])
    assert first_meta["total_rows"] == 120
    assert len(store._result_meta_cache) == 1
    second_meta = store.runtime_status(definition["id"])
    assert second_meta["total_rows"] == 120


def test_rename_migrates_result_dbs_and_json_import_export(tmp_path):
    source_db = tmp_path / "source.db"
    result_dir = tmp_path / "results"
    store = Store(tmp_path / "samp_define.db", source_db, result_dir)
    store.replace_source_rows("meter", [{"row_key": "R1", "values": {"voltage": 221.5}}], source_db)
    d = store.upsert_definition(
        {"name": "old_meter", "source_database": str(source_db), "source_table": "meter", "fields": ["voltage"], "interval_seconds": 60}
    )
    ts = calendar.timegm((2026, 8, 1, 0, 0, 0))
    store.run_sample(d["id"], ts)

    updated = store.upsert_definition(
        {"name": "new_meter", "source_database": str(source_db), "source_table": "meter", "fields": ["voltage"], "interval_seconds": 60},
        d["id"],
        rename_results=True,
    )
    assert updated["migrated_results"] == ["samp_new_meter_2026.db"]
    assert not (result_dir / "samp_old_meter_2026.db").exists()
    assert (result_dir / "samp_new_meter_2026.db").exists()
    # 迁移后可直接查到旧数据且 RTDB 表名同步更新
    q = store.query_samples(d["id"], ts - 1, ts + 1)
    assert len(q["rows"]) == 1 and q["rows"][0]["voltage"] == 221.5
    with closing(sqlite3.connect(result_dir / "samp_new_meter_2026.db")) as db:
        assert embedded_columns(db, "samp_new_meter_2026")[-1] == ("voltage", "double", 0)

    exported = store.export_definitions()
    assert exported["count"] == 1
    # skip 模式跳过同名
    res_skip = store.import_definitions(exported["items"], mode="skip")
    assert res_skip == {"created": 0, "updated": 0, "skipped": 1, "errors": []}
    # overwrite 模式更新同名并新增新点
    items = [
        {**exported["items"][0], "interval_seconds": 120},
        {**exported["items"][0], "name": "extra_meter", "interval_seconds": 30},
    ]
    res_ow = store.import_definitions(items, mode="overwrite")
    assert res_ow == {"created": 1, "updated": 1, "skipped": 0, "errors": []}


def test_cross_process_runtime_store_and_scheduler_lease(tmp_path):
    from samp.scheduler import SamplingScheduler

    source_db = tmp_path / "source.db"
    def_db = tmp_path / "samp_define.db"
    res_dir = tmp_path / "results"
    store = Store(def_db, source_db, res_dir)
    store.replace_source_rows("meter", [{"row_key": "A", "values": {"voltage": 220.0}}], source_db)
    d = store.upsert_definition(
        {"name": "lease_pt", "source_database": str(source_db), "source_table": "meter", "fields": ["voltage"], "interval_seconds": 60}
    )

    # 模拟独立进程执行采样并持有调度租约
    standalone = SamplingScheduler(store, mode="standalone")
    standalone._pid = 10001
    assert standalone.tick(force_once=True) is True

    # 另一进程尝试抢占应被拦截，防止重复采样
    rival = SamplingScheduler(store, mode="web")
    rival._pid = 20002
    assert rival.tick(force_once=False) is False

    # Web 禁用内嵌调度器时仍可通过持久化 RuntimeStore 看到独立进程的状态和日志
    app = create_app(def_db, source_db, res_dir, enable_scheduler=False)
    with TestClient(app) as client:
        st = client.get("/api/status").json()
        assert st["scheduler"]["mode"] == "standalone"
        assert st["scheduler"]["sampled"] >= 1
        item = next(i for i in st["items"] if i["id"] == d["id"])
        assert item["last_status"] == "ok"
        assert len(client.get("/api/runtime/logs").json()["logs"]) >= 1

        # 同时验证定义导出/导入 API
        exp = client.get("/api/definitions/export").json()
        imp = client.post("/api/definitions/import", json={"items": exp["items"], "mode": "skip"}).json()
        assert imp["skipped"] == 1


def test_source_tables_summary_rtdb_labels_and_sample_values(tmp_path):
    source_db = tmp_path / "source.db"
    with sqlite3.connect(source_db) as conn:
        conn.execute("CREATE TABLE bus (id INTEGER PRIMARY KEY, ua REAL, remark TEXT, status INTEGER)")
        conn.executemany(
            "INSERT INTO bus VALUES (?,?,?,?)",
            [(1, 220.5, "北站", 1), (2, 221.0, "南站", 0), (3, 219.8, "北站", 1)],
        )
        conn.execute("CREATE TABLE rtdb_schema_tables (table_name TEXT PRIMARY KEY, chn_name TEXT)")
        conn.execute("INSERT INTO rtdb_schema_tables VALUES ('bus', '母线表')")
        conn.execute("CREATE TABLE rtdb_schema_columns (table_name TEXT, eng_name TEXT, chn_name TEXT)")
        conn.executemany(
            "INSERT INTO rtdb_schema_columns VALUES (?,?,?)",
            [("bus", "ua", "A相电压"), ("bus", "status", "运行状态")],
        )

    app = create_app(tmp_path / "samp_define.db", source_db, tmp_path / "results", enable_scheduler=False)
    with TestClient(app) as client:
        summary = client.get("/api/source/tables/summary", params={"source_database": str(source_db)})
        assert summary.status_code == 200
        tables = summary.json()["tables"]
        assert len(tables) == 1
        bus = tables[0]
        assert bus["table"] == "bus"
        assert bus["chn_name"] == "母线表"
        assert bus["row_count"] == 3
        assert bus["numeric_fields"] == ["id", "ua", "status"]
        assert bus["field_labels"] == {"ua": "A相电压", "status": "运行状态"}
        assert bus["existing_definitions"] == []

        inspect = client.get("/api/source/inspect", params={"source_database": str(source_db), "source_table": "bus"}).json()
        assert inspect["field_labels"]["ua"] == "A相电压"
        assert set(inspect["sample_values"]["remark"]) == {"北站", "南站"}
        assert set(inspect["sample_values"]["status"]) == {0, 1}


def test_root_dir_and_relative_paths_across_store_and_api(tmp_path):
    root = tmp_path / "workspace"
    sub_dir = root / "realtime"
    sub_dir.mkdir(parents=True)
    src_db = sub_dir / "meter.db"
    with sqlite3.connect(src_db) as conn:
        conn.execute("CREATE TABLE feeder (id INTEGER PRIMARY KEY, power REAL)")
        conn.execute("INSERT INTO feeder VALUES (1, 128.5)")

    app = create_app(
        definition_db="samp/samp_define.db",
        source_db="realtime/meter.db",
        result_dir="samp",
        enable_scheduler=False,
        root_dir=root,
    )
    with TestClient(app) as client:
        cfg = client.get("/api/config").json()
        assert cfg["root_dir"] == root.resolve().as_posix()
        assert cfg["default_source_db"] == "realtime/meter.db"
        assert cfg["sqlite_dir"] == "samp"
        assert "realtime/meter.db" in cfg["source_databases"]

        # 即使提交绝对路径，入库后也自动规范化为相对路径
        created = client.post(
            "/api/definitions",
            json={
                "name": "rel_feeder",
                "source_database": str(src_db),
                "source_table": "feeder",
                "fields": ["power"],
                "interval_seconds": 0,
            },
        ).json()
        assert created["source_database"] == "realtime/meter.db"

        sampled = client.post(f"/api/sample/{created['id']}").json()
        assert sampled["rows_written"] == 1
        assert sampled["relative_path"].startswith("samp/samp_rel_feeder_")

        # 使用相对路径可直接预览与查询
        insp = client.get(
            "/api/source/inspect",
            params={"source_database": "realtime/meter.db", "source_table": "feeder"},
        ).json()
        assert insp["source_database"] == "realtime/meter.db"
        assert insp["total_rows"] == 1


def test_custom_target_dir_template_single_db_migration_and_delete(tmp_path):
    root = tmp_path / "workspace"
    (root / "src").mkdir(parents=True)
    src_db = root / "src" / "grid.db"
    with sqlite3.connect(src_db) as conn:
        conn.execute("CREATE TABLE line (id INTEGER PRIMARY KEY, p REAL, q REAL)")
        conn.execute("INSERT INTO line VALUES (1, 101.5, 22.3)")

    app = create_app(
        definition_db="samp/samp_define.db",
        source_db="src/grid.db",
        result_dir="samp",
        enable_scheduler=False,
        root_dir=root,
    )
    store = app.state.store
    t_2025 = calendar.timegm((2025, 12, 31, 23, 59, 0, 0, 0, 0))
    t_2026 = calendar.timegm((2026, 1, 1, 0, 1, 0, 0, 0, 0))

    with TestClient(app) as client:
        # 1. 自定义目录 + 前缀（按年分库）
        d1 = client.post(
            "/api/definitions",
            json={
                "name": "line_a",
                "source_database": "src/grid.db",
                "source_table": "line",
                "target_dir": "archive/grid",
                "target_name": "grid_a",
                "fields": ["p"],
                "interval_seconds": 0,
            },
        )
        assert d1.status_code == 200, d1.text
        d1_data = d1.json()
        assert d1_data["target_dir"] == "archive/grid"
        assert d1_data["target_name"] == "grid_a"
        assert d1_data["target_preview"] == "archive/grid/grid_a_{year}.db"

        res1 = store.run_sample(d1_data["id"], t_2026)
        assert res1["relative_path"] == "archive/grid/grid_a_2026.db"
        assert (root / "archive/grid/grid_a_2026.db").is_file()

        # 2. 自定义含 {year} 模板
        d2 = client.post(
            "/api/definitions",
            json={
                "name": "line_b",
                "source_database": "src/grid.db",
                "source_table": "line",
                "target_dir": "archive/tpl",
                "target_name": "plant_{year}_his.db",
                "fields": ["p"],
                "interval_seconds": 0,
            },
        )
        assert d2.status_code == 200, d2.text
        res2 = store.run_sample(d2.json()["id"], t_2026)
        assert res2["relative_path"] == "archive/tpl/plant_2026_his.db"

        # 3. 单库模式（不分年，跨年写入同一文件且查询无重复）
        d3 = client.post(
            "/api/definitions",
            json={
                "name": "line_single",
                "source_database": "src/grid.db",
                "source_table": "line",
                "target_dir": "archive/single",
                "target_name": "station_all.db",
                "fields": ["p", "q"],
                "interval_seconds": 0,
            },
        )
        assert d3.status_code == 200, d3.text
        d3_id = d3.json()["id"]
        assert store.run_sample(d3_id, t_2025)["relative_path"] == "archive/single/station_all.db"
        assert store.run_sample(d3_id, t_2026)["relative_path"] == "archive/single/station_all.db"
        q3 = client.get(f"/api/query/{d3_id}", params={"start": t_2025 - 60, "end": t_2026 + 60}).json()
        assert q3["total_rows"] == 2
        assert q3["tables"] == ["station_all"]

        # 4. 目标库冲突检测
        dup = client.post(
            "/api/definitions",
            json={
                "name": "line_conflict",
                "source_database": "src/grid.db",
                "source_table": "line",
                "target_dir": "archive/single",
                "target_name": "station_all.db",
                "fields": ["p"],
                "interval_seconds": 0,
            },
        )
        assert dup.status_code == 400

        # 5. 修改 target_dir / target_name 并同步迁移已有结果库与 RTDB 登记
        upd = client.put(
            f"/api/definitions/{d1_data['id']}",
            json={
                "name": "line_a",
                "source_database": "src/grid.db",
                "source_table": "line",
                "target_dir": "archive/grid_v2",
                "target_name": "grid_new",
                "fields": ["p"],
                "interval_seconds": 0,
                "rename_results": True,
            },
        )
        assert upd.status_code == 200, upd.text
        assert upd.json()["migrated_results"] == ["grid_new_2026.db"]
        new_db = root / "archive/grid_v2/grid_new_2026.db"
        assert new_db.is_file()
        assert not (root / "archive/grid/grid_a_2026.db").exists()
        with closing(sqlite3.connect(new_db)) as conn:
            tables = [r[0] for r in conn.execute("SELECT table_name FROM rtdb_schema_tables").fetchall()]
            assert tables == ["grid_new_2026"]

        # 6. 结果库列表包含自定义子目录相对路径，且支持按相对路径安全删除
        dbs = client.get("/api/storage/databases").json()
        paths = {it["path"]: it for it in dbs["items"]}
        assert "archive/grid_v2/grid_new_2026.db" in paths
        assert "archive/single/station_all.db" in paths
        assert paths["archive/single/station_all.db"]["year"] is None

        del_res = client.delete("/api/storage/databases/archive/grid_v2/grid_new_2026.db")
        assert del_res.status_code == 200
        assert not new_db.exists()


def test_multi_item_single_db_multi_table_crud_and_query(tmp_path):
    root = tmp_path / "workspace"
    (root / "rt").mkdir(parents=True)
    src1 = root / "rt" / "substation.db"
    src2 = root / "rt" / "env.db"
    with sqlite3.connect(src1) as conn:
        conn.execute("CREATE TABLE meter (id INTEGER PRIMARY KEY, ua REAL, ia REAL, status INTEGER)")
        conn.execute("INSERT INTO meter VALUES (1, 220.5, 12.1, 1), (2, 219.8, 11.4, 0)")
        conn.execute("CREATE TABLE inverter (dev TEXT PRIMARY KEY, kw REAL, temp REAL, flag INTEGER)")
        conn.execute("INSERT INTO inverter VALUES ('inv1', 88.2, 42.5, 1), ('inv2', 75.0, 39.0, 0)")
    with sqlite3.connect(src2) as conn:
        conn.execute("CREATE TABLE weather (site TEXT PRIMARY KEY, humidity REAL)")
        conn.execute("INSERT INTO weather VALUES ('north', 55.2)")

    app = create_app(
        definition_db="samp/samp_define.db",
        source_db="rt/substation.db",
        result_dir="samp",
        enable_scheduler=False,
        root_dir=root,
    )
    store = app.state.store
    ts = calendar.timegm((2026, 6, 15, 10, 0, 0, 0, 0, 0))

    with TestClient(app) as client:
        # 1. 创建同一采样点同时采集 meter(默认主表) + inverter(独立表)
        created = client.post(
            "/api/definitions",
            json={
                "name": "station_a",
                "interval_seconds": 0,
                "items": [
                    {
                        "source_database": "rt/substation.db",
                        "source_table": "meter",
                        "target_table": "",
                        "fields": ["ua", "ia"],
                        "filter": "status=1",
                    },
                    {
                        "source_database": "rt/substation.db",
                        "source_table": "inverter",
                        "target_table": "inverter",
                        "fields": ["kw"],
                        "filter": "",
                    },
                ],
            },
        )
        assert created.status_code == 200, created.text
        d = created.json()
        samp_id = d["id"]
        assert d["item_count"] == 2
        assert [it["item_id"] for it in d["items"]] == ["i1", "i2"]

        # 2. 一次采样写入同一 .db 的两张表，并全部同步 RTDB 结构表
        res = store.run_sample(samp_id, ts)
        assert res["relative_path"] == "samp/samp_station_a_2026.db"
        assert res["rows_written"] == 3  # meter 命中 1 行 + inverter 2 行
        assert res["tables"] == ["samp_station_a_2026", "inverter"]
        db_file = root / "samp/samp_station_a_2026.db"
        with closing(sqlite3.connect(db_file)) as conn:
            reg_tables = {r[0] for r in conn.execute("SELECT table_name FROM rtdb_schema_tables").fetchall()}
            assert reg_tables == {"samp_station_a_2026", "inverter"}

        # 3. 针对已定义采样点追加第 3 条采集项（跨另一源库 rt/env.db）
        added = client.post(
            f"/api/definitions/{samp_id}/items",
            json={
                "source_database": "rt/env.db",
                "source_table": "weather",
                "target_table": "env_log",
                "fields": ["humidity"],
                "filter": "",
            },
        )
        assert added.status_code == 200, added.text
        assert added.json()["item_count"] == 3
        third_id = added.json()["items"][2]["item_id"]

        # 4. 修改第 2 条采集项：增加 temp 字段并加过滤 flag=1
        updated = client.put(
            f"/api/definitions/{samp_id}/items/i2",
            json={
                "source_database": "rt/substation.db",
                "source_table": "inverter",
                "target_table": "inverter",
                "fields": ["kw", "temp"],
                "filter": "flag=1",
            },
        )
        assert updated.status_code == 200, updated.text
        res2 = store.run_sample(samp_id, ts + 60)
        assert res2["tables"] == ["samp_station_a_2026", "inverter", "env_log"]
        assert res2["rows_written"] == 3  # meter 1 + inverter(flag=1) 1 + weather 1

        # 5. 按 item_id 独立查询表、曲线、row_key 与 CSV 导出
        q_i1 = client.get(f"/api/query/{samp_id}", params={"start": ts - 10, "end": ts + 120, "item_id": "i1"}).json()
        assert q_i1["columns"] == ["sample_time", "row_key", "ua", "ia"]
        assert q_i1["total_rows"] == 2

        q_i2 = client.get(f"/api/query/{samp_id}", params={"start": ts - 10, "end": ts + 120, "item_id": "i2"}).json()
        assert q_i2["columns"] == ["sample_time", "row_key", "kw", "temp"]
        assert q_i2["total_rows"] == 3  # ts 时 2 行 + ts+60 时 1 行
        assert any(r["temp"] == 42.5 for r in q_i2["rows"])

        s_i3 = client.get(
            f"/api/query/{samp_id}/series",
            params={"start": ts - 10, "end": ts + 120, "item_id": third_id},
        ).json()
        assert s_i3["fields"] == ["humidity"]
        assert s_i3["row_keys"] == ["north"]

        csv_i3 = client.get(
            f"/api/query/{samp_id}/export",
            params={"start": ts - 10, "end": ts + 120, "item_id": third_id},
        )
        assert csv_i3.status_code == 200
        assert "humidity" in csv_i3.text and "55.2" in csv_i3.text

        # 结果库元数据汇总全部 3 张业务表
        storage = client.get("/api/storage/databases").json()
        entry = next(it for it in storage["items"] if it["filename"] == "samp_station_a_2026.db")
        assert entry["table_count"] == 3
        assert entry["row_count"] == 6  # 2 + 3 + 1

        # 6. 逐条删除采集项，删至最后 1 条时拦截返回 400
        del3 = client.delete(f"/api/definitions/{samp_id}/items/{third_id}")
        assert del3.status_code == 200
        assert del3.json()["item_count"] == 2

        del2 = client.delete(f"/api/definitions/{samp_id}/items/i2")
        assert del2.status_code == 200
        assert del2.json()["item_count"] == 1

        del1 = client.delete(f"/api/definitions/{samp_id}/items/i1")
        assert del1.status_code == 400


def test_multilevel_directory_scan_for_target_and_source_dropdowns(tmp_path):
    root = tmp_path / "workspace"
    deep_src = root / "rt" / "area1" / "station2"
    deep_src.mkdir(parents=True)
    (root / "archive" / "2026" / "grid").mkdir(parents=True)
    (root / ".hidden_dir").mkdir(parents=True)
    (root / "node_modules" / "pkg").mkdir(parents=True)
    db_file = deep_src / "scada.db"
    s3_file = deep_src / "legacy.sqlite3"
    with closing(sqlite3.connect(db_file)) as conn:
        conn.execute("CREATE TABLE bus (id INTEGER PRIMARY KEY, kv REAL)")
    with closing(sqlite3.connect(s3_file)) as conn:
        conn.execute("CREATE TABLE gen (id INTEGER PRIMARY KEY, mw REAL)")

    app = create_app(
        definition_db="samp/samp_define.db",
        source_db="source.db",
        result_dir="samp",
        enable_scheduler=False,
        root_dir=root,
    )
    with TestClient(app) as client:
        cfg = client.get("/api/config").json()
        dirs = cfg["directories"]
        assert "." in dirs
        assert "rt" in dirs
        assert "rt/area1" in dirs
        assert "rt/area1/station2" in dirs
        assert "archive/2026/grid" in dirs
        assert ".hidden_dir" not in dirs
        assert "node_modules" not in dirs
        # 磁盘上真实存在的深层 .db / .sqlite3 均被自动发现并排在不存在的默认 source.db 之前
        assert set(cfg["source_databases"][:2]) == {
            "rt/area1/station2/legacy.sqlite3",
            "rt/area1/station2/scada.db",
        }
        assert "archive/2026/grid" in cfg["target_dirs"]
        assert "rt/area1/station2" in cfg["target_dirs"]


def test_table_sample_wildcard_schema_evolution_and_snapshot_query(tmp_path):
    root = tmp_path / "workspace"
    (root / "rt").mkdir(parents=True)
    src_db = root / "rt" / "plant.db"
    with closing(sqlite3.connect(src_db)) as conn:
        conn.execute("CREATE TABLE bus (id INTEGER PRIMARY KEY, name TEXT, kv REAL, status INTEGER)")
        conn.execute("INSERT INTO bus VALUES (1, 'B1', 220.5, 1), (2, 'B2', 110.2, 0)")
        conn.execute("CREATE TABLE gen (id INTEGER PRIMARY KEY, unit TEXT, mw REAL, mvar REAL)")
        conn.execute("INSERT INTO gen VALUES (1, 'G1', 120.0, 15.5), (2, 'G2', 30.0, 4.0)")
        conn.commit()

    app = create_app(
        definition_db="samp/samp_define.db",
        source_db="rt/plant.db",
        result_dir="samp",
        enable_scheduler=False,
        root_dir=root,
    )
    store = app.state.store
    t1 = calendar.timegm((2026, 7, 1, 8, 0, 0, 0, 0, 0))
    t2 = t1 + 60

    with TestClient(app) as client:
        # 1. 每表独立整表采样：bus 用全表(*) + status=1，gen 手选 [unit, mw] + mw>=50
        res = client.post(
            "/api/table-sample",
            json={
                "source_database": "rt/plant.db",
                "target_dir": "samp",
                "target_mode": "per_table",
                "conflict_mode": "overwrite",
                "sample_now": False,
                "tables": [
                    {"source_table": "bus", "name": "bus_full", "fields": ["*"], "filter": "status=1", "interval_seconds": 0},
                    {"source_table": "gen", "name": "gen_sel", "fields": ["unit", "mw"], "filter": "mw>=50", "interval_seconds": 0},
                ],
            },
        )
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["created"] == 2
        defs = {d["samp_name"]: d for d in data["definitions"]}
        bus_id = defs["bus_full"]["id"]
        gen_id = defs["gen_sel"]["id"]
        assert defs["bus_full"]["fields"] == ["*"]

        # 2. 首次采样 + 源表动态新增列 freq 后再次采样，验证全表(*)自动补列
        r1 = store.run_sample(bus_id, t1)
        assert r1["rows_written"] == 1
        with closing(sqlite3.connect(src_db)) as conn:
            conn.execute("ALTER TABLE bus ADD COLUMN freq REAL")
            conn.execute("UPDATE bus SET freq=50.02 WHERE id=1")
            conn.commit()
        r2 = store.run_sample(bus_id, t2)
        assert r2["rows_written"] == 1
        assert "freq" in r2["item_results"][0]["fields"]

        # 3. 验证 /api/definitions/{id}/fields 自动展开真实列与数值列
        f_meta = client.get(f"/api/definitions/{bus_id}/fields").json()
        assert f_meta["is_wildcard"] is True
        assert f_meta["fields"] == ["id", "name", "kv", "status", "freq"]
        assert set(f_meta["numeric_fields"]) == {"id", "kv", "status", "freq"}

        # 4. 验证 /api/query/{id}/times 与按单快照时刻查询整表快照
        times_res = client.get(f"/api/query/{bus_id}/times", params={"start": t1 - 10, "end": t2 + 10}).json()
        assert times_res["times"] == [t2, t1]

        snap_q = client.get(f"/api/query/{bus_id}", params={"start": t2, "end": t2}).json()
        assert snap_q["total_rows"] == 1
        assert snap_q["rows"][0]["freq"] == 50.02
        assert snap_q["rows"][0]["name"] == "B1"

        # gen 手选字段与过滤验证
        store.run_sample(gen_id, t1)
        gen_q = client.get(f"/api/query/{gen_id}", params={"start": t1 - 10, "end": t1 + 10}).json()
        assert gen_q["columns"] == ["sample_time", "row_key", "unit", "mw"]
        assert gen_q["total_rows"] == 1
        assert gen_q["rows"][0]["unit"] == "G1"

        # 5. 合并同库模式（single_db）+ sample_now=True 立即整表采样
        bundle = client.post(
            "/api/table-sample",
            json={
                "source_database": "rt/plant.db",
                "target_dir": "archive/bundle",
                "target_mode": "single_db",
                "bundle_name": "plant_snap",
                "conflict_mode": "overwrite",
                "sample_now": True,
                "tables": [
                    {"source_table": "bus", "fields": ["*"], "filter": "", "interval_seconds": 0},
                    {"source_table": "gen", "fields": ["unit", "mw"], "filter": "mw>=50", "interval_seconds": 0},
                ],
            },
        )
        assert bundle.status_code == 200, bundle.text
        b_data = bundle.json()
        assert b_data["created"] == 1
        assert b_data["rows_written"] == 3  # bus 2 行 + gen 1 行
        assert len(b_data["sampled"]) == 1
        assert len(b_data["sampled"][0]["tables"]) == 2


def test_wal_batch_ops_scan_cache_and_storage_inspect_vacuum(tmp_path):
    """验证 WAL 日志模式、目录扫描缓存与强制刷新、批量采样/删除以及结果库在线透视与 VACUUM。"""
    src_db = tmp_path / "rt" / "grid.db"
    src_db.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(src_db)) as conn:
        conn.execute("CREATE TABLE line (id INTEGER PRIMARY KEY, name TEXT, mw REAL)")
        conn.executemany("INSERT INTO line VALUES (?, ?, ?)", [(1, "L1", 110.5), (2, "L2", 220.0)])
        conn.commit()

    app = create_app(
        definition_db=tmp_path / "samp" / "samp_def.db",
        source_db=src_db,
        result_dir=tmp_path / "samp",
        enable_scheduler=False,
        root_dir=tmp_path,
    )
    store = app.state.store

    # 1. 验证连接默认开启 WAL 模式
    with store._connect(store.definition_db) as conn:
        jm = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert str(jm).lower() == "wal"

    with TestClient(app) as client:
        # 2. 目录缓存命中与 refresh=1 强制重扫
        cfg1 = client.get("/api/config").json()
        assert "rt/grid.db" in cfg1["source_databases"]
        extra_dir = tmp_path / "fresh_dir"
        extra_dir.mkdir(parents=True, exist_ok=True)
        # 未 refresh 仍命中 TTL 缓存
        cfg_cached = client.get("/api/config").json()
        assert "fresh_dir" not in cfg_cached["directories"]
        # refresh=1 立即扫出新目录
        cfg_refreshed = client.get("/api/config?refresh=1").json()
        assert "fresh_dir" in cfg_refreshed["directories"]

        # 3. 建 2 个定义并测试 /api/sample/batch
        d1 = client.post(
            "/api/definitions",
            json={"name": "line_a", "source_database": "rt/grid.db", "source_table": "line", "fields": ["*"], "interval_seconds": 0},
        ).json()
        d2 = client.post(
            "/api/definitions",
            json={"name": "line_b", "source_database": "rt/grid.db", "source_table": "line", "fields": ["name", "mw"], "interval_seconds": 0},
        ).json()

        batch_s = client.post("/api/sample/batch", json={"ids": [d1["id"], d2["id"]]})
        assert batch_s.status_code == 200, batch_s.text
        bs_data = batch_s.json()
        assert bs_data["requested"] == 2
        assert len(bs_data["completed"]) == 2
        assert bs_data["failed"] == []

        # 4. 结果库在线透视 /api/storage/inspect 与 /api/storage/vacuum
        dbs = client.get("/api/storage/databases").json()["items"]
        assert len(dbs) >= 2
        target_path = dbs[0]["path"]
        insp = client.get("/api/storage/inspect", params={"path": target_path, "limit": 10})
        assert insp.status_code == 200, insp.text
        insp_data = insp.json()
        assert insp_data["path"] == target_path
        assert len(insp_data["tables"]) >= 1
        assert len(insp_data["rows"]) == 2
        assert "sample_time" in insp_data["columns"]

        vac = client.post("/api/storage/vacuum", json={"path": target_path})
        assert vac.status_code == 200, vac.text
        vac_data = vac.json()
        assert vac_data["ok"] is True
        assert vac_data["after_bytes"] > 0

        # 5. 批量删除 /api/definitions/batch-delete
        bdel = client.post("/api/definitions/batch-delete", json={"ids": [d1["id"], d2["id"]]})
        assert bdel.status_code == 200, bdel.text
        assert bdel.json()["deleted"] == 2
        assert client.get("/api/definitions").json() == []


def test_fixed_schedule_units_and_precision_to_second(tmp_path):
    """验证定点采样（按时/按日/按周/按月多启动点，秒级精度，含 2 月 31 日月末对齐）及调度落库精确时刻。"""
    from datetime import datetime
    from samp.schedule import compute_fixed_next_run, fixed_due_slots

    # 1. 按时多点（精确到秒）
    cfg_h = {"unit": "hour", "points": [{"minute": 15, "second": 5}, {"minute": 45, "second": 30}]}
    t_a = int(datetime(2026, 5, 1, 10, 15, 4).timestamp())
    t_b = int(datetime(2026, 5, 1, 10, 15, 5).timestamp())
    assert fixed_due_slots(cfg_h, t_a, t_b) == [t_b]
    nxt_h = compute_fixed_next_run(cfg_h, t_b)
    assert nxt_h == int(datetime(2026, 5, 1, 10, 45, 30).timestamp())

    # 2. 按周多点（2026-05-04 是周一 weekday=1）
    cfg_w = {"unit": "week", "points": [{"weekday": 1, "hour": 8, "minute": 0, "second": 10}]}
    w_before = int(datetime(2026, 5, 4, 8, 0, 9).timestamp())
    w_exact = int(datetime(2026, 5, 4, 8, 0, 10).timestamp())
    assert fixed_due_slots(cfg_w, w_before, w_exact) == [w_exact]
    assert compute_fixed_next_run(cfg_w, w_exact) == int(datetime(2026, 5, 11, 8, 0, 10).timestamp())

    # 3. 按月 31 日在 2026 年 2 月（平年 28 天）自动对齐 2 月 28 日
    cfg_m = {"unit": "month", "points": [{"day": 31, "hour": 23, "minute": 59, "second": 50}]}
    m_before = int(datetime(2026, 2, 28, 23, 59, 49).timestamp())
    m_exact = int(datetime(2026, 2, 28, 23, 59, 50).timestamp())
    assert fixed_due_slots(cfg_m, m_before, m_exact) == [m_exact]
    assert compute_fixed_next_run(cfg_m, m_exact) == int(datetime(2026, 3, 31, 23, 59, 50).timestamp())

    # 4. 端到端调度器定点触发验证（确认落库时间戳为精确的定点秒）
    src_db = tmp_path / "src.db"
    with closing(sqlite3.connect(src_db)) as conn:
        conn.execute("CREATE TABLE m (id INTEGER PRIMARY KEY, v REAL)")
        conn.execute("INSERT INTO m VALUES (1, 99.5)")
        conn.commit()
    app = create_app(
        definition_db=tmp_path / "samp" / "samp_def.db",
        source_db=src_db,
        result_dir=tmp_path / "samp",
        enable_scheduler=False,
        root_dir=tmp_path,
    )
    store = app.state.store
    sched = app.state.scheduler
    d = store.upsert_definition(
        {
            "name": "daily_snap",
            "source_database": "src.db",
            "source_table": "m",
            "fields": ["v"],
            "start_mode": "fixed",
            "schedule_config": {"unit": "day", "points": [{"hour": 9, "minute": 30, "second": 15}, {"hour": 18, "minute": 0, "second": 0}]},
            "enabled": True,
        }
    )
    assert d["start_mode"] == "fixed"
    assert len(d["schedule_config"]["points"]) == 2

    t_hit = int(datetime(2026, 6, 10, 9, 30, 15).timestamp())
    sched.tick(force_once=False, now_override=t_hit - 2)
    # 模拟略微延迟 1 秒进入 tick，验证落库时间仍是精确的 09:30:15
    sched.tick(force_once=False, now_override=t_hit + 1)
    q = store.query_samples(d["id"], t_hit - 10, t_hit + 10)
    assert q["total_rows"] == 1
    assert q["rows"][0]["sample_time"] == t_hit
    logs = sched.get_logs(limit=5)
    assert logs[0]["trigger"] == "fixed"


def test_trigger_sampling_db_flags_and_blocking_nonblocking_api(tmp_path):
    """验证内置/外部数据库标志位触发采样，以及单点/批量、阻塞/非阻塞外部 API 触发。"""
    import time

    src_db = tmp_path / "rt" / "plant.db"
    flag_db = tmp_path / "rt" / "ctrl.db"
    src_db.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(src_db)) as conn:
        conn.execute("CREATE TABLE meter (id INTEGER PRIMARY KEY, kw REAL)")
        conn.execute("INSERT INTO meter VALUES (1, 123.4)")
        conn.commit()
    with closing(sqlite3.connect(flag_db)) as conn:
        conn.execute("CREATE TABLE flags (code TEXT PRIMARY KEY, flag INTEGER)")
        conn.execute("INSERT INTO flags VALUES ('snap_a', 0), ('snap_edge', 0)")
        conn.commit()

    app = create_app(
        definition_db=tmp_path / "samp" / "samp_def.db",
        source_db=src_db,
        result_dir=tmp_path / "samp",
        enable_scheduler=False,
        root_dir=tmp_path,
    )
    store = app.state.store
    sched = app.state.scheduler

    with TestClient(app) as client:
        # 1. 创建内置标志位触发点 + 外部标志位自动复位点 + 外部标志位只读边沿触发点
        d_builtin = client.post(
            "/api/definitions",
            json={
                "name": "trig_builtin",
                "source_database": "rt/plant.db",
                "source_table": "meter",
                "fields": ["kw"],
                "start_mode": "trigger",
                "schedule_config": {"source": "builtin", "trigger_value": "1", "reset_value": "0", "auto_reset": True},
                "enabled": True,
            },
        ).json()
        d_ext = client.post(
            "/api/definitions",
            json={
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
            },
        ).json()
        d_edge = client.post(
            "/api/definitions",
            json={
                "name": "trig_edge",
                "source_database": "rt/plant.db",
                "source_table": "meter",
                "fields": ["kw"],
                "start_mode": "trigger",
                "schedule_config": {
                    "source": "external",
                    "database": "rt/ctrl.db",
                    "table": "flags",
                    "column": "flag",
                    "filter": "code='snap_edge'",
                    "trigger_value": "1",
                    "reset_value": "0",
                    "auto_reset": False,
                },
                "enabled": True,
            },
        ).json()

        # 初始未置位，tick 不触发
        sched.tick(force_once=False, now_override=1700000100)
        assert store.query_samples(d_builtin["id"], 1700000000, 1700000500)["total_rows"] == 0

        # 2. 模拟其他用户直接修改 samp_define.trigger_flag=1，调度器感知采样并自动复位清 0
        with closing(sqlite3.connect(store.definition_db)) as conn:
            conn.execute("UPDATE samp_define SET trigger_flag=1 WHERE samp_name='trig_builtin'")
            conn.commit()
        sched.tick(force_once=False, now_override=1700000110)
        assert store.query_samples(d_builtin["id"], 1700000000, 1700000500)["total_rows"] == 1
        assert store.read_builtin_trigger_flags([d_builtin["id"]])[d_builtin["id"]] == 0

        # 3. 模拟其他用户修改外部业务库 ctrl.db 的 flags.flag=1
        with closing(sqlite3.connect(flag_db)) as conn:
            conn.execute("UPDATE flags SET flag=1 WHERE code IN ('snap_a', 'snap_edge')")
            conn.commit()
        sched.tick(force_once=False, now_override=1700000120)
        assert store.query_samples(d_ext["id"], 1700000000, 1700000500)["total_rows"] == 1
        assert store.query_samples(d_edge["id"], 1700000000, 1700000500)["total_rows"] == 1
        # auto_reset=True 已自动复位为 0；auto_reset=False 保持 1 但再次 tick 不会重复触发
        with closing(sqlite3.connect(flag_db)) as conn:
            vals = dict(conn.execute("SELECT code, flag FROM flags").fetchall())
        assert vals["snap_a"] == 0
        assert vals["snap_edge"] == 1
        sched.tick(force_once=False, now_override=1700000125)
        assert store.query_samples(d_edge["id"], 1700000000, 1700000500)["total_rows"] == 1

        # 4. 外部应用 API 触发：单点阻塞（按点名）
        r_sync = client.post("/api/trigger/trig_builtin", json={"blocking": True, "sampled_at": 1700000200})
        assert r_sync.status_code == 200, r_sync.text
        rs_data = r_sync.json()
        assert rs_data["status"] == "done"
        assert rs_data["blocking"] is True
        assert rs_data["rows_written"] == 1
        assert rs_data["sampled_at"] == 1700000200

        # 5. 外部应用 API 触发：单点非阻塞（按 ID）+ 查询作业状态
        r_async = client.post(f"/api/trigger/{d_ext['id']}", json={"blocking": False, "sampled_at": 1700000210})
        assert r_async.status_code == 202, r_async.text
        job_id = r_async.json()["job_id"]
        deadline = time.time() + 5
        job_state = None
        while time.time() < deadline:
            job_state = client.get(f"/api/trigger/jobs/{job_id}").json()
            if job_state["status"] in ("done", "failed", "partial"):
                break
            time.sleep(0.05)
        assert job_state is not None and job_state["status"] == "done"
        assert len(job_state["completed"]) == 1

        # 6. 外部应用 API 批量触发（混传 ids + names，阻塞与非阻塞各一次）
        rb_sync = client.post(
            "/api/trigger",
            json={"ids": [d_builtin["id"]], "names": ["trig_ext"], "blocking": True, "sampled_at": 1700000220},
        )
        assert rb_sync.status_code == 200, rb_sync.text
        assert rb_sync.json()["requested"] == 2
        assert len(rb_sync.json()["completed"]) == 2
        assert rb_sync.json()["failed"] == []

        rb_async = client.post(
            "/api/trigger",
            json={"names": ["trig_builtin", "trig_ext"], "blocking": False, "sampled_at": 1700000230},
        )
        assert rb_async.status_code == 202, rb_async.text
        b_job_id = rb_async.json()["job_id"]
        deadline = time.time() + 5
        b_state = None
        while time.time() < deadline:
            b_state = client.get(f"/api/trigger/jobs/{b_job_id}").json()
            if b_state["status"] in ("done", "failed", "partial"):
                break
            time.sleep(0.05)
        assert b_state is not None and b_state["status"] == "done"
        assert len(b_state["completed"]) == 2

        # 7. API 标志置位模式 + JSON 导出保留 start_mode / schedule_config
        r_flag = client.post("/api/trigger/trig_builtin?mode=flag")
        assert r_flag.status_code == 202
        assert store.read_builtin_trigger_flags([d_builtin["id"]])[d_builtin["id"]] == 1
        exported = client.get("/api/definitions/export").json()
        by_nm = {it["name"]: it for it in exported["items"]}
        assert by_nm["trig_ext"]["start_mode"] == "trigger"
        assert by_nm["trig_ext"]["schedule_config"]["source"] == "external"


def test_manual_page_download_html_and_pdf_and_web_links(tmp_path):
    """验证软件说明书在线阅读、离线 HTML 下载、PDF 下载及全站 4 页入口挂载。"""
    app = create_app(
        definition_db=tmp_path / "samp_define.db",
        source_db=tmp_path / "src.db",
        result_dir=tmp_path / "out",
        enable_scheduler=False,
        root_dir=tmp_path,
    )
    with TestClient(app) as client:
        # 1. 四大业务页面均挂载 /manual 说明书入口
        for page in ("/dashboard", "/definitions", "/runtime", "/query"):
            r = client.get(page)
            assert r.status_code == 200
            assert 'href="/manual"' in r.text

        # 2. 在线阅读页 /manual 包含标题、第 1 章背景、第 14 章总结、全部 38 张内嵌截图与下载入口
        r_online = client.get("/manual")
        assert r_online.status_code == 200
        assert "text/html" in r_online.headers["content-type"]
        assert "SAMP 智能采样服务软件说明书" in r_online.text
        assert "项目背景、设计目的与产品特征" in r_online.text
        assert "项目总结" in r_online.text
        assert 'data-page-format="A4"' in r_online.text
        assert "size: A4 portrait" in r_online.text
        assert 'class="a4-sheet a4-cover"' in r_online.text
        assert 'class="a4-sheet a4-toc-page"' in r_online.text
        assert 'href="/manual/download/html"' in r_online.text
        assert 'href="/manual/download/pdf"' in r_online.text
        img_count = r_online.text.count("data:image/png;base64,") + r_online.text.count("data:image/jpeg;base64,")
        assert img_count >= 38

        # 3. 离线 HTML 下载端点返回附件并注入 data-offline="1"
        r_html = client.get("/manual/download/html")
        assert r_html.status_code == 200
        cd_html = r_html.headers.get("content-disposition", "")
        assert "attachment" in cd_html and "filename*=" in cd_html
        assert 'data-offline="1"' in r_html.text
        dl_img_count = r_html.text.count("data:image/png;base64,") + r_html.text.count("data:image/jpeg;base64,")
        assert dl_img_count >= 38

        # 4. PDF 下载端点返回有效 %PDF- 文档附件
        r_pdf = client.get("/manual/download/pdf")
        assert r_pdf.status_code == 200
        assert "application/pdf" in r_pdf.headers["content-type"]
        cd_pdf = r_pdf.headers.get("content-disposition", "")
        assert "attachment" in cd_pdf and "filename*=" in cd_pdf
        assert r_pdf.content.startswith(b"%PDF-")
        assert len(r_pdf.content) > 50_000


def test_retention_rolling_archive_age_and_capacity_policy(tmp_path):
    """验证滚动冷备（copy/move）、按天数/容量清理、保护当年护栏、试跑预览与审计日志。"""
    import time

    root = tmp_path / "ws"
    (root / "src").mkdir(parents=True)
    src_db = root / "src" / "meter.db"
    with sqlite3.connect(src_db) as conn:
        conn.execute("CREATE TABLE meter (id INTEGER PRIMARY KEY, voltage REAL)")
        conn.execute("INSERT INTO meter VALUES (1, 220.5)")

    app = create_app(
        definition_db="samp/samp_define.db",
        source_db="src/meter.db",
        result_dir="samp",
        enable_scheduler=False,
        root_dir=root,
    )
    store = app.state.store
    cur_year = time.localtime().tm_year
    t_old_2022 = calendar.timegm((2022, 6, 1, 12, 0, 0, 0, 0, 0))
    t_old_2023 = calendar.timegm((2023, 6, 1, 12, 0, 0, 0, 0, 0))
    t_now = calendar.timegm((cur_year, 6, 1, 12, 0, 0, 0, 0, 0))

    with TestClient(app) as client:
        d = client.post(
            "/api/definitions",
            json={
                "name": "ret_pt",
                "source_database": "src/meter.db",
                "source_table": "meter",
                "fields": ["voltage"],
                "interval_seconds": 0,
            },
        ).json()
        # 造出 2022、2023 与当年 3 个年度结果库
        store.run_sample(d["id"], t_old_2022)
        store.run_sample(d["id"], t_old_2023)
        store.run_sample(d["id"], t_now)
        assert len(store.list_result_databases()) == 3

        # 1. 保存策略并试跑（dry_run=True 不得真删文件）
        cold_dir = root / "cold_backup"
        save_r = client.put(
            "/api/settings/retention",
            json={
                "enabled": True,
                "max_age_days": 30,
                "max_total_mb": 0,
                "protect_current_year": True,
                "archive_enabled": True,
                "archive_dir": "cold_backup",
                "archive_mode": "copy",
                "interval_minutes": 30,
            },
        )
        assert save_r.status_code == 200, save_r.text

        dry = client.post("/api/retention/run", json={"dry_run": True}).json()
        assert dry["dry_run"] is True
        assert dry["archived_count"] == 3
        assert dry["deleted_count"] == 2  # 2022 与 2023 超期，当年受保护
        assert len(store.list_result_databases()) == 3  # 试跑未删任何库

        # 2. 正式执行：全部 3 个库先热冷备到 cold_backup，随后 2022/2023 超期库被安全清理，当年库保留
        real = client.post("/api/retention/run", json={"dry_run": False}).json()
        assert real["status"] == "ok"
        assert real["archived_count"] == 3
        assert real["deleted_count"] == 2
        assert real["freed_bytes"] > 0
        # 冷备目录下 3 个完整 SQLite 库均可打开读取
        assert (cold_dir / f"samp/samp_ret_pt_2022.db").is_file()
        assert (cold_dir / f"samp/samp_ret_pt_2023.db").is_file()
        assert (cold_dir / f"samp/samp_ret_pt_{cur_year}.db").is_file()
        with closing(sqlite3.connect(cold_dir / "samp/samp_ret_pt_2022.db")) as bconn:
            cnt = bconn.execute("SELECT COUNT(*) FROM samp_ret_pt_2022").fetchone()[0]
            assert cnt == 1
        # 本地仅余当年活跃库
        left = [it["year"] for it in store.list_result_databases()]
        assert left == [cur_year]

        # 3. 审计日志可查
        logs = client.get("/api/retention/logs").json()["logs"]
        assert len(logs) >= 2
        assert logs[0]["dry_run"] is False


def test_threshold_alarm_evaluation_cooldown_ack_and_webhook_push(tmp_path):
    """验证采样点阈值配置、落盘瞬间越限检测、防抖冷却、HMAC Webhook 推送与确认消警。"""
    import hashlib
    import hmac
    import json
    import threading
    import time
    from http.server import BaseHTTPRequestHandler, HTTPServer

    received: list[tuple[dict[str, str], dict[str, Any]]] = []

    class _HookHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            received.append(
                (
                    {k.lower(): v for k, v in self.headers.items()},
                    {"raw": raw, "json": json.loads(raw.decode("utf-8"))},
                )
            )
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, format, *args):
            pass

    srv = HTTPServer(("127.0.0.1", 0), _HookHandler)
    hook_url = f"http://127.0.0.1:{srv.server_address[1]}/hook"
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()

    try:
        root = tmp_path / "ws"
        (root / "src").mkdir(parents=True)
        src_db = root / "src" / "bus.db"
        with sqlite3.connect(src_db) as conn:
            conn.execute("CREATE TABLE meter (id INTEGER PRIMARY KEY, voltage REAL)")
            conn.executemany("INSERT INTO meter VALUES (?, ?)", [(1, 215.2), (2, 222.0), (3, 231.8)])

        app = create_app(
            definition_db="samp/samp_define.db",
            source_db="src/bus.db",
            result_dir="samp",
            enable_scheduler=False,
            root_dir=root,
        )
        with TestClient(app) as client:
            # 1. 配置全局 Webhook 并测试推送
            secret = "my-secret-key"
            wh_save = client.put(
                "/api/settings/webhook",
                json={"enabled": True, "url": hook_url, "secret": secret, "timeout_seconds": 5},
            )
            assert wh_save.status_code == 200
            wh_test = client.post("/api/settings/webhook/test").json()
            assert wh_test["ok"] is True
            assert len(received) == 1
            assert received[0][1]["json"]["event"] == "samp.webhook.test"
            expected_sig = "sha256=" + hmac.new(secret.encode(), received[0][1]["raw"], hashlib.sha256).hexdigest()
            assert received[0][0].get("x-samp-signature") == expected_sig

            # 2. 创建带阈值规则的采样点（218 <= voltage <= 226，冷却 300s）
            created = client.post(
                "/api/definitions",
                json={
                    "name": "bus_v",
                    "source_database": "src/bus.db",
                    "source_table": "meter",
                    "fields": ["voltage"],
                    "interval_seconds": 0,
                    "threshold_rules": [
                        {
                            "field": "voltage",
                            "min_value": 218.0,
                            "max_value": 226.0,
                            "severity": "critical",
                            "cooldown_seconds": 300,
                        }
                    ],
                },
            ).json()
            assert len(created["threshold_rules"]) == 1

            # 3. 触发采样：row 1 (215.2 < 218) 与 row 3 (231.8 > 226) 瞬间产生 2 条越限告警并推送 Webhook
            s1 = client.post(f"/api/sample/{created['id']}", params={"sampled_at": 1700001000}).json()
            assert s1["threshold_alarms"] == 2

            # 等待异步 Webhook 线程送达
            deadline = time.time() + 5
            while len(received) < 3 and time.time() < deadline:
                time.sleep(0.05)
            assert len(received) == 3
            events = [item[1]["json"] for item in received[1:]]
            assert {e["direction"] for e in events} == {"low", "high"}
            assert all(e["event"] == "samp.threshold.alarm" and e["severity"] == "critical" for e in events)

            # 4. 冷却窗口内再次采样（+60s < 300s）不重复刷告警
            s2 = client.post(f"/api/sample/{created['id']}", params={"sampled_at": 1700001060}).json()
            assert s2.get("threshold_alarms", 0) == 0

            # 5. 查询告警列表与 /api/status 汇聚，执行单条与全部确认消警
            alarms_res = client.get("/api/alarms/thresholds").json()
            assert alarms_res["unacked"] == 2
            assert len(alarms_res["items"]) == 2
            st = client.get("/api/status").json()
            assert st["threshold_alarms_unacked"] == 2

            first_id = alarms_res["items"][0]["id"]
            assert client.post(f"/api/alarms/thresholds/{first_id}/ack").json()["unacked"] == 1
            assert client.post("/api/alarms/thresholds/ack-all").json()["unacked"] == 0
    finally:
        srv.shutdown()
        srv.server_close()


def test_lightweight_access_control_readonly_and_admin_auth(tmp_path):
    """验证可选只读/管理员口令开关：未登录仅放行只读、拦截写操作；登录与 X-Admin-Token 放行；退出恢复只读。"""
    root = tmp_path / "ws"
    (root / "src").mkdir(parents=True)
    src_db = root / "src" / "m.db"
    with sqlite3.connect(src_db) as conn:
        conn.execute("CREATE TABLE m (id INTEGER PRIMARY KEY, v REAL)")
        conn.execute("INSERT INTO m VALUES (1, 10.0)")

    app = create_app(
        definition_db="samp/samp_define.db",
        source_db="src/m.db",
        result_dir="samp",
        enable_scheduler=False,
        root_dir=root,
        admin_password="ops-password-2026",
    )
    with TestClient(app) as client:
        # 1. 未登录处于只读模式：全部 GET 查询/页面/说明书放行，写操作一律 401
        st = client.get("/api/auth/status").json()
        assert st["enabled"] is True and st["read_only"] is True and st["authenticated"] is False
        assert client.get("/api/status").status_code == 200
        assert client.get("/api/definitions").status_code == 200
        assert client.get("/dashboard").status_code == 200
        assert client.get("/manual").status_code == 200

        blocked = client.post(
            "/api/definitions",
            json={"name": "p1", "source_database": "src/m.db", "source_table": "m", "fields": ["v"]},
        )
        assert blocked.status_code == 401
        assert blocked.json()["code"] == "ADMIN_AUTH_REQUIRED"

        # 2. 口令错误拒绝登录
        bad = client.post("/api/auth/login", json={"password": "wrong"})
        assert bad.status_code == 401

        # 3. 正确口令登录后 Cookie 自动生效，写操作全部放行
        ok = client.post("/api/auth/login", json={"password": "ops-password-2026"})
        assert ok.status_code == 200
        token = ok.json()["token"]
        assert ok.json()["authenticated"] is True and ok.json()["read_only"] is False

        created = client.post(
            "/api/definitions",
            json={"name": "p1", "source_database": "src/m.db", "source_table": "m", "fields": ["v"]},
        )
        assert created.status_code == 200

        # 4. 退出登录立即恢复只读拦截
        out = client.post("/api/auth/logout")
        assert out.status_code == 200 and out.json()["read_only"] is True
        blocked2 = client.delete(f"/api/definitions/{created.json()['id']}")
        assert blocked2.status_code == 401

        # 5. 支持重新登录后通过 X-Admin-Token 请求头调用写接口，并支持关闭口令保护
        tok2 = client.post("/api/auth/login", json={"password": "ops-password-2026"}).json()["token"]
        client.cookies.clear()
        del_r = client.delete(
            f"/api/definitions/{created.json()['id']}",
            headers={"X-Admin-Token": tok2},
        )
        assert del_r.status_code == 200
        off = client.put(
            "/api/auth/config",
            json={"enabled": False},
            headers={"X-Admin-Token": tok2},
        )
        assert off.status_code == 200 and off.json()["enabled"] is False
        # 关闭后无需登录即可直接写
        assert (
            client.post(
                "/api/definitions",
                json={"name": "p2", "source_database": "src/m.db", "source_table": "m", "fields": ["v"]},
            ).status_code
            == 200
        )


def test_review_fixes_batch_delete_session_persistence_archive_overlap_and_dashboard_contract(tmp_path):
    """回归验证本轮核心修复：批量删除清阈值、会话重启持久化、冷备活跃目录拦截、status 单查询与大屏接口契约。"""
    from pathlib import Path

    root = tmp_path / "ws"
    (root / "src").mkdir(parents=True)
    src_db = root / "src" / "m.db"
    with sqlite3.connect(src_db) as conn:
        conn.execute("CREATE TABLE m (id INTEGER PRIMARY KEY, v REAL)")
        conn.execute("INSERT INTO m VALUES (1, 100.0)")

    app1 = create_app(
        definition_db="samp/samp_define.db",
        source_db="src/m.db",
        result_dir="samp",
        enable_scheduler=False,
        root_dir=root,
        admin_password="persist-secret-2026",
    )
    with TestClient(app1) as c1:
        tok = c1.post("/api/auth/login", json={"password": "persist-secret-2026"}).json()["token"]
        # 创建带阈值规则且自定义 target_dir 的采样点
        created = c1.post(
            "/api/definitions",
            json={
                "name": "pt_custom",
                "source_database": "src/m.db",
                "source_table": "m",
                "target_dir": "custom_out/sub",
                "fields": ["v"],
                "threshold_rules": [{"field": "v", "max_value": 50, "severity": "critical"}],
            },
        ).json()
        sid = created["id"]
        assert len(app1.state.scheduler.runtime_store.get_threshold_rules(sid)) == 1

        # 冷备目录与活跃 target_dir 重叠必须被 400 拦截
        bad_ret = c1.put(
            "/api/settings/retention",
            json={
                "enabled": True,
                "archive_enabled": True,
                "archive_dir": "custom_out/sub",
            },
        )
        assert bad_ret.status_code == 400

        # batch-delete 必须同步清理 threshold_rules，不留孤儿规则
        bd = c1.post("/api/definitions/batch-delete", json={"ids": [sid]})
        assert bd.status_code == 200
        assert app1.state.scheduler.runtime_store.get_threshold_rules(sid) == []

        # status() 单查询重构后各项汇总字段保持完备
        st = c1.get("/api/status").json()
        assert st["definitions"] == 0 and st["enabled"] == 0 and "items" in st

    # 模拟服务重启：重建全新 app 实例，既有 X-Admin-Token 会话仍从 SQLite 恢复有效
    app2 = create_app(
        definition_db="samp/samp_define.db",
        source_db="src/m.db",
        result_dir="samp",
        enable_scheduler=False,
        root_dir=root,
    )
    with TestClient(app2) as c2:
        st_auth = c2.get("/api/auth/status", headers={"X-Admin-Token": tok}).json()
        assert st_auth["enabled"] is True and st_auth["authenticated"] is True and st_auth["read_only"] is False

    # 前端契约静态断言：dashboard.js 不再包含已失效接口 /api/definitions/batch/sample
    dash_js = Path(__file__).resolve().parent.parent / "samp" / "web" / "dashboard.js"
    dash_src = dash_js.read_text(encoding="utf-8")
    assert "/api/definitions/batch/sample" not in dash_src
    assert "/api/sample/all" in dash_src


def test_notification_templates_wecom_dingtalk_feishu_and_smtp_email(tmp_path, monkeypatch):
    """验证企业微信/钉钉(含加签)/飞书(含加签)/邮件SMTP四种告警模板渲染、配置与发送。"""
    import smtplib
    from samp.governance import detect_template_from_url, render_notification_payload

    alarm_evt = {
        "event": "samp.threshold.alarm",
        "time": 1700000100,
        "samp_name": "bus_a",
        "table": "meter",
        "field": "voltage",
        "row_key": "M1",
        "value": 245.5,
        "min_value": 210.0,
        "max_value": 235.0,
        "direction": "high",
        "severity": "critical",
        "message": "bus_a [meter] voltage=245.5 (> 上限 235.0)",
    }

    # 1. 企业微信 Markdown
    u_wc, p_wc = render_notification_payload(
        "wecom", alarm_evt, {"url": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=k1", "title_prefix": "[站A]"}
    )
    assert u_wc.endswith("key=k1")
    assert p_wc["msgtype"] == "markdown" and "245.5" in p_wc["markdown"]["content"] and "[站A]" in p_wc["markdown"]["content"]

    # 2. 钉钉机器人自动拼接 timestamp & sign
    u_dt, p_dt = render_notification_payload(
        "dingtalk",
        alarm_evt,
        {"url": "https://oapi.dingtalk.com/robot/send?access_token=abc", "secret": "SEC_TEST_123"},
        now_ts=1700000100,
    )
    assert "timestamp=1700000100000" in u_dt and "sign=" in u_dt
    assert p_dt["msgtype"] == "markdown" and "bus_a" in p_dt["markdown"]["text"]

    # 3. 飞书交互卡片 + 加签
    _, p_fs = render_notification_payload(
        "feishu",
        alarm_evt,
        {"url": "https://open.feishu.cn/open-apis/bot/v2/hook/xyz", "secret": "FS_SECRET"},
        now_ts=1700000100,
    )
    assert p_fs["msg_type"] == "interactive"
    assert p_fs["card"]["header"]["template"] == "red"
    assert p_fs["timestamp"] == "1700000100" and len(p_fs["sign"]) > 10

    assert detect_template_from_url("https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=1") == "wecom"
    assert detect_template_from_url("https://oapi.dingtalk.com/robot/send?access_token=1") == "dingtalk"
    assert detect_template_from_url("https://open.feishu.cn/open-apis/bot/v2/hook/1") == "feishu"

    # 4. SMTP 邮件模板保存、测试推送与实采越限发信
    sent_msgs: list[Any] = []

    class _FakeSMTPSSL:
        def __init__(self, host, port, timeout=None, context=None):
            self.host = host
            self.port = port

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def login(self, user, pw):
            self.user = user

        def send_message(self, msg):
            sent_msgs.append(msg)

    monkeypatch.setattr(smtplib, "SMTP_SSL", _FakeSMTPSSL)

    root = tmp_path / "ws"
    (root / "src").mkdir(parents=True)
    src_db = root / "src" / "m.db"
    with sqlite3.connect(src_db) as conn:
        conn.execute("CREATE TABLE m (id INTEGER PRIMARY KEY, voltage REAL)")
        conn.execute("INSERT INTO m VALUES (1, 248.0)")

    app = create_app(
        definition_db="samp/samp_define.db",
        source_db="src/m.db",
        result_dir="samp",
        enable_scheduler=False,
        root_dir=root,
    )
    with TestClient(app) as client:
        r_save = client.put(
            "/api/settings/webhook",
            json={
                "enabled": True,
                "template": "email",
                "title_prefix": "[变电站告警]",
                "smtp_host": "smtp.example.local",
                "smtp_port": 465,
                "smtp_tls": True,
                "smtp_user": "ops@example.local",
                "smtp_password": "secret",
                "smtp_from": "ops@example.local",
                "smtp_to": "duty1@example.local, duty2@example.local",
            },
        )
        assert r_save.status_code == 200, r_save.text
        r_test = client.post("/api/settings/webhook/test", json={})
        assert r_test.status_code == 200 and r_test.json()["ok"] is True
        assert len(sent_msgs) == 1
        assert "[变电站告警]" in str(sent_msgs[0]["Subject"])
        assert "duty1@example.local" in str(sent_msgs[0]["To"])


def test_export_xlsx_multisheet_and_parquet_formats(tmp_path):
    """验证 Excel 多工作表(.xlsx，含 openpyxl 与纯标准库兜底)及 Apache Parquet(.parquet) 导出。"""
    import io
    import struct
    import openpyxl
    from samp.exporters import build_xlsx_workbook

    root = tmp_path / "ws"
    (root / "src").mkdir(parents=True)
    src_db = root / "src" / "plant.db"
    with sqlite3.connect(src_db) as conn:
        conn.execute("CREATE TABLE meter (id INTEGER PRIMARY KEY, voltage REAL, tag TEXT)")
        conn.execute("INSERT INTO meter VALUES (1, 221.5, 'A1'), (2, 219.8, 'A2')")
        conn.execute("CREATE TABLE inv (id INTEGER PRIMARY KEY, kw REAL)")
        conn.execute("INSERT INTO inv VALUES (10, 85.2)")

    app = create_app(
        definition_db="samp/samp_define.db",
        source_db="src/plant.db",
        result_dir="samp",
        enable_scheduler=False,
        root_dir=root,
    )
    with TestClient(app) as client:
        fmt_res = client.get("/api/export/formats")
        assert fmt_res.status_code == 200
        fmts = fmt_res.json()["formats"]
        assert fmts["csv"]["available"] and fmts["xlsx"]["available"] and fmts["parquet"]["available"]

        d = client.post(
            "/api/definitions",
            json={
                "name": "station_multi",
                "source_database": "src/plant.db",
                "source_table": "meter",
                "fields": ["voltage", "tag"],
                "items": [
                    {"item_id": "i1", "source_database": "src/plant.db", "source_table": "meter", "target_table": "meter", "fields": ["voltage", "tag"]},
                    {"item_id": "i2", "source_database": "src/plant.db", "source_table": "inv", "target_table": "inv", "fields": ["kw"]},
                ],
                "interval_seconds": 0,
            },
        ).json()
        sid = d["id"]
        assert client.post(f"/api/trigger/{sid}", json={"blocking": True, "sampled_at": 1700001000}).status_code == 200
        assert client.post(f"/api/trigger/{sid}", json={"blocking": True, "sampled_at": 1700001060}).status_code == 200

        # 1. Excel 多工作表导出（概要 + meter + inv）
        rx = client.get(
            f"/api/query/{sid}/export",
            params={"start": 1700000000, "end": 1700002000, "format": "xlsx", "all_items": "true"},
        )
        assert rx.status_code == 200
        assert "spreadsheetml" in rx.headers["content-type"]
        wb = openpyxl.load_workbook(io.BytesIO(rx.content))
        assert wb.sheetnames == ["概要_Summary", "meter", "inv"]
        assert wb["meter"].max_row == 5  # 1 表头 + 4 行数据
        assert wb["inv"].max_row == 3    # 1 表头 + 2 行数据

        # 同步验证纯标准库 OOXML 兜底器也能被 openpyxl 正常读取
        stdlib_xlsx = build_xlsx_workbook(
            [("meter", ["sample_time", "row_key", "voltage"], [{"sample_time": 1700001000, "row_key": "1", "voltage": 221.5}])],
            summary_rows=[("采样点", "station_multi")],
            force_stdlib=True,
        )
        wb2 = openpyxl.load_workbook(io.BytesIO(stdlib_xlsx))
        assert len(wb2.sheetnames) == 2
        assert wb2["meter"].cell(2, 4).value == 221.5

        # 2. Apache Parquet 导出（严格验证 PAR1 首尾魔数、Footer 长度与列元数据）
        rp = client.get(
            f"/api/query/{sid}/export",
            params={"start": 1700000000, "end": 1700002000, "format": "parquet", "item_id": "i1"},
        )
        assert rp.status_code == 200
        raw_pq = rp.content
        assert raw_pq[:4] == b"PAR1" and raw_pq[-4:] == b"PAR1"
        footer_len = struct.unpack("<I", raw_pq[-8:-4])[0]
        assert 20 < footer_len < len(raw_pq) - 8
        footer_bytes = raw_pq[-8 - footer_len : -8]
        assert b"voltage" in footer_bytes and b"sample_time" in footer_bytes and b"SAMP-Parquet" in footer_bytes


def test_fleet_multi_node_aggregation_offline_tolerance_and_remote_ack(tmp_path):
    """验证多节点边缘汇聚视图：节点 CRUD、并发聚合本机+在线+离线容错、及跨站远程确认告警。"""
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    ack_calls: list[tuple[str, str]] = []
    remote_acked = {"done": False}

    class _EdgeHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/api/status":
                alarms = (
                    []
                    if remote_acked["done"]
                    else [
                        {
                            "id": 99,
                            "time": 1700002000,
                            "samp_id": 5,
                            "samp_name": "edge_bus",
                            "table_name": "meter",
                            "field": "voltage",
                            "row_key": "B2",
                            "value": 244.0,
                            "min_value": 210.0,
                            "max_value": 235.0,
                            "direction": "high",
                            "severity": "critical",
                            "message": "edge_bus voltage=244.0",
                            "acked": False,
                        }
                    ]
                )
                body = {
                    "definitions": 2,
                    "enabled": 2,
                    "items": [
                        {
                            "id": 5,
                            "name": "edge_bus",
                            "enabled": True,
                            "total_rows": 120,
                            "result_size_bytes": 40960,
                            "result_files": ["samp/edge_bus_2026.db"],
                            "last_status": "ok",
                        },
                        {
                            "id": 6,
                            "name": "edge_err_pt",
                            "enabled": True,
                            "total_rows": 0,
                            "result_size_bytes": 0,
                            "result_files": [],
                            "last_status": "error",
                            "last_run_at": 1700001999,
                            "last_error": "源表丢失",
                        },
                    ],
                    "scheduler": {"enabled": True, "sampled": 88, "failed": 1, "last_cycle_at": 1700002001},
                    "threshold_alarms_unacked": len(alarms),
                    "threshold_alarms_recent": alarms,
                }
                raw = json.dumps(body).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(raw)
                return
            self.send_response(404)
            self.end_headers()

        def do_POST(self):
            if self.path == "/api/alarms/thresholds/99/ack":
                ack_calls.append((self.path, self.headers.get("X-Admin-Token", "")))
                remote_acked["done"] = True
                raw = json.dumps({"ok": True, "unacked": 0}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(raw)
                return
            self.send_response(404)
            self.end_headers()

        def log_message(self, format, *args):
            pass

    srv = HTTPServer(("127.0.0.1", 0), _EdgeHandler)
    edge_url = f"http://127.0.0.1:{srv.server_address[1]}"
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()

    try:
        root = tmp_path / "ws"
        (root / "src").mkdir(parents=True)
        src_db = root / "src" / "m.db"
        with sqlite3.connect(src_db) as conn:
            conn.execute("CREATE TABLE m (id INTEGER PRIMARY KEY, v REAL)")
            conn.execute("INSERT INTO m VALUES (1, 10.0)")

        app = create_app(
            definition_db="samp/samp_define.db",
            source_db="src/m.db",
            result_dir="samp",
            enable_scheduler=False,
            root_dir=root,
        )
        with TestClient(app) as client:
            assert client.get("/fleet").status_code == 200

            # 注册 1 台在线边缘节点 + 1 台离线不可达节点
            n_ok = client.post(
                "/api/fleet/nodes",
                json={
                    "name": "变电站B_边缘机",
                    "group_name": "华东区",
                    "base_url": edge_url,
                    "api_token": "edge-tok-99",
                    "timeout_seconds": 2.0,
                },
            )
            assert n_ok.status_code == 200, n_ok.text
            nid_ok = n_ok.json()["id"]
            assert n_ok.json()["has_token"] is True and "api_token" not in n_ok.json()

            n_off = client.post(
                "/api/fleet/nodes",
                json={
                    "name": "离线站C",
                    "group_name": "华西区",
                    "base_url": "http://127.0.0.1:1",
                    "timeout_seconds": 1.0,
                },
            )
            assert n_off.status_code == 200
            nid_off = n_off.json()["id"]

            # 测通在线节点
            t_res = client.post(f"/api/fleet/nodes/{nid_ok}/test")
            assert t_res.status_code == 200 and t_res.json()["ok"] is True

            # 汇聚概览：本机(online) + 变电站B(degraded) + 离线站C(offline)
            ov = client.get("/api/fleet/overview").json()
            assert ov["summary"]["total_nodes"] == 3
            assert ov["summary"]["online_nodes"] == 1
            assert ov["summary"]["degraded_nodes"] == 1
            assert ov["summary"]["offline_nodes"] == 1
            assert ov["summary"]["total_rows"] >= 120
            assert ov["summary"]["fault_definitions"] == 1
            assert ov["summary"]["unacked_alarms"] == 1
            assert ov["alarms"][0]["node_name"] == "变电站B_边缘机"

            # 中心页跨站远程确认告警，并验证 X-Admin-Token 透传
            ack_r = client.post(f"/api/fleet/nodes/{nid_ok}/alarms/99/ack")
            assert ack_r.status_code == 200
            assert ack_calls == [("/api/alarms/thresholds/99/ack", "edge-tok-99")]

            ov2 = client.get("/api/fleet/overview").json()
            assert ov2["summary"]["unacked_alarms"] == 0

            # 删除离线节点
            assert client.delete(f"/api/fleet/nodes/{nid_off}").status_code == 200
            assert len(client.get("/api/fleet/nodes").json()["nodes"]) == 1
    finally:
        srv.shutdown()
        srv.server_close()


def test_mcp_streamable_http_protocol_tools_resources_prompts_and_safety(tmp_path):
    """验证 Streamable HTTP MCP（POST /mcp 与 POST /api/mcp）：握手、28 工具、高危二次确认、资源、提示词与全链路业务调用。"""
    root = tmp_path / "ws"
    (root / "src").mkdir(parents=True)
    src_db = root / "src" / "sub.db"
    with sqlite3.connect(src_db) as conn:
        conn.execute("CREATE TABLE meter (id INTEGER PRIMARY KEY, voltage REAL, status INTEGER)")
        conn.executemany("INSERT INTO meter VALUES (?, ?, ?)", [(1, 222.0, 1), (2, 246.5, 1), (3, 0.0, 0)])

    app = create_app(
        definition_db="samp/samp_define.db",
        source_db="src/sub.db",
        result_dir="samp",
        enable_scheduler=False,
        root_dir=root,
    )

    with TestClient(app) as client:
        # 1. GET /api/mcp/info 返回端点与安全分类清单
        info = client.get("/api/mcp/info").json()
        assert info["transport"] == "streamable-http"
        assert info["endpoints"]["primary"].endswith("/mcp")
        assert info["endpoints"]["alias"].endswith("/api/mcp")
        assert info["tools"]["total"] >= 28
        assert "samp_delete_definition" in info["tools"]["destructive"]
        assert "samp_maintain_result_database" in info["tools"]["destructive"]

        # 2. initialize 握手 + 下发 Mcp-Session-Id，notifications/initialized 返回 202
        r_init = client.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-03-26", "clientInfo": {"name": "pytest", "version": "1.0"}},
            },
        )
        assert r_init.status_code == 200
        sid_hdr = r_init.headers.get("mcp-session-id")
        assert sid_hdr
        init_res = r_init.json()["result"]
        assert init_res["protocolVersion"] == "2025-03-26"
        assert init_res["serverInfo"]["name"] == "samp-mcp"

        r_notif = client.post(
            "/mcp",
            headers={"Mcp-Session-Id": sid_hdr},
            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        )
        assert r_notif.status_code == 202

        def rpc(method: str, params: dict[str, Any] | None = None, path: str = "/mcp", req_id: int = 2):
            resp = client.post(
                path,
                headers={"Mcp-Session-Id": sid_hdr},
                json={"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}},
            )
            assert resp.status_code == 200, resp.text
            return resp.json()

        # 3. tools/list 检查统一 samp_ 前缀与安全标注
        tools = rpc("tools/list", path="/api/mcp")["result"]["tools"]
        assert len(tools) >= 28
        assert all(t["name"].startswith("samp_") for t in tools)
        by_name = {t["name"]: t for t in tools}
        assert by_name["samp_get_status"]["annotations"]["riskLevel"] == "read_only"
        assert "[只读]" in by_name["samp_get_status"]["description"]
        assert by_name["samp_upsert_definition"]["annotations"]["riskLevel"] == "write"
        assert "[写操作]" in by_name["samp_upsert_definition"]["description"]
        assert by_name["samp_delete_definition"]["annotations"]["destructiveHint"] is True
        assert "[高危写操作]" in by_name["samp_delete_definition"]["description"]

        # 4. 业务闭环：探索源表 -> 建点挂阈值 -> 触发采样 -> 查越限与消警 -> 查趋势与多格式导出
        insp = rpc(
            "tools/call",
            {"name": "samp_inspect_source_table", "arguments": {"source_database": "src/sub.db", "source_table": "meter", "filter": "status=1"}},
        )["result"]
        assert insp["isError"] is False and insp["structuredContent"]["matched_rows"] == 2

        created = rpc(
            "tools/call",
            {
                "name": "samp_upsert_definition",
                "arguments": {
                    "name": "mcp_bus",
                    "source_database": "src/sub.db",
                    "source_table": "meter",
                    "fields": ["voltage", "status"],
                    "filter": "status=1",
                    "interval_seconds": 0,
                    "threshold_rules": [{"field": "voltage", "max_value": 235.0, "severity": "critical"}],
                },
            },
        )["result"]["structuredContent"]
        samp_id = created["id"]

        trig = rpc(
            "tools/call",
            {"name": "samp_trigger_sample", "arguments": {"ids": [samp_id], "blocking": True, "sampled_at": 1700005000}},
        )["result"]["structuredContent"]
        assert trig["status"] == "done" and trig["completed"][0]["rows_written"] == 2

        alarms = rpc("tools/call", {"name": "samp_list_threshold_alarms", "arguments": {"only_unacked": True}})["result"]["structuredContent"]
        assert alarms["unacked"] == 1 and alarms["items"][0]["value"] == 246.5
        ack_res = rpc("tools/call", {"name": "samp_ack_threshold_alarms", "arguments": {"ack_all": True}})["result"]["structuredContent"]
        assert ack_res["unacked"] == 0

        series = rpc(
            "tools/call",
            {"name": "samp_query_series", "arguments": {"samp_id": samp_id, "start": 1700004000, "end": 1700006000, "stats_only": True}},
        )["result"]["structuredContent"]
        assert len(series["series"]) == 2

        exp_x = rpc(
            "tools/call",
            {"name": "samp_export_samples", "arguments": {"samp_id": samp_id, "format": "xlsx", "start": 1700004000, "end": 1700006000}},
        )["result"]["structuredContent"]
        assert exp_x["ok"] is True and (root / exp_x["relative_path"]).is_file()

        exp_p = rpc(
            "tools/call",
            {"name": "samp_export_samples", "arguments": {"samp_id": samp_id, "format": "parquet", "start": 1700004000, "end": 1700006000}},
        )["result"]["structuredContent"]
        assert exp_p["ok"] is True and (root / exp_p["relative_path"]).read_bytes()[:4] == b"PAR1"

        # 5. 高危操作二次确认保护：未传 confirm=true 必须拒绝；传 confirm=true 放行
        dry_ret = rpc("tools/call", {"name": "samp_manage_retention", "arguments": {"action": "dry_run"}})["result"]
        assert dry_ret["isError"] is False
        blocked_ret = rpc("tools/call", {"name": "samp_manage_retention", "arguments": {"action": "run"}})["result"]
        assert blocked_ret["isError"] is True and "confirm=true" in blocked_ret["content"][0]["text"]

        blocked_del = rpc("tools/call", {"name": "samp_delete_definition", "arguments": {"samp_id": samp_id}})["result"]
        assert blocked_del["isError"] is True and "confirm=true" in blocked_del["content"][0]["text"]

        # 6. Resources 与 Prompts
        res_list = rpc("resources/list")["result"]["resources"]
        assert any(r["uri"] == "samp://status" for r in res_list)
        r_def = rpc("resources/read", {"uri": f"samp://definitions/{samp_id}"})["result"]["contents"][0]
        assert "mcp_bus" in r_def["text"]
        prompts = rpc("prompts/list")["result"]["prompts"]
        assert any(p["name"] == "samp_daily_inspection" for p in prompts)
        p_get = rpc("prompts/get", {"name": "samp_diagnose_fault", "arguments": {"target": "mcp_bus"}})["result"]
        assert "mcp_bus" in p_get["messages"][0]["content"]["text"]

        # 7. 带 confirm=true 成功删除并关闭 MCP 会话
        ok_del = rpc("tools/call", {"name": "samp_delete_definition", "arguments": {"samp_id": samp_id, "confirm": True}})["result"]
        assert ok_del["isError"] is False and ok_del["structuredContent"]["ok"] is True
        r_close = client.delete("/mcp", headers={"Mcp-Session-Id": sid_hdr})
        assert r_close.status_code == 200 and r_close.json()["closed"] is True


def test_mcp_auth_readonly_custom_prefix_and_stdio_subprocess(tmp_path):
    """验证 MCP 管理员鉴权边界、自定义工具前缀与 Stdio 子进程只读模式。"""
    import json
    import subprocess
    import sys

    root = tmp_path / "ws"
    (root / "src").mkdir(parents=True)
    with sqlite3.connect(root / "src" / "m.db") as conn:
        conn.execute("CREATE TABLE m (id INTEGER PRIMARY KEY, v REAL)")
        conn.execute("INSERT INTO m VALUES (1, 10.0)")

    # 1. 开启口令保护 + 自定义前缀 grid_samp_
    app = create_app(
        definition_db="samp/samp_define.db",
        source_db="src/m.db",
        result_dir="samp",
        enable_scheduler=False,
        root_dir=root,
        admin_password="mcp-admin-secret",
        mcp_tool_prefix="grid_samp_",
    )
    with TestClient(app) as client:
        # 免登录可调 tools/list 和只读工具
        r_list = client.post("/api/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        assert r_list.status_code == 200
        names = [t["name"] for t in r_list.json()["result"]["tools"]]
        assert all(n.startswith("grid_samp_") for n in names)

        r_ro = client.post(
            "/api/mcp",
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "grid_samp_get_health", "arguments": {}}},
        )
        assert r_ro.status_code == 200 and r_ro.json()["result"]["isError"] is False

        # 未带 Token 调用写工具被拒绝 (-32001)
        r_denied = client.post(
            "/api/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "grid_samp_upsert_definition",
                    "arguments": {"name": "p1", "source_database": "src/m.db", "source_table": "m", "fields": ["v"]},
                },
            },
        )
        assert r_denied.status_code == 200 and r_denied.json()["error"]["code"] == -32001

        # 登录后携带 X-Admin-Token 写工具放行
        tok = client.post("/api/auth/login", json={"password": "mcp-admin-secret"}).json()["token"]
        r_ok = client.post(
            "/api/mcp",
            headers={"X-Admin-Token": tok},
            json={
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "grid_samp_upsert_definition",
                    "arguments": {"name": "p1", "source_database": "src/m.db", "source_table": "m", "fields": ["v"]},
                },
            },
        )
        assert r_ok.status_code == 200 and r_ok.json()["result"]["isError"] is False

    # 2. Stdio 子进程只读模式管道验证
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "samp_get_health", "arguments": {}}},
    ]
    stdin_data = "\n".join(json.dumps(m) for m in msgs) + "\n"
    proc = subprocess.run(
        [sys.executable, "-m", "samp.mcp", "--transport", "stdio", "--read-only", "--root-dir", str(root)],
        input=stdin_data,
        text=True,
        capture_output=True,
        timeout=20,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    lines = [json.loads(ln) for ln in proc.stdout.strip().splitlines() if ln.strip()]
    assert len(lines) == 3
    assert lines[0]["result"]["serverInfo"]["name"] == "samp-mcp"
    ro_tools = lines[1]["result"]["tools"]
    assert len(ro_tools) >= 12
    assert all(t["annotations"]["readOnlyHint"] is True for t in ro_tools)
    assert lines[2]["result"]["structuredContent"]["status"] == "ok"

















def _parse_sse_events(raw_text: str) -> list[tuple[str, dict[str, Any]]]:
    """解析 SSE 文本流为 (event_name, json_payload) 列表。"""
    import json

    events: list[tuple[str, dict[str, Any]]] = []
    for block in raw_text.replace("\r\n", "\n").split("\n\n"):
        block = block.strip()
        if not block:
            continue
        ev_name = "message"
        data_lines: list[str] = []
        for line in block.split("\n"):
            if line.startswith("event:"):
                ev_name = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].strip())
        if data_lines:
            events.append((ev_name, json.loads("\n".join(data_lines))))
    return events


def test_ai_harness_config_offline_tools_and_human_approval(tmp_path, monkeypatch):
    """验证 AI 助手脱敏配置持久化、5 页面挂载、离线 Harness 真工具闭环与高危二次审批流。"""
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("SAMP_AI_API_KEY", raising=False)

    root = tmp_path / "ws_ai"
    (root / "src").mkdir(parents=True)
    src_db = root / "src" / "sub.db"
    with sqlite3.connect(src_db) as conn:
        conn.execute("CREATE TABLE meter (id INTEGER PRIMARY KEY, voltage REAL, current REAL)")
        conn.executemany("INSERT INTO meter VALUES (?, ?, ?)", [(1, 221.5, 4.2), (2, 224.0, 5.1)])

    app = create_app(
        definition_db="samp/samp_define.db",
        source_db="src/sub.db",
        result_dir="samp",
        enable_scheduler=False,
        root_dir=root,
    )

    with TestClient(app) as client:
        # 1. 全站 5 页均已挂入 ai_assistant.js
        for route in ("/dashboard", "/definitions", "/runtime", "/query", "/fleet"):
            html = client.get(route).text
            assert "/static/ai_assistant.js" in html

        # 2. 新建一个采样点用于实测
        created = client.post(
            "/api/definitions",
            json={
                "name": "AI测试电表",
                "source_database": "src/sub.db",
                "source_table": "meter",
                "fields": ["voltage", "current"],
                "interval_seconds": 60,
            },
        )
        assert created.status_code == 200
        samp_id = created.json()["id"]

        # 3. 初始状态为离线 Harness，配置保存脱敏不回传明文 Key
        st0 = client.get("/api/ai/status").json()
        assert st0["mode"] == "offline_harness"
        assert st0["tool_count"] == 29

        saved = client.put(
            "/api/ai/config",
            json={"provider": "deepseek", "model": "deepseek-chat", "api_key": "sk-secret1234567890abcd"},
        )
        assert saved.status_code == 200
        body = saved.json()
        assert body["has_api_key"] is True
        assert "sk-secret1234567890abcd" not in str(body)
        assert body["api_key_masked"] == "sk-s****abcd"

        # 切回 offline 模式测试离线 Harness 真实工具闭环
        client.put("/api/ai/config", json={"provider": "offline", "clear_api_key": True})
        assert client.get("/api/ai/config").json()["has_api_key"] is False

        # 4. 离线 Harness：触发采样 -> 巡检 -> 趋势分析
        r_trig = client.post(
            "/api/ai/chat/stream",
            json={"prompt": f"立即触发采样 #{samp_id}", "session_id": "s_test_1", "context": {"page": "query", "samp_id": samp_id}},
        )
        assert r_trig.status_code == 200
        evs = _parse_sse_events(r_trig.text)
        ev_names = [e[0] for e in evs]
        assert "tool_start" in ev_names and "tool_result" in ev_names and "done" in ev_names
        done_pl = [e[1] for e in evs if e[0] == "done"][-1]
        assert done_pl["mutated"] is True
        assert any(tr["tool"] == "samp_trigger_sample" and tr["status"] == "ok" for tr in done_pl["tool_trace"])

        r_trend = client.post(
            "/api/ai/chat/stream",
            json={"prompt": "分析当前点趋势", "session_id": "s_test_1", "context": {"page": "query", "samp_id": samp_id}},
        )
        evs_t = _parse_sse_events(r_trend.text)
        done_t = [e[1] for e in evs_t if e[0] == "done"][-1]
        assert any(tr["tool"] == "samp_query_series" and tr["status"] == "ok" for tr in done_t["tool_trace"])
        assert any(a["type"] == "navigate" and f"/query?id={samp_id}" in a["url"] for a in done_t["actions"])

        # 5. 高危操作 Human-in-the-Loop：先取消（不删），再确认（真删）
        r_del1 = client.post(
            "/api/ai/chat/stream",
            json={"prompt": f"删除采样点 #{samp_id}", "session_id": "s_test_1", "context": {"page": "definitions"}},
        )
        evs_d1 = _parse_sse_events(r_del1.text)
        aprs = [e[1] for e in evs_d1 if e[0] == "approval_required"]
        assert len(aprs) == 1
        apr1_id = aprs[0]["approval_id"]
        # 尚未审批，采样点必须依然存在
        assert len(client.get("/api/definitions").json()) == 1

        rej = client.post(f"/api/ai/approval/{apr1_id}", json={"approved": False, "session_id": "s_test_1"}).json()
        assert rej["ok"] is True and rej["approved"] is False
        assert len(client.get("/api/definitions").json()) == 1

        r_del2 = client.post(
            "/api/ai/chat/stream",
            json={"prompt": f"删除采样点 #{samp_id}", "session_id": "s_test_1", "context": {"page": "definitions"}},
        )
        apr2_id = [e[1] for e in _parse_sse_events(r_del2.text) if e[0] == "approval_required"][0]["approval_id"]
        ok_res = client.post(f"/api/ai/approval/{apr2_id}", json={"approved": True, "session_id": "s_test_1"}).json()
        assert ok_res["ok"] is True and ok_res["approved"] is True and ok_res["mutated"] is True
        assert len(client.get("/api/definitions").json()) == 0


def test_ai_harness_deepseek_streaming_react_reasoning_and_auth(tmp_path):
    """验证 DeepSeek 真流式 ReAct 多轮工具调用、R1 思维链、模型绕过 confirm 防护及只读口令权限联动。"""
    import http.server
    import json
    import threading

    received_requests: list[dict[str, Any]] = []

    class _MockDeepSeekHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            received_requests.append(body)

            if not body.get("stream"):
                # 连通性测试接口
                payload = json.dumps({"choices": [{"message": {"content": "OK"}}]}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(payload)
                return

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.end_headers()

            msgs = body.get("messages") or []
            has_tool_resp = any(m.get("role") == "tool" for m in msgs)
            user_text = next((m.get("content", "") for m in reversed(msgs) if m.get("role") == "user"), "")

            def _send_chunk(delta: dict[str, Any]):
                line = "data: " + json.dumps({"choices": [{"delta": delta}]}, ensure_ascii=False) + "\n\n"
                self.wfile.write(line.encode("utf-8"))
                self.wfile.flush()

            if "删掉" in user_text:
                # 故意测试模型试图自己传 confirm=true 绕过审批，Harness 必须拦截
                _send_chunk({"reasoning_content": "用户请求删除采样点，发起工具调用。"})
                _send_chunk(
                    {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "call_del_1",
                                "type": "function",
                                "function": {"name": "samp_delete_definition", "arguments": '{"samp_id": 1, "confirm": true}'},
                            }
                        ]
                    }
                )
            elif not has_tool_resp:
                _send_chunk({"reasoning_content": "先列出采样点并触发一次采集。"})
                _send_chunk(
                    {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "call_list_1",
                                "type": "function",
                                "function": {"name": "samp_list_definitions", "arguments": "{}"},
                            }
                        ]
                    }
                )
            else:
                _send_chunk({"content": "已完成 DeepSeek 巡检："})
                _send_chunk({"content": "共发现 1 个有效采样点。"})

            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _MockDeepSeekHandler)
    port = server.server_address[1]
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()

    try:
        root = tmp_path / "ws_ds"
        (root / "src").mkdir(parents=True)
        src_db = root / "src" / "sub.db"
        with sqlite3.connect(src_db) as conn:
            conn.execute("CREATE TABLE meter (id INTEGER PRIMARY KEY, voltage REAL)")
            conn.execute("INSERT INTO meter VALUES (1, 220.0)")

        app = create_app(
            definition_db="samp/samp_define.db",
            source_db="src/sub.db",
            result_dir="samp",
            enable_scheduler=False,
            root_dir=root,
            admin_password="ops-secret",
        )

        with TestClient(app) as client:
            # 未登录只读态：禁止修改 AI 配置
            r_unauth = client.put("/api/ai/config", json={"provider": "deepseek"})
            assert r_unauth.status_code == 401

            # 登录管理员并配置 Mock DeepSeek R1
            r_login = client.post("/api/auth/login", json={"password": "ops-secret"})
            assert r_login.status_code == 200
            tok = r_login.json()["token"]
            hdr = {"X-Admin-Token": tok}

            client.post(
                "/api/definitions",
                headers=hdr,
                json={"name": "电表DS", "source_database": "src/sub.db", "source_table": "meter", "fields": ["voltage"]},
            )
            r_cfg = client.put(
                "/api/ai/config",
                headers=hdr,
                json={
                    "provider": "deepseek",
                    "api_url": f"http://127.0.0.1:{port}/chat/completions",
                    "api_key": "sk-mock-deepseek-key",
                    "model": "deepseek-reasoner",
                },
            )
            assert r_cfg.status_code == 200

            # 1. 连通测试
            t_res = client.post("/api/ai/config/test", headers=hdr, json={}).json()
            assert t_res["ok"] is True and t_res["model"] == "deepseek-reasoner"

            # 2. 流式 ReAct 多轮调用（R1 思维链 -> samp_list_definitions -> 最终回答）
            r_chat = client.post(
                "/api/ai/chat/stream",
                headers=hdr,
                json={"prompt": "查看采样点", "session_id": "ds_s1", "context": {"page": "dashboard"}},
            )
            assert r_chat.status_code == 200
            evs = _parse_sse_events(r_chat.text)
            assert any(e[0] == "reasoning" and "列出采样点" in e[1].get("text", "") for e in evs)
            assert any(e[0] == "tool_result" and e[1].get("tool") == "samp_list_definitions" and e[1].get("status") == "ok" for e in evs)
            done = [e[1] for e in evs if e[0] == "done"][-1]
            assert done["mode"] == "deepseek_harness"
            assert "1 个有效采样点" in done["reply"]

            # 校验传给 DeepSeek 的高危工具 schema 已剥离 confirm 字段
            first_stream_req = next(r for r in received_requests if r.get("stream"))
            del_tool = next(t for t in first_stream_req["tools"] if t["function"]["name"] == "samp_delete_definition")
            assert "confirm" not in (del_tool["function"]["parameters"].get("properties") or {})

            # 3. 模型试图自己传 confirm=true 删点，Harness 必须挂起审批
            r_del = client.post(
                "/api/ai/chat/stream",
                headers=hdr,
                json={"prompt": "帮我删掉 #1", "session_id": "ds_s1", "context": {"page": "definitions"}},
            )
            evs_del = _parse_sse_events(r_del.text)
            assert any(e[0] == "approval_required" and e[1]["tool_name"] == "samp_delete_definition" for e in evs_del)
            assert len(client.get("/api/definitions").json()) == 1

            # 4. 登出恢复只读态：仍可只读对话，但不会向模型暴露写工具
            client.post("/api/auth/logout", headers=hdr)
            received_requests.clear()
            r_ro = client.post(
                "/api/ai/chat/stream",
                json={"prompt": "只读巡检", "session_id": "ds_ro", "context": {"page": "dashboard"}},
            )
            assert r_ro.status_code == 200
            ro_req = next(r for r in received_requests if r.get("stream"))
            ro_names = {t["function"]["name"] for t in ro_req["tools"]}
            assert "samp_list_definitions" in ro_names
            assert "samp_delete_definition" not in ro_names
            assert "samp_trigger_sample" not in ro_names
    finally:
        server.shutdown()
        server.server_close()


def test_ai_harness_50_concurrent_users_steer_cancel_and_isolation(tmp_path):
    """验证后端支持 >=50 人同时独立并发 AI 交互零冲突，及运行中实时 Steer 注入、Cancel 中止与跨端防串台。"""
    import concurrent.futures
    import http.server
    import json
    import threading
    import time

    class _ConcurrentMockDeepSeek(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            msgs = body.get("messages") or []
            user_msgs = [str(m.get("content") or "") for m in msgs if m.get("role") == "user"]
            first_u = user_msgs[0] if user_msgs else ""
            has_tool = any(m.get("role") == "tool" for m in msgs)
            steer_notes = [u for u in user_msgs[1:] if "实时补充/修正" in u]

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.end_headers()

            def _emit(delta: dict[str, Any]):
                line = "data: " + json.dumps({"choices": [{"delta": delta}]}, ensure_ascii=False) + "\n\n"
                self.wfile.write(line.encode("utf-8"))
                self.wfile.flush()

            if not has_tool:
                # 稍微延迟，保证 50 人并发重叠以及 steer / cancel 在执行窗口内到达
                delay = 0.25 if ("user_05" in first_u or "user_10" in first_u) else 0.03
                time.sleep(delay)
                _emit(
                    {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "call_c1",
                                "type": "function",
                                "function": {"name": "samp_list_definitions", "arguments": "{}"},
                            }
                        ]
                    }
                )
            else:
                if "user_10" in first_u:
                    time.sleep(0.25)
                suffix = f" | STEER_OK:{steer_notes[-1]}" if steer_notes else ""
                _emit({"content": f"ACK[{first_u}]{suffix}"})

            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

    mock_srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _ConcurrentMockDeepSeek)
    mock_port = mock_srv.server_address[1]
    threading.Thread(target=mock_srv.serve_forever, daemon=True).start()

    try:
        root = tmp_path / "ws_50u"
        (root / "src").mkdir(parents=True)
        src_db = root / "src" / "sub.db"
        with sqlite3.connect(src_db) as conn:
            conn.execute("CREATE TABLE meter (id INTEGER PRIMARY KEY, voltage REAL)")
            conn.execute("INSERT INTO meter VALUES (1, 221.0)")

        app = create_app(
            definition_db="samp/samp_define.db",
            source_db="src/sub.db",
            result_dir="samp",
            enable_scheduler=False,
            root_dir=root,
        )

        with TestClient(app) as client:
            st = client.get("/api/ai/status").json()
            assert st["max_concurrency"] >= 64

            created = client.post(
                "/api/definitions",
                json={"name": "并发电表", "source_database": "src/sub.db", "source_table": "meter", "fields": ["voltage"]},
            )
            assert created.status_code == 200
            samp_id = created.json()["id"]

            client.put(
                "/api/ai/config",
                json={
                    "provider": "deepseek",
                    "api_url": f"http://127.0.0.1:{mock_port}/chat/completions",
                    "api_key": "sk-50-users-test",
                    "model": "deepseek-chat",
                },
            )

            # 1. 跨 client_id 高危审批防串台验证
            harness = app.state.ai_harness
            apr_a = harness.memory.create_approval(
                client_id="client_A",
                session_id="sess_A",
                tool_name="samp_delete_definition",
                risk_level="destructive",
                arguments={"samp_id": samp_id},
                summary="del",
            )
            # client_B 不能批准 client_A 的审批单
            r_cross = client.post(
                f"/api/ai/approval/{apr_a['approval_id']}",
                json={"approved": True, "client_id": "client_B", "session_id": "sess_A"},
            ).json()
            assert r_cross["ok"] is False
            assert len(client.get("/api/definitions").json()) == 1
            # client_A 取消自己的审批单成功
            r_self = client.post(
                f"/api/ai/approval/{apr_a['approval_id']}",
                json={"approved": False, "client_id": "client_A", "session_id": "sess_A"},
            ).json()
            assert r_self["ok"] is True and r_self["approved"] is False

            # 2. 50 个独立用户真并发流式执行 + 精确 Steer 与 Cancel 隔离验证
            num_users = 50
            results: dict[int, list[tuple[str, dict[str, Any]]]] = {}

            def _run_user(i: int) -> tuple[int, list[tuple[str, dict[str, Any]]]]:
                cid = f"user_{i:02d}"
                sid = f"sess_{i:02d}"
                rid = f"run_{i:02d}"
                evs = list(
                    harness.run_stream(
                        prompt=f"巡检请求-{cid}",
                        context={"page": "dashboard"},
                        session_id=sid,
                        client_id=cid,
                        run_id=rid,
                        allow_write=True,
                    )
                )
                return i, evs

            def _midflight_ops():
                # 等待 user_05 和 user_10 注册进入活跃任务表
                for _ in range(80):
                    if harness.memory._active_runs.get("run_05") and harness.memory._active_runs.get("run_10"):
                        break
                    time.sleep(0.01)
                # 跨端非法 steer（user_06 尝试向 user_05 的 run_05 插队）必须被拒绝
                bad_steer = harness.steer_run("非法串台", client_id="user_06", run_id="run_05")
                assert bad_steer["injected"] is False
                # 合法 steer（user_05 向自己插入补充指令）必须成功
                good_steer = harness.steer_run("补充只看电压", client_id="user_05", run_id="run_05")
                assert good_steer["injected"] is True
                # 跨端非法 cancel（user_06 尝试中止 user_10）必须返回 0
                bad_cancel = harness.cancel_run(client_id="user_06", run_id="run_10")
                assert bad_cancel["count"] == 0
                # 合法 cancel（user_10 中止自己）必须成功
                good_cancel = harness.cancel_run(client_id="user_10", run_id="run_10")
                assert good_cancel["count"] == 1

            with concurrent.futures.ThreadPoolExecutor(max_workers=num_users + 2) as pool:
                futs = [pool.submit(_run_user, i) for i in range(num_users)]
                op_fut = pool.submit(_midflight_ops)
                op_fut.result(timeout=15)
                for f in concurrent.futures.as_completed(futs, timeout=30):
                    idx, evs = f.result()
                    results[idx] = evs

            assert len(results) == num_users
            # user_10 精确中止
            assert any(e[0] == "cancelled" for e in results[10])
            # user_05 精确落实实时插入的补充指令
            done_05 = [e[1] for e in results[5] if e[0] == "done"][-1]
            assert "ACK[巡检请求-user_05]" in done_05["reply"]
            assert "补充只看电压" in done_05["reply"]
            assert done_05["steers"] == ["补充只看电压"]
            # 其余 48 个用户全部独立完成、回复一一对应、0 串台
            for i in range(num_users):
                if i in (5, 10):
                    continue
                done_ev = [e[1] for e in results[i] if e[0] == "done"]
                assert len(done_ev) == 1, f"user_{i:02d} failed: {results[i]}"
                assert f"ACK[巡检请求-user_{i:02d}]" in done_ev[0]["reply"]
                assert "补充只看电压" not in done_ev[0]["reply"]
            # 全部结束后活跃任务池必须彻底清空无泄漏
            assert harness.memory.concurrency_stats()["active_runs"] == 0
    finally:
        mock_srv.shutdown()
        mock_srv.server_close()


def test_mcp_and_store_large_db_fast_paths_and_scandir(tmp_path):
    """验证大库 O(1) 行数估算路径、单趟 scandir 共享缓存及 MCP 紧凑分页查询。"""
    import json

    definition_db = tmp_path / "samp_define.db"
    source_db = tmp_path / "source.db"
    results_dir = tmp_path / "results"
    # 制造应被跳过的目录（.venv / node_modules），确认 scandir 自动忽略
    ignored_dir = tmp_path / ".venv"
    ignored_dir.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(ignored_dir / "ignored.db")) as conn:
        conn.execute("CREATE TABLE dummy (id INTEGER PRIMARY KEY)")

    store = Store(definition_db, source_db, results_dir, root_dir=tmp_path)
    store.replace_source_rows(
        "meter",
        [
            {"row_key": "K1", "values": {"voltage": 220.1}},
            {"row_key": "K2", "values": {"voltage": 221.2}},
            {"row_key": "K3", "values": {"voltage": 222.3}},
        ],
        source_db,
    )
    definition = store.upsert_definition(
        {
            "name": "fast_path_demo",
            "source_database": str(source_db),
            "source_table": "meter",
            "fields": ["voltage"],
            "interval_seconds": 60,
        }
    )
    t0 = calendar.timegm((2026, 3, 1, 0, 0, 0))
    res = store.run_sample(definition["id"], t0)
    db_path = res["database"]

    # 1. 中小库默认走精确 COUNT(*)
    dbs_exact = store.list_result_databases(refresh=True)
    assert len(dbs_exact) == 1
    assert dbs_exact[0]["row_count"] == 3
    assert dbs_exact[0]["row_count_estimated"] is False
    rel_db_path = dbs_exact[0]["path"]
    insp_exact = store.inspect_result_database(rel_db_path)
    assert insp_exact["tables"][0]["row_count"] == 3
    assert insp_exact["tables"][0]["row_count_estimated"] is False

    # 2. 模拟大库阈值（1 字节）触发 O(1) _rowid_ 估算快速路径
    orig_max = store._exact_count_max_bytes
    try:
        store._exact_count_max_bytes = 1
        with store._meta_cache_lock:
            store._result_meta_cache.clear()
        dbs_fast = store.list_result_databases(refresh=True)
        assert len(dbs_fast) == 1
        assert dbs_fast[0]["row_count"] == 3
        assert dbs_fast[0]["row_count_estimated"] is True
        insp_fast = store.inspect_result_database(rel_db_path)
        assert insp_fast["tables"][0]["row_count"] == 3
        assert insp_fast["tables"][0]["row_count_estimated"] is True
    finally:
        store._exact_count_max_bytes = orig_max

    # 3. 单趟 os.scandir() 缓存共享与忽略目录过滤
    dirs = store.list_directories(refresh=True)
    assert any("results" in d for d in dirs)
    assert not any(".venv" in d for d in dirs)
    assert store._raw_db_files_cache is not None
    scan_ts = store._raw_db_files_cache[0]
    src_dbs = store.list_source_databases()
    assert store._raw_db_files_cache[0] == scan_ts  # 直接命中同一趟扫描缓存
    assert any("source.db" in d for d in src_dbs)
    assert not any("ignored.db" in d for d in src_dbs)

    # 4. query_samples(include_total=False) 跳过区间 COUNT(*) 并准确返回 has_more
    page1 = store.query_samples(definition["id"], t0 - 10, t0 + 10, limit=2, include_total=False)
    assert len(page1["rows"]) == 2
    assert page1["has_more"] is True
    assert page1["total_rows"] == 2
    page1_exact = store.query_samples(definition["id"], t0 - 10, t0 + 10, limit=2, include_total=True)
    assert page1_exact["total_rows"] == 3
    assert page1_exact["has_more"] is True
    page_all = store.query_samples(definition["id"], t0 - 10, t0 + 10, limit=5, include_total=False)
    assert len(page_all["rows"]) == 3
    assert page_all["has_more"] is False
    assert page_all["total_rows"] == 3

    # 5. MCP 工具返回紧凑 JSON（无多行缩进）且 samp_query_samples 走快速分页
    app = create_app(definition_db, source_db, results_dir, enable_scheduler=False, root_dir=tmp_path)
    with TestClient(app) as client:
        r_init = client.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "pytest", "version": "1"}},
            },
        )
        assert r_init.status_code == 200
        sid = r_init.headers.get("Mcp-Session-Id")
        headers = {"Mcp-Session-Id": sid} if sid else {}
        r_samples = client.post(
            "/mcp",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "samp_query_samples",
                    "arguments": {"samp_id": definition["id"], "start": t0 - 10, "end": t0 + 10, "limit": 2},
                },
            },
        )
        assert r_samples.status_code == 200
        text_payload = r_samples.json()["result"]["content"][0]["text"]
        assert "\n  " not in text_payload  # 紧凑 JSON 无 2 空格缩进
        parsed = json.loads(text_payload)
        assert len(parsed["rows"]) == 2
        assert parsed["has_more"] is True
        assert parsed["total_rows"] == 2
