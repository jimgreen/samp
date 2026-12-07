/* SAMP 全站 DeepSeek + MCP Agent Harness 实用化 AI 控制台弹窗（v2）
 * 参考 Qinling MCP Console 架构，完整集成：
 * 1. 窗口大小自由调节：悬浮 8 方向拖拽缩放 + 双击大窗切换 / 右侧停靠左缘拖拽调宽，尺寸持久化；
 * 2. 风格 100% 跟随主画面 16 套主题（含结果页内嵌 HTML 实时主题变量注入）；
 * 3. 左侧历史指令栏：关键词/时间/状态筛选、单条/批量/清空删除、右键填入重发、滑动指示器与本地持久化；
 * 4. 独立结果直览页（日志 / 结果 / 分屏三视图 + 拖拽分屏 + 上/下一份 + 打印/新窗口/下载/复制）；
 * 5. 指令排队托盘 + 拖拽/上下调序 + 「插入当前」实时 Steer 注入 + 撤回编辑 + 删除 + 串行自动续跑；
 * 6. 多人并发隔离：每浏览器自动分配唯一 client_id，后端 24 并发线程池零冲突不串台。
 */
(function () {
  "use strict";

  const AI_I18N = {
    "zh-CN": {
      "ai.btn": "AI 助手",
      "ai.btn_title": "打开 SAMP AI 运维助手 (Ctrl+K)",
      "ai.title": "SAMP AI 控制台",
      "ai.mode_deepseek": "DeepSeek",
      "ai.mode_llm": "LLM",
      "ai.mode_offline": "本地 Harness",
      "ai.ctx_dashboard": "大屏",
      "ai.ctx_definitions": "定义",
      "ai.ctx_runtime": "监控",
      "ai.ctx_query": "查询",
      "ai.ctx_fleet": "多节点",
      "ai.sb_toggle": "显示/隐藏历史指令栏",
      "ai.sb_title": "历史指令",
      "ai.sb_float": "切换悬浮 / 嵌入侧栏",
      "ai.sb_hide": "隐藏侧栏",
      "ai.sb_search": "关键词筛选...",
      "ai.sb_empty": "暂无历史指令",
      "ai.sb_del_one": "删除该条历史",
      "ai.sb_reset": "重置筛选",
      "ai.f_all": "全部时间",
      "ai.f_today": "今天",
      "ai.f_24h": "近24h",
      "ai.f_7d": "近7天",
      "ai.f_30d": "近30天",
      "ai.s_all": "全部状态",
      "ai.s_done": "已完成",
      "ai.s_working": "处理中",
      "ai.s_error": "失败",
      "ai.s_cancelled": "已中止",
      "ai.tab_log": "日志",
      "ai.tab_result": "结果",
      "ai.tab_split": "分屏",
      "ai.tab_split_tip": "宽窗分屏（左日志 + 右结果）",
      "ai.res_prev": "上一份 (Alt+←)",
      "ai.res_next": "下一份 (Alt+→)",
      "ai.res_source": "原文",
      "ai.res_render": "网页",
      "ai.res_print": "打印 / 另存 PDF",
      "ai.res_open": "新窗口",
      "ai.res_dl": "下载",
      "ai.res_copy": "复制",
      "ai.res_copied": "已复制",
      "ai.res_empty": "暂无可预览结果，发送指令或点击左侧历史记录查看",
      "ai.res_tools_hdr": "关联 MCP 工具执行记录",
      "ai.cfg_toggle": "模型与 DeepSeek 配置",
      "ai.new_chat": "新对话",
      "ai.max_toggle": "大窗 / 标准窗切换",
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
      "ai.input_ph": "输入运维指令（Enter 发送，运行中自动排队，↑/↓ 翻历史）",
      "ai.send": "发送",
      "ai.enqueue": "排队",
      "ai.stop": "中止",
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
      "ai.stopped": "已中止当前指令。",
      "ai.empty_title": "DeepSeek + 29 个 MCP 工具",
      "ai.empty_sub": "支持多轮工具编排、指令排队/插队、历史检索与独立结果直览",
      "ai.p_deepseek": "DeepSeek",
      "ai.p_openai": "OpenAI 兼容",
      "ai.p_ollama": "Ollama 本地",
      "ai.p_offline": "离线 Harness",
      "ai.q_inspect": "每日值班巡检",
      "ai.q_alarms": "查越限告警",
      "ai.q_storage": "存储与孤儿库",
      "ai.q_fleet": "多节点状态",
      "ai.q_defs": "采样点清单",
      "ai.q_sources": "探索源库",
      "ai.q_logs": "排查失败日志",
      "ai.q_trigger_all": "全部采样",
      "ai.q_ack_all": "一键消警",
      "ai.q_trend": "分析当前趋势",
      "ai.q_trigger_one": "立即采样当前点",
      "ai.queue_title": "等候序列",
      "ai.queue_inject": "插入当前执行（补充/修正）",
      "ai.queue_inject_short": "插入当前",
      "ai.queue_up": "上移一位",
      "ai.queue_down": "下移一位",
      "ai.queue_edit": "撤回到编辑态",
      "ai.queue_del": "删除该条指令",
      "ai.ack_sending": "提交中",
      "ai.ack_injected": "已注入执行",
      "ai.ack_done": "已落实",
      "ai.ack_sub": "附带补充/修正",
      "ai.ack_sub_badge": "附带 {n} 条补充",
      "ai.ctx_reuse": "填入编辑重发",
      "ai.ctx_del_one": "删除该条历史",
      "ai.ctx_del_filtered": "删除当前筛选 ({n} 条)",
      "ai.ctx_clear_all": "清空历史指令",
      "ai.cfm_del_one": "确定删除该条历史指令？",
      "ai.cfm_del_filtered": "确定删除当前筛选出的 {n} 条历史指令？",
      "ai.cfm_clear_all": "确定清空全部历史指令（运行中指令会保留）？",
      "ai.view_result": "看结果",
      "ai.retry": "重试",
      "ai.scroll_bottom": "回到底部",
      "ai.resizer_tip": "拖拽调整宽度，双击复位"
    },
    "en-US": {
      "ai.btn": "AI",
      "ai.btn_title": "Open SAMP AI Console (Ctrl+K)",
      "ai.title": "SAMP AI Console",
      "ai.mode_deepseek": "DeepSeek",
      "ai.mode_llm": "LLM",
      "ai.mode_offline": "Local Harness",
      "ai.ctx_dashboard": "Dashboard",
      "ai.ctx_definitions": "Definitions",
      "ai.ctx_runtime": "Runtime",
      "ai.ctx_query": "Query",
      "ai.ctx_fleet": "Fleet",
      "ai.sb_toggle": "Toggle History Sidebar",
      "ai.sb_title": "History",
      "ai.sb_float": "Toggle Float / Dock Sidebar",
      "ai.sb_hide": "Hide Sidebar",
      "ai.sb_search": "Filter keyword...",
      "ai.sb_empty": "No history yet",
      "ai.sb_del_one": "Delete entry",
      "ai.sb_reset": "Reset filters",
      "ai.f_all": "All time",
      "ai.f_today": "Today",
      "ai.f_24h": "Last 24h",
      "ai.f_7d": "Last 7d",
      "ai.f_30d": "Last 30d",
      "ai.s_all": "All status",
      "ai.s_done": "Done",
      "ai.s_working": "Working",
      "ai.s_error": "Failed",
      "ai.s_cancelled": "Stopped",
      "ai.tab_log": "Logs",
      "ai.tab_result": "Result",
      "ai.tab_split": "Split",
      "ai.tab_split_tip": "Split View (Logs + Result)",
      "ai.res_prev": "Previous (Alt+←)",
      "ai.res_next": "Next (Alt+→)",
      "ai.res_source": "Source",
      "ai.res_render": "Render",
      "ai.res_print": "Print / PDF",
      "ai.res_open": "New Tab",
      "ai.res_dl": "Download",
      "ai.res_copy": "Copy",
      "ai.res_copied": "Copied",
      "ai.res_empty": "No result selected. Run a command or click a history entry.",
      "ai.res_tools_hdr": "MCP Tool Execution Summary",
      "ai.cfg_toggle": "Model & DeepSeek Settings",
      "ai.new_chat": "New Chat",
      "ai.max_toggle": "Expand / Restore Window",
      "ai.dock_toggle": "Float / Dock Right",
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
      "ai.input_ph": "Command SAMP (Enter send, queues while busy, ↑/↓ history)",
      "ai.send": "Send",
      "ai.enqueue": "Queue",
      "ai.stop": "Stop",
      "ai.thinking": "Reasoning",
      "ai.trace_count": "{n} MCP tool(s)",
      "ai.risk_ro": "RO",
      "ai.risk_wr": "WR",
      "ai.risk_ds": "RISK",
      "ai.apr_title": "High-Risk Approval",
      "ai.apr_cancel": "Cancel",
      "ai.apr_confirm": "Confirm & Run",
      "ai.apr_done": "Approved",
      "ai.apr_rejected": "Cancelled",
      "ai.stopped": "Task stopped.",
      "ai.empty_title": "DeepSeek + 29 MCP Tools",
      "ai.empty_sub": "Tool orchestration, command queue/steer, history & dedicated result view",
      "ai.p_deepseek": "DeepSeek",
      "ai.p_openai": "OpenAI Compatible",
      "ai.p_ollama": "Ollama Local",
      "ai.p_offline": "Offline Harness",
      "ai.q_inspect": "Daily Inspection",
      "ai.q_alarms": "Unacked Alarms",
      "ai.q_storage": "Storage & Orphans",
      "ai.q_fleet": "Fleet Overview",
      "ai.q_defs": "Definitions",
      "ai.q_sources": "Explore Sources",
      "ai.q_logs": "Failed Logs",
      "ai.q_trigger_all": "Sample All",
      "ai.q_ack_all": "Ack Alarms",
      "ai.q_trend": "Analyze Trend",
      "ai.q_trigger_one": "Sample Current",
      "ai.queue_title": "Queue",
      "ai.queue_inject": "Inject into running task",
      "ai.queue_inject_short": "Inject",
      "ai.queue_up": "Move up",
      "ai.queue_down": "Move down",
      "ai.queue_edit": "Recall to editor",
      "ai.queue_del": "Remove",
      "ai.ack_sending": "Sending",
      "ai.ack_injected": "Injected",
      "ai.ack_done": "Applied",
      "ai.ack_sub": "Attached Steers",
      "ai.ack_sub_badge": "+{n} steer",
      "ai.ctx_reuse": "Edit & Resend",
      "ai.ctx_del_one": "Delete Entry",
      "ai.ctx_del_filtered": "Delete Filtered ({n})",
      "ai.ctx_clear_all": "Clear History",
      "ai.cfm_del_one": "Delete this history entry?",
      "ai.cfm_del_filtered": "Delete {n} filtered history entries?",
      "ai.cfm_clear_all": "Clear all history (running task is preserved)?",
      "ai.view_result": "Result",
      "ai.retry": "Retry",
      "ai.scroll_bottom": "Scroll bottom",
      "ai.resizer_tip": "Drag to resize, double-click reset"
    },
    "ru-RU": {
      "ai.btn": "ИИ",
      "ai.btn_title": "Открыть ИИ-консоль SAMP (Ctrl+K)",
      "ai.title": "ИИ-консоль SAMP",
      "ai.mode_deepseek": "DeepSeek",
      "ai.mode_llm": "LLM",
      "ai.mode_offline": "Локальный Harness",
      "ai.ctx_dashboard": "Панель",
      "ai.ctx_definitions": "Правила",
      "ai.ctx_runtime": "Монитор",
      "ai.ctx_query": "Запрос",
      "ai.ctx_fleet": "Узлы",
      "ai.sb_toggle": "Показать/скрыть историю",
      "ai.sb_title": "История",
      "ai.sb_float": "Окно / Закрепить панель",
      "ai.sb_hide": "Скрыть",
      "ai.sb_search": "Поиск...",
      "ai.sb_empty": "История пуста",
      "ai.sb_del_one": "Удалить запись",
      "ai.sb_reset": "Сбросить",
      "ai.f_all": "Всё время",
      "ai.f_today": "Сегодня",
      "ai.f_24h": "24 ч",
      "ai.f_7d": "7 дней",
      "ai.f_30d": "30 дней",
      "ai.s_all": "Все статусы",
      "ai.s_done": "Готово",
      "ai.s_working": "В работе",
      "ai.s_error": "Ошибка",
      "ai.s_cancelled": "Остановлено",
      "ai.tab_log": "Журнал",
      "ai.tab_result": "Результат",
      "ai.tab_split": "Раздельно",
      "ai.tab_split_tip": "Раздельный вид (Журнал + Результат)",
      "ai.res_prev": "Предыдущий (Alt+←)",
      "ai.res_next": "Следующий (Alt+→)",
      "ai.res_source": "Текст",
      "ai.res_render": "Страница",
      "ai.res_print": "Печать / PDF",
      "ai.res_open": "Вкладка",
      "ai.res_dl": "Скачать",
      "ai.res_copy": "Копия",
      "ai.res_copied": "Готово",
      "ai.res_empty": "Нет результата. Выполните команду или выберите из истории.",
      "ai.res_tools_hdr": "Вызовы инструментов MCP",
      "ai.cfg_toggle": "Настройки модели и DeepSeek",
      "ai.new_chat": "Новый чат",
      "ai.max_toggle": "Увеличить / Восстановить",
      "ai.dock_toggle": "Окно / Справа",
      "ai.close": "Закрыть (Esc)",
      "ai.cfg_provider": "Провайдер",
      "ai.cfg_model": "Модель",
      "ai.cfg_url": "API URL",
      "ai.cfg_key": "API Key",
      "ai.cfg_key_ph": "Введите sk-...",
      "ai.cfg_key_saved": "Сохранен ({mask})",
      "ai.cfg_steps": "Шаги",
      "ai.cfg_temp": "Темп.",
      "ai.cfg_test": "Тест",
      "ai.cfg_save": "Сохранить",
      "ai.cfg_saved": "Сохранено",
      "ai.cfg_testing": "Проверка…",
      "ai.cfg_test_ok": "Доступно · {ms}мс",
      "ai.cfg_custom_model": "Другая модель…",
      "ai.readonly_tag": "Только чтение",
      "ai.input_ph": "Команда (Enter — отпр./очередь, ↑/↓ — история)",
      "ai.send": "Отпр.",
      "ai.enqueue": "В очередь",
      "ai.stop": "Стоп",
      "ai.thinking": "Рассуждение",
      "ai.trace_count": "Инструментов MCP: {n}",
      "ai.risk_ro": "ЧТ",
      "ai.risk_wr": "ЗАП",
      "ai.risk_ds": "РИСК",
      "ai.apr_title": "Подтверждение",
      "ai.apr_cancel": "Отмена",
      "ai.apr_confirm": "Выполнить",
      "ai.apr_done": "Выполнено",
      "ai.apr_rejected": "Отменено",
      "ai.stopped": "Задача остановлена.",
      "ai.empty_title": "DeepSeek + 29 инструментов MCP",
      "ai.empty_sub": "Очередь команд, вставка на лету, история и отдельный просмотр результатов",
      "ai.p_deepseek": "DeepSeek",
      "ai.p_openai": "OpenAI-совм.",
      "ai.p_ollama": "Ollama",
      "ai.p_offline": "Офлайн Harness",
      "ai.q_inspect": "Дежурный обход",
      "ai.q_alarms": "Тревоги",
      "ai.q_storage": "Хранилище",
      "ai.q_fleet": "Узлы",
      "ai.q_defs": "Правила",
      "ai.q_sources": "Источники",
      "ai.q_logs": "Ошибки",
      "ai.q_trigger_all": "Собрать все",
      "ai.q_ack_all": "Квитировать",
      "ai.q_trend": "Тренд",
      "ai.q_trigger_one": "Собрать текущую",
      "ai.queue_title": "Очередь",
      "ai.queue_inject": "Вставить в текущую задачу",
      "ai.queue_inject_short": "Вставить",
      "ai.queue_up": "Вверх",
      "ai.queue_down": "Вниз",
      "ai.queue_edit": "В редактор",
      "ai.queue_del": "Удалить",
      "ai.ack_sending": "Отправка",
      "ai.ack_injected": "Вставлено",
      "ai.ack_done": "Применено",
      "ai.ack_sub": "Доп. команды",
      "ai.ack_sub_badge": "+{n} доп.",
      "ai.ctx_reuse": "Изменить и повторить",
      "ai.ctx_del_one": "Удалить запись",
      "ai.ctx_del_filtered": "Удалить найденные ({n})",
      "ai.ctx_clear_all": "Очистить историю",
      "ai.cfm_del_one": "Удалить эту запись из истории?",
      "ai.cfm_del_filtered": "Удалить {n} отфильтрованных записей?",
      "ai.cfm_clear_all": "Очистить всю историю (активная задача сохранится)?",
      "ai.view_result": "Результат",
      "ai.retry": "Повтор",
      "ai.scroll_bottom": "Вниз",
      "ai.resizer_tip": "Перетащите для ширины, двойной клик — сброс"
    }
  };

  if (window.SAMP_I18N) {
    Object.keys(AI_I18N).forEach((lang) => {
      window.SAMP_I18N[lang] = Object.assign(window.SAMP_I18N[lang] || {}, AI_I18N[lang]);
    });
  }

  /* ===================== 持久化键（每终端独立 client_id，多人使用零冲突） ===================== */
  const K_CLIENT = "samp_ai_client_id_v2";
  const K_SESSION = "samp_ai_session_id_v2";
  const K_DOCK = "samp_ai_dock_mode_v2";
  const K_WIN_RECT = "samp_ai_win_rect_v2";
  const K_DOCK_W = "samp_ai_dock_w_v2";
  const K_SB_OPEN = "samp_ai_sb_open_v2";
  const K_SB_MODE = "samp_ai_sb_mode_v2";
  const K_SB_W = "samp_ai_sb_w_v2";
  const K_SPLIT_W = "samp_ai_split_w_v2";
  const K_ITEMS = "samp_ai_history_items_v2";

  const PROVIDER_DEFAULTS = {
    deepseek: { url: "https://api.deepseek.com/chat/completions", models: ["deepseek-chat", "deepseek-reasoner"] },
    openai_compatible: { url: "https://api.openai.com/v1/chat/completions", models: ["gpt-4o-mini", "gpt-4.1-mini", "deepseek-chat"] },
    ollama: { url: "http://127.0.0.1:11434/v1/chat/completions", models: ["qwen2.5:14b", "deepseek-r1:14b", "llama3.1:8b"] },
    offline: { url: "", models: ["offline-samp-harness"] }
  };

  const SPARK_SVG =
    '<svg class="ico ico-xs" viewBox="0 0 24 24"><path d="M12 3l1.9 5.3L19 10l-5.1 1.7L12 17l-1.9-5.3L5 10l5.1-1.7L12 3z"/><path d="M19 3l.7 1.8L21.5 5.5l-1.8.7L19 8l-.7-1.8-1.8-.7 1.8-.7L19 3z"/></svg>';

  function genId(prefix) {
    let hex = "";
    try {
      if (typeof crypto !== "undefined" && typeof crypto.getRandomValues === "function") {
        const a = new Uint8Array(5);
        crypto.getRandomValues(a);
        hex = Array.from(a).map((b) => b.toString(16).padStart(2, "0")).join("");
      } else {
        hex = Math.random().toString(16).slice(2, 12);
      }
    } catch {
      hex = Math.random().toString(16).slice(2, 12);
    }
    return `${prefix}_${hex}`;
  }

  let _clientId = localStorage.getItem(K_CLIENT);
  if (!_clientId) {
    _clientId = genId("cli");
    localStorage.setItem(K_CLIENT, _clientId);
  }
  let _sessionId = sessionStorage.getItem(K_SESSION) || genId("s");
  sessionStorage.setItem(K_SESSION, _sessionId);

  function _t(key, params) {
    return window.SAMP ? window.SAMP.t(key, params) : key;
  }
  function _esc(v) {
    return window.SAMP ? window.SAMP.esc(v) : String(v ?? "");
  }

  /* ===================== 状态模型 ===================== */
  const state = {
    open: false,
    docked: localStorage.getItem(K_DOCK) === "docked",
    maximized: false,
    prevFloatRect: null,
    winRect: (() => {
      try {
        const r = JSON.parse(localStorage.getItem(K_WIN_RECT) || "null");
        if (r && r.w >= 440 && r.h >= 360) return r;
      } catch {}
      return { w: Math.min(820, Math.max(560, Math.round(window.innerWidth * 0.62))), h: Math.min(680, Math.round(window.innerHeight * 0.80)), left: null, top: null };
    })(),
    dockW: (() => {
      const w = parseInt(localStorage.getItem(K_DOCK_W) || "", 10);
      return Number.isFinite(w) && w >= 380 && w <= 1080 ? w : Math.min(660, Math.max(460, Math.round(window.innerWidth * 0.45)));
    })(),
    sbOpen: localStorage.getItem(K_SB_OPEN) !== "0",
    sbMode: localStorage.getItem(K_SB_MODE) === "floating" ? "floating" : "docked",
    sbW: (() => {
      const w = parseInt(localStorage.getItem(K_SB_W) || "", 10);
      return Number.isFinite(w) && w >= 180 && w <= 360 ? w : 228;
    })(),
    splitPct: (() => {
      const p = parseFloat(localStorage.getItem(K_SPLIT_W) || "");
      return Number.isFinite(p) && p >= 28 && p <= 70 ? p : 46;
    })(),
    activeTab: "log", // "log" | "result" | "split"
    cfgOpen: false,
    status: { mode: "offline_harness", model: "offline-samp-harness", live_llm: false, allow_write: true, tool_count: 29 },
    items: (() => {
      // 每条记录对应一次完整的「主指令 + 可选↳补充 + 步骤轨迹 + 回复 + 结果」
      try {
        const arr = JSON.parse(localStorage.getItem(K_ITEMS) || "[]");
        if (Array.isArray(arr)) {
          return arr.map((it) => (it.status === "working" ? { ...it, status: "cancelled" } : it));
        }
      } catch {}
      return [];
    })(),
    activeItemId: "",
    resultItemId: "",
    resultShowSource: false,
    queue: [], // [{ id, text, createdAt }]
    queueCollapsed: false,
    abortCtrl: null,
    activeRunId: "",
    ctxTargetId: null,
    inputHist: { idx: -1, draft: "", snap: [] }
  };

  function saveItems() {
    try {
      const slim = state.items.slice(-80).map((it) => ({
        ...it,
        // 避免超长 base64 撑爆 localStorage
        content: String(it.content || "").slice(0, 48000),
        reasoning: String(it.reasoning || "").slice(0, 12000)
      }));
      localStorage.setItem(K_ITEMS, JSON.stringify(slim));
    } catch {}
  }

  function hasWorking() {
    return state.items.some((it) => it.status === "working");
  }

  function getWorkingItem() {
    for (let i = state.items.length - 1; i >= 0; i--) {
      if (state.items[i].status === "working") return state.items[i];
    }
    return null;
  }

  function formatClock(ms) {
    const d = new Date(ms || Date.now());
    const p = (n) => String(n).padStart(2, "0");
    return `${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
  }

  function formatShortDate(ms) {
    const d = new Date(ms || Date.now());
    const p = (n) => String(n).padStart(2, "0");
    return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  }

  /* ===================== 页面上下文与快捷指令 ===================== */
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
      if (sel?.selectedOptions?.[0]) parts.push(`选中点=${sel.selectedOptions[0].textContent.trim()}`);
    } else if (page === "runtime" && location.hash) {
      parts.push(`页签=${location.hash.slice(1)}`);
    }
    return { page, samp_id: sampId, summary: parts.join(" · ") };
  }

  function quickPromptsForContext(ctx) {
    const idTag = ctx.samp_id ? ` #${ctx.samp_id}` : "";
    if (ctx.page === "definitions") {
      return [
        { label: _t("ai.q_defs"), prompt: "列出全部采样点定义" },
        { label: _t("ai.q_sources"), prompt: "探索当前可用的源数据库和表结构" },
        { label: _t("ai.q_logs"), prompt: "排查近期失败日志与异常采样点" },
        { label: _t("ai.q_trigger_all"), prompt: "立即触发全部已启用采样点采样一次" }
      ];
    }
    if (ctx.page === "runtime") {
      return [
        { label: _t("ai.q_logs"), prompt: "排查近期失败日志并给出修复建议" },
        { label: _t("ai.q_alarms"), prompt: "查看当前未确认的阈值越限告警" },
        { label: _t("ai.q_storage"), prompt: "检查结果库存储占用、孤儿库与归档策略" },
        { label: _t("ai.q_ack_all"), prompt: "确认全部未消警越限告警" }
      ];
    }
    if (ctx.page === "query") {
      return [
        { label: _t("ai.q_trend"), prompt: `分析采样点${idTag || ""}近24小时趋势、极值与异常波动` },
        { label: _t("ai.q_trigger_one"), prompt: idTag ? `立即触发采样点${idTag}采样一次` : "触发全部已启用采样点采样一次" },
        { label: _t("ai.q_alarms"), prompt: "查看当前未确认越限告警" },
        { label: _t("ai.q_defs"), prompt: "列出全部采样点定义" }
      ];
    }
    if (ctx.page === "fleet") {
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

  /* ===================== 风格跟随主画面（含内嵌 HTML 主题注入） ===================== */
  function buildHostThemePayload() {
    const cs = getComputedStyle(document.documentElement);
    const g = (k, fb) => (cs.getPropertyValue(k) || "").trim() || fb;
    const theme = document.documentElement.getAttribute("data-theme") || "ethereal-aurora";
    const isDark = document.documentElement.getAttribute("data-color-scheme") !== "light";
    const bgCanvas = g("--bg-canvas", isDark ? "#0B0F19" : "#F8FAFC");
    const bgSurface = g("--bg-surface", isDark ? "#111827" : "#FFFFFF");
    const bgSubtle = g("--bg-subtle", isDark ? "#1E293B" : "#F1F5F9");
    const textPrimary = g("--text-primary", isDark ? "#F8FAFC" : "#0F172A");
    const textSecondary = g("--text-secondary", isDark ? "#94A3B8" : "#475569");
    const accent = g("--accent", "#38BDF8");
    const borderCol = g("--border-color", isDark ? "rgba(255,255,255,0.12)" : "#E2E8F0");
    const cssText = `:root,html,body{color-scheme:${isDark ? "dark" : "light"}!important;--bg-canvas:${bgCanvas};--bg-surface:${bgSurface};--bg-subtle:${bgSubtle};--text-primary:${textPrimary};--text-secondary:${textSecondary};--accent:${accent};--border-color:${borderCol};background:${bgCanvas}!important;color:${textPrimary}!important;font-family:"Inter","Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;}`;
    return { type: "samp-host-theme", theme, isDark, cssText };
  }

  function injectHostThemeHtml(rawHtml) {
    const p = buildHostThemePayload();
    const tag = `<style id="__samp_host_theme__">${p.cssText}</style><script>window.addEventListener("message",function(e){if(e.data&&e.data.type==="samp-host-theme"){var s=document.getElementById("__samp_host_theme__");if(s)s.textContent=e.data.cssText;}});<` + `/script>`;
    return /<\/head>/i.test(rawHtml) ? rawHtml.replace(/<\/head>/i, `${tag}</head>`) : `${tag}${rawHtml}`;
  }

  function syncResultIframeTheme() {
    const iframe = document.querySelector("#ai-result-viewport iframe.ai-result-iframe");
    if (!iframe || !iframe.contentWindow) return;
    try { iframe.contentWindow.postMessage(buildHostThemePayload(), "*"); } catch {}
  }

  /* ===================== Markdown 与内嵌 HTML 提取 ===================== */
  function extractEmbeddedHtml(text) {
    const src = String(text || "").replace(/\r\n?/g, "\n");
    if (!src.includes("```")) return null;
    const re = /```(?:html|htm)?\s*\n([\s\S]*?)```/gi;
    let m;
    while ((m = re.exec(src)) !== null) {
      const body = (m[1] || "").trim();
      if (/(?:<!doctype\s+html|<html[\s>])/i.test(body) && /<\/html>/i.test(body)) {
        const tm = body.match(/<title[^>]*>([\s\S]*?)<\/title>/i);
        return { html: body, title: (tm && tm[1] ? tm[1].trim() : "report.html"), filename: "samp_ai_report.html" };
      }
    }
    return null;
  }

  function renderMarkdown(rawText) {
    const src = String(rawText || "").replace(/\r\n?/g, "\n");
    if (!src.trim()) return "";
    const copyLbl = _esc(_t("ai.res_copy"));
    const blocks = [];
    const text = src.replace(/```([a-zA-Z0-9_-]*)\n([\s\S]*?)```/g, (_m, _lang, body) => {
      const idx = blocks.length;
      blocks.push(
        `<div class="ai-pre-wrap"><button type="button" class="ai-code-copy">${copyLbl}</button><pre class="ai-code-block"><code>${_esc(body.replace(/\n$/, ""))}</code></pre></div>`
      );
      return `\n@@CB_${idx}@@\n`;
    });

    const inline = (line) =>
      _esc(line)
        .replace(/`([^`\n]+)`/g, '<code class="ai-inline-code">$1</code>')
        .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
        .replace(/(^|[\s(（])\*([^*\s][^*]*?)\*(?=[\s).,，。；：！？]|$)/g, "$1<em>$2</em>");

    const isSep = (l) => /^\s*\|?(\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?\s*$/.test(l);
    const splitRow = (l) => l.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => inline(c.trim()));

    const lines = text.split("\n");
    const out = [];
    let i = 0;
    while (i < lines.length) {
      const ln = lines[i];
      const tr = ln.trim();
      if (!tr) { i++; continue; }
      const cbm = tr.match(/^@@CB_(\d+)@@$/);
      if (cbm) { out.push(blocks[Number(cbm[1])] || ""); i++; continue; }
      if (/^([-*_]){3,}$/.test(tr)) { out.push("<hr>"); i++; continue; }
      const hm = tr.match(/^(#{1,4})\s+(.+)$/);
      if (hm) { out.push(`<h${Math.min(4, hm[1].length + 1)}>${inline(hm[2])}</h${Math.min(4, hm[1].length + 1)}>`); i++; continue; }
      if (tr.startsWith(">")) {
        const ql = [];
        while (i < lines.length && lines[i].trim().startsWith(">")) {
          ql.push(inline(lines[i].trim().replace(/^>\s?/, "")));
          i++;
        }
        out.push(`<blockquote>${ql.join("<br>")}</blockquote>`);
        continue;
      }
      if (tr.includes("|") && i + 1 < lines.length && isSep(lines[i + 1])) {
        const hdrs = splitRow(lines[i]);
        i += 2;
        const rows = [];
        while (i < lines.length && lines[i].trim() && lines[i].includes("|")) {
          rows.push(splitRow(lines[i]));
          i++;
        }
        const ths = hdrs.map((h) => `<th>${h}</th>`).join("");
        const trs = rows.map((r) => `<tr>${hdrs.map((_, k) => `<td>${r[k] || ""}</td>`).join("")}</tr>`).join("");
        out.push(`<div class="ai-md-table-wrap"><table><thead><tr>${ths}</tr></thead><tbody>${trs}</tbody></table></div>`);
        continue;
      }
      if (/^\s*[-*•]\s+/.test(ln)) {
        const ul = [];
        while (i < lines.length && /^\s*[-*•]\s+/.test(lines[i])) {
          ul.push(`<li>${inline(lines[i].replace(/^\s*[-*•]\s+/, ""))}</li>`);
          i++;
        }
        out.push(`<ul>${ul.join("")}</ul>`);
        continue;
      }
      if (/^\s*\d+[.)]\s+/.test(ln)) {
        const ol = [];
        while (i < lines.length && /^\s*\d+[.)]\s+/.test(lines[i])) {
          ol.push(`<li>${inline(lines[i].replace(/^\s*\d+[.)]\s+/, ""))}</li>`);
          i++;
        }
        out.push(`<ol>${ol.join("")}</ol>`);
        continue;
      }
      out.push(`<p>${inline(ln)}</p>`);
      i++;
    }
    return out.join("");
  }

  async function copyText(text, btnEl) {
    const str = String(text || "");
    if (!str) return;
    let ok = false;
    if (window.SAMP && typeof window.SAMP.safeCopyText === "function") {
      ok = await window.SAMP.safeCopyText(str);
    } else {
      if (typeof navigator !== "undefined" && navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        try { await navigator.clipboard.writeText(str); ok = true; } catch {}
      }
      if (!ok) {
        const prevActive = document.activeElement;
        const openDialogs = document.querySelectorAll("dialog[open]");
        const host = openDialogs.length ? openDialogs[openDialogs.length - 1] : document.body;
        const ta = document.createElement("textarea");
        ta.value = str;
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.top = "0";
        ta.style.left = "-9999px";
        ta.style.opacity = "0";
        ta.style.pointerEvents = "none";
        host.appendChild(ta);
        const onCopy = (event) => {
          if (event.clipboardData) {
            event.clipboardData.setData("text/plain", str);
            event.preventDefault();
            ok = true;
          }
        };
        document.addEventListener("copy", onCopy);
        try {
          ta.focus({ preventScroll: true });
          ta.select();
          ta.setSelectionRange(0, str.length);
          ok = document.execCommand("copy") || ok;
        } catch {
          /* 忽略同步复制异常 */
        } finally {
          document.removeEventListener("copy", onCopy);
          ta.remove();
          if (prevActive && typeof prevActive.focus === "function" && document.contains(prevActive)) {
            try { prevActive.focus({ preventScroll: true }); } catch {}
          }
        }
      }
    }
    if (ok && btnEl) {
      const orig = btnEl.dataset.orig || btnEl.textContent;
      btnEl.dataset.orig = orig;
      btnEl.textContent = _t("ai.res_copied");
      btnEl.classList.add("copied");
      clearTimeout(btnEl._tmr);
      btnEl._tmr = setTimeout(() => {
        btnEl.textContent = btnEl.dataset.orig;
        btnEl.classList.remove("copied");
      }, 1300);
    }
  }

  function downloadFile(content, filename, mime) {
    if (typeof window.scadaExportFile === "function") {
      void window.scadaExportFile({ title: "导出 AI 内容", filename, content: String(content ?? ""), mime: mime || "text/plain;charset=utf-8" });
      return;
    }
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  }

  /* ===================== DOM 构建 ===================== */
  let _n = null;

  function ensureDom() {
    if (_n) return _n;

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

    const panel = document.createElement("section");
    panel.id = "samp-ai-panel";
    panel.className = "ai-panel";
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-label", "SAMP AI Console");
    panel.innerHTML = `
      <!-- 顶栏 40px -->
      <header class="ai-head" id="ai-drag-handle">
        <div class="ai-head-left">
          <button type="button" class="ai-icon-btn" id="ai-btn-sb">
            <svg class="ico ico-xs" viewBox="0 0 24 24"><rect x="3" y="3" width="18" height="18" rx="2"/><line x1="9" y1="3" x2="9" y2="21"/></svg>
          </button>
          <span class="ai-head-icon">${SPARK_SVG}</span>
          <strong class="ai-title" id="ai-title-txt"></strong>
          <span class="ai-mode-pill" id="ai-mode-pill"></span>
          <span class="ai-ctx-pill" id="ai-ctx-pill"></span>
        </div>
        <div class="ai-head-actions">
          <button type="button" class="ai-icon-btn" id="ai-btn-cfg">
            <svg class="ico ico-xs" viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.85 1 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>
          </button>
          <button type="button" class="ai-icon-btn" id="ai-btn-clear">
            <svg class="ico ico-xs" viewBox="0 0 24 24"><path d="M12 5v14"/><path d="M5 12h14"/></svg>
          </button>
          <button type="button" class="ai-icon-btn" id="ai-btn-max">
            <svg class="ico ico-xs" viewBox="0 0 24 24"><polyline points="15 3 21 3 21 9"/><polyline points="9 21 3 21 3 15"/><line x1="21" y1="3" x2="14" y2="10"/><line x1="3" y1="21" x2="10" y2="14"/></svg>
          </button>
          <button type="button" class="ai-icon-btn" id="ai-btn-dock">
            <svg class="ico ico-xs" viewBox="0 0 24 24"><rect x="3" y="3" width="18" height="18" rx="2"/><line x1="15" y1="3" x2="15" y2="21"/></svg>
          </button>
          <button type="button" class="ai-icon-btn" id="ai-btn-close">
            <svg class="ico ico-xs" viewBox="0 0 24 24"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
          </button>
        </div>
      </header>

      <!-- 内嵌 DeepSeek 配置抽屉 -->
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

      <!-- 主体外壳：左侧历史指令栏 + 右侧工作台（日志 / 结果 / 分屏 + 排队托盘 + 输入区） -->
      <div class="ai-body-shell" id="ai-body-shell">
        <div class="ai-sb-backdrop" id="ai-sb-backdrop"></div>
        <aside class="ai-hist-sidebar" id="ai-hist-sidebar">
          <div class="ai-sb-head">
            <div class="ai-sb-title-wrap">
              <span class="ai-sb-title" id="ai-sb-title"></span>
              <span class="ai-sb-count" id="ai-sb-count">0</span>
            </div>
            <div class="ai-sb-acts">
              <button type="button" class="ai-icon-btn" id="ai-sb-mode">
                <svg class="ico ico-xs" viewBox="0 0 24 24"><path d="M12 17v5"/><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"/></svg>
              </button>
              <button type="button" class="ai-icon-btn" id="ai-sb-close">
                <svg class="ico ico-xs" viewBox="0 0 24 24"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
              </button>
            </div>
          </div>
          <div class="ai-sb-filters">
            <div class="ai-sb-search-row">
              <input type="search" id="ai-sb-search" class="ctrl ctrl-sm ai-sb-search-inp">
              <button type="button" class="ai-icon-btn hidden" id="ai-sb-reset">×</button>
            </div>
            <div class="ai-sb-sel-row">
              <select id="ai-sb-time" class="select-ctrl ctrl-sm">
                <option value="all"></option>
                <option value="today"></option>
                <option value="24h"></option>
                <option value="7d"></option>
                <option value="30d"></option>
              </select>
              <select id="ai-sb-status" class="select-ctrl ctrl-sm">
                <option value="all"></option>
                <option value="done"></option>
                <option value="working"></option>
                <option value="error"></option>
                <option value="cancelled"></option>
              </select>
            </div>
          </div>
          <div class="ai-sb-list" id="ai-sb-list" role="listbox">
            <div class="ai-sb-indicator" id="ai-sb-indicator"></div>
          </div>
          <div class="ai-sb-resizer" id="ai-sb-resizer"></div>
        </aside>

        <div class="ai-workspace">
          <!-- 单行分页标签栏：日志 / 结果 / 分屏 + 右侧结果直览工具栏 -->
          <div class="ai-stage-bar">
            <div class="ai-tab-group" role="tablist">
              <button type="button" class="ai-tab-btn active" id="ai-tab-log" role="tab">
                <span id="ai-tab-log-lbl"></span>
                <span class="ai-tab-pill hidden" id="ai-badge-log"></span>
              </button>
              <button type="button" class="ai-tab-btn" id="ai-tab-result" role="tab">
                <span id="ai-tab-result-lbl"></span>
                <span class="ai-tab-pill ok hidden" id="ai-badge-result"></span>
              </button>
              <button type="button" class="ai-tab-btn" id="ai-tab-split" role="tab">
                <span id="ai-tab-split-lbl"></span>
              </button>
            </div>
            <div class="ai-res-tools hidden" id="ai-res-tools">
              <button type="button" class="ai-icon-btn" id="ai-res-prev" disabled>
                <svg class="ico ico-xs" viewBox="0 0 24 24"><polyline points="15 18 9 12 15 6"/></svg>
              </button>
              <button type="button" class="ai-icon-btn" id="ai-res-next" disabled>
                <svg class="ico ico-xs" viewBox="0 0 24 24"><polyline points="9 18 15 12 9 6"/></svg>
              </button>
              <span class="ai-res-title" id="ai-res-title">—</span>
              <button type="button" class="btn xs hidden" id="ai-res-mode"></button>
              <button type="button" class="ai-icon-btn" id="ai-res-copy">
                <svg class="ico ico-xs" viewBox="0 0 24 24"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>
              </button>
              <button type="button" class="ai-icon-btn" id="ai-res-print">
                <svg class="ico ico-xs" viewBox="0 0 24 24"><polyline points="6 9 6 2 18 2 18 9"/><path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><rect x="6" y="14" width="12" height="8"/></svg>
              </button>
              <button type="button" class="btn xs" id="ai-res-open"></button>
              <button type="button" class="btn primary xs" id="ai-res-dl"></button>
            </div>
          </div>

          <!-- 上方主内容区：日志页 / 分屏拖拽轨 / 独立结果直览页 -->
          <div class="ai-stage-body" id="ai-stage-body">
            <div class="ai-pane active" id="ai-pane-log">
              <div class="ai-messages" id="ai-messages"></div>
              <button type="button" class="ai-scroll-bottom hidden" id="ai-scroll-bottom">
                <svg class="ico ico-xs" viewBox="0 0 24 24"><polyline points="6 9 12 15 18 9"/></svg>
              </button>
            </div>
            <div class="ai-split-resizer" id="ai-split-resizer"></div>
            <div class="ai-pane" id="ai-pane-result">
              <div class="ai-result-viewport" id="ai-result-viewport"></div>
            </div>
          </div>

          <!-- 底部固定区：等候指令序列托盘 + 快捷指令条 + 输入区 -->
          <footer class="ai-composer-wrap">
            <div class="ai-queue-panel hidden" id="ai-queue-panel">
              <div class="ai-queue-head" id="ai-queue-head">
                <div class="ai-queue-head-l">
                  <span id="ai-queue-title"></span>
                  <span class="ai-queue-count" id="ai-queue-count">0</span>
                </div>
                <svg class="ico ico-xs ai-queue-chev" viewBox="0 0 24 24"><polyline points="6 9 12 15 18 9"/></svg>
              </div>
              <div class="ai-queue-list" id="ai-queue-list"></div>
            </div>

            <div class="ai-quick-bar" id="ai-quick-bar"></div>

            <div class="ai-composer">
              <textarea id="ai-input" class="ai-input" rows="1"></textarea>
              <button type="button" class="btn danger sm hidden" id="ai-btn-stop"></button>
              <button type="button" class="btn primary sm" id="ai-btn-send"></button>
            </div>
          </footer>
        </div>
      </div>

      <!-- 悬浮 8 方向缩放手柄 + 停靠左缘调宽手柄（置于 DOM 末尾确保最顶层命中） -->
      <div class="ai-rz ai-rz-n" data-rz="n"></div>
      <div class="ai-rz ai-rz-s" data-rz="s"></div>
      <div class="ai-rz ai-rz-e" data-rz="e"></div>
      <div class="ai-rz ai-rz-w" data-rz="w"></div>
      <div class="ai-rz ai-rz-ne" data-rz="ne"></div>
      <div class="ai-rz ai-rz-nw" data-rz="nw"></div>
      <div class="ai-rz ai-rz-se" data-rz="se"></div>
      <div class="ai-rz ai-rz-sw" data-rz="sw"></div>
      <div class="ai-dock-resizer" id="ai-dock-resizer"></div>
    `;
    document.body.appendChild(panel);

    // 历史栏右键菜单
    const ctxMenu = document.createElement("div");
    ctxMenu.id = "ai-sb-ctxmenu";
    ctxMenu.className = "ai-ctx-menu";
    ctxMenu.innerHTML = `
      <button type="button" class="ai-ctx-item" id="ai-ctx-reuse"></button>
      <button type="button" class="ai-ctx-item danger" id="ai-ctx-del-one"></button>
      <button type="button" class="ai-ctx-item danger" id="ai-ctx-del-filtered"></button>
      <div class="ai-ctx-sep"></div>
      <button type="button" class="ai-ctx-item danger" id="ai-ctx-clear-all"></button>
    `;
    document.body.appendChild(ctxMenu);

    _n = {
      launchBtn,
      panel,
      dragHandle: panel.querySelector("#ai-drag-handle"),
      dockResizer: panel.querySelector("#ai-dock-resizer"),
      btnSb: panel.querySelector("#ai-btn-sb"),
      titleTxt: panel.querySelector("#ai-title-txt"),
      modePill: panel.querySelector("#ai-mode-pill"),
      ctxPill: panel.querySelector("#ai-ctx-pill"),
      btnCfg: panel.querySelector("#ai-btn-cfg"),
      btnClear: panel.querySelector("#ai-btn-clear"),
      btnMax: panel.querySelector("#ai-btn-max"),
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
      bodyShell: panel.querySelector("#ai-body-shell"),
      sbBackdrop: panel.querySelector("#ai-sb-backdrop"),
      sidebar: panel.querySelector("#ai-hist-sidebar"),
      sbTitle: panel.querySelector("#ai-sb-title"),
      sbCount: panel.querySelector("#ai-sb-count"),
      sbMode: panel.querySelector("#ai-sb-mode"),
      sbClose: panel.querySelector("#ai-sb-close"),
      sbSearch: panel.querySelector("#ai-sb-search"),
      sbReset: panel.querySelector("#ai-sb-reset"),
      sbTime: panel.querySelector("#ai-sb-time"),
      sbStatus: panel.querySelector("#ai-sb-status"),
      sbList: panel.querySelector("#ai-sb-list"),
      sbInd: panel.querySelector("#ai-sb-indicator"),
      sbResizer: panel.querySelector("#ai-sb-resizer"),
      tabLog: panel.querySelector("#ai-tab-log"),
      tabResult: panel.querySelector("#ai-tab-result"),
      tabSplit: panel.querySelector("#ai-tab-split"),
      badgeLog: panel.querySelector("#ai-badge-log"),
      badgeResult: panel.querySelector("#ai-badge-result"),
      resTools: panel.querySelector("#ai-res-tools"),
      resPrev: panel.querySelector("#ai-res-prev"),
      resNext: panel.querySelector("#ai-res-next"),
      resTitle: panel.querySelector("#ai-res-title"),
      resMode: panel.querySelector("#ai-res-mode"),
      resCopy: panel.querySelector("#ai-res-copy"),
      resPrint: panel.querySelector("#ai-res-print"),
      resOpen: panel.querySelector("#ai-res-open"),
      resDl: panel.querySelector("#ai-res-dl"),
      stageBody: panel.querySelector("#ai-stage-body"),
      paneLog: panel.querySelector("#ai-pane-log"),
      paneResult: panel.querySelector("#ai-pane-result"),
      splitResizer: panel.querySelector("#ai-split-resizer"),
      messagesEl: panel.querySelector("#ai-messages"),
      scrollBottom: panel.querySelector("#ai-scroll-bottom"),
      resultVp: panel.querySelector("#ai-result-viewport"),
      queuePanel: panel.querySelector("#ai-queue-panel"),
      queueHead: panel.querySelector("#ai-queue-head"),
      queueTitle: panel.querySelector("#ai-queue-title"),
      queueCount: panel.querySelector("#ai-queue-count"),
      queueList: panel.querySelector("#ai-queue-list"),
      quickBar: panel.querySelector("#ai-quick-bar"),
      input: panel.querySelector("#ai-input"),
      btnStop: panel.querySelector("#ai-btn-stop"),
      btnSend: panel.querySelector("#ai-btn-send"),
      ctxMenu,
      ctxReuse: ctxMenu.querySelector("#ai-ctx-reuse"),
      ctxDelOne: ctxMenu.querySelector("#ai-ctx-del-one"),
      ctxDelFiltered: ctxMenu.querySelector("#ai-ctx-del-filtered"),
      ctxClearAll: ctxMenu.querySelector("#ai-ctx-clear-all")
    };

    bindAllEvents();
    syncLabels();
    applyWindowGeometry();
    applySidebarLayout();
    renderQuickBar();
    renderAll();

    // 默认预加载最近一条完成记录到独立结果页
    const lastDone = state.items.slice().reverse().find((it) => it.status === "done");
    if (lastDone) {
      state.resultItemId = lastDone.id;
      state.activeItemId = lastDone.id;
      renderResultPane();
    }
    refreshStatus();
    return _n;
  }

  /* ===================== 窗口尺寸调节、拖拽、停靠与分屏 ===================== */
  function clampFloatRect(r) {
    const maxW = Math.max(440, window.innerWidth - 20);
    const maxH = Math.max(360, window.innerHeight - 62);
    const w = Math.max(440, Math.min(maxW, Math.round(r.w || 760)));
    const h = Math.max(360, Math.min(maxH, Math.round(r.h || 620)));
    let left = r.left == null ? Math.max(10, window.innerWidth - w - 16) : Math.round(r.left);
    let top = r.top == null ? Math.max(58, window.innerHeight - h - 16) : Math.round(r.top);
    left = Math.max(8, Math.min(window.innerWidth - w - 8, left));
    top = Math.max(56, Math.min(window.innerHeight - h - 8, top));
    return { w, h, left, top };
  }

  function applyWindowGeometry() {
    if (!_n) return;
    const p = _n.panel;
    p.classList.toggle("is-docked", state.docked);
    _n.btnDock.classList.toggle("active", state.docked);
    _n.btnMax.classList.toggle("active", !state.docked && state.maximized);
    p.style.setProperty("--ai-sb-w", `${state.sbW}px`);
    p.style.setProperty("--ai-split-w", `${state.splitPct}%`);

    if (state.docked) {
      const dw = Math.max(380, Math.min(Math.round(window.innerWidth * 0.9), state.dockW));
      p.style.left = "";
      p.style.top = "";
      p.style.right = "";
      p.style.bottom = "";
      p.style.width = `${dw}px`;
      p.style.height = "";
    } else if (state.maximized) {
      const w = Math.min(1160, window.innerWidth - 28);
      const h = Math.min(820, window.innerHeight - 68);
      p.style.right = "auto";
      p.style.bottom = "auto";
      p.style.width = `${w}px`;
      p.style.height = `${h}px`;
      p.style.left = `${Math.round((window.innerWidth - w) / 2)}px`;
      p.style.top = `${Math.max(56, Math.round((window.innerHeight - h + 44) / 2))}px`;
    } else {
      const rc = clampFloatRect(state.winRect);
      state.winRect = rc;
      p.style.right = "auto";
      p.style.bottom = "auto";
      p.style.width = `${rc.w}px`;
      p.style.height = `${rc.h}px`;
      p.style.left = `${rc.left}px`;
      p.style.top = `${rc.top}px`;
    }
    syncSplitCapability();
  }

  function syncSplitCapability() {
    if (!_n) return;
    const w = _n.panel.getBoundingClientRect().width || (state.docked ? state.dockW : state.winRect.w);
    const canSplit = w >= 740;
    _n.tabSplit.classList.toggle("hidden", !canSplit);
    if (!canSplit && state.activeTab === "split") {
      switchTab("result");
    }
  }

  function isSidebarFloatEffective() {
    if (!_n) return false;
    const w = _n.panel.getBoundingClientRect().width || (state.docked ? state.dockW : state.winRect.w);
    return state.sbMode === "floating" || w < 640;
  }

  function applySidebarLayout() {
    if (!_n) return;
    const fl = isSidebarFloatEffective();
    _n.bodyShell.classList.toggle("sb-hidden", !state.sbOpen);
    _n.bodyShell.classList.toggle("sb-floating", fl);
    _n.btnSb.classList.toggle("active", state.sbOpen);
    _n.sbMode.classList.toggle("active", state.sbMode === "docked");
    _n.panel.style.setProperty("--ai-sb-w", `${state.sbW}px`);
    if (state.sbOpen) requestAnimationFrame(() => syncSbIndicator(true));
  }

  function syncSbIndicator(instant = false) {
    if (!_n) return;
    const list = _n.sbList;
    const ind = _n.sbInd;
    const sel = list.querySelector(".ai-sb-item.is-selected");
    if (!sel) {
      ind.style.opacity = "0";
      return;
    }
    const lr = list.getBoundingClientRect();
    const ir = sel.getBoundingClientRect();
    const y = ir.top - lr.top + list.scrollTop + 5;
    const h = Math.max(16, ir.height - 10);
    if (instant) ind.style.transition = "none";
    ind.style.transform = `translate3d(0,${Math.round(y)}px,0)`;
    ind.style.height = `${Math.round(h)}px`;
    ind.style.opacity = "1";
    if (instant) {
      ind.getBoundingClientRect();
      ind.style.transition = "";
    }
  }

  function switchTab(nextTab) {
    const w = _n?.panel.getBoundingClientRect().width || (state.docked ? state.dockW : state.winRect.w);
    const tab = nextTab === "split" ? (w >= 740 ? "split" : "result") : (nextTab === "result" ? "result" : "log");
    state.activeTab = tab;
    const isLog = tab === "log";
    const isRes = tab === "result";
    const isSplit = tab === "split";
    _n.stageBody.classList.toggle("is-split", isSplit);
    _n.tabLog.classList.toggle("active", isLog);
    _n.tabResult.classList.toggle("active", isRes);
    _n.tabSplit.classList.toggle("active", isSplit);
    _n.paneLog.classList.toggle("active", isLog || isSplit);
    _n.paneResult.classList.toggle("active", isRes || isSplit);
    syncResultToolbar();
    if (isRes || isSplit) renderResultPane();
    if (isLog || isSplit) scrollLogBottom();
  }

  /* ===================== 历史筛选与删除 ===================== */
  function getFilteredItems() {
    const kw = (_n?.sbSearch?.value || "").trim().toLowerCase();
    const tMode = _n?.sbTime?.value || "all";
    const sMode = _n?.sbStatus?.value || "all";
    const now = Date.now();
    let minTs = 0;
    if (tMode === "today") { const d = new Date(); d.setHours(0, 0, 0, 0); minTs = d.getTime(); }
    else if (tMode === "24h") minTs = now - 86400000;
    else if (tMode === "7d") minTs = now - 7 * 86400000;
    else if (tMode === "30d") minTs = now - 30 * 86400000;

    return state.items
      .slice()
      .reverse()
      .filter((it) => {
        if (minTs && (it.createdAt || 0) < minTs) return false;
        if (sMode !== "all" && it.status !== sMode) return false;
        if (!kw) return true;
        const steerStr = (it.steers || []).map((s) => s.text).join(" ");
        return `${it.prompt} ${steerStr} ${it.content || ""}`.toLowerCase().includes(kw);
      });
  }

  function highlightKw(text, kw) {
    const raw = String(text || "");
    if (!kw) return _esc(raw);
    try {
      const re = new RegExp(`(${kw.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")})`, "gi");
      return raw.split(re).map((p, i) => (i % 2 === 1 ? `<mark class="ai-sb-hl">${_esc(p)}</mark>` : _esc(p))).join("");
    } catch {
      return _esc(raw);
    }
  }

  function deleteItemsByIds(ids) {
    const idSet = new Set(ids);
    state.items = state.items.filter((it) => it.status === "working" || !idSet.has(it.id));
    if (idSet.has(state.resultItemId)) {
      const fb = state.items.slice().reverse().find((it) => it.status === "done");
      state.resultItemId = fb ? fb.id : "";
      state.activeItemId = state.resultItemId;
    }
    saveItems();
    renderAll();
  }

  async function confirmDeleteOne(id) {
    const it = state.items.find((x) => x.id === id);
    if (!it || it.status === "working") return;
    const ok = await window.SAMP.confirmModal({
      title: _t("ai.sb_del_one"),
      body: `${_t("ai.cfm_del_one")}\n「${(it.prompt || "").slice(0, 48)}」`,
      confirmText: _t("action.delete")
    });
    if (ok) deleteItemsByIds([id]);
  }

  async function confirmDeleteFiltered() {
    const targets = getFilteredItems().filter((it) => it.status !== "working");
    if (!targets.length) return;
    const ok = await window.SAMP.confirmModal({
      title: _t("ai.ctx_clear_all"),
      body: _t("ai.cfm_del_filtered", { n: targets.length }),
      confirmText: _t("action.delete")
    });
    if (ok) deleteItemsByIds(targets.map((x) => x.id));
  }

  async function confirmClearAllHistory() {
    const targets = state.items.filter((it) => it.status !== "working");
    if (!targets.length) return;
    const ok = await window.SAMP.confirmModal({
      title: _t("ai.ctx_clear_all"),
      body: _t("ai.cfm_clear_all"),
      confirmText: _t("action.delete")
    });
    if (ok) {
      deleteItemsByIds(targets.map((x) => x.id));
      try { await fetch(`/api/ai/session/${encodeURIComponent(_sessionId)}?client_id=${encodeURIComponent(_clientId)}`, { method: "DELETE" }); } catch {}
    }
  }

  function openHistoryItem(id) {
    const it = state.items.find((x) => x.id === id);
    if (!it) return;
    state.activeItemId = it.id;
    state.resultItemId = it.id;
    state.resultShowSource = false;
    renderHistorySidebar(false);
    renderResultPane();
    if (state.activeTab !== "split") switchTab("result");
    if (isSidebarFloatEffective()) {
      state.sbOpen = false;
      localStorage.setItem(K_SB_OPEN, "0");
      applySidebarLayout();
    }
  }

  function stepResult(delta) {
    const list = getFilteredItems();
    if (list.length <= 1) return;
    const idx = list.findIndex((it) => it.id === state.resultItemId);
    const next = idx < 0 ? 0 : idx + delta;
    if (next < 0 || next >= list.length) return;
    openHistoryItem(list[next].id);
  }

  /* ===================== 渲染：左侧历史栏 / 日志流 / 独立结果页 / 等候队列 ===================== */
  function renderHistorySidebar(instant = false) {
    if (!_n) return;
    const list = getFilteredItems();
    const total = state.items.length;
    const kw = (_n.sbSearch.value || "").trim();
    _n.sbCount.textContent = list.length === total ? String(total) : `${list.length}/${total}`;
    const hasFilter = Boolean(kw || _n.sbTime.value !== "all" || _n.sbStatus.value !== "all");
    _n.sbReset.classList.toggle("hidden", !hasFilter);

    _n.sbList.innerHTML = "";
    _n.sbList.appendChild(_n.sbInd);

    if (!list.length) {
      const empty = document.createElement("div");
      empty.className = "ai-sb-empty";
      empty.textContent = _t("ai.sb_empty");
      _n.sbList.appendChild(empty);
      syncSbIndicator(true);
      syncResultToolbar();
      return;
    }

    const frag = document.createDocumentFragment();
    list.forEach((it) => {
      const card = document.createElement("div");
      const sel = state.activeItemId === it.id;
      card.className = `ai-sb-item${sel ? " is-selected" : ""}`;
      card.dataset.itemId = it.id;
      card.tabIndex = 0;

      let badgeCls = "ai-sb-badge";
      let badgeTxt = extractEmbeddedHtml(it.content) ? "HTML" : "MD";
      if (it.status === "working") { badgeCls += " work"; badgeTxt = _t("ai.s_working"); }
      else if (it.status === "error") { badgeCls += " err"; badgeTxt = _t("ai.s_error"); }
      else if (it.status === "cancelled") { badgeCls += " warn"; badgeTxt = _t("ai.s_cancelled"); }

      const steersHtml = (it.steers && it.steers.length)
        ? `<div class="ai-sb-steers">${it.steers.map((s) => `<div class="ai-sb-steer"><span>↳</span>${highlightKw(s.text, kw)}</div>`).join("")}</div>`
        : "";
      const brief = String(it.content || "").replace(/```[\s\S]*?```/g, " ").replace(/[#>*`|\-]+/g, " ").replace(/\s+/g, " ").trim() || (it.status === "working" ? _t("ai.s_working") : "—");
      const delHtml = it.status === "working"
        ? ""
        : `<button type="button" class="ai-sb-del" data-sb-del="${_esc(it.id)}" title="${_esc(_t("ai.sb_del_one"))}">×</button>`;

      card.innerHTML = `
        <div class="ai-sb-item-head">
          <div class="ai-sb-q">${highlightKw(it.prompt, kw)}</div>
          ${delHtml}
        </div>
        ${steersHtml}
        <div class="ai-sb-ans">${highlightKw(brief.slice(0, 72), kw)}</div>
        <div class="ai-sb-meta">
          <span>${_esc(formatShortDate(it.createdAt))}</span>
          <span class="ai-sb-meta-r">
            ${it.steers?.length ? `<span class="ai-mini-pill">+${it.steers.length}</span>` : ""}
            <span class="${badgeCls}">${_esc(badgeTxt)}</span>
          </span>
        </div>
      `;
      frag.appendChild(card);
    });
    _n.sbList.appendChild(frag);
    syncResultToolbar();
    requestAnimationFrame(() => syncSbIndicator(instant));
  }

  function riskBadge(risk) {
    if (risk === "destructive") return `<span class="ai-risk ds">${_esc(_t("ai.risk_ds"))}</span>`;
    if (risk === "write") return `<span class="ai-risk wr">${_esc(_t("ai.risk_wr"))}</span>`;
    return `<span class="ai-risk ro">${_esc(_t("ai.risk_ro"))}</span>`;
  }

  function renderLogFeed(autoScroll = false) {
    if (!_n) return;
    const el = _n.messagesEl;
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 64;

    if (!state.items.length) {
      el.innerHTML = `<div class="ai-empty"><div class="ai-empty-icon">${SPARK_SVG}</div><div class="ai-empty-title">${_esc(_t("ai.empty_title"))}</div><div class="ai-empty-sub">${_esc(_t("ai.empty_sub"))}</div></div>`;
      updateTabBadges();
      return;
    }

    el.innerHTML = state.items.map((it) => {
      const userHtml = `<div class="ai-msg ai-msg-user"><div class="ai-msg-meta">${_esc(formatClock(it.createdAt))}</div><div class="ai-bubble">${_esc(it.prompt)}</div></div>`;

      // 结构化步骤清单卡片（实时步骤 + ↳ 附带补充指令状态）
      let stepCardHtml = "";
      const hasSteps = (it.steps && it.steps.length) || (it.steers && it.steers.length) || it.status === "working";
      if (hasSteps) {
        const stCls = it.status === "working" ? "work" : it.status === "error" ? "err" : it.status === "cancelled" ? "warn" : "ok";
        const latestLabel = it.status === "working"
          ? (it.liveStatus || _t("ai.s_working"))
          : `${_t(`ai.s_${it.status}`)} · ${(it.traces || []).length} MCP`;
        const stepsRows = (it.steps || []).map((st, idx) => {
          const isLast = idx === it.steps.length - 1;
          const kind = isLast && it.status === "working" ? "active" : (st.err ? "err" : "done");
          return `<div class="ai-step-row ${kind}"><span class="ai-step-dot"></span><span class="ai-step-txt">${_esc(st.text)}</span><span class="ai-step-tm">${_esc(st.time || "")}</span></div>`;
        }).join("");
        const steersBlock = (it.steers && it.steers.length)
          ? `<div class="ai-steer-group"><div class="ai-steer-hdr">${_esc(_t("ai.ack_sub"))} <span class="ai-mini-pill">${it.steers.length}</span></div>${it.steers.map((s) => {
              const sc = s.status === "done" ? "ok" : s.status === "injected" ? "ok" : "warn";
              const sl = s.status === "done" ? _t("ai.ack_done") : s.status === "injected" ? _t("ai.ack_injected") : _t("ai.ack_sending");
              return `<div class="ai-steer-row"><span class="ai-steer-txt"><b>↳</b> ${_esc(s.text)}</span><span class="ai-ack-pill ${sc}">${_esc(sl)}</span></div>`;
            }).join("")}</div>`
          : "";
        stepCardHtml = `<details class="ai-step-box ${stCls}" ${it.status === "working" || it.steers?.length ? "open" : ""}>
          <summary><span class="ai-step-head-l">${it.status === "working" ? '<span class="ai-spinner"></span>' : `<span class="ai-st-dot ${stCls}"></span>`}<span>${_esc(latestLabel)}</span></span>${it.steers?.length ? `<span class="ai-mini-pill">${_esc(_t("ai.ack_sub_badge", { n: it.steers.length }))}</span>` : ""}</summary>
          <div class="ai-step-body">${stepsRows}${steersBlock}</div>
        </details>`;
      }

      const reasonHtml = it.reasoning
        ? `<details class="ai-reasoning"><summary>${_esc(_t("ai.thinking"))}</summary><pre>${_esc(it.reasoning)}</pre></details>`
        : "";

      const tracesHtml = (it.traces && it.traces.length)
        ? `<div class="ai-trace-box"><div class="ai-trace-head">${_esc(_t("ai.trace_count", { n: it.traces.length }))}</div>${it.traces.map((tr) => {
            const c = tr.status === "ok" ? "ok" : tr.status === "error" ? "err" : "pending";
            const ms = tr.elapsed_ms != null ? `<span class="ai-tr-ms">${tr.elapsed_ms}ms</span>` : "";
            const det = tr.summary || (tr.arguments ? JSON.stringify(tr.arguments) : "");
            return `<details class="ai-trace-item ${c}"><summary>${riskBadge(tr.risk_level)}<code>${_esc(tr.tool)}</code>${ms}</summary><pre>${_esc(det)}</pre></details>`;
          }).join("")}</div>`
        : "";

      const mdHtml = it.content ? `<div class="ai-md">${renderMarkdown(it.content)}</div>` : "";

      let aprHtml = "";
      if (it.approval) {
        const ap = it.approval;
        const done = ap.resolved != null;
        aprHtml = `<div class="ai-approval-card ${done ? "is-resolved" : ""}">
          <div class="ai-apr-head">${riskBadge("destructive")}<strong>${_esc(_t("ai.apr_title"))}</strong><code>${_esc(ap.tool_name)}</code></div>
          <pre class="ai-apr-args">${_esc(JSON.stringify(ap.masked_arguments || {}, null, 2))}</pre>
          ${done
            ? `<div class="ai-apr-state">${_esc(ap.resolved ? _t("ai.apr_done") : _t("ai.apr_rejected"))}</div>`
            : `<div class="ai-apr-btns">
                <button type="button" class="btn xs" data-apr-id="${_esc(ap.approval_id)}" data-apr-ok="0" data-item-id="${_esc(it.id)}">${_esc(_t("ai.apr_cancel"))}</button>
                <button type="button" class="btn danger-solid xs" data-apr-id="${_esc(ap.approval_id)}" data-apr-ok="1" data-item-id="${_esc(it.id)}">${_esc(_t("ai.apr_confirm"))}</button>
              </div>`}
        </div>`;
      }

      const actsHtml = (it.actions && it.actions.length)
        ? `<div class="ai-action-row">${it.actions.map((a) => `<button type="button" class="ai-act-btn" data-ai-action="${_esc(a.type)}" data-url="${_esc(a.url || "")}">${_esc(a.label)}</button>`).join("")}</div>`
        : "";

      const footActs = it.status !== "working"
        ? `<div class="ai-bubble-foot">
            <button type="button" class="ai-foot-btn" data-open-result="${_esc(it.id)}">${_esc(_t("ai.view_result"))} ↗</button>
            ${it.content ? `<button type="button" class="ai-foot-btn" data-copy-item="${_esc(it.id)}">${_esc(_t("ai.res_copy"))}</button>` : ""}
            <button type="button" class="ai-foot-btn" data-retry-item="${_esc(it.id)}">${_esc(_t("ai.retry"))}</button>
          </div>`
        : "";

      const sugHtml = (it.suggested && it.suggested.length && it.id === state.items[state.items.length - 1].id && !hasWorking())
        ? `<div class="ai-suggest-row">${it.suggested.map((s) => `<button type="button" class="ai-sug-btn" data-ai-suggest="${_esc(s)}">${_esc(s)}</button>`).join("")}</div>`
        : "";

      const botHtml = `<div class="ai-msg ai-msg-assistant" data-item-id="${_esc(it.id)}"><div class="ai-bubble">${stepCardHtml}${reasonHtml}${tracesHtml}${mdHtml}${aprHtml}${actsHtml}${footActs}${sugHtml}</div></div>`;
      return userHtml + botHtml;
    }).join("");

    updateTabBadges();
    if (autoScroll || atBottom) scrollLogBottom();
    else updateScrollBottomBtn();
  }

  function syncResultToolbar() {
    if (!_n) return;
    const item = state.items.find((x) => x.id === state.resultItemId) || null;
    const visible = (state.activeTab === "result" || state.activeTab === "split") && Boolean(item);
    _n.resTools.classList.toggle("hidden", !visible);
    if (!item) return;

    const list = getFilteredItems();
    const idx = list.findIndex((x) => x.id === item.id);
    _n.resPrev.disabled = list.length <= 1 || idx <= 0;
    _n.resNext.disabled = list.length <= 1 || idx < 0 || idx >= list.length - 1;
    _n.resTitle.textContent = item.prompt || "—";
    _n.resTitle.title = item.prompt || "";

    const embed = extractEmbeddedHtml(item.content);
    _n.resMode.classList.toggle("hidden", !embed);
    if (embed) _n.resMode.textContent = state.resultShowSource ? _t("ai.res_render") : _t("ai.res_source");
  }

  function renderResultPane() {
    if (!_n) return;
    const vp = _n.resultVp;
    const item = state.items.find((x) => x.id === state.resultItemId) || null;
    syncResultToolbar();

    if (!item) {
      vp.innerHTML = `<div class="ai-res-empty">${_esc(_t("ai.res_empty"))}</div>`;
      return;
    }

    const embed = extractEmbeddedHtml(item.content);
    if (embed && !state.resultShowSource) {
      vp.innerHTML = "";
      const iframe = document.createElement("iframe");
      iframe.className = "ai-result-iframe";
      iframe.setAttribute("sandbox", "allow-scripts allow-modals");
      iframe.addEventListener("load", syncResultIframeTheme);
      iframe.srcdoc = injectHostThemeHtml(embed.html);
      vp.appendChild(iframe);
      return;
    }

    const steersHtml = (item.steers && item.steers.length)
      ? `<div class="ai-res-steers">${item.steers.map((s) => `<span><b>↳</b> ${_esc(s.text)}</span>`).join("")}</div>`
      : "";

    const tracesTbl = (item.traces && item.traces.length)
      ? `<details class="ai-res-traces"><summary>${_esc(_t("ai.res_tools_hdr"))} (${item.traces.length})</summary>
          <div class="ai-md-table-wrap"><table>
            <thead><tr><th>工具</th><th>级别</th><th>耗时</th><th>摘要</th></tr></thead>
            <tbody>${item.traces.map((tr) => `<tr><td><code>${_esc(tr.tool)}</code></td><td>${riskBadge(tr.risk_level)}</td><td>${tr.elapsed_ms ?? "-"}ms</td><td>${_esc((tr.summary || "").slice(0, 140))}</td></tr>`).join("")}</tbody>
          </table></div>
        </details>`
      : "";

    const actsHtml = (item.actions && item.actions.length)
      ? `<div class="ai-action-row">${item.actions.map((a) => `<button type="button" class="ai-act-btn" data-ai-action="${_esc(a.type)}" data-url="${_esc(a.url || "")}">${_esc(a.label)}</button>`).join("")}</div>`
      : "";

    vp.innerHTML = `
      <div class="ai-res-doc">
        <div class="ai-res-doc-head">
          <div class="ai-res-doc-q">${_esc(item.prompt)}</div>
          <div class="ai-res-doc-meta">
            <span>${_esc(formatShortDate(item.createdAt))}</span>
            <span>${_esc(item.model || state.status.model || "Harness")}</span>
            <span class="ai-sb-badge ${item.status === "error" ? "err" : item.status === "working" ? "work" : ""}">${_esc(_t(`ai.s_${item.status}`))}</span>
          </div>
          ${steersHtml}
        </div>
        <div class="ai-res-card ai-md">${renderMarkdown(item.content || (item.status === "working" ? _t("ai.s_working") : "—"))}</div>
        ${actsHtml}
        ${tracesTbl}
      </div>
    `;
  }

  function renderQueue() {
    if (!_n) return;
    const q = state.queue;
    _n.queueCount.textContent = String(q.length);
    _n.queuePanel.classList.toggle("hidden", q.length === 0);
    _n.queuePanel.classList.toggle("collapsed", state.queueCollapsed);
    _n.btnSend.textContent = hasWorking() ? _t("ai.enqueue") : _t("ai.send");
    _n.btnStop.classList.toggle("hidden", !hasWorking());

    if (!q.length) {
      _n.queueList.innerHTML = "";
      return;
    }

    let dragIdx = -1;
    _n.queueList.innerHTML = "";
    q.forEach((item, idx) => {
      const row = document.createElement("div");
      row.className = "ai-queue-item";
      if (q.length > 1) {
        row.draggable = true;
        row.addEventListener("dragstart", () => { dragIdx = idx; row.classList.add("is-dragging"); });
        row.addEventListener("dragend", () => { dragIdx = -1; row.classList.remove("is-dragging"); });
        row.addEventListener("dragover", (e) => { if (dragIdx >= 0 && dragIdx !== idx) e.preventDefault(); });
        row.addEventListener("drop", (e) => {
          if (dragIdx < 0 || dragIdx === idx) return;
          e.preventDefault();
          moveQueue(dragIdx, idx);
        });
      }
      row.innerHTML = `
        <span class="ai-q-idx">${idx + 1}</span>
        <span class="ai-q-txt" title="${_esc(item.text)}">${_esc(item.text)}</span>
        <div class="ai-q-acts">
          ${q.length > 1 ? `<button type="button" class="ai-q-btn" data-q-up="${idx}" ${idx === 0 ? "disabled" : ""} title="${_esc(_t("ai.queue_up"))}">↑</button><button type="button" class="ai-q-btn" data-q-dn="${idx}" ${idx === q.length - 1 ? "disabled" : ""} title="${_esc(_t("ai.queue_down"))}">↓</button>` : ""}
          <button type="button" class="ai-q-btn inject" data-q-inject="${_esc(item.id)}" title="${_esc(_t("ai.queue_inject"))}">↳ ${_esc(_t("ai.queue_inject_short"))}</button>
          <button type="button" class="ai-q-btn" data-q-edit="${_esc(item.id)}" title="${_esc(_t("ai.queue_edit"))}">✎</button>
          <button type="button" class="ai-q-btn del" data-q-del="${_esc(item.id)}" title="${_esc(_t("ai.queue_del"))}">×</button>
        </div>
      `;
      _n.queueList.appendChild(row);
    });
  }

  function updateTabBadges() {
    if (!_n) return;
    const wk = getWorkingItem();
    if (wk) {
      const sub = (wk.steers || []).length;
      _n.badgeLog.textContent = sub ? `${(wk.traces || []).length} · +${sub}` : _t("ai.s_working");
      _n.badgeLog.classList.remove("hidden");
    } else {
      _n.badgeLog.classList.add("hidden");
    }
    const resItem = state.items.find((x) => x.id === state.resultItemId);
    if (resItem) {
      _n.badgeResult.textContent = extractEmbeddedHtml(resItem.content) ? "HTML" : "MD";
      _n.badgeResult.classList.remove("hidden");
    } else {
      _n.badgeResult.classList.add("hidden");
    }
    _n.btnSend.textContent = hasWorking() ? _t("ai.enqueue") : _t("ai.send");
    _n.btnStop.classList.toggle("hidden", !hasWorking());
  }

  function renderAll(autoScroll = false) {
    renderHistorySidebar(false);
    renderLogFeed(autoScroll);
    if (state.activeTab === "result" || state.activeTab === "split") renderResultPane();
    renderQueue();
    updateTabBadges();
  }

  function scrollLogBottom(smooth = false) {
    if (!_n) return;
    const el = _n.messagesEl;
    if (smooth && el.scrollTo) el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
    else el.scrollTop = el.scrollHeight;
    updateScrollBottomBtn();
  }

  function updateScrollBottomBtn() {
    if (!_n) return;
    const el = _n.messagesEl;
    _n.scrollBottom.classList.toggle("hidden", el.scrollHeight - el.scrollTop - el.clientHeight < 120);
  }

  /* ===================== 队列操作（排队 / 调序 / 插入当前 / 撤回 / 删除） ===================== */
  function enqueuePrompt(text) {
    state.queue.push({ id: genId("q"), text, createdAt: Date.now() });
    state.queueCollapsed = false;
    renderQueue();
  }

  function moveQueue(from, to) {
    if (from < 0 || to < 0 || from >= state.queue.length || to >= state.queue.length || from === to) return;
    const [m] = state.queue.splice(from, 1);
    state.queue.splice(to, 0, m);
    renderQueue();
  }

  function recallQueue(id) {
    const idx = state.queue.findIndex((x) => x.id === id);
    if (idx < 0) return;
    const [it] = state.queue.splice(idx, 1);
    renderQueue();
    const cur = _n.input.value.trim();
    _n.input.value = cur ? `${it.text}\n${cur}` : it.text;
    autoResizeInput();
    _n.input.focus();
  }

  function removeQueue(id) {
    state.queue = state.queue.filter((x) => x.id !== id);
    renderQueue();
  }

  async function injectQueueItem(id) {
    const idx = state.queue.findIndex((x) => x.id === id);
    if (idx < 0) return;
    const [qItem] = state.queue.splice(idx, 1);
    renderQueue();

    const wk = getWorkingItem();
    if (!wk) {
      await executePrompt(qItem.text, true);
      return;
    }

    if (!Array.isArray(wk.steers)) wk.steers = [];
    const entry = { text: qItem.text, status: "sending", ts: Date.now() };
    wk.steers.push(entry);
    renderAll(true);

    try {
      const resp = await fetch("/api/ai/steer", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          text: qItem.text,
          client_id: _clientId,
          session_id: _sessionId,
          run_id: state.activeRunId || wk.runId || ""
        })
      });
      const res = resp.ok ? await resp.json() : { injected: false };
      if (res.injected) {
        entry.status = "injected";
        renderAll(true);
      } else {
        // 原任务刚结束，撤回附带标记并作为新指令直接发出
        wk.steers = wk.steers.filter((s) => s !== entry);
        renderAll(false);
        await executePrompt(qItem.text, true);
      }
    } catch {
      entry.status = "injected";
      renderAll(false);
    }
  }

  function flushNextQueue() {
    if (!state.queue.length || hasWorking()) return;
    setTimeout(() => {
      if (!state.queue.length || hasWorking()) return;
      const next = state.queue.shift();
      renderQueue();
      if (next) executePrompt(next.text, true);
    }, 120);
  }

  /* ===================== 流式执行与中止 ===================== */
  async function stopActiveRun() {
    const wk = getWorkingItem();
    if (state.abortCtrl) {
      try { state.abortCtrl.abort(); } catch {}
      state.abortCtrl = null;
    }
    try {
      await fetch("/api/ai/cancel", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ client_id: _clientId, session_id: _sessionId, run_id: state.activeRunId || "" })
      });
    } catch {}
    if (wk && wk.status === "working") {
      wk.status = "cancelled";
      if (!wk.content) wk.content = _t("ai.stopped");
      saveItems();
      renderAll(false);
      flushNextQueue();
    }
  }

  async function executePrompt(rawText, fromQueue = false) {
    const prompt = String(rawText || "").trim();
    if (!prompt) return;

    if (!fromQueue && hasWorking()) {
      enqueuePrompt(prompt);
      _n.input.value = "";
      autoResizeInput();
      resetInputHist();
      return;
    }

    _n.input.value = "";
    autoResizeInput();
    resetInputHist();

    if (state.activeTab === "result") switchTab("log");

    const history = state.items
      .filter((it) => it.status === "done" && it.content)
      .slice(-6)
      .flatMap((it) => [
        { role: "user", content: it.prompt },
        { role: "assistant", content: it.content }
      ]);

    const item = {
      id: genId("it"),
      runId: genId("run"),
      prompt,
      content: "",
      reasoning: "",
      status: "working",
      liveStatus: "Harness…",
      steps: [{ text: "已提交至 Harness 引擎", time: formatClock(Date.now()) }],
      steers: [],
      traces: [],
      actions: [],
      suggested: [],
      approval: null,
      model: state.status.model || "",
      createdAt: Date.now()
    };
    state.items.push(item);
    state.activeItemId = item.id;
    state.activeRunId = item.runId;
    saveItems();
    renderAll(true);

    state.abortCtrl = new AbortController();

    try {
      const resp = await fetch("/api/ai/chat/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: state.abortCtrl.signal,
        body: JSON.stringify({
          prompt,
          client_id: _clientId,
          session_id: _sessionId,
          run_id: item.runId,
          context: collectPageContext(),
          history
        })
      });
      if (!resp.ok || !resp.body) {
        let msg = `HTTP ${resp.status}`;
        try { msg = (await resp.json()).detail || msg; } catch {}
        throw new Error(msg);
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buf = "";

      const onEvent = (evName, pl) => {
        if (evName === "run_started") {
          item.runId = pl.run_id || item.runId;
          state.activeRunId = item.runId;
        } else if (evName === "status") {
          item.liveStatus = pl.message || "";
          if (pl.message) item.steps.push({ text: pl.message, time: formatClock(Date.now()) });
          renderLogFeed(true);
        } else if (evName === "steer_applied") {
          const hit = (item.steers || []).find((s) => s.text === pl.text);
          if (hit) hit.status = "injected";
          else item.steers.push({ text: pl.text, status: "injected", ts: Date.now() });
          item.steps.push({ text: `↳ 注入补充：${pl.text}`, time: formatClock(Date.now()) });
          renderAll(true);
        } else if (evName === "reasoning") {
          item.reasoning += pl.text || "";
          renderLogFeed(true);
        } else if (evName === "delta") {
          item.content += pl.text || "";
          renderLogFeed(true);
        } else if (evName === "tool_start") {
          item.traces.push({ tool: pl.tool, risk_level: pl.risk_level || "read_only", status: "pending", arguments: pl.arguments || {} });
          item.steps.push({ text: `调用 ${pl.tool}`, time: formatClock(Date.now()) });
          renderLogFeed(true);
        } else if (evName === "tool_result") {
          const idx = item.traces.findIndex((x) => x.tool === pl.tool && x.status === "pending");
          if (idx >= 0) item.traces[idx] = { ...item.traces[idx], ...pl };
          else item.traces.push(pl);
          renderLogFeed(true);
        } else if (evName === "approval_required") {
          item.approval = pl;
          renderLogFeed(true);
        } else if (evName === "cancelled") {
          item.status = "cancelled";
          if (!item.content) item.content = pl.message || _t("ai.stopped");
        } else if (evName === "done") {
          if (pl.session_id) {
            _sessionId = pl.session_id;
            sessionStorage.setItem(K_SESSION, _sessionId);
          }
          item.status = "done";
          item.model = pl.model || item.model;
          if (!item.content && pl.reply) item.content = pl.reply;
          if (pl.actions) item.actions = pl.actions;
          if (pl.suggested_prompts) item.suggested = pl.suggested_prompts;
          if (pl.pending_approval) item.approval = pl.pending_approval;
          (item.steers || []).forEach((s) => { s.status = "done"; });
          state.resultItemId = item.id;
          state.activeItemId = item.id;
          state.resultShowSource = false;
          if (pl.mutated) window.dispatchEvent(new CustomEvent("samp:ai-mutated"));
        } else if (evName === "error") {
          item.status = "error";
          item.content += `\n\n> ${pl.error || "Error"}`;
          item.steps.push({ text: pl.error || "Error", time: formatClock(Date.now()), err: true });
        }
      };

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const parts = buf.split(/\r?\n\r?\n/);
        buf = parts.pop() || "";
        for (const blk of parts) {
          let evName = "message";
          const dl = [];
          for (const ln of blk.split(/\r?\n/)) {
            if (ln.startsWith("event:")) evName = ln.slice(6).trim();
            else if (ln.startsWith("data:")) dl.push(ln.slice(5).trim());
          }
          if (dl.length) {
            try { onEvent(evName, JSON.parse(dl.join("\n"))); } catch {}
          }
        }
      }

      if (item.status === "working") {
        item.status = "done";
        state.resultItemId = item.id;
      }
    } catch (err) {
      if (err && err.name === "AbortError") {
        item.status = "cancelled";
        if (!item.content) item.content = _t("ai.stopped");
      } else {
        item.status = "error";
        item.content = `> ${err?.message || String(err)}`;
      }
    } finally {
      state.abortCtrl = null;
      state.activeRunId = "";
      saveItems();
      renderAll(true);
      flushNextQueue();
    }
  }

  async function handleApprovalClick(approvalId, approved, itemId) {
    const item = state.items.find((x) => x.id === itemId);
    if (!item || !item.approval || item.approval.resolved != null) return;
    try {
      const res = await window.SAMP.api(`/api/ai/approval/${encodeURIComponent(approvalId)}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ approved, client_id: _clientId, session_id: _sessionId })
      });
      item.approval.resolved = approved;
      item.content += `\n\n---\n${res.reply || (approved ? _t("ai.apr_done") : _t("ai.apr_rejected"))}`;
      if (res.actions && res.actions.length) item.actions = [...(item.actions || []), ...res.actions];
      saveItems();
      renderAll(true);
      if (res.mutated) window.dispatchEvent(new CustomEvent("samp:ai-mutated"));
    } catch (err) {
      window.SAMP?.toast?.(err.message || String(err), "error");
    }
  }

  /* ===================== 模型配置 ===================== */
  async function refreshStatus() {
    try {
      const r = await fetch("/api/ai/status");
      if (r.ok) {
        state.status = await r.json();
        renderStatusBadges();
      }
    } catch {}
  }

  function populateModelSelect(provider, curModel) {
    const preset = PROVIDER_DEFAULTS[provider] || PROVIDER_DEFAULTS.deepseek;
    const opts = preset.models.slice();
    const isPreset = opts.includes(curModel);
    _n.cfgModelSel.innerHTML =
      opts.map((m) => `<option value="${_esc(m)}">${_esc(m)}</option>`).join("") +
      `<option value="__custom__">${_esc(_t("ai.cfg_custom_model"))}</option>`;
    if (isPreset) {
      _n.cfgModelSel.value = curModel;
      _n.cfgModelCustom.classList.add("hidden");
      _n.cfgModelCustom.value = "";
    } else {
      _n.cfgModelSel.value = "__custom__";
      _n.cfgModelCustom.classList.remove("hidden");
      _n.cfgModelCustom.value = curModel || "";
    }
  }

  async function loadConfigToForm() {
    _n.cfgMsg.textContent = "";
    _n.cfgMsg.className = "ai-cfg-msg";
    try {
      const cfg = await window.SAMP.api("/api/ai/config");
      _n.cfgProvider.value = cfg.provider || "deepseek";
      _n.cfgUrl.value = cfg.api_url || "";
      _n.cfgKey.value = "";
      _n.cfgKey.placeholder = cfg.has_api_key ? _t("ai.cfg_key_saved", { mask: cfg.api_key_masked || "****" }) : _t("ai.cfg_key_ph");
      _n.cfgSteps.value = String(cfg.max_steps || 8);
      _n.cfgTemp.value = String(cfg.temperature ?? 0.2);
      populateModelSelect(cfg.provider || "deepseek", cfg.model || "deepseek-chat");
      _n.cfgUrl.disabled = cfg.provider === "offline";
      _n.cfgKey.disabled = cfg.provider === "offline" || cfg.provider === "ollama";
    } catch (err) {
      _n.cfgMsg.textContent = err.message || String(err);
      _n.cfgMsg.className = "ai-cfg-msg err";
    }
  }

  function readCfgPayload() {
    const model = _n.cfgModelSel.value === "__custom__" ? _n.cfgModelCustom.value.trim() : _n.cfgModelSel.value;
    const p = {
      provider: _n.cfgProvider.value,
      model: model || undefined,
      api_url: _n.cfgUrl.value.trim(),
      max_steps: Number(_n.cfgSteps.value) || 8,
      temperature: Number(_n.cfgTemp.value)
    };
    const k = _n.cfgKey.value.trim();
    if (k) p.api_key = k;
    return p;
  }

  /* ===================== 标签与文本同步 ===================== */
  function syncLabels() {
    if (!_n) return;
    if (_n.launchBtn) {
      _n.launchBtn.querySelector(".ai-launch-label").textContent = _t("ai.btn");
      _n.launchBtn.title = _t("ai.btn_title");
    }
    _n.titleTxt.textContent = _t("ai.title");
    _n.btnSb.title = _t("ai.sb_toggle");
    _n.btnCfg.title = _t("ai.cfg_toggle");
    _n.btnClear.title = _t("ai.new_chat");
    _n.btnMax.title = _t("ai.max_toggle");
    _n.btnDock.title = _t("ai.dock_toggle");
    _n.btnClose.title = _t("ai.close");
    _n.sbTitle.textContent = _t("ai.sb_title");
    _n.sbMode.title = _t("ai.sb_float");
    _n.sbClose.title = _t("ai.sb_hide");
    _n.sbSearch.placeholder = _t("ai.sb_search");
    _n.sbReset.title = _t("ai.sb_reset");
    _n.sbResizer.title = _t("ai.resizer_tip");
    _n.dockResizer.title = _t("ai.resizer_tip");
    _n.splitResizer.title = _t("ai.resizer_tip");

    const tOpts = ["ai.f_all", "ai.f_today", "ai.f_24h", "ai.f_7d", "ai.f_30d"];
    tOpts.forEach((k, i) => { if (_n.sbTime.options[i]) _n.sbTime.options[i].textContent = _t(k); });
    const sOpts = ["ai.s_all", "ai.s_done", "ai.s_working", "ai.s_error", "ai.s_cancelled"];
    sOpts.forEach((k, i) => { if (_n.sbStatus.options[i]) _n.sbStatus.options[i].textContent = _t(k); });

    _n.panel.querySelector("#ai-tab-log-lbl").textContent = _t("ai.tab_log");
    _n.panel.querySelector("#ai-tab-result-lbl").textContent = _t("ai.tab_result");
    _n.panel.querySelector("#ai-tab-split-lbl").textContent = _t("ai.tab_split");
    _n.tabSplit.title = _t("ai.tab_split_tip");
    _n.resPrev.title = _t("ai.res_prev");
    _n.resNext.title = _t("ai.res_next");
    _n.resCopy.title = _t("ai.res_copy");
    _n.resPrint.title = _t("ai.res_print");
    _n.resOpen.textContent = _t("ai.res_open");
    _n.resDl.textContent = _t("ai.res_dl");
    _n.scrollBottom.title = _t("ai.scroll_bottom");
    _n.queueTitle.textContent = _t("ai.queue_title");

    _n.panel.querySelector("#ai-lbl-provider").textContent = _t("ai.cfg_provider");
    _n.panel.querySelector("#ai-lbl-model").textContent = _t("ai.cfg_model");
    _n.panel.querySelector("#ai-lbl-url").textContent = _t("ai.cfg_url");
    _n.panel.querySelector("#ai-lbl-key").textContent = _t("ai.cfg_key");
    _n.panel.querySelector("#ai-lbl-steps").textContent = _t("ai.cfg_steps");
    _n.panel.querySelector("#ai-lbl-temp").textContent = _t("ai.cfg_temp");
    _n.cfgProvider.options[0].textContent = _t("ai.p_deepseek");
    _n.cfgProvider.options[1].textContent = _t("ai.p_openai");
    _n.cfgProvider.options[2].textContent = _t("ai.p_ollama");
    _n.cfgProvider.options[3].textContent = _t("ai.p_offline");
    _n.cfgTest.textContent = _t("ai.cfg_test");
    _n.cfgSave.textContent = _t("ai.cfg_save");
    _n.input.placeholder = _t("ai.input_ph");
    _n.btnStop.textContent = _t("ai.stop");
    _n.btnSend.textContent = hasWorking() ? _t("ai.enqueue") : _t("ai.send");

    _n.ctxReuse.textContent = _t("ai.ctx_reuse");
    _n.ctxDelOne.textContent = _t("ai.ctx_del_one");
    _n.ctxClearAll.textContent = _t("ai.ctx_clear_all");
    renderStatusBadges();
  }

  function renderStatusBadges() {
    if (!_n) return;
    const ctx = collectPageContext();
    const ctxName = _t(`ai.ctx_${ctx.page}`);
    _n.ctxPill.textContent = ctx.samp_id ? `${ctxName} #${ctx.samp_id}` : ctxName;
    const isLive = Boolean(state.status.live_llm);
    _n.modePill.className = `ai-mode-pill ${isLive ? "is-live" : "is-offline"}`;
    const base = state.status.mode === "deepseek_harness"
      ? (state.status.model || _t("ai.mode_deepseek"))
      : state.status.mode === "llm_harness"
      ? (state.status.model || _t("ai.mode_llm"))
      : _t("ai.mode_offline");
    _n.modePill.textContent = state.status.allow_write === false ? `${base} · ${_t("ai.readonly_tag")}` : base;
    _n.launchBtn?.classList.toggle("is-live", isLive);
  }

  function renderQuickBar() {
    if (!_n) return;
    const items = quickPromptsForContext(collectPageContext());
    _n.quickBar.innerHTML = items.map((it) => `<button type="button" class="ai-qchip" data-ai-prompt="${_esc(it.prompt)}">${_esc(it.label)}</button>`).join("");
  }

  function autoResizeInput() {
    if (!_n) return;
    _n.input.style.height = "34px";
    _n.input.style.height = `${Math.min(104, _n.input.scrollHeight)}px`;
  }

  function resetInputHist() {
    state.inputHist = { idx: -1, draft: "", snap: [] };
  }

  function triggerPageRefresh() {
    window.dispatchEvent(new CustomEvent("samp:ai-mutated"));
    const btn = document.getElementById("btn-dash-refresh") || document.getElementById("btn-refresh") || document.getElementById("btn-fleet-refresh") || document.getElementById("btn-q-run");
    if (btn) btn.click();
    else location.reload();
  }

  /* ===================== 全部交互事件绑定 ===================== */
  function bindAllEvents() {
    const n = _n;

    n.btnClose.addEventListener("click", () => setOpen(false));
    n.btnMax.addEventListener("click", () => {
      if (state.docked) { state.docked = false; localStorage.setItem(K_DOCK, "floating"); }
      state.maximized = !state.maximized;
      applyWindowGeometry();
      applySidebarLayout();
    });
    n.dragHandle.addEventListener("dblclick", (ev) => {
      if (ev.target.closest("button")) return;
      n.btnMax.click();
    });
    n.btnDock.addEventListener("click", () => {
      state.docked = !state.docked;
      state.maximized = false;
      localStorage.setItem(K_DOCK, state.docked ? "docked" : "floating");
      applyWindowGeometry();
      applySidebarLayout();
    });

    n.btnSb.addEventListener("click", () => {
      state.sbOpen = !state.sbOpen;
      localStorage.setItem(K_SB_OPEN, state.sbOpen ? "1" : "0");
      applySidebarLayout();
    });
    n.sbClose.addEventListener("click", () => {
      state.sbOpen = false;
      localStorage.setItem(K_SB_OPEN, "0");
      applySidebarLayout();
    });
    n.sbBackdrop.addEventListener("click", () => {
      state.sbOpen = false;
      localStorage.setItem(K_SB_OPEN, "0");
      applySidebarLayout();
    });
    n.sbMode.addEventListener("click", () => {
      state.sbMode = state.sbMode === "docked" ? "floating" : "docked";
      localStorage.setItem(K_SB_MODE, state.sbMode);
      applySidebarLayout();
    });

    n.btnCfg.addEventListener("click", async () => {
      state.cfgOpen = !state.cfgOpen;
      n.cfgDrawer.classList.toggle("hidden", !state.cfgOpen);
      n.btnCfg.classList.toggle("active", state.cfgOpen);
      if (state.cfgOpen) await loadConfigToForm();
    });
    n.btnClear.addEventListener("click", async () => {
      try { await fetch(`/api/ai/session/${encodeURIComponent(_sessionId)}?client_id=${encodeURIComponent(_clientId)}`, { method: "DELETE" }); } catch {}
      _sessionId = genId("s");
      sessionStorage.setItem(K_SESSION, _sessionId);
      window.SAMP?.toast?.(_t("ai.new_chat"), "ok");
    });

    // 模型配置表单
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
    n.cfgTest.addEventListener("click", async () => {
      n.cfgMsg.textContent = _t("ai.cfg_testing");
      n.cfgMsg.className = "ai-cfg-msg";
      n.cfgTest.disabled = true;
      try {
        const res = await window.SAMP.api("/api/ai/config/test", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(readCfgPayload())
        });
        n.cfgMsg.textContent = res.ok ? _t("ai.cfg_test_ok", { ms: res.elapsed_ms ?? 0 }) : (res.error || "Failed");
        n.cfgMsg.className = `ai-cfg-msg ${res.ok ? "ok" : "err"}`;
      } catch (err) {
        n.cfgMsg.textContent = err.message || String(err);
        n.cfgMsg.className = "ai-cfg-msg err";
      } finally {
        n.cfgTest.disabled = false;
      }
    });
    n.cfgSave.addEventListener("click", async () => {
      n.cfgSave.disabled = true;
      try {
        const saved = await window.SAMP.api("/api/ai/config", {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(readCfgPayload())
        });
        n.cfgKey.value = "";
        n.cfgKey.placeholder = saved.has_api_key ? _t("ai.cfg_key_saved", { mask: saved.api_key_masked || "****" }) : _t("ai.cfg_key_ph");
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
    });

    // 历史筛选、点击、删除与右键菜单
    n.sbSearch.addEventListener("input", () => renderHistorySidebar(true));
    n.sbTime.addEventListener("change", () => renderHistorySidebar(true));
    n.sbStatus.addEventListener("change", () => renderHistorySidebar(true));
    n.sbReset.addEventListener("click", () => {
      n.sbSearch.value = "";
      n.sbTime.value = "all";
      n.sbStatus.value = "all";
      renderHistorySidebar(true);
    });
    n.sbList.addEventListener("scroll", () => syncSbIndicator(true), { passive: true });
    n.sbList.addEventListener("click", (ev) => {
      const del = ev.target.closest("[data-sb-del]");
      if (del) { ev.stopPropagation(); confirmDeleteOne(del.dataset.sbDel); return; }
      const card = ev.target.closest(".ai-sb-item[data-item-id]");
      if (card) openHistoryItem(card.dataset.itemId);
    });
    const openCtx = (ev, itemId) => {
      ev.preventDefault();
      ev.stopPropagation();
      state.ctxTargetId = itemId;
      const item = itemId ? state.items.find((x) => x.id === itemId) : null;
      n.ctxReuse.classList.toggle("hidden", !item);
      n.ctxDelOne.classList.toggle("hidden", !item || item.status === "working");
      const filteredDel = getFilteredItems().filter((x) => x.status !== "working");
      const showFiltered = filteredDel.length > 0 && filteredDel.length < state.items.length;
      n.ctxDelFiltered.classList.toggle("hidden", !showFiltered);
      if (showFiltered) n.ctxDelFiltered.textContent = _t("ai.ctx_del_filtered", { n: filteredDel.length });
      n.ctxMenu.classList.add("open");
      const mw = n.ctxMenu.offsetWidth || 160;
      const mh = n.ctxMenu.offsetHeight || 110;
      n.ctxMenu.style.left = `${Math.max(8, Math.min(window.innerWidth - mw - 8, ev.clientX))}px`;
      n.ctxMenu.style.top = `${Math.max(8, Math.min(window.innerHeight - mh - 8, ev.clientY))}px`;
    };
    n.sidebar.addEventListener("contextmenu", (ev) => {
      const card = ev.target.closest(".ai-sb-item[data-item-id]");
      openCtx(ev, card ? card.dataset.itemId : null);
    });
    document.addEventListener("click", () => n.ctxMenu.classList.remove("open"));
    n.ctxReuse.addEventListener("click", () => {
      const it = state.items.find((x) => x.id === state.ctxTargetId);
      if (it) { n.input.value = it.prompt; autoResizeInput(); n.input.focus(); }
    });
    n.ctxDelOne.addEventListener("click", () => { if (state.ctxTargetId) confirmDeleteOne(state.ctxTargetId); });
    n.ctxDelFiltered.addEventListener("click", () => confirmDeleteFiltered());
    n.ctxClearAll.addEventListener("click", () => confirmClearAllHistory());

    // 分页标签与结果页工具栏
    n.tabLog.addEventListener("click", () => switchTab("log"));
    n.tabResult.addEventListener("click", () => switchTab("result"));
    n.tabSplit.addEventListener("click", () => switchTab(state.activeTab === "split" ? "result" : "split"));
    n.resPrev.addEventListener("click", () => stepResult(-1));
    n.resNext.addEventListener("click", () => stepResult(1));
    n.resMode.addEventListener("click", () => { state.resultShowSource = !state.resultShowSource; renderResultPane(); });
    n.resCopy.addEventListener("click", () => {
      const it = state.items.find((x) => x.id === state.resultItemId);
      if (it) copyText(it.content || "", n.resCopy);
    });
    n.resPrint.addEventListener("click", () => {
      const iframe = n.resultVp.querySelector("iframe.ai-result-iframe");
      if (iframe?.contentWindow) { iframe.contentWindow.focus(); iframe.contentWindow.print(); return; }
      const it = state.items.find((x) => x.id === state.resultItemId);
      if (!it) return;
      const w = window.open("", "_blank");
      if (!w) return;
      w.document.write(injectHostThemeHtml(`<!doctype html><html><head><meta charset="utf-8"><title>${_esc(it.prompt)}</title></head><body style="padding:24px;max-width:900px;margin:auto;"><h2>${_esc(it.prompt)}</h2>${renderMarkdown(it.content)}</body></html>`));
      w.document.close();
      w.print();
    });
    n.resOpen.addEventListener("click", () => {
      const it = state.items.find((x) => x.id === state.resultItemId);
      if (!it) return;
      const embed = extractEmbeddedHtml(it.content);
      const html = embed
        ? injectHostThemeHtml(embed.html)
        : injectHostThemeHtml(`<!doctype html><html><head><meta charset="utf-8"><title>${_esc(it.prompt)}</title><style>body{padding:24px;max-width:960px;margin:auto;line-height:1.6;}table{border-collapse:collapse;width:100%;}th,td{border:1px solid var(--border-color);padding:6px 8px;}pre{padding:10px;border-radius:6px;overflow:auto;background:var(--bg-subtle);}</style></head><body><h2>${_esc(it.prompt)}</h2>${renderMarkdown(it.content)}</body></html>`);
      const url = URL.createObjectURL(new Blob([html], { type: "text/html; charset=utf-8" }));
      window.open(url, "_blank");
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    });
    n.resDl.addEventListener("click", () => {
      const it = state.items.find((x) => x.id === state.resultItemId);
      if (!it) return;
      const embed = extractEmbeddedHtml(it.content);
      if (embed) downloadFile(embed.html, embed.filename, "text/html; charset=utf-8");
      else downloadFile(`# ${it.prompt}\n\n${it.content || ""}`, `samp_ai_${it.id}.md`, "text/markdown; charset=utf-8");
    });

    // 等候队列操作委托
    n.queueHead.addEventListener("click", () => { state.queueCollapsed = !state.queueCollapsed; renderQueue(); });
    n.queueList.addEventListener("click", (ev) => {
      const b = ev.target.closest("button");
      if (!b) return;
      if (b.dataset.qUp != null) moveQueue(Number(b.dataset.qUp), Number(b.dataset.qUp) - 1);
      else if (b.dataset.qDn != null) moveQueue(Number(b.dataset.qDn), Number(b.dataset.qDn) + 1);
      else if (b.dataset.qInject) injectQueueItem(b.dataset.qInject);
      else if (b.dataset.qEdit) recallQueue(b.dataset.qEdit);
      else if (b.dataset.qDel) removeQueue(b.dataset.qDel);
    });

    // 快捷条、日志消息与结果页按钮委托
    n.quickBar.addEventListener("click", (ev) => {
      const b = ev.target.closest("[data-ai-prompt]");
      if (b) executePrompt(b.dataset.aiPrompt);
    });
    const handleContentClick = (ev) => {
      const codeCopy = ev.target.closest(".ai-code-copy");
      if (codeCopy) {
        const code = codeCopy.parentElement?.querySelector("code");
        if (code) copyText(code.textContent || "", codeCopy);
        return;
      }
      const act = ev.target.closest("[data-ai-action]");
      if (act) {
        if (act.dataset.aiAction === "navigate" && act.dataset.url) location.href = act.dataset.url;
        else if (act.dataset.aiAction === "refresh") triggerPageRefresh();
        return;
      }
      const openR = ev.target.closest("[data-open-result]");
      if (openR) { openHistoryItem(openR.dataset.openResult); return; }
      const copyIt = ev.target.closest("[data-copy-item]");
      if (copyIt) {
        const it = state.items.find((x) => x.id === copyIt.dataset.copyItem);
        if (it) copyText(it.content || "", copyIt);
        return;
      }
      const retryIt = ev.target.closest("[data-retry-item]");
      if (retryIt) {
        const it = state.items.find((x) => x.id === retryIt.dataset.retryItem);
        if (it) executePrompt(it.prompt);
        return;
      }
      const sug = ev.target.closest("[data-ai-suggest]");
      if (sug) { executePrompt(sug.dataset.aiSuggest); return; }
      const apr = ev.target.closest("[data-apr-id]");
      if (apr) handleApprovalClick(apr.dataset.aprId, apr.dataset.aprOk === "1", apr.dataset.itemId);
    };
    n.messagesEl.addEventListener("click", handleContentClick);
    n.resultVp.addEventListener("click", handleContentClick);
    n.messagesEl.addEventListener("scroll", updateScrollBottomBtn, { passive: true });
    n.scrollBottom.addEventListener("click", () => scrollLogBottom(true));

    // 输入框（Enter 发送/排队、↑/↓ 翻历史指令）
    n.btnSend.addEventListener("click", () => executePrompt(n.input.value));
    n.btnStop.addEventListener("click", () => stopActiveRun());
    n.input.addEventListener("input", () => { resetInputHist(); autoResizeInput(); });
    n.input.addEventListener("keydown", (ev) => {
      if (ev.isComposing) return;
      if (ev.key === "Enter" && !ev.shiftKey) {
        ev.preventDefault();
        executePrompt(n.input.value);
        return;
      }
      if ((ev.key === "ArrowUp" || ev.key === "ArrowDown") && !ev.shiftKey && !ev.ctrlKey && !ev.altKey) {
        const val = n.input.value;
        const pos = n.input.selectionStart ?? 0;
        const inBrowse = state.inputHist.idx !== -1;
        if (ev.key === "ArrowUp") {
          if (!inBrowse && val.slice(0, pos).includes("\n")) return;
          if (!inBrowse) {
            const snap = state.items.map((x) => x.prompt).filter(Boolean);
            if (!snap.length) return;
            state.inputHist = { idx: snap.length - 1, draft: val, snap };
          } else if (state.inputHist.idx > 0) {
            state.inputHist.idx -= 1;
          } else { ev.preventDefault(); return; }
          ev.preventDefault();
          n.input.value = state.inputHist.snap[state.inputHist.idx] || "";
          autoResizeInput();
        } else if (ev.key === "ArrowDown" && inBrowse) {
          ev.preventDefault();
          if (state.inputHist.idx < state.inputHist.snap.length - 1) {
            state.inputHist.idx += 1;
            n.input.value = state.inputHist.snap[state.inputHist.idx] || "";
          } else {
            n.input.value = state.inputHist.draft;
            resetInputHist();
          }
          autoResizeInput();
        }
      }
    });

    // 标题栏拖拽移动（悬浮态，window 级监听避免快速拖动丢事件）
    {
      let moving = false, mdx = 0, mdy = 0, pid = null;
      const onMove = (ev) => {
        if (!moving) return;
        state.winRect = clampFloatRect({ ...state.winRect, left: ev.clientX - mdx, top: ev.clientY - mdy });
        applyWindowGeometry();
      };
      const endMove = () => {
        if (!moving) return;
        moving = false;
        if (pid != null) { try { n.dragHandle.releasePointerCapture?.(pid); } catch {} pid = null; }
        window.removeEventListener("pointermove", onMove);
        window.removeEventListener("pointerup", endMove);
        window.removeEventListener("pointercancel", endMove);
        document.body.classList.remove("ai-resizing");
        localStorage.setItem(K_WIN_RECT, JSON.stringify(state.winRect));
      };
      n.dragHandle.addEventListener("pointerdown", (ev) => {
        if (state.docked || state.maximized || ev.button !== 0 || ev.target.closest("button")) return;
        ev.preventDefault();
        const rc = n.panel.getBoundingClientRect();
        moving = true;
        mdx = ev.clientX - rc.left;
        mdy = ev.clientY - rc.top;
        pid = ev.pointerId;
        try { n.dragHandle.setPointerCapture?.(pid); } catch {}
        document.body.classList.add("ai-resizing");
        window.addEventListener("pointermove", onMove);
        window.addEventListener("pointerup", endMove);
        window.addEventListener("pointercancel", endMove);
      });
    }

    // 悬浮态 8 方向拖拽缩放（window 级监听 + 视口边界夹取不反推原点）
    n.panel.querySelectorAll(".ai-rz").forEach((h) => {
      let resizing = false, dir = "", sx = 0, sy = 0, sr = null, pid = null;
      const onRzMove = (ev) => {
        if (!resizing) return;
        ev.preventDefault();
        const dx = ev.clientX - sx;
        const dy = ev.clientY - sy;
        let { left, top, w, h: hh } = sr;
        if (dir.includes("e")) {
          const maxRightW = Math.max(440, window.innerWidth - sr.left - 8);
          w = Math.max(440, Math.min(maxRightW, sr.w + dx));
        }
        if (dir.includes("s")) {
          const maxBottomH = Math.max(360, window.innerHeight - sr.top - 8);
          hh = Math.max(360, Math.min(maxBottomH, sr.h + dy));
        }
        if (dir.includes("w")) {
          const maxLeftW = sr.left + sr.w - 8;
          const nw = Math.max(440, Math.min(maxLeftW, sr.w - dx));
          left = sr.left + (sr.w - nw);
          w = nw;
        }
        if (dir.includes("n")) {
          const maxTopH = sr.top + sr.h - 56;
          const nh = Math.max(360, Math.min(maxTopH, sr.h - dy));
          top = sr.top + (sr.h - nh);
          hh = nh;
        }
        state.winRect = clampFloatRect({ left, top, w, h: hh });
        applyWindowGeometry();
        applySidebarLayout();
      };
      const endRz = () => {
        if (!resizing) return;
        resizing = false;
        if (pid != null) { try { h.releasePointerCapture?.(pid); } catch {} pid = null; }
        window.removeEventListener("pointermove", onRzMove);
        window.removeEventListener("pointerup", endRz);
        window.removeEventListener("pointercancel", endRz);
        document.body.classList.remove("ai-resizing");
        localStorage.setItem(K_WIN_RECT, JSON.stringify(state.winRect));
      };
      h.addEventListener("pointerdown", (ev) => {
        if (state.docked || ev.button !== 0) return;
        ev.preventDefault();
        ev.stopPropagation();
        state.maximized = false;
        const r = n.panel.getBoundingClientRect();
        resizing = true;
        dir = h.dataset.rz;
        sx = ev.clientX;
        sy = ev.clientY;
        sr = { left: r.left, top: r.top, w: r.width, h: r.height };
        pid = ev.pointerId;
        try { h.setPointerCapture?.(pid); } catch {}
        document.body.classList.add("ai-resizing");
        window.addEventListener("pointermove", onRzMove);
        window.addEventListener("pointerup", endRz);
        window.addEventListener("pointercancel", endRz);
      });
    });

    // 停靠态左缘调宽
    {
      let dr = false, sx = 0, sw = state.dockW, pid = null;
      const onDrMove = (ev) => {
        if (!dr) return;
        state.dockW = Math.max(380, Math.min(Math.round(window.innerWidth * 0.9), Math.round(sw + (sx - ev.clientX))));
        applyWindowGeometry();
        applySidebarLayout();
      };
      const endDr = () => {
        if (!dr) return;
        dr = false;
        if (pid != null) { try { n.dockResizer.releasePointerCapture?.(pid); } catch {} pid = null; }
        window.removeEventListener("pointermove", onDrMove);
        window.removeEventListener("pointerup", endDr);
        window.removeEventListener("pointercancel", endDr);
        n.dockResizer.classList.remove("dragging");
        document.body.classList.remove("ai-resizing");
        localStorage.setItem(K_DOCK_W, String(state.dockW));
      };
      n.dockResizer.addEventListener("pointerdown", (ev) => {
        if (!state.docked || ev.button !== 0) return;
        ev.preventDefault();
        ev.stopPropagation();
        dr = true; sx = ev.clientX; sw = state.dockW; pid = ev.pointerId;
        try { n.dockResizer.setPointerCapture?.(pid); } catch {}
        n.dockResizer.classList.add("dragging");
        document.body.classList.add("ai-resizing");
        window.addEventListener("pointermove", onDrMove);
        window.addEventListener("pointerup", endDr);
        window.addEventListener("pointercancel", endDr);
      });
      n.dockResizer.addEventListener("dblclick", () => {
        state.dockW = 540;
        localStorage.setItem(K_DOCK_W, "540");
        applyWindowGeometry();
      });
    }

    // 左侧历史栏右缘调宽
    {
      let sr = false, sx = 0, sw = state.sbW;
      n.sbResizer.addEventListener("pointerdown", (ev) => {
        if (ev.button !== 0) return;
        ev.preventDefault();
        sr = true; sx = ev.clientX; sw = state.sbW;
        n.sbResizer.setPointerCapture?.(ev.pointerId);
        n.sbResizer.classList.add("dragging");
        document.body.classList.add("ai-resizing");
      });
      n.sbResizer.addEventListener("pointermove", (ev) => {
        if (!sr) return;
        state.sbW = Math.max(180, Math.min(360, Math.round(sw + (ev.clientX - sx))));
        n.panel.style.setProperty("--ai-sb-w", `${state.sbW}px`);
      });
      const endSr = (ev) => {
        if (!sr) return;
        sr = false;
        n.sbResizer.releasePointerCapture?.(ev.pointerId);
        n.sbResizer.classList.remove("dragging");
        document.body.classList.remove("ai-resizing");
        localStorage.setItem(K_SB_W, String(state.sbW));
        syncSbIndicator(true);
      };
      n.sbResizer.addEventListener("pointerup", endSr);
      n.sbResizer.addEventListener("pointercancel", endSr);
      n.sbResizer.addEventListener("dblclick", () => {
        state.sbW = 228;
        localStorage.setItem(K_SB_W, "228");
        applySidebarLayout();
      });
    }

    // 分屏拖拽轨调比
    {
      let sp = false;
      n.splitResizer.addEventListener("pointerdown", (ev) => {
        if (state.activeTab !== "split" || ev.button !== 0) return;
        ev.preventDefault();
        sp = true;
        n.splitResizer.setPointerCapture?.(ev.pointerId);
        n.splitResizer.classList.add("dragging");
        document.body.classList.add("ai-resizing");
      });
      n.splitResizer.addEventListener("pointermove", (ev) => {
        if (!sp) return;
        const r = n.stageBody.getBoundingClientRect();
        if (r.width <= 0) return;
        state.splitPct = Math.max(28, Math.min(70, Math.round(((ev.clientX - r.left) / r.width) * 1000) / 10));
        n.panel.style.setProperty("--ai-split-w", `${state.splitPct}%`);
      });
      const endSp = (ev) => {
        if (!sp) return;
        sp = false;
        n.splitResizer.releasePointerCapture?.(ev.pointerId);
        n.splitResizer.classList.remove("dragging");
        document.body.classList.remove("ai-resizing");
        localStorage.setItem(K_SPLIT_W, String(state.splitPct));
      };
      n.splitResizer.addEventListener("pointerup", endSp);
      n.splitResizer.addEventListener("pointercancel", endSp);
      n.splitResizer.addEventListener("dblclick", () => {
        state.splitPct = 46;
        localStorage.setItem(K_SPLIT_W, "46");
        n.panel.style.setProperty("--ai-split-w", "46%");
      });
    }

    // 全局快捷键 & 窗口尺寸变化 & 主题/语言/权限联动
    document.addEventListener("keydown", (ev) => {
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "k") {
        ev.preventDefault();
        togglePanel();
        return;
      }
      if (!state.open) return;
      if (ev.key === "Escape") {
        if (document.getElementById("samp-confirm-backdrop")?.classList.contains("open")) return;
        if (document.querySelector(".modal-backdrop.open")) return;
        n.ctxMenu.classList.remove("open");
        setOpen(false);
        return;
      }
      if (ev.altKey && !ev.ctrlKey && !ev.metaKey) {
        if (ev.key === "ArrowLeft") { ev.preventDefault(); stepResult(-1); }
        else if (ev.key === "ArrowRight") { ev.preventDefault(); stepResult(1); }
      }
    });

    window.addEventListener("resize", () => {
      if (state.open) { applyWindowGeometry(); applySidebarLayout(); }
    });
    window.addEventListener("samp:auth-changed", () => refreshStatus());
    window.SAMP?.onLangChange?.(() => { syncLabels(); renderQuickBar(); renderAll(false); });
    window.SAMP?.onThemeChange?.(() => syncResultIframeTheme());
    new MutationObserver(() => syncResultIframeTheme()).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme", "data-color-scheme"] });
  }

  function setOpen(next) {
    ensureDom();
    state.open = Boolean(next);
    _n.panel.classList.toggle("open", state.open);
    _n.launchBtn?.classList.toggle("active", state.open);
    if (state.open) {
      applyWindowGeometry();
      applySidebarLayout();
      renderStatusBadges();
      renderQuickBar();
      refreshStatus();
      setTimeout(() => _n.input?.focus(), 40);
    }
  }

  function togglePanel() {
    setOpen(!state.open);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", ensureDom);
  } else {
    ensureDom();
  }

  window.SAMP_AI = { open: () => setOpen(true), close: () => setOpen(false), toggle: togglePanel, clientId: _clientId };
})();
