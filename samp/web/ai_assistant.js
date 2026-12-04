/* SAMP 全站 DeepSeek + MCP Agent Harness 实用化 AI 助手弹窗
 * 特性：全站 5 页统一入口（顶栏按钮 + Ctrl+K）、悬浮可拖拽/右侧停靠双形态、
 * 16 套主题与中/英/俄三语实时联动、DeepSeek V3/R1 真流式 SSE、MCP 工具执行轨迹、
 * Human-in-the-Loop 高危二次确认卡片、页面上下文感知与 UI 动作联动。
 */
(function () {
  "use strict";

  const AI_I18N = {
    "zh-CN": {
      "ai.btn": "AI 助手",
      "ai.btn_title": "打开 SAMP AI 运维助手 (Ctrl+K)",
      "ai.title": "SAMP AI 助手",
      "ai.mode_deepseek": "DeepSeek",
      "ai.mode_llm": "LLM",
      "ai.mode_offline": "本地 Harness",
      "ai.ctx_dashboard": "大屏",
      "ai.ctx_definitions": "定义",
      "ai.ctx_runtime": "监控",
      "ai.ctx_query": "查询",
      "ai.ctx_fleet": "多节点",
      "ai.cfg_toggle": "模型与 DeepSeek 配置",
      "ai.new_chat": "新建会话",
      "ai.dock_toggle": "切换悬浮 / 右侧停靠",
      "ai.close": "关闭 (Esc)",
      "ai.cfg_provider": "模型源",
      "ai.cfg_model": "模型",
      "ai.cfg_url": "接口地址",
      "ai.cfg_key": "API Key",
      "ai.cfg_key_ph": "输入 sk-... 密钥",
      "ai.cfg_key_saved": "已配置（{mask}），留空保持不变",
      "ai.cfg_steps": "最大步数",
      "ai.cfg_temp": "温度",
      "ai.cfg_test": "测试连通",
      "ai.cfg_save": "保存配置",
      "ai.cfg_saved": "AI 配置已保存",
      "ai.cfg_testing": "测通中…",
      "ai.cfg_test_ok": "连通正常 · {ms}ms",
      "ai.cfg_custom_model": "自定义模型名…",
      "ai.readonly_tag": "只读态",
      "ai.input_ph": "输入运维或查询指令（Enter 发送，Shift+Enter 换行）",
      "ai.send": "发送",
      "ai.stop": "停止",
      "ai.thinking": "思考过程",
      "ai.trace_count": "调用 {n} 个 MCP 工具",
      "ai.risk_ro": "只读",
      "ai.risk_wr": "写",
      "ai.risk_ds": "高危",
      "ai.apr_title": "高危操作确认",
      "ai.apr_cancel": "取消",
      "ai.apr_confirm": "确认执行",
      "ai.apr_done": "已确认执行",
      "ai.apr_rejected": "已取消",
      "ai.stopped": "已停止生成。",
      "ai.empty_title": "基于 DeepSeek + 29 个 MCP 工具",
      "ai.empty_sub": "可直接巡检状态、排查故障、探索源库、分析趋势、触发采样与消警",
      "ai.p_deepseek": "DeepSeek",
      "ai.p_openai": "OpenAI 兼容",
      "ai.p_ollama": "Ollama 本地",
      "ai.p_offline": "离线 Harness",
      "ai.q_inspect": "每日值班巡检",
      "ai.q_alarms": "查未确认越限告警",
      "ai.q_storage": "结果库与孤儿库占用",
      "ai.q_fleet": "多节点跨站状态",
      "ai.q_defs": "采样点定义清单",
      "ai.q_sources": "探索源库与源表",
      "ai.q_logs": "排查近期失败日志",
      "ai.q_trigger_all": "触发全部采样",
      "ai.q_ack_all": "一键消警全部越限",
      "ai.q_trend": "分析当前点近期趋势",
      "ai.q_trigger_one": "立即采样当前点"
    },
    "en-US": {
      "ai.btn": "AI",
      "ai.btn_title": "Open SAMP AI Assistant (Ctrl+K)",
      "ai.title": "SAMP AI Assistant",
      "ai.mode_deepseek": "DeepSeek",
      "ai.mode_llm": "LLM",
      "ai.mode_offline": "Local Harness",
      "ai.ctx_dashboard": "Dashboard",
      "ai.ctx_definitions": "Definitions",
      "ai.ctx_runtime": "Runtime",
      "ai.ctx_query": "Query",
      "ai.ctx_fleet": "Fleet",
      "ai.cfg_toggle": "Model & DeepSeek Settings",
      "ai.new_chat": "New Chat",
      "ai.dock_toggle": "Toggle Floating / Docked",
      "ai.close": "Close (Esc)",
      "ai.cfg_provider": "Provider",
      "ai.cfg_model": "Model",
      "ai.cfg_url": "API URL",
      "ai.cfg_key": "API Key",
      "ai.cfg_key_ph": "Enter sk-... key",
      "ai.cfg_key_saved": "Saved ({mask}), leave blank to keep",
      "ai.cfg_steps": "Max Steps",
      "ai.cfg_temp": "Temp",
      "ai.cfg_test": "Test",
      "ai.cfg_save": "Save",
      "ai.cfg_saved": "AI config saved",
      "ai.cfg_testing": "Testing…",
      "ai.cfg_test_ok": "Connected · {ms}ms",
      "ai.cfg_custom_model": "Custom model…",
      "ai.readonly_tag": "Read-only",
      "ai.input_ph": "Ask or command SAMP (Enter to send, Shift+Enter newline)",
      "ai.send": "Send",
      "ai.stop": "Stop",
      "ai.thinking": "Reasoning",
      "ai.trace_count": "{n} MCP tool(s)",
      "ai.risk_ro": "RO",
      "ai.risk_wr": "WR",
      "ai.risk_ds": "RISK",
      "ai.apr_title": "High-Risk Action Approval",
      "ai.apr_cancel": "Cancel",
      "ai.apr_confirm": "Confirm & Run",
      "ai.apr_done": "Approved & executed",
      "ai.apr_rejected": "Cancelled",
      "ai.stopped": "Generation stopped.",
      "ai.empty_title": "DeepSeek + 29 MCP Tools",
      "ai.empty_sub": "Inspect status, diagnose errors, query trends, trigger sampling & ack alarms",
      "ai.p_deepseek": "DeepSeek",
      "ai.p_openai": "OpenAI Compatible",
      "ai.p_ollama": "Ollama Local",
      "ai.p_offline": "Offline Harness",
      "ai.q_inspect": "Daily Inspection",
      "ai.q_alarms": "Unacked Alarms",
      "ai.q_storage": "Storage & Orphans",
      "ai.q_fleet": "Fleet Overview",
      "ai.q_defs": "List Definitions",
      "ai.q_sources": "Explore Sources",
      "ai.q_logs": "Failed Logs",
      "ai.q_trigger_all": "Sample All Now",
      "ai.q_ack_all": "Ack All Alarms",
      "ai.q_trend": "Analyze Current Trend",
      "ai.q_trigger_one": "Sample Current Point"
    },
    "ru-RU": {
      "ai.btn": "ИИ",
      "ai.btn_title": "Открыть ИИ-помощник SAMP (Ctrl+K)",
      "ai.title": "ИИ-помощник SAMP",
      "ai.mode_deepseek": "DeepSeek",
      "ai.mode_llm": "LLM",
      "ai.mode_offline": "Локальный Harness",
      "ai.ctx_dashboard": "Панель",
      "ai.ctx_definitions": "Правила",
      "ai.ctx_runtime": "Монитор",
      "ai.ctx_query": "Запрос",
      "ai.ctx_fleet": "Узлы",
      "ai.cfg_toggle": "Настройки модели и DeepSeek",
      "ai.new_chat": "Новый чат",
      "ai.dock_toggle": "Окно / Справа",
      "ai.close": "Закрыть (Esc)",
      "ai.cfg_provider": "Провайдер",
      "ai.cfg_model": "Модель",
      "ai.cfg_url": "API URL",
      "ai.cfg_key": "API Key",
      "ai.cfg_key_ph": "Введите ключ sk-...",
      "ai.cfg_key_saved": "Сохранен ({mask}), пусто = без изм.",
      "ai.cfg_steps": "Шаги",
      "ai.cfg_temp": "Темп.",
      "ai.cfg_test": "Тест",
      "ai.cfg_save": "Сохранить",
      "ai.cfg_saved": "Настройки ИИ сохранены",
      "ai.cfg_testing": "Проверка…",
      "ai.cfg_test_ok": "Доступно · {ms}мс",
      "ai.cfg_custom_model": "Другая модель…",
      "ai.readonly_tag": "Только чтение",
      "ai.input_ph": "Введите запрос или команду (Enter — отправить)",
      "ai.send": "Отпр.",
      "ai.stop": "Стоп",
      "ai.thinking": "Рассуждение",
      "ai.trace_count": "Инструментов MCP: {n}",
      "ai.risk_ro": "ЧТ",
      "ai.risk_wr": "ЗАП",
      "ai.risk_ds": "РИСК",
      "ai.apr_title": "Подтверждение операции",
      "ai.apr_cancel": "Отмена",
      "ai.apr_confirm": "Выполнить",
      "ai.apr_done": "Выполнено",
      "ai.apr_rejected": "Отменено",
      "ai.stopped": "Генерация остановлена.",
      "ai.empty_title": "DeepSeek + 29 инструментов MCP",
      "ai.empty_sub": "Диагностика, журналы, тренды, запуск выборок и квитирование тревог",
      "ai.p_deepseek": "DeepSeek",
      "ai.p_openai": "OpenAI-совм.",
      "ai.p_ollama": "Ollama локально",
      "ai.p_offline": "Офлайн Harness",
      "ai.q_inspect": "Дежурный обход",
      "ai.q_alarms": "Активные тревоги",
      "ai.q_storage": "Хранилище и сироты",
      "ai.q_fleet": "Сводка узлов",
      "ai.q_defs": "Список правил",
      "ai.q_sources": "Источники БД",
      "ai.q_logs": "Журнал ошибок",
      "ai.q_trigger_all": "Собрать все",
      "ai.q_ack_all": "Квитировать все",
      "ai.q_trend": "Анализ тренда",
      "ai.q_trigger_one": "Собрать текущую"
    }
  };

  if (window.SAMP_I18N) {
    Object.keys(AI_I18N).forEach((lang) => {
      window.SAMP_I18N[lang] = Object.assign(window.SAMP_I18N[lang] || {}, AI_I18N[lang]);
    });
  }

  const STORAGE_KEY_DOCK = "samp_ai_dock_mode";
  const STORAGE_KEY_SESSION = "samp_ai_session_id";
  const STORAGE_KEY_MSGS = "samp_ai_messages_v1";

  const PROVIDER_DEFAULTS = {
    deepseek: { url: "https://api.deepseek.com/chat/completions", models: ["deepseek-chat", "deepseek-reasoner"] },
    openai_compatible: { url: "https://api.openai.com/v1/chat/completions", models: ["gpt-4o-mini", "gpt-4.1-mini", "deepseek-chat"] },
    ollama: { url: "http://127.0.0.1:11434/v1/chat/completions", models: ["qwen2.5:14b", "deepseek-r1:14b", "llama3.1:8b"] },
    offline: { url: "", models: ["offline-samp-harness"] }
  };

  const SPARK_SVG =
    '<svg class="ico ico-xs" viewBox="0 0 24 24"><path d="M12 3l1.9 5.3L19 10l-5.1 1.7L12 17l-1.9-5.3L5 10l5.1-1.7L12 3z"/><path d="M19 3l.7 1.8L21.5 5.5l-1.8.7L19 8l-.7-1.8-1.8-.7 1.8-.7L19 3z"/></svg>';

  let _open = false;
  let _docked = localStorage.getItem(STORAGE_KEY_DOCK) === "docked";
  let _cfgOpen = false;
  let _streaming = false;
  let _abortCtrl = null;
  let _status = { mode: "offline_harness", model: "offline-samp-harness", live_llm: false, allow_write: true, tool_count: 29 };
  let _cfgCache = null;
  let _sessionId = sessionStorage.getItem(STORAGE_KEY_SESSION) || `s_${Math.random().toString(36).slice(2, 12)}`;
  sessionStorage.setItem(STORAGE_KEY_SESSION, _sessionId);

  let _messages = [];
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY_MSGS);
    if (raw) _messages = JSON.parse(raw) || [];
  } catch {
    _messages = [];
  }

  function _saveMessages() {
    try {
      sessionStorage.setItem(STORAGE_KEY_MSGS, JSON.stringify(_messages.slice(-30)));
    } catch {}
  }

  function _t(key, params) {
    return window.SAMP ? window.SAMP.t(key, params) : key;
  }

  function _esc(v) {
    return window.SAMP ? window.SAMP.esc(v) : String(v ?? "");
  }

  /* ===================== 页面上下文自动采集 ===================== */
  function collectPageContext() {
    const path = location.pathname || "/dashboard";
    let page = "dashboard";
    if (path.startsWith("/definitions")) page = "definitions";
    else if (path.startsWith("/runtime")) page = "runtime";
    else if (path.startsWith("/query")) page = "query";
    else if (path.startsWith("/fleet")) page = "fleet";

    let sampId = null;
    const qs = new URLSearchParams(location.search);
    const qId = qs.get("id") || qs.get("edit");
    if (qId && /^\d+$/.test(qId)) sampId = Number(qId);

    if (page === "query") {
      const sel = document.getElementById("q-def") || document.getElementById("query-def");
      if (sel && sel.value && /^\d+$/.test(sel.value)) sampId = Number(sel.value);
    }

    const parts = [];
    if (page === "query") {
      const sel = document.getElementById("q-def") || document.getElementById("query-def");
      if (sel && sel.selectedOptions && sel.selectedOptions[0]) {
        parts.push(`选中点=${sel.selectedOptions[0].textContent.trim()}`);
      }
    } else if (page === "runtime" && location.hash) {
      parts.push(`页签=${location.hash.slice(1)}`);
    }
    return { page, samp_id: sampId, summary: parts.join(" · ") };
  }

  function quickPromptsForContext(ctx) {
    const p = ctx.page;
    const idTag = ctx.samp_id ? ` #${ctx.samp_id}` : "";
    if (p === "definitions") {
      return [
        { label: _t("ai.q_defs"), prompt: "列出全部采样点定义" },
        { label: _t("ai.q_sources"), prompt: "探索当前可用的源数据库和表结构" },
        { label: _t("ai.q_logs"), prompt: "排查近期失败日志与异常采样点" },
        { label: _t("ai.q_trigger_all"), prompt: "立即触发全部已启用采样点采样一次" }
      ];
    }
    if (p === "runtime") {
      return [
        { label: _t("ai.q_logs"), prompt: "排查近期失败日志并给出修复建议" },
        { label: _t("ai.q_alarms"), prompt: "查看当前未确认的阈值越限告警" },
        { label: _t("ai.q_storage"), prompt: "检查结果库存储占用、孤儿库与归档策略" },
        { label: _t("ai.q_ack_all"), prompt: "确认全部未消警越限告警" }
      ];
    }
    if (p === "query") {
      return [
        { label: _t("ai.q_trend"), prompt: `分析采样点${idTag || ""}近24小时趋势、极值与异常波动` },
        { label: _t("ai.q_trigger_one"), prompt: idTag ? `立即触发采样点${idTag}采样一次` : "触发全部已启用采样点采样一次" },
        { label: _t("ai.q_alarms"), prompt: "查看当前未确认越限告警" },
        { label: _t("ai.q_defs"), prompt: "列出全部采样点定义" }
      ];
    }
    if (p === "fleet") {
      return [
        { label: _t("ai.q_fleet"), prompt: "巡检多节点边缘工控机状态、延迟与跨站越限告警" },
        { label: _t("ai.q_alarms"), prompt: "查看本机未确认越限告警" },
        { label: _t("ai.q_inspect"), prompt: "生成本机每日值班巡检报告" }
      ];
    }
    return [
      { label: _t("ai.q_inspect"), prompt: "执行每日值班巡检，汇总运行状态、异常点与未确认告警" },
      { label: _t("ai.q_alarms"), prompt: "查看当前未确认阈值越限告警" },
      { label: _t("ai.q_storage"), prompt: "检查结果库存储占用、孤儿库与滚动归档策略" },
      { label: _t("ai.q_fleet"), prompt: "查看多节点边缘汇聚状态" }
    ];
  }

  /* ===================== 安全轻量 Markdown 渲染 ===================== */
  function renderMarkdown(md) {
    const src = String(md || "");
    if (!src.trim()) return "";
    const blocks = [];
    let safe = _esc(src);
    // 先提取围栏代码块避免内部被行内规则改写
    safe = safe.replace(/```([a-zA-Z0-9_-]*)\n([\s\S]*?)```/g, (_m, lang, code) => {
      const idx = blocks.length;
      blocks.push(`<pre class="ai-code-block"><code>${code.replace(/\n$/, "")}</code></pre>`);
      return `@@CODEBLOCK_${idx}@@`;
    });

    const lines = safe.split(/\r?\n/);
    const out = [];
    let inUl = false;
    let inOl = false;

    const closeLists = () => {
      if (inUl) { out.push("</ul>"); inUl = false; }
      if (inOl) { out.push("</ol>"); inOl = false; }
    };

    const inline = (line) =>
      line
        .replace(/`([^`]+)`/g, '<code class="ai-inline-code">$1</code>')
        .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
        .replace(/\*([^*]+)\*/g, "<em>$1</em>");

    for (const rawLine of lines) {
      const line = rawLine;
      if (/^@@CODEBLOCK_(\d+)@@$/.test(line.trim())) {
        closeLists();
        const idx = Number(line.trim().match(/^@@CODEBLOCK_(\d+)@@$/)[1]);
        out.push(blocks[idx] || "");
        continue;
      }
      if (/^###\s+(.+)$/.test(line)) {
        closeLists();
        out.push(`<h4>${inline(line.replace(/^###\s+/, ""))}</h4>`);
      } else if (/^##\s+(.+)$/.test(line)) {
        closeLists();
        out.push(`<h3>${inline(line.replace(/^##\s+/, ""))}</h3>`);
      } else if (/^&gt;\s?(.*)$/.test(line)) {
        closeLists();
        out.push(`<blockquote>${inline(line.replace(/^&gt;\s?/, ""))}</blockquote>`);
      } else if (/^\s*[-*]\s+(.+)$/.test(line)) {
        if (inOl) { out.push("</ol>"); inOl = false; }
        if (!inUl) { out.push("<ul>"); inUl = true; }
        out.push(`<li>${inline(line.replace(/^\s*[-*]\s+/, ""))}</li>`);
      } else if (/^\s*\d+\.\s+(.+)$/.test(line)) {
        if (inUl) { out.push("</ul>"); inUl = false; }
        if (!inOl) { out.push("<ol>"); inOl = true; }
        out.push(`<li>${inline(line.replace(/^\s*\d+\.\s+/, ""))}</li>`);
      } else if (!line.trim()) {
        closeLists();
      } else {
        closeLists();
        out.push(`<p>${inline(line)}</p>`);
      }
    }
    closeLists();
    return out.join("");
  }

  /* ===================== DOM 构建 ===================== */
  let _nodes = null;

  function ensureDom() {
    if (_nodes) return _nodes;

    // 1. 顶栏启动按钮
    const topRight = document.querySelector(".portal-right");
    let launchBtn = document.getElementById("ai-launch-btn");
    if (topRight && !launchBtn) {
      launchBtn = document.createElement("button");
      launchBtn.type = "button";
      launchBtn.id = "ai-launch-btn";
      launchBtn.className = "ai-launch-btn";
      launchBtn.innerHTML = `${SPARK_SVG}<span class="ai-launch-label"></span><span class="ai-launch-dot"></span>`;
      const anchor = document.getElementById("auth-pill-btn") || topRight.querySelector(".ui-global-controls");
      if (anchor) topRight.insertBefore(launchBtn, anchor);
      else topRight.appendChild(launchBtn);
      launchBtn.addEventListener("click", () => togglePanel());
    }

    // 2. 弹窗主体（支持 floating 可拖拽 / docked 右侧停靠）
    const panel = document.createElement("section");
    panel.id = "samp-ai-panel";
    panel.className = "ai-panel";
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-label", "SAMP AI Assistant");
    panel.innerHTML = `
      <header class="ai-head" id="ai-drag-handle">
        <div class="ai-head-left">
          <span class="ai-head-icon">${SPARK_SVG}</span>
          <strong class="ai-title" id="ai-title-txt"></strong>
          <span class="ai-mode-pill" id="ai-mode-pill"></span>
          <span class="ai-ctx-pill" id="ai-ctx-pill"></span>
        </div>
        <div class="ai-head-actions">
          <button type="button" class="ai-icon-btn" id="ai-btn-cfg">
            <svg class="ico ico-xs" viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.01a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51h.01a1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.01a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>
          </button>
          <button type="button" class="ai-icon-btn" id="ai-btn-clear">
            <svg class="ico ico-xs" viewBox="0 0 24 24"><path d="M12 5v14"/><path d="M5 12h14"/></svg>
          </button>
          <button type="button" class="ai-icon-btn" id="ai-btn-dock">
            <svg class="ico ico-xs" viewBox="0 0 24 24"><rect x="3" y="3" width="18" height="18" rx="2"/><line x1="15" y1="3" x2="15" y2="21"/></svg>
          </button>
          <button type="button" class="ai-icon-btn" id="ai-btn-close">
            <svg class="ico ico-xs" viewBox="0 0 24 24"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
          </button>
        </div>
      </header>

      <div class="ai-cfg-drawer hidden" id="ai-cfg-drawer">
        <div class="ai-cfg-grid">
          <label class="ai-cfg-field">
            <span id="ai-lbl-provider"></span>
            <select id="ai-cfg-provider" class="select-ctrl ctrl-sm">
              <option value="deepseek"></option>
              <option value="openai_compatible"></option>
              <option value="ollama"></option>
              <option value="offline"></option>
            </select>
          </label>
          <label class="ai-cfg-field">
            <span id="ai-lbl-model"></span>
            <div class="ai-model-combo">
              <select id="ai-cfg-model-sel" class="select-ctrl ctrl-sm"></select>
              <input type="text" id="ai-cfg-model-custom" class="ctrl ctrl-sm hidden">
            </div>
          </label>
          <label class="ai-cfg-field ai-cfg-span2">
            <span id="ai-lbl-url"></span>
            <input type="text" id="ai-cfg-url" class="ctrl ctrl-sm" spellcheck="false">
          </label>
          <label class="ai-cfg-field ai-cfg-span2">
            <span id="ai-lbl-key"></span>
            <input type="password" id="ai-cfg-key" class="ctrl ctrl-sm" autocomplete="off">
          </label>
          <label class="ai-cfg-field">
            <span id="ai-lbl-steps"></span>
            <input type="number" id="ai-cfg-steps" class="ctrl ctrl-sm" min="1" max="12" value="8">
          </label>
          <label class="ai-cfg-field">
            <span id="ai-lbl-temp"></span>
            <input type="number" id="ai-cfg-temp" class="ctrl ctrl-sm" min="0" max="1.5" step="0.1" value="0.2">
          </label>
        </div>
        <div class="ai-cfg-foot">
          <span class="ai-cfg-msg" id="ai-cfg-msg"></span>
          <div class="ai-cfg-btns">
            <button type="button" class="btn xs" id="ai-cfg-test"></button>
            <button type="button" class="btn primary xs" id="ai-cfg-save"></button>
          </div>
        </div>
      </div>

      <div class="ai-quick-bar" id="ai-quick-bar"></div>
      <div class="ai-messages" id="ai-messages"></div>
      <div class="ai-live-bar hidden" id="ai-live-bar">
        <span class="ai-spinner"></span>
        <span id="ai-live-text"></span>
      </div>

      <footer class="ai-composer">
        <textarea id="ai-input" class="ai-input" rows="2"></textarea>
        <div class="ai-composer-actions">
          <button type="button" class="btn primary sm" id="ai-btn-send"></button>
          <button type="button" class="btn danger sm hidden" id="ai-btn-stop"></button>
        </div>
      </footer>
    `;
    document.body.appendChild(panel);

    _nodes = {
      launchBtn,
      panel,
      dragHandle: panel.querySelector("#ai-drag-handle"),
      titleTxt: panel.querySelector("#ai-title-txt"),
      modePill: panel.querySelector("#ai-mode-pill"),
      ctxPill: panel.querySelector("#ai-ctx-pill"),
      btnCfg: panel.querySelector("#ai-btn-cfg"),
      btnClear: panel.querySelector("#ai-btn-clear"),
      btnDock: panel.querySelector("#ai-btn-dock"),
      btnClose: panel.querySelector("#ai-btn-close"),
      cfgDrawer: panel.querySelector("#ai-cfg-drawer"),
      cfgProvider: panel.querySelector("#ai-cfg-provider"),
      cfgModelSel: panel.querySelector("#ai-cfg-model-sel"),
      cfgModelCustom: panel.querySelector("#ai-cfg-model-custom"),
      cfgUrl: panel.querySelector("#ai-cfg-url"),
      cfgKey: panel.querySelector("#ai-cfg-key"),
      cfgSteps: panel.querySelector("#ai-cfg-steps"),
      cfgTemp: panel.querySelector("#ai-cfg-temp"),
      cfgMsg: panel.querySelector("#ai-cfg-msg"),
      cfgTest: panel.querySelector("#ai-cfg-test"),
      cfgSave: panel.querySelector("#ai-cfg-save"),
      quickBar: panel.querySelector("#ai-quick-bar"),
      messagesEl: panel.querySelector("#ai-messages"),
      liveBar: panel.querySelector("#ai-live-bar"),
      liveText: panel.querySelector("#ai-live-text"),
      input: panel.querySelector("#ai-input"),
      btnSend: panel.querySelector("#ai-btn-send"),
      btnStop: panel.querySelector("#ai-btn-stop")
    };

    bindEvents();
    syncLabels();
    syncDockClass();
    renderQuickBar();
    renderMessages();
    refreshStatus();
    return _nodes;
  }

  /* ===================== 交互绑定与拖拽 ===================== */
  function bindEvents() {
    const n = _nodes;
    n.btnClose.addEventListener("click", () => setOpen(false));
    n.btnDock.addEventListener("click", () => {
      _docked = !_docked;
      localStorage.setItem(STORAGE_KEY_DOCK, _docked ? "docked" : "floating");
      n.panel.style.left = "";
      n.panel.style.top = "";
      n.panel.style.right = "";
      n.panel.style.bottom = "";
      syncDockClass();
    });
    n.btnCfg.addEventListener("click", async () => {
      _cfgOpen = !_cfgOpen;
      n.cfgDrawer.classList.toggle("hidden", !_cfgOpen);
      n.btnCfg.classList.toggle("active", _cfgOpen);
      if (_cfgOpen) await loadConfigToForm();
    });
    n.btnClear.addEventListener("click", async () => {
      if (_streaming) stopStream();
      try {
        await fetch(`/api/ai/session/${encodeURIComponent(_sessionId)}`, { method: "DELETE" });
      } catch {}
      _sessionId = `s_${Math.random().toString(36).slice(2, 12)}`;
      sessionStorage.setItem(STORAGE_KEY_SESSION, _sessionId);
      _messages = [];
      _saveMessages();
      renderMessages();
    });

    n.cfgProvider.addEventListener("change", () => {
      const p = n.cfgProvider.value;
      const preset = PROVIDER_DEFAULTS[p] || PROVIDER_DEFAULTS.deepseek;
      n.cfgUrl.value = preset.url;
      populateModelSelect(p, preset.models[0]);
      n.cfgUrl.disabled = p === "offline";
      n.cfgKey.disabled = p === "offline" || p === "ollama";
    });

    n.cfgModelSel.addEventListener("change", () => {
      const isCustom = n.cfgModelSel.value === "__custom__";
      n.cfgModelCustom.classList.toggle("hidden", !isCustom);
      if (isCustom) n.cfgModelCustom.focus();
    });

    n.cfgTest.addEventListener("click", testConfig);
    n.cfgSave.addEventListener("click", saveConfig);

    n.btnSend.addEventListener("click", () => sendPrompt(n.input.value));
    n.btnStop.addEventListener("click", stopStream);
    n.input.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" && !ev.shiftKey) {
        ev.preventDefault();
        sendPrompt(n.input.value);
      }
    });

    // 快捷按钮 & 推荐追问 & UI 动作 & 高危审批委托点击
    n.quickBar.addEventListener("click", (ev) => {
      const btn = ev.target.closest("[data-ai-prompt]");
      if (!btn || _streaming) return;
      sendPrompt(btn.dataset.aiPrompt);
    });

    n.messagesEl.addEventListener("click", (ev) => {
      const sug = ev.target.closest("[data-ai-suggest]");
      if (sug && !_streaming) {
        sendPrompt(sug.dataset.aiSuggest);
        return;
      }
      const act = ev.target.closest("[data-ai-action]");
      if (act) {
        const type = act.dataset.aiAction;
        if (type === "navigate" && act.dataset.url) {
          location.href = act.dataset.url;
        } else if (type === "refresh") {
          triggerPageRefresh();
        }
        return;
      }
      const aprBtn = ev.target.closest("[data-apr-id]");
      if (aprBtn) {
        handleApprovalClick(aprBtn.dataset.aprId, aprBtn.dataset.aprOk === "1", Number(aprBtn.dataset.msgIdx));
      }
    });

    // 悬浮模式标题栏拖拽
    let dragging = false;
    let dx = 0;
    let dy = 0;
    n.dragHandle.addEventListener("pointerdown", (ev) => {
      if (_docked || ev.button !== 0 || ev.target.closest("button")) return;
      const rect = n.panel.getBoundingClientRect();
      dragging = true;
      dx = ev.clientX - rect.left;
      dy = ev.clientY - rect.top;
      n.panel.style.right = "auto";
      n.panel.style.bottom = "auto";
      n.panel.style.left = `${rect.left}px`;
      n.panel.style.top = `${rect.top}px`;
      n.dragHandle.setPointerCapture?.(ev.pointerId);
    });
    n.dragHandle.addEventListener("pointermove", (ev) => {
      if (!dragging) return;
      const w = n.panel.offsetWidth;
      const h = n.panel.offsetHeight;
      const nx = Math.max(8, Math.min(window.innerWidth - w - 8, ev.clientX - dx));
      const ny = Math.max(46, Math.min(window.innerHeight - h - 8, ev.clientY - dy));
      n.panel.style.left = `${nx}px`;
      n.panel.style.top = `${ny}px`;
    });
    const endDrag = (ev) => {
      if (!dragging) return;
      dragging = false;
      n.dragHandle.releasePointerCapture?.(ev.pointerId);
    };
    n.dragHandle.addEventListener("pointerup", endDrag);
    n.dragHandle.addEventListener("pointercancel", endDrag);

    // 全局快捷键 Ctrl+K / Cmd+K & Esc
    document.addEventListener("keydown", (ev) => {
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "k") {
        ev.preventDefault();
        togglePanel();
        return;
      }
      if (ev.key === "Escape" && _open) {
        if (document.getElementById("samp-confirm-backdrop")?.classList.contains("open")) return;
        if (document.querySelector(".modal-backdrop.open")) return;
        setOpen(false);
      }
    });

    // 权限态变化或语言切换时刷新
    window.addEventListener("samp:auth-changed", () => refreshStatus());
    window.SAMP?.onLangChange?.(() => {
      syncLabels();
      renderQuickBar();
      renderMessages();
    });
  }

  function triggerPageRefresh() {
    window.dispatchEvent(new CustomEvent("samp:ai-mutated"));
    const btn =
      document.getElementById("btn-dash-refresh") ||
      document.getElementById("btn-refresh") ||
      document.getElementById("btn-fleet-refresh") ||
      document.getElementById("btn-q-run");
    if (btn) btn.click();
    else location.reload();
  }

  function syncDockClass() {
    if (!_nodes) return;
    _nodes.panel.classList.toggle("is-docked", _docked);
    _nodes.btnDock.classList.toggle("active", _docked);
  }

  function syncLabels() {
    if (!_nodes) return;
    const n = _nodes;
    if (n.launchBtn) {
      n.launchBtn.querySelector(".ai-launch-label").textContent = _t("ai.btn");
      n.launchBtn.title = _t("ai.btn_title");
    }
    n.titleTxt.textContent = _t("ai.title");
    n.btnCfg.title = _t("ai.cfg_toggle");
    n.btnClear.title = _t("ai.new_chat");
    n.btnDock.title = _t("ai.dock_toggle");
    n.btnClose.title = _t("ai.close");

    n.panel.querySelector("#ai-lbl-provider").textContent = _t("ai.cfg_provider");
    n.panel.querySelector("#ai-lbl-model").textContent = _t("ai.cfg_model");
    n.panel.querySelector("#ai-lbl-url").textContent = _t("ai.cfg_url");
    n.panel.querySelector("#ai-lbl-key").textContent = _t("ai.cfg_key");
    n.panel.querySelector("#ai-lbl-steps").textContent = _t("ai.cfg_steps");
    n.panel.querySelector("#ai-lbl-temp").textContent = _t("ai.cfg_temp");
    n.cfgProvider.options[0].textContent = _t("ai.p_deepseek");
    n.cfgProvider.options[1].textContent = _t("ai.p_openai");
    n.cfgProvider.options[2].textContent = _t("ai.p_ollama");
    n.cfgProvider.options[3].textContent = _t("ai.p_offline");
    n.cfgTest.textContent = _t("ai.cfg_test");
    n.cfgSave.textContent = _t("ai.cfg_save");
    n.input.placeholder = _t("ai.input_ph");
    n.btnSend.textContent = _t("ai.send");
    n.btnStop.textContent = _t("ai.stop");
    renderStatusBadges();
  }

  function renderStatusBadges() {
    if (!_nodes) return;
    const n = _nodes;
    const ctx = collectPageContext();
    const ctxName = _t(`ai.ctx_${ctx.page}`);
    n.ctxPill.textContent = ctx.samp_id ? `${ctxName} #${ctx.samp_id}` : ctxName;

    const mode = _status.mode || "offline_harness";
    const isLive = Boolean(_status.live_llm);
    n.modePill.className = `ai-mode-pill ${isLive ? "is-live" : "is-offline"}`;
    const baseLabel =
      mode === "deepseek_harness"
        ? _status.model || _t("ai.mode_deepseek")
        : mode === "llm_harness"
        ? _status.model || _t("ai.mode_llm")
        : _t("ai.mode_offline");
    n.modePill.textContent = _status.allow_write === false ? `${baseLabel} · ${_t("ai.readonly_tag")}` : baseLabel;

    if (n.launchBtn) {
      n.launchBtn.classList.toggle("is-live", isLive);
    }
  }

  function renderQuickBar() {
    if (!_nodes) return;
    const ctx = collectPageContext();
    const items = quickPromptsForContext(ctx);
    _nodes.quickBar.innerHTML = items
      .map((it) => `<button type="button" class="ai-qchip" data-ai-prompt="${_esc(it.prompt)}">${_esc(it.label)}</button>`)
      .join("");
  }

  /* ===================== 状态与模型配置 ===================== */
  async function refreshStatus() {
    try {
      const res = await fetch("/api/ai/status");
      if (res.ok) {
        _status = await res.json();
        renderStatusBadges();
      }
    } catch {}
  }

  function populateModelSelect(provider, currentModel) {
    const n = _nodes;
    const preset = PROVIDER_DEFAULTS[provider] || PROVIDER_DEFAULTS.deepseek;
    const opts = preset.models.slice();
    const isPreset = opts.includes(currentModel);
    n.cfgModelSel.innerHTML =
      opts.map((m) => `<option value="${_esc(m)}">${_esc(m)}</option>`).join("") +
      `<option value="__custom__">${_esc(_t("ai.cfg_custom_model"))}</option>`;
    if (isPreset) {
      n.cfgModelSel.value = currentModel;
      n.cfgModelCustom.classList.add("hidden");
      n.cfgModelCustom.value = "";
    } else {
      n.cfgModelSel.value = "__custom__";
      n.cfgModelCustom.classList.remove("hidden");
      n.cfgModelCustom.value = currentModel || "";
    }
  }

  function getSelectedModel() {
    const n = _nodes;
    if (n.cfgModelSel.value === "__custom__") {
      return n.cfgModelCustom.value.trim();
    }
    return n.cfgModelSel.value;
  }

  async function loadConfigToForm() {
    const n = _nodes;
    n.cfgMsg.textContent = "";
    n.cfgMsg.className = "ai-cfg-msg";
    try {
      const cfg = await window.SAMP.api("/api/ai/config");
      _cfgCache = cfg;
      n.cfgProvider.value = cfg.provider || "deepseek";
      n.cfgUrl.value = cfg.api_url || "";
      n.cfgKey.value = "";
      n.cfgKey.placeholder = cfg.has_api_key
        ? _t("ai.cfg_key_saved", { mask: cfg.api_key_masked || "****" })
        : _t("ai.cfg_key_ph");
      n.cfgSteps.value = String(cfg.max_steps || 8);
      n.cfgTemp.value = String(cfg.temperature ?? 0.2);
      populateModelSelect(cfg.provider || "deepseek", cfg.model || "deepseek-chat");
      n.cfgUrl.disabled = cfg.provider === "offline";
      n.cfgKey.disabled = cfg.provider === "offline" || cfg.provider === "ollama";
    } catch (err) {
      n.cfgMsg.textContent = err.message || String(err);
      n.cfgMsg.className = "ai-cfg-msg err";
    }
  }

  function readFormPayload() {
    const n = _nodes;
    const payload = {
      provider: n.cfgProvider.value,
      model: getSelectedModel() || undefined,
      api_url: n.cfgUrl.value.trim(),
      max_steps: Number(n.cfgSteps.value) || 8,
      temperature: Number(n.cfgTemp.value)
    };
    const keyVal = n.cfgKey.value.trim();
    if (keyVal) payload.api_key = keyVal;
    return payload;
  }

  async function testConfig() {
    const n = _nodes;
    n.cfgMsg.textContent = _t("ai.cfg_testing");
    n.cfgMsg.className = "ai-cfg-msg";
    n.cfgTest.disabled = true;
    try {
      const res = await window.SAMP.api("/api/ai/config/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(readFormPayload())
      });
      if (res.ok) {
        n.cfgMsg.textContent = _t("ai.cfg_test_ok", { ms: res.elapsed_ms ?? 0 });
        n.cfgMsg.className = "ai-cfg-msg ok";
      } else {
        n.cfgMsg.textContent = res.error || "Failed";
        n.cfgMsg.className = "ai-cfg-msg err";
      }
    } catch (err) {
      n.cfgMsg.textContent = err.message || String(err);
      n.cfgMsg.className = "ai-cfg-msg err";
    } finally {
      n.cfgTest.disabled = false;
    }
  }

  async function saveConfig() {
    const n = _nodes;
    n.cfgSave.disabled = true;
    try {
      const saved = await window.SAMP.api("/api/ai/config", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(readFormPayload())
      });
      _cfgCache = saved;
      n.cfgKey.value = "";
      n.cfgKey.placeholder = saved.has_api_key
        ? _t("ai.cfg_key_saved", { mask: saved.api_key_masked || "****" })
        : _t("ai.cfg_key_ph");
      n.cfgMsg.textContent = _t("ai.cfg_saved");
      n.cfgMsg.className = "ai-cfg-msg ok";
      window.SAMP?.toast?.(_t("ai.cfg_saved"), "ok");
      await refreshStatus();
    } catch (err) {
      n.cfgMsg.textContent = err.message || String(err);
      n.cfgMsg.className = "ai-cfg-msg err";
    } finally {
      n.cfgSave.disabled = false;
    }
  }

  /* ===================== 对话渲染与流式通信 ===================== */
  function riskBadgeHtml(risk) {
    if (risk === "destructive") return `<span class="ai-risk ds">${_esc(_t("ai.risk_ds"))}</span>`;
    if (risk === "write") return `<span class="ai-risk wr">${_esc(_t("ai.risk_wr"))}</span>`;
    return `<span class="ai-risk ro">${_esc(_t("ai.risk_ro"))}</span>`;
  }

  function renderSingleMessage(m, idx) {
    if (m.role === "user") {
      return `<div class="ai-msg ai-msg-user"><div class="ai-bubble">${_esc(m.content)}</div></div>`;
    }

    let html = `<div class="ai-msg ai-msg-assistant" data-msg-idx="${idx}"><div class="ai-bubble">`;

    if (m.reasoning) {
      html += `<details class="ai-reasoning"><summary>${_esc(_t("ai.thinking"))}</summary><pre>${_esc(m.reasoning)}</pre></details>`;
    }

    if (m.traces && m.traces.length) {
      const items = m.traces
        .map((tr) => {
          const stCls = tr.status === "ok" ? "ok" : tr.status === "error" ? "err" : "pending";
          const ms = tr.elapsed_ms != null ? `<span class="ai-tr-ms">${tr.elapsed_ms}ms</span>` : "";
          const detail = tr.summary || (tr.arguments ? JSON.stringify(tr.arguments) : "");
          return `<details class="ai-trace-item ${stCls}"><summary>${riskBadgeHtml(tr.risk_level)}<code>${_esc(tr.tool)}</code>${ms}</summary><pre>${_esc(detail)}</pre></details>`;
        })
        .join("");
      html += `<div class="ai-trace-box"><div class="ai-trace-head">${_esc(_t("ai.trace_count", { n: m.traces.length }))}</div>${items}</div>`;
    }

    if (m.content) {
      html += `<div class="ai-md">${renderMarkdown(m.content)}</div>`;
    }

    if (m.approval) {
      const ap = m.approval;
      const done = ap.resolved != null;
      const argsJson = JSON.stringify(ap.masked_arguments || {}, null, 2);
      html += `<div class="ai-approval-card ${done ? "is-resolved" : ""}">
        <div class="ai-apr-head">${riskBadgeHtml("destructive")}<strong>${_esc(_t("ai.apr_title"))}</strong><code>${_esc(ap.tool_name)}</code></div>
        <pre class="ai-apr-args">${_esc(argsJson)}</pre>
        ${
          done
            ? `<div class="ai-apr-state">${_esc(ap.resolved ? _t("ai.apr_done") : _t("ai.apr_rejected"))}</div>`
            : `<div class="ai-apr-btns">
                <button type="button" class="btn xs" data-apr-id="${_esc(ap.approval_id)}" data-apr-ok="0" data-msg-idx="${idx}">${_esc(_t("ai.apr_cancel"))}</button>
                <button type="button" class="btn danger-solid xs" data-apr-id="${_esc(ap.approval_id)}" data-apr-ok="1" data-msg-idx="${idx}">${_esc(_t("ai.apr_confirm"))}</button>
              </div>`
        }
      </div>`;
    }

    if (m.actions && m.actions.length) {
      html += `<div class="ai-action-row">${m.actions
        .map(
          (a) =>
            `<button type="button" class="ai-act-btn" data-ai-action="${_esc(a.type)}" data-url="${_esc(a.url || "")}">${_esc(a.label)}</button>`
        )
        .join("")}</div>`;
    }

    if (m.suggested && m.suggested.length && idx === _messages.length - 1 && !_streaming) {
      html += `<div class="ai-suggest-row">${m.suggested
        .map((s) => `<button type="button" class="ai-sug-btn" data-ai-suggest="${_esc(s)}">${_esc(s)}</button>`)
        .join("")}</div>`;
    }

    html += `</div></div>`;
    return html;
  }

  function renderMessages(scrollBottom = true) {
    if (!_nodes) return;
    const el = _nodes.messagesEl;
    if (!_messages.length) {
      el.innerHTML = `<div class="ai-empty">
        <div class="ai-empty-icon">${SPARK_SVG}</div>
        <div class="ai-empty-title">${_esc(_t("ai.empty_title"))}</div>
        <div class="ai-empty-sub">${_esc(_t("ai.empty_sub"))}</div>
      </div>`;
      return;
    }
    el.innerHTML = _messages.map((m, idx) => renderSingleMessage(m, idx)).join("");
    if (scrollBottom) {
      el.scrollTop = el.scrollHeight;
    }
  }

  function setStreamingUI(active, liveText = "") {
    _streaming = active;
    if (!_nodes) return;
    _nodes.btnSend.classList.toggle("hidden", active);
    _nodes.btnStop.classList.toggle("hidden", !active);
    _nodes.liveBar.classList.toggle("hidden", !active);
    if (liveText) _nodes.liveText.textContent = liveText;
  }

  function stopStream() {
    if (_abortCtrl) {
      try { _abortCtrl.abort(); } catch {}
      _abortCtrl = null;
    }
    setStreamingUI(false);
  }

  async function handleApprovalClick(approvalId, approved, msgIdx) {
    const msg = _messages[msgIdx];
    if (!msg || !msg.approval || msg.approval.resolved != null) return;
    try {
      const res = await window.SAMP.api(`/api/ai/approval/${encodeURIComponent(approvalId)}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ approved, session_id: _sessionId })
      });
      msg.approval.resolved = approved;
      const follow = {
        role: "assistant",
        content: res.reply || (approved ? _t("ai.apr_done") : _t("ai.apr_rejected")),
        actions: res.actions || [],
        traces: []
      };
      _messages.push(follow);
      _saveMessages();
      renderMessages();
      if (res.mutated) {
        window.dispatchEvent(new CustomEvent("samp:ai-mutated"));
      }
    } catch (err) {
      window.SAMP?.toast?.(err.message || String(err), "error");
    }
  }

  async function sendPrompt(rawText) {
    const prompt = String(rawText || "").trim();
    if (!prompt || _streaming) return;
    const n = _nodes;
    n.input.value = "";

    const history = _messages
      .filter((m) => m.role === "user" || (m.role === "assistant" && m.content))
      .slice(-8)
      .map((m) => ({ role: m.role, content: m.content }));

    _messages.push({ role: "user", content: prompt });
    const botMsg = { role: "assistant", content: "", reasoning: "", traces: [], actions: [], suggested: [], approval: null };
    _messages.push(botMsg);
    renderMessages();

    _abortCtrl = new AbortController();
    setStreamingUI(true, "Harness…");

    try {
      const resp = await fetch("/api/ai/chat/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: _abortCtrl.signal,
        body: JSON.stringify({
          prompt,
          session_id: _sessionId,
          context: collectPageContext(),
          history
        })
      });
      if (!resp.ok || !resp.body) {
        let detail = `HTTP ${resp.status}`;
        try {
          const j = await resp.json();
          detail = j.detail || detail;
        } catch {}
        throw new Error(detail);
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buf = "";
      let curEvent = "message";

      const handleEvent = (evName, payload) => {
        if (evName === "status") {
          _nodes.liveText.textContent = payload.message || "";
        } else if (evName === "reasoning") {
          botMsg.reasoning += payload.text || "";
          renderMessages();
        } else if (evName === "delta") {
          botMsg.content += payload.text || "";
          renderMessages();
        } else if (evName === "tool_start") {
          botMsg.traces.push({
            tool: payload.tool,
            risk_level: payload.risk_level || "read_only",
            status: "pending",
            arguments: payload.arguments || {}
          });
          renderMessages();
        } else if (evName === "tool_result") {
          const idx = botMsg.traces.findIndex((x) => x.tool === payload.tool && x.status === "pending");
          if (idx >= 0) {
            botMsg.traces[idx] = { ...botMsg.traces[idx], ...payload };
          } else {
            botMsg.traces.push(payload);
          }
          renderMessages();
        } else if (evName === "approval_required") {
          botMsg.approval = payload;
          renderMessages();
        } else if (evName === "done") {
          if (payload.session_id) {
            _sessionId = payload.session_id;
            sessionStorage.setItem(STORAGE_KEY_SESSION, _sessionId);
          }
          if (!botMsg.content && payload.reply) botMsg.content = payload.reply;
          if (payload.actions) botMsg.actions = payload.actions;
          if (payload.suggested_prompts) botMsg.suggested = payload.suggested_prompts;
          if (payload.pending_approval) botMsg.approval = payload.pending_approval;
          if (payload.mutated) {
            window.dispatchEvent(new CustomEvent("samp:ai-mutated"));
          }
          renderMessages();
        } else if (evName === "error") {
          botMsg.content += `\n\n> ${payload.error || "Error"}`;
          renderMessages();
        }
      };

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const parts = buf.split(/\r?\n\r?\n/);
        buf = parts.pop() || "";
        for (const block of parts) {
          let evName = curEvent;
          const dataLines = [];
          for (const line of block.split(/\r?\n/)) {
            if (line.startsWith("event:")) evName = line.slice(6).trim();
            else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
          }
          if (dataLines.length) {
            try {
              handleEvent(evName, JSON.parse(dataLines.join("\n")));
            } catch {}
          }
        }
      }
    } catch (err) {
      if (err && err.name === "AbortError") {
        if (!botMsg.content) botMsg.content = _t("ai.stopped");
      } else {
        botMsg.content = `> ${err?.message || String(err)}`;
      }
    } finally {
      _abortCtrl = null;
      setStreamingUI(false);
      _saveMessages();
      renderMessages();
    }
  }

  function setOpen(next) {
    ensureDom();
    _open = Boolean(next);
    _nodes.panel.classList.toggle("open", _open);
    _nodes.launchBtn?.classList.toggle("active", _open);
    if (_open) {
      renderStatusBadges();
      renderQuickBar();
      refreshStatus();
      setTimeout(() => _nodes.input?.focus(), 40);
    }
  }

  function togglePanel() {
    setOpen(!_open);
  }

  function boot() {
    ensureDom();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }

  window.SAMP_AI = { open: () => setOpen(true), close: () => setOpen(false), toggle: togglePanel };
})();
