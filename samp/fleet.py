"""SAMP 多节点边缘汇聚引擎：并发聚合多台边缘工控机的运行状态、故障点与越限告警。"""

from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from .runtime_store import RuntimeStore
from .scheduler import SamplingScheduler
from .store import Store


class FleetAggregator:
    """跨站多边缘节点实时状态聚合器（支持本机零开销直读 + 远程并发容错拉取）。"""

    def __init__(self, store: Store, scheduler: SamplingScheduler, runtime_store: RuntimeStore):
        self.store = store
        self.scheduler = scheduler
        self.runtime_store = runtime_store

    def _local_status_payload(self) -> dict[str, Any]:
        value = self.store.status()
        snaps = self.scheduler.snapshot_all_definitions(value["items"])
        for item in value["items"]:
            item.update(snaps.get(item["id"], {}))
        value["scheduler"] = self.scheduler.snapshot_summary()
        value["threshold_alarms_unacked"] = self.runtime_store.count_unacked_threshold_alarms()
        value["threshold_alarms_recent"] = self.runtime_store.list_threshold_alarms(limit=50, only_unacked=True)
        return value

    @staticmethod
    def _http_json(
        url: str,
        *,
        method: str = "GET",
        token: str = "",
        timeout: float = 3.0,
    ) -> tuple[int, dict[str, Any]]:
        headers = {
            "Accept": "application/json",
            "User-Agent": "SAMP-Fleet/0.2.0",
        }
        if token:
            headers["X-Admin-Token"] = token
        req = urllib.request.Request(url, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            code = int(getattr(resp, "status", 200))
            raw = resp.read().decode("utf-8", errors="replace")
            return code, json.loads(raw) if raw.strip() else {}

    @staticmethod
    def _summarize_node_status(
        *,
        node_id: int,
        name: str,
        group_name: str,
        base_url: str,
        is_local: bool,
        enabled: bool,
        status_payload: dict[str, Any],
        latency_ms: float,
    ) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
        items = status_payload.get("items") or []
        sched = status_payload.get("scheduler") or {}
        alarms_raw = status_payload.get("threshold_alarms_recent") or []
        unacked_alarms = int(status_payload.get("threshold_alarms_unacked") or len(alarms_raw))

        total_rows = sum(int(it.get("total_rows") or 0) for it in items)
        total_size = sum(int(it.get("result_size_bytes") or 0) for it in items)
        result_dbs = sum(len(it.get("result_files") or []) for it in items)
        if result_dbs == 0 and status_payload.get("result_databases") is not None:
            result_dbs = int(status_payload.get("result_databases") or 0)

        faults: list[dict[str, Any]] = []
        for it in items:
            if it.get("last_status") == "error":
                faults.append(
                    {
                        "node_id": node_id,
                        "node_name": name,
                        "node_group": group_name,
                        "node_base_url": base_url,
                        "is_local": is_local,
                        "samp_id": it.get("id"),
                        "samp_name": it.get("name") or it.get("samp_name") or "",
                        "time": it.get("last_run_at"),
                        "message": it.get("last_error") or "采样失败",
                    }
                )

        alarms: list[dict[str, Any]] = []
        for a in alarms_raw:
            alarms.append(
                {
                    **a,
                    "node_id": node_id,
                    "node_name": name,
                    "node_group": group_name,
                    "node_base_url": base_url,
                    "is_local": is_local,
                }
            )

        sched_enabled = sched.get("enabled") is not False
        sched_err = bool(sched.get("last_error")) and not sched.get("last_success_at")
        sched_state = "off" if not sched_enabled else ("error" if sched_err else "running")
        health_status = "degraded" if (faults or unacked_alarms > 0 or sched_state == "error") else "online"

        node_summary = {
            "id": node_id,
            "name": name,
            "group_name": group_name,
            "base_url": base_url,
            "is_local": is_local,
            "enabled": enabled,
            "status": health_status,
            "latency_ms": round(latency_ms, 1),
            "error": "",
            "definitions": int(status_payload.get("definitions") if status_payload.get("definitions") is not None else len(items)),
            "enabled_definitions": int(
                status_payload.get("enabled")
                if status_payload.get("enabled") is not None
                else sum(1 for it in items if it.get("enabled"))
            ),
            "result_dbs": result_dbs,
            "total_rows": total_rows,
            "total_size_bytes": total_size,
            "scheduler_state": sched_state,
            "sampled": int(sched.get("sampled") or 0),
            "failed": int(sched.get("failed") or 0),
            "last_cycle_at": sched.get("last_cycle_at"),
            "fault_count": len(faults),
            "unacked_alarms": unacked_alarms,
            "updated_at": int(time.time()),
        }
        return node_summary, alarms, faults

    def _probe_remote_node(self, node: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
        nid = int(node["id"])
        name = str(node["name"])
        group_name = str(node.get("group_name") or "默认站区")
        base_url = str(node["base_url"]).rstrip("/")
        token = str(node.get("api_token") or "")
        timeout = float(node.get("timeout_seconds") or 3.0)

        if not node.get("enabled", True):
            return (
                {
                    "id": nid,
                    "name": name,
                    "group_name": group_name,
                    "base_url": base_url,
                    "is_local": False,
                    "enabled": False,
                    "status": "disabled",
                    "latency_ms": None,
                    "error": "",
                    "definitions": 0,
                    "enabled_definitions": 0,
                    "result_dbs": 0,
                    "total_rows": 0,
                    "total_size_bytes": 0,
                    "scheduler_state": "off",
                    "sampled": 0,
                    "failed": 0,
                    "last_cycle_at": None,
                    "fault_count": 0,
                    "unacked_alarms": 0,
                    "updated_at": int(time.time()),
                },
                [],
                [],
            )

        t0 = time.perf_counter()
        try:
            _, data = self._http_json(f"{base_url}/api/status", token=token, timeout=timeout)
            latency_ms = (time.perf_counter() - t0) * 1000.0
            return self._summarize_node_status(
                node_id=nid,
                name=name,
                group_name=group_name,
                base_url=base_url,
                is_local=False,
                enabled=True,
                status_payload=data,
                latency_ms=latency_ms,
            )
        except urllib.error.HTTPError as exc:
            err_msg = f"HTTP {exc.code}"
        except urllib.error.URLError as exc:
            err_msg = f"连接失败: {exc.reason}"
        except Exception as exc:
            err_msg = str(exc)

        from .runtime_log import get_runtime_logger
        rlog = get_runtime_logger()
        if rlog is not None:
            rlog.log_throttled(f"samp:fleet:{nid}", "WARNING", "fleet", "node_offline", f"边缘节点 {name} ({base_url}) 离线：{err_msg}", cooldown_sec=120.0)

        latency_ms = (time.perf_counter() - t0) * 1000.0
        return (
            {
                "id": nid,
                "name": name,
                "group_name": group_name,
                "base_url": base_url,
                "is_local": False,
                "enabled": True,
                "status": "offline",
                "latency_ms": round(latency_ms, 1),
                "error": err_msg,
                "definitions": 0,
                "enabled_definitions": 0,
                "result_dbs": 0,
                "total_rows": 0,
                "total_size_bytes": 0,
                "scheduler_state": "offline",
                "sampled": 0,
                "failed": 0,
                "last_cycle_at": None,
                "fault_count": 0,
                "unacked_alarms": 0,
                "updated_at": int(time.time()),
            },
            [],
            [],
        )

    def test_node(self, node_id: int) -> dict[str, Any]:
        node = self.runtime_store.get_edge_node(node_id, include_secret=True)
        if not node:
            raise KeyError(f"边缘节点 #{node_id} 不存在")
        summary, _, _ = self._probe_remote_node({**node, "enabled": True})
        return {
            "ok": summary["status"] in ("online", "degraded"),
            "status": summary["status"],
            "latency_ms": summary["latency_ms"],
            "definitions": summary["definitions"],
            "unacked_alarms": summary["unacked_alarms"],
            "error": summary["error"],
        }

    def ack_node_alarm(self, node_id: int, alarm_id: int) -> dict[str, Any]:
        if int(node_id) == 0:
            ok = self.runtime_store.ack_threshold_alarm(alarm_id)
            if not ok:
                raise KeyError("本机告警记录不存在")
            return {"ok": True, "node_id": 0, "alarm_id": alarm_id}

        node = self.runtime_store.get_edge_node(node_id, include_secret=True)
        if not node:
            raise KeyError(f"边缘节点 #{node_id} 不存在")
        base_url = str(node["base_url"]).rstrip("/")
        token = str(node.get("api_token") or "")
        timeout = float(node.get("timeout_seconds") or 3.0)
        try:
            code, body = self._http_json(
                f"{base_url}/api/alarms/thresholds/{int(alarm_id)}/ack",
                method="POST",
                token=token,
                timeout=timeout,
            )
            if 200 <= code < 300:
                return {"ok": True, "node_id": int(node_id), "alarm_id": int(alarm_id), "remote": body}
            raise RuntimeError(f"远端返回 HTTP {code}")
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read(200).decode("utf-8", errors="replace").strip()
            except Exception:
                pass
            raise RuntimeError(f"远端确认失败 (HTTP {exc.code}): {detail}") from exc
        except Exception as exc:
            raise RuntimeError(f"远端确认失败: {exc}") from exc

    def overview(self, include_local: bool = True) -> dict[str, Any]:
        """并发拉取本机与全部已注册边缘节点状态并输出汇聚视图快照。"""
        nodes_out: list[dict[str, Any]] = []
        alarms_out: list[dict[str, Any]] = []
        faults_out: list[dict[str, Any]] = []

        if include_local:
            t0 = time.perf_counter()
            local_payload = self._local_status_payload()
            host_label = socket.gethostname() or "local"
            n_sum, n_alarms, n_faults = self._summarize_node_status(
                node_id=0,
                name=f"本机 ({host_label})",
                group_name="本机中心",
                base_url="",
                is_local=True,
                enabled=True,
                status_payload=local_payload,
                latency_ms=(time.perf_counter() - t0) * 1000.0,
            )
            nodes_out.append(n_sum)
            alarms_out.extend(n_alarms)
            faults_out.extend(n_faults)

        remotes = self.runtime_store.list_edge_nodes(include_secret=True)
        if remotes:
            workers = max(1, min(8, len(remotes)))
            remote_results: dict[int, tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]] = {}
            with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="samp-fleet") as pool:
                fut_map = {pool.submit(self._probe_remote_node, r): int(r["id"]) for r in remotes}
                for fut in as_completed(fut_map):
                    nid = fut_map[fut]
                    remote_results[nid] = fut.result()
            # 保持原有排序稳定
            for r in remotes:
                n_sum, n_alarms, n_faults = remote_results[int(r["id"])]
                nodes_out.append(n_sum)
                alarms_out.extend(n_alarms)
                faults_out.extend(n_faults)

        alarms_out.sort(key=lambda x: int(x.get("time") or 0), reverse=True)
        faults_out.sort(key=lambda x: int(x.get("time") or 0), reverse=True)

        groups = sorted({str(n["group_name"]) for n in nodes_out})
        summary = {
            "total_nodes": len(nodes_out),
            "online_nodes": sum(1 for n in nodes_out if n["status"] == "online"),
            "degraded_nodes": sum(1 for n in nodes_out if n["status"] == "degraded"),
            "offline_nodes": sum(1 for n in nodes_out if n["status"] == "offline"),
            "disabled_nodes": sum(1 for n in nodes_out if n["status"] == "disabled"),
            "total_definitions": sum(int(n["definitions"]) for n in nodes_out),
            "enabled_definitions": sum(int(n["enabled_definitions"]) for n in nodes_out),
            "total_result_dbs": sum(int(n["result_dbs"]) for n in nodes_out),
            "total_rows": sum(int(n["total_rows"]) for n in nodes_out),
            "total_size_bytes": sum(int(n["total_size_bytes"]) for n in nodes_out),
            "fault_definitions": len(faults_out),
            "unacked_alarms": sum(int(n["unacked_alarms"]) for n in nodes_out),
        }
        return {
            "time": int(time.time()),
            "groups": groups,
            "summary": summary,
            "nodes": nodes_out,
            "alarms": alarms_out[:200],
            "faults": faults_out[:200],
        }
