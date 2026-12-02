/* SAMP 多节点边缘汇聚中心逻辑：跨站并发巡检、节点增删改测通、告警汇总与跨站远程消警 */

(function () {
  const {
    $,
    esc,
    t,
    ICONS,
    api,
    toast,
    confirmModal,
    formatTime,
    formatBytes,
    buildThresholdQueryUrl,
    initChrome,
    onLangChange
  } = window.SAMP;

  const state = {
    overview: null,
    subTab: "alarms",
    groupFilter: "",
    statusFilter: "all",
    keyword: "",
    selectedNodeId: "",
    autoTimer: null
  };

  function statusBadge(st) {
    if (st === "online") return `<span class="badge ok">${esc(t("fleet.st_online"))}</span>`;
    if (st === "degraded") return `<span class="badge warn">${esc(t("fleet.st_degraded"))}</span>`;
    if (st === "offline") return `<span class="badge danger">${esc(t("fleet.st_offline"))}</span>`;
    return `<span class="badge muted">${esc(t("fleet.st_disabled"))}</span>`;
  }

  function renderMetrics() {
    const s = state.overview?.summary;
    if (!s) return;
    const activeOnline = (s.online_nodes || 0) + (s.degraded_nodes || 0);
    $("fl-online").textContent = `${activeOnline} / ${s.total_nodes || 0}`;
    $("fl-online").className = `metric-val ${s.offline_nodes > 0 ? "danger" : s.degraded_nodes > 0 ? "warn" : "ok"}`;
    $("fl-dot").className = `dot ${s.offline_nodes > 0 ? "danger" : s.degraded_nodes > 0 ? "warn" : "ok"}`;
    $("fl-defs").textContent = `${s.enabled_definitions || 0} / ${s.total_definitions || 0}`;
    $("fl-rows").textContent = String(s.total_rows || 0);
    $("fl-size").textContent = formatBytes(s.total_size_bytes || 0);
    $("fl-faults").textContent = String(s.fault_definitions || 0);
    $("fl-faults").className = `metric-val ${(s.fault_definitions || 0) > 0 ? "danger" : ""}`;
    $("fl-alarms").textContent = String(s.unacked_alarms || 0);
    $("fl-alarms").className = `metric-val ${(s.unacked_alarms || 0) > 0 ? "warn" : ""}`;

    const ab = $("fl-alarm-badge");
    if (ab) {
      ab.textContent = String((state.overview?.alarms || []).length);
      ab.classList.toggle("hidden", !(state.overview?.alarms || []).length);
    }
    const fb = $("fl-fault-badge");
    if (fb) {
      fb.textContent = String((state.overview?.faults || []).length);
      fb.classList.toggle("hidden", !(state.overview?.faults || []).length);
    }
    $("fl-last-poll").textContent = formatTime(state.overview?.time, true);
  }

  function renderFilterOptions() {
    const groups = state.overview?.groups || [];
    const gSel = $("fl-group-filter");
    if (gSel) {
      const prev = state.groupFilter;
      gSel.innerHTML =
        `<option value="">${esc(t("fleet.all_groups"))}</option>` +
        groups.map((g) => `<option value="${esc(g)}">${esc(g)}</option>`).join("");
      gSel.value = groups.includes(prev) ? prev : "";
      state.groupFilter = gSel.value;
    }

    const nodes = state.overview?.nodes || [];
    const nSel = $("fl-node-scope");
    if (nSel) {
      const prev = state.selectedNodeId;
      nSel.innerHTML =
        `<option value="">${esc(t("fleet.filter_node_all"))}</option>` +
        nodes.map((n) => `<option value="${n.id}">${esc(n.name)}</option>`).join("");
      nSel.value = nodes.some((n) => String(n.id) === String(prev)) ? String(prev) : "";
      state.selectedNodeId = nSel.value;
    }
  }

  function renderNodesTable() {
    const tbody = $("fl-nodes-tbody");
    const kw = state.keyword.trim().toLowerCase();
    const list = (state.overview?.nodes || []).filter((n) => {
      if (state.groupFilter && n.group_name !== state.groupFilter) return false;
      if (state.statusFilter !== "all" && n.status !== state.statusFilter) return false;
      if (kw && !`${n.name} ${n.group_name} ${n.base_url} ${n.error || ""}`.toLowerCase().includes(kw)) return false;
      return true;
    });
    if (!list.length) {
      tbody.innerHTML = `<tr><td colspan="11" class="empty-cell">${esc(t("empty.dash"))}</td></tr>`;
      return;
    }

    tbody.innerHTML = list
      .map((n) => {
        const selected = String(state.selectedNodeId) === String(n.id) ? " selected" : "";
        const localTag = n.is_local ? ` <span class="badge ok">${esc(t("fleet.local_tag"))}</span>` : "";
        const dashHref = n.is_local ? "/dashboard" : `${n.base_url}/dashboard`;
        const schedBadge =
          n.scheduler_state === "running"
            ? `<span class="badge ok">${esc(t("state.running"))}</span>`
            : n.scheduler_state === "off"
            ? `<span class="badge muted">${esc(t("state.disabled_sched"))}</span>`
            : `<span class="badge danger">${esc(n.error || t("state.error"))}</span>`;
        const alarmCell =
          (n.unacked_alarms || 0) > 0
            ? `<span class="badge danger">${n.unacked_alarms}</span>`
            : `<span class="text-muted">0</span>`;
        const remoteBtns = n.is_local
          ? ""
          : `
            <button type="button" class="btn xs icon-only" data-fleet-test="${n.id}" title="${esc(t("fleet.test_conn"))}">${ICONS.refresh}</button>
            <button type="button" class="btn xs icon-only" data-fleet-edit="${n.id}" title="${esc(t("action.edit"))}">${ICONS.edit}</button>
            <button type="button" class="btn xs icon-only danger" data-fleet-del="${n.id}" data-name="${esc(n.name)}" title="${esc(t("action.delete"))}">${ICONS.trash}</button>`;

        return `
          <tr class="fleet-node-row${selected}" data-node-id="${n.id}">
            <td><strong>${esc(n.name)}</strong>${localTag}</td>
            <td>${esc(n.group_name)}</td>
            <td title="${esc(n.error || "")}">${statusBadge(n.status)}</td>
            <td class="mono cell-ellipsis" title="${esc(n.base_url || location.origin)}">${esc(n.base_url || location.origin)}</td>
            <td class="num mono">${n.latency_ms !== null && n.latency_ms !== undefined ? esc(n.latency_ms) : esc(t("empty.dash"))}</td>
            <td class="num mono">${n.enabled_definitions} / ${n.definitions}</td>
            <td class="num mono">${n.total_rows}</td>
            <td class="num mono">${esc(formatBytes(n.total_size_bytes || 0))}</td>
            <td class="cell-ellipsis-sm" title="${esc(n.error || "")}">${schedBadge}</td>
            <td class="num">${alarmCell}</td>
            <td class="sticky-actions">
              <div class="cell-actions">
                <a class="btn xs icon-only" href="${esc(dashHref)}" target="${n.is_local ? "_self" : "_blank"}" rel="noopener" title="${esc(t("fleet.open_remote"))}">${ICONS.chart}</a>
                ${remoteBtns}
              </div>
            </td>
          </tr>`;
      })
      .join("");
  }

  function renderSubTables() {
    const scope = state.selectedNodeId;
    const alarms = (state.overview?.alarms || []).filter((a) => !scope || String(a.node_id) === String(scope));
    const aBody = $("fl-alarms-tbody");
    if (!alarms.length) {
      aBody.innerHTML = `<tr><td colspan="8" class="empty-cell">${esc(t("empty.dash"))}</td></tr>`;
    } else {
      aBody.innerHTML = alarms
        .map((a) => {
          const bound = a.direction === "high" ? `> ${a.max_value}` : `< ${a.min_value}`;
          const sevCls = a.severity === "critical" ? "danger" : "warn";
          const relCurve = buildThresholdQueryUrl(a);
          const curveHref = a.is_local ? relCurve : `${a.node_base_url}${relCurve}`;
          return `
            <tr class="row-error">
              <td class="num mono">${esc(formatTime(a.time, true))}</td>
              <td><strong>${esc(a.node_name)}</strong></td>
              <td>${esc(a.samp_name)} <span class="mono text-muted">${esc(a.table_name || "")}</span></td>
              <td class="mono">${esc(a.field)}</td>
              <td class="mono">${esc(a.row_key)}</td>
              <td class="num mono"><strong class="text-danger">${esc(a.value)}</strong> <span class="text-muted">(${esc(bound)})</span></td>
              <td><span class="badge ${sevCls}">${esc(t(a.severity === "critical" ? "sev.critical" : "sev.warn"))}</span></td>
              <td class="sticky-actions">
                <div class="cell-actions">
                  <a class="btn xs icon-only" href="${esc(curveHref)}" target="${a.is_local ? "_self" : "_blank"}" rel="noopener" title="${esc(t("alarm.view_curve"))}">${ICONS.chart}</a>
                  <button type="button" class="btn xs" data-fleet-ack="${a.id}" data-node-id="${a.node_id}" data-node-name="${esc(a.node_name)}">${esc(t("alarm.ack"))}</button>
                </div>
              </td>
            </tr>`;
        })
        .join("");
    }

    const faults = (state.overview?.faults || []).filter((f) => !scope || String(f.node_id) === String(scope));
    const fBody = $("fl-faults-tbody");
    if (!faults.length) {
      fBody.innerHTML = `<tr><td colspan="5" class="empty-cell">${esc(t("empty.dash"))}</td></tr>`;
    } else {
      fBody.innerHTML = faults
        .map((f) => {
          const editHref = f.is_local ? `/definitions?edit=${f.samp_id}` : `${f.node_base_url}/definitions?edit=${f.samp_id}`;
          return `
            <tr class="row-error">
              <td class="num mono">${esc(formatTime(f.time, true))}</td>
              <td><strong>${esc(f.node_name)}</strong></td>
              <td>${esc(f.samp_name)}</td>
              <td class="text-danger cell-ellipsis" title="${esc(f.message || "")}">${esc(f.message || "")}</td>
              <td class="sticky-actions">
                <div class="cell-actions">
                  <a class="btn xs icon-only" href="${esc(editHref)}" target="${f.is_local ? "_self" : "_blank"}" rel="noopener" title="${esc(t("action.edit"))}">${ICONS.edit}</a>
                </div>
              </td>
            </tr>`;
        })
        .join("");
    }
  }

  function setSubTab(tab) {
    state.subTab = tab;
    $("fl-sub-tabs").querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.sub === tab));
    $("fl-pane-alarms").classList.toggle("hidden", tab !== "alarms");
    $("fl-pane-faults").classList.toggle("hidden", tab !== "faults");
  }

  async function loadOverview() {
    try {
      state.overview = await api("/api/fleet/overview");
      renderMetrics();
      renderFilterOptions();
      renderNodesTable();
      renderSubTables();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function openNodeModal(node = null) {
    $("fleet-modal-title").textContent = t(node ? "fleet.modal_edit" : "fleet.modal_add");
    $("fn-id").value = node ? String(node.id) : "";
    $("fn-name").value = node ? node.name : "";
    $("fn-group").value = node ? node.group_name : "默认站区";
    $("fn-url").value = node ? node.base_url : "";
    $("fn-token").value = "";
    $("fn-timeout").value = node ? String(node.timeout_seconds ?? 3) : "3";
    $("fn-enabled").checked = node ? Boolean(node.enabled) : true;
    $("fleet-node-backdrop").classList.add("open");
    setTimeout(() => $("fn-name")?.focus(), 40);
  }

  function closeNodeModal() {
    $("fleet-node-backdrop").classList.remove("open");
  }

  async function saveNode() {
    const id = $("fn-id").value;
    const tokenVal = $("fn-token").value.trim();
    const payload = {
      name: $("fn-name").value.trim(),
      group_name: $("fn-group").value.trim() || "默认站区",
      base_url: $("fn-url").value.trim(),
      api_token: id ? (tokenVal ? tokenVal : null) : tokenVal,
      timeout_seconds: Math.max(1, Math.min(15, Number($("fn-timeout").value || 3))),
      enabled: $("fn-enabled").checked
    };
    try {
      await api(id ? `/api/fleet/nodes/${id}` : "/api/fleet/nodes", {
        method: id ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      toast(t("fleet.toast_saved"), "ok");
      closeNodeModal();
      await loadOverview();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function resetAutoTimer() {
    clearInterval(state.autoTimer);
    state.autoTimer = null;
    const sec = Number($("fl-auto")?.value || 0);
    if (sec > 0) {
      state.autoTimer = setInterval(() => {
        if (!document.hidden) loadOverview();
      }, sec * 1000);
    }
  }

  function bindEvents() {
    $("fl-group-filter").addEventListener("change", (e) => {
      state.groupFilter = e.target.value;
      renderNodesTable();
    });
    $("fl-status-filter").addEventListener("change", (e) => {
      state.statusFilter = e.target.value;
      renderNodesTable();
    });
    $("fl-search").addEventListener("input", (e) => {
      state.keyword = e.target.value;
      renderNodesTable();
    });
    $("fl-auto").addEventListener("change", resetAutoTimer);
    $("btn-fleet-add").addEventListener("click", () => openNodeModal(null));
    $("btn-fleet-poll").addEventListener("click", loadOverview);

    $("fl-sub-tabs").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-sub]");
      if (btn) setSubTab(btn.dataset.sub);
    });
    $("fl-node-scope").addEventListener("change", (e) => {
      state.selectedNodeId = e.target.value;
      renderNodesTable();
      renderSubTables();
    });

    $("fl-nodes-tbody").addEventListener("click", async (e) => {
      const testBtn = e.target.closest("[data-fleet-test]");
      if (testBtn) {
        e.stopPropagation();
        const nid = Number(testBtn.dataset.fleetTest);
        const node = (state.overview?.nodes || []).find((n) => n.id === nid);
        try {
          const res = await api(`/api/fleet/nodes/${nid}/test`, { method: "POST" });
          toast(
            res.ok
              ? t("fleet.toast_test_ok", { name: node?.name || `#${nid}`, ms: res.latency_ms, defs: res.definitions })
              : t("fleet.toast_test_err", { name: node?.name || `#${nid}`, err: res.error || "offline" }),
            res.ok ? "ok" : "error"
          );
          await loadOverview();
        } catch (err) {
          toast(err.message, "error");
        }
        return;
      }

      const editBtn = e.target.closest("[data-fleet-edit]");
      if (editBtn) {
        e.stopPropagation();
        const nid = Number(editBtn.dataset.fleetEdit);
        try {
          const listRes = await api("/api/fleet/nodes");
          const found = (listRes.nodes || []).find((n) => n.id === nid);
          if (found) openNodeModal(found);
        } catch (err) {
          toast(err.message, "error");
        }
        return;
      }

      const delBtn = e.target.closest("[data-fleet-del]");
      if (delBtn) {
        e.stopPropagation();
        const nid = Number(delBtn.dataset.fleetDel);
        const nm = delBtn.dataset.name || `#${nid}`;
        const ok = await confirmModal({
          title: t("fleet.confirm_del_title"),
          body: t("fleet.confirm_del_body", { name: nm }),
          confirmText: t("action.delete")
        });
        if (!ok) return;
        try {
          await api(`/api/fleet/nodes/${nid}`, { method: "DELETE" });
          toast(t("fleet.toast_deleted", { name: nm }), "ok");
          if (String(state.selectedNodeId) === String(nid)) state.selectedNodeId = "";
          await loadOverview();
        } catch (err) {
          toast(err.message, "error");
        }
        return;
      }

      if (e.target.closest("a")) return;
      const tr = e.target.closest("tr[data-node-id]");
      if (!tr) return;
      const clickedId = tr.dataset.nodeId;
      state.selectedNodeId = String(state.selectedNodeId) === String(clickedId) ? "" : clickedId;
      $("fl-node-scope").value = state.selectedNodeId;
      renderNodesTable();
      renderSubTables();
    });

    $("fl-alarms-tbody").addEventListener("click", async (e) => {
      const btn = e.target.closest("[data-fleet-ack]");
      if (!btn) return;
      const alarmId = Number(btn.dataset.fleetAck);
      const nodeId = Number(btn.dataset.nodeId);
      const nodeName = btn.dataset.nodeName || "";
      try {
        await api(`/api/fleet/nodes/${nodeId}/alarms/${alarmId}/ack`, { method: "POST" });
        toast(t("fleet.toast_acked", { node: nodeName }), "ok");
        await loadOverview();
      } catch (err) {
        toast(err.message, "error");
      }
    });

    $("fleet-modal-close").addEventListener("click", closeNodeModal);
    $("fleet-modal-cancel").addEventListener("click", closeNodeModal);
    $("fleet-node-backdrop").addEventListener("click", (e) => {
      if (e.target === $("fleet-node-backdrop")) closeNodeModal();
    });
    $("fleet-modal-save").addEventListener("click", saveNode);

    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) loadOverview();
    });
    window.addEventListener("samp:auth-changed", () => loadOverview());
    onLangChange(() => {
      renderMetrics();
      renderFilterOptions();
      renderNodesTable();
      renderSubTables();
    });
  }

  initChrome({ pollGlobalAlarms: true });
  bindEvents();
  loadOverview();
  resetAutoTimer();
})();
