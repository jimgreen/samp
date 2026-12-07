/* SAMP 前端公共模块：API、5 主题引擎、三语 i18n、全局异常报警闭环、统一矢量图标与模态确认框 */

const $ = (id) => document.getElementById(id);

const esc = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;"
  }[ch]));

/** 生成兼容非 HTTPS 局域网 HTTP 环境的标准 RFC4122 UUID v4。 */
function safeRandomUUID() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  const bytes = new Uint8Array(16);
  if (typeof crypto !== "undefined" && typeof crypto.getRandomValues === "function") {
    crypto.getRandomValues(bytes);
  } else {
    for (let i = 0; i < 16; i += 1) bytes[i] = Math.floor(Math.random() * 256);
  }
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

/** 兼容非 HTTPS 局域网 HTTP 与模态 <dialog open>（Top Layer）的统一剪贴板写入。 */
async function safeCopyText(value) {
  const text = String(value ?? "");
  if (!text) return false;
  if (typeof navigator !== "undefined" && navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      /* 非安全上下文或权限受限时自动回退至同步选区复制 */
    }
  }
  const prevActive = document.activeElement;
  const openDialogs = document.querySelectorAll("dialog[open]");
  const host = openDialogs.length ? openDialogs[openDialogs.length - 1] : document.body;
  const textarea = document.createElement("textarea");
  textarea.value = text;
  textarea.setAttribute("readonly", "");
  textarea.style.position = "fixed";
  textarea.style.top = "0";
  textarea.style.left = "-9999px";
  textarea.style.opacity = "0";
  textarea.style.pointerEvents = "none";
  host.appendChild(textarea);
  let copied = false;
  const onCopy = (event) => {
    if (event.clipboardData) {
      event.clipboardData.setData("text/plain", text);
      event.preventDefault();
      copied = true;
    }
  };
  document.addEventListener("copy", onCopy);
  try {
    textarea.focus({ preventScroll: true });
    textarea.select();
    textarea.setSelectionRange(0, text.length);
    copied = document.execCommand("copy") || copied;
  } catch {
    /* 忽略同步复制异常 */
  } finally {
    document.removeEventListener("copy", onCopy);
    textarea.remove();
    if (prevActive && typeof prevActive.focus === "function" && document.contains(prevActive)) {
      try { prevActive.focus({ preventScroll: true }); } catch {}
    }
  }
  return copied;
}

/* ===================== 统一 1.5px 线宽矢量图标集 ===================== */
const ICONS = {
  edit: '<svg class="ico ico-xs" viewBox="0 0 24 24"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg>',
  copy: '<svg class="ico ico-xs" viewBox="0 0 24 24"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>',
  play: '<svg class="ico ico-xs" viewBox="0 0 24 24"><polygon points="6 4 20 12 6 20 6 4"/></svg>',
  chart: '<svg class="ico ico-xs" viewBox="0 0 24 24"><path d="M3 3v18h18"/><path d="m19 9-5 5-4-4-3 3"/></svg>',
  power: '<svg class="ico ico-xs" viewBox="0 0 24 24"><path d="M12 2v10"/><path d="M18.4 6.6a9 9 0 1 1-12.77.04"/></svg>',
  trash: '<svg class="ico ico-xs" viewBox="0 0 24 24"><path d="M3 6h18"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>',
  eye: '<svg class="ico ico-xs" viewBox="0 0 24 24"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/></svg>',
  compress: '<svg class="ico ico-xs" viewBox="0 0 24 24"><path d="M4 14h6v6"/><path d="M20 10h-6V4"/><path d="M14 10l7-7"/><path d="M3 21l7-7"/></svg>',
  refresh: '<svg class="ico ico-xs" viewBox="0 0 24 24"><path d="M21 12a9 9 0 1 1-2.64-6.36"/><path d="M21 3v6h-6"/></svg>',
  download: '<svg class="ico ico-xs" viewBox="0 0 24 24"><path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M4 20h16"/></svg>'
};

const THEME_SWATCHES = {
  "cloud-lotus": { key: "theme.lotus", bg: "#F4F7FF", accent: "#7C6BF6", group: "light" },
  "minimalist-light": { key: "theme.light", bg: "#F4F6F8", accent: "#2563EB", group: "light" },
  "arctic-frost": { key: "theme.arctic", bg: "#F0F6FB", accent: "#0284C7", group: "light" },
  "warm-paper": { key: "theme.warm", bg: "#F6F2E9", accent: "#15803D", group: "light" },
  "slate-daylight": { key: "theme.slate", bg: "#EDF1F5", accent: "#1D4ED8", group: "light" },
  "bento-grid": { key: "theme.bento", bg: "#F5F5F7", accent: "#0071E3", group: "light" },
  editorial: { key: "theme.editorial", bg: "#FAF9F6", accent: "#9F1239", group: "light" },
  "ethereal-aurora": { key: "theme.aurora", bg: "#0C1126", accent: "#7DD3FC", group: "dark" },
  "precision-dark": { key: "theme.dark", bg: "#0B0F19", accent: "#38BDF8", group: "dark" },
  "ocean-slate": { key: "theme.ocean", bg: "#071422", accent: "#38BDF8", group: "dark" },
  "nord-dark": { key: "theme.nord", bg: "#242933", accent: "#88C0D0", group: "dark" },
  "industrial-amber": { key: "theme.amber", bg: "#121110", accent: "#F59E0B", group: "dark" },
  glassmorphism: { key: "theme.glass", bg: "#0F172A", accent: "#60A5FA", group: "dark" },
  "sci-fi-cyan": { key: "theme.cyan", bg: "#040812", accent: "#00E5FF", group: "dark" },
  "sci-fi-purple": { key: "theme.purple", bg: "#090614", accent: "#C084FC", group: "dark" },
  "sci-fi-matrix": { key: "theme.matrix", bg: "#040D08", accent: "#00E676", group: "dark" }
};

/* ===================== 多语言引擎（i18n） ===================== */
const LANG_STORAGE_KEY = "samp_lang";
const THEME_STORAGE_KEY = "samp_theme";
const ACK_STORAGE_KEY = "samp_acked_alarms";
const SUPPORTED_LANGS = ["zh-CN", "en-US", "ru-RU"];
const SUPPORTED_THEMES = Object.keys(THEME_SWATCHES);
const DARK_THEMES = new Set(SUPPORTED_THEMES.filter((k) => THEME_SWATCHES[k].group === "dark"));
const _i18nListeners = [];
const _themeListeners = [];

function getLang() {
  const saved = localStorage.getItem(LANG_STORAGE_KEY);
  return SUPPORTED_LANGS.includes(saved) ? saved : "zh-CN";
}

function t(key, params = {}) {
  const dict = (window.SAMP_I18N && window.SAMP_I18N[getLang()]) || window.SAMP_I18N["zh-CN"] || {};
  const fallback = (window.SAMP_I18N && window.SAMP_I18N["zh-CN"]) || {};
  let text = dict[key] ?? fallback[key] ?? key;
  for (const [k, v] of Object.entries(params)) {
    text = text.replaceAll(`{${k}}`, String(v ?? ""));
  }
  return text;
}

function applyI18nToDOM(root = document) {
  document.documentElement.lang = getLang();
  const titleKey = document.body?.dataset?.titleKey;
  if (titleKey) {
    document.title = t(titleKey);
  }
  root.querySelectorAll("[data-i18n]").forEach((node) => {
    node.textContent = t(node.dataset.i18n);
  });
  root.querySelectorAll("[data-i18n-placeholder]").forEach((node) => {
    node.placeholder = t(node.dataset.i18nPlaceholder);
  });
  root.querySelectorAll("[data-i18n-title]").forEach((node) => {
    node.title = t(node.dataset.i18nTitle);
  });
}

function setLang(lang) {
  if (!SUPPORTED_LANGS.includes(lang)) return;
  localStorage.setItem(LANG_STORAGE_KEY, lang);
  applyI18nToDOM();
  syncThemePickerUI();
  renderAlarmUI();
  _i18nListeners.forEach((fn) => fn(lang));
}

function onLangChange(fn) {
  _i18nListeners.push(fn);
}

/* ===================== 14 主题与三语统一紧凑选择器 ===================== */
const LANG_SHORT = { "zh-CN": "中", "en-US": "EN", "ru-RU": "RU" };
const LANG_FULL = { "zh-CN": "中文", "en-US": "EN", "ru-RU": "RU" };
let _themePickerNodes = null;

function _swatchDotsHtml(theme) {
  const sw = THEME_SWATCHES[theme] || THEME_SWATCHES["minimalist-light"];
  return `<span class="theme-dot-pair"><span class="theme-dot" style="background:${sw.bg}"></span><span class="theme-dot" style="background:${sw.accent}"></span></span>`;
}

function syncThemePickerUI() {
  if (!_themePickerNodes) return;
  const cur = getTheme();
  const lang = getLang();
  const sw = THEME_SWATCHES[cur] || THEME_SWATCHES["minimalist-light"];
  const shortLang = LANG_SHORT[lang] || "中";
  _themePickerNodes.btn.innerHTML = `${_swatchDotsHtml(cur)}<span class="pref-lang-code">${esc(shortLang)}</span><span class="tree-caret">▾</span>`;
  _themePickerNodes.btn.title = `${t(sw.key)} · ${LANG_FULL[lang] || lang}`;

  const langBar = SUPPORTED_LANGS.map((code) => {
    const active = code === lang ? " active" : "";
    return `<button type="button" class="pref-lang-btn${active}" data-lang-id="${code}">${esc(LANG_FULL[code] || code)}</button>`;
  }).join("");

  const lightIds = SUPPORTED_THEMES.filter((id) => THEME_SWATCHES[id].group === "light");
  const darkIds = SUPPORTED_THEMES.filter((id) => THEME_SWATCHES[id].group === "dark");
  const renderOpts = (ids) =>
    ids
      .map((id) => {
        const meta = THEME_SWATCHES[id];
        const active = id === cur ? " active" : "";
        return `<button type="button" class="theme-opt${active}" data-theme-id="${id}">${_swatchDotsHtml(id)}<span>${esc(t(meta.key))}</span></button>`;
      })
      .join("");

  _themePickerNodes.menu.innerHTML =
    `<div class="pref-lang-row"><span class="pref-section-label">${esc(t("lang.label"))}</span><div class="pref-lang-seg">${langBar}</div></div>` +
    `<div class="theme-group-title">${esc(t("theme.group_light"))}</div><div class="theme-grid">${renderOpts(lightIds)}</div>` +
    `<div class="theme-group-title">${esc(t("theme.group_dark"))}</div><div class="theme-grid">${renderOpts(darkIds)}</div>`;

  const langSel = $("lang-select");
  if (langSel && langSel.value !== lang) langSel.value = lang;
}

function initThemePicker(themeSelect, langSelect) {
  if (!themeSelect || _themePickerNodes) return;
  const wrap = document.createElement("div");
  wrap.className = "theme-picker";
  const btn = document.createElement("button");
  btn.type = "button";
  btn.id = "theme-picker-btn";
  btn.className = "theme-swatch-btn pref-trigger";
  const menu = document.createElement("div");
  menu.id = "theme-picker-menu";
  menu.className = "theme-menu pref-menu";

  themeSelect.classList.add("hidden");
  if (langSelect) langSelect.classList.add("hidden");
  themeSelect.parentNode.insertBefore(wrap, themeSelect);
  wrap.appendChild(btn);
  wrap.appendChild(menu);
  _themePickerNodes = { wrap, btn, menu };
  syncThemePickerUI();

  btn.addEventListener("click", (event) => {
    event.stopPropagation();
    menu.classList.toggle("open");
  });
  menu.addEventListener("click", (event) => {
    const langOpt = event.target.closest("[data-lang-id]");
    if (langOpt) {
      setLang(langOpt.dataset.langId);
      return;
    }
    const opt = event.target.closest("[data-theme-id]");
    if (!opt) return;
    applyTheme(opt.dataset.themeId);
    menu.classList.remove("open");
  });
  document.addEventListener("click", (event) => {
    if (!wrap.contains(event.target)) menu.classList.remove("open");
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") menu.classList.remove("open");
  });
}

function getTheme() {
  const saved = localStorage.getItem(THEME_STORAGE_KEY);
  return SUPPORTED_THEMES.includes(saved) ? saved : "ethereal-aurora";
}

function applyTheme(theme) {
  const target = SUPPORTED_THEMES.includes(theme) ? theme : "ethereal-aurora";
  document.documentElement.setAttribute("data-theme", target);
  document.documentElement.setAttribute("data-color-scheme", DARK_THEMES.has(target) ? "dark" : "light");
  localStorage.setItem(THEME_STORAGE_KEY, target);
  const sel = $("theme-select");
  if (sel) sel.value = target;
  syncThemePickerUI();
  _themeListeners.forEach((fn) => fn(target));
}

function onThemeChange(fn) {
  _themeListeners.push(fn);
}

/* ===================== 分级异常与确认状态闭环（确认 ≠ 恢复） ===================== */
let _activeAlarms = [];

function _getAckedSet() {
  try {
    return new Set(JSON.parse(sessionStorage.getItem(ACK_STORAGE_KEY) || "[]"));
  } catch {
    return new Set();
  }
}

function _saveAckedSet(set) {
  try {
    sessionStorage.setItem(ACK_STORAGE_KEY, JSON.stringify([...set]));
  } catch {}
}

function _ensureAlarmDrawer() {
  let backdrop = $("samp-alarm-backdrop");
  if (backdrop) return backdrop;
  backdrop = document.createElement("div");
  backdrop.id = "samp-alarm-backdrop";
  backdrop.className = "drawer-backdrop";
  backdrop.innerHTML = `
    <div class="drawer drawer-alarm" role="dialog" aria-modal="true">
      <div class="drawer-head">
        <h2 id="samp-alarm-title"></h2>
        <div class="toolbar-group">
          <button type="button" class="btn xs" id="samp-alarm-ack-all"></button>
          <button type="button" class="btn ghost xs" id="samp-alarm-close"></button>
        </div>
      </div>
      <div class="drawer-body" id="samp-alarm-list"></div>
    </div>
  `;
  document.body.appendChild(backdrop);
  $("samp-alarm-close").addEventListener("click", () => backdrop.classList.remove("open"));
  $("samp-alarm-ack-all").addEventListener("click", async () => {
    const acked = _getAckedSet();
    _activeAlarms.forEach((a) => acked.add(a.sig));
    _saveAckedSet(acked);
    if (_activeAlarms.some((a) => a.kind === "threshold")) {
      try {
        await api("/api/alarms/thresholds/ack-all", { method: "POST" });
        _activeAlarms = _activeAlarms.filter((a) => a.kind !== "threshold");
      } catch (err) {
        toast(err.message, "error");
      }
    }
    renderAlarmUI();
  });
  $("samp-alarm-list").addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-ack-sig]");
    if (!btn) return;
    const sig = btn.dataset.ackSig;
    const alarmId = btn.dataset.thresholdAlarmId;
    if (alarmId) {
      try {
        await api(`/api/alarms/thresholds/${alarmId}/ack`, { method: "POST" });
        _activeAlarms = _activeAlarms.filter((a) => String(a.alarmId) !== String(alarmId));
        renderAlarmUI();
      } catch (err) {
        toast(err.message, "error");
      }
      return;
    }
    const acked = _getAckedSet();
    acked.add(sig);
    _saveAckedSet(acked);
    renderAlarmUI();
  });
  return backdrop;
}

function buildThresholdQueryUrl(a) {
  const qs = new URLSearchParams();
  if (a.samp_id || a.id) qs.set("id", String(a.samp_id || a.id));
  qs.set("range", "day");
  qs.set("mode", "shared");
  if (a.field) qs.set("field", String(a.field));
  if (a.min_value !== null && a.min_value !== undefined && a.min_value !== "") qs.set("ref_low", String(a.min_value));
  if (a.max_value !== null && a.max_value !== undefined && a.max_value !== "") qs.set("ref_high", String(a.max_value));
  return `/query?${qs.toString()}`;
}

function renderAlarmUI() {
  const pill = $("alarm-pill");
  if (!pill) return;
  const count = _activeAlarms.length;
  if (!count) {
    pill.classList.add("hidden");
    const backdrop = $("samp-alarm-backdrop");
    if (backdrop) backdrop.classList.remove("open");
    return;
  }
  const acked = _getAckedSet();
  const unacked = _activeAlarms.filter((a) => a.kind === "threshold" || !acked.has(a.sig)).length;
  pill.classList.remove("hidden");
  pill.classList.toggle("acked", unacked === 0);
  pill.innerHTML = `<span class="alarm-dot"></span><span>${esc(t("alarm.badge", { n: count }))}</span>`;

  const backdrop = $("samp-alarm-backdrop");
  if (!backdrop) return;
  $("samp-alarm-title").textContent = `${t("alarm.title")} (${count})`;
  $("samp-alarm-ack-all").textContent = t("alarm.ack_all");
  $("samp-alarm-close").textContent = t("action.close");
  $("samp-alarm-list").innerHTML = _activeAlarms
    .map((a) => {
      const isAcked = a.kind !== "threshold" && acked.has(a.sig);
      const locHref = a.kind === "threshold" ? "/runtime#alarms" : a.id ? `/definitions?edit=${a.id}` : "/runtime#logs";
      const curveBtn =
        a.kind === "threshold"
          ? `<a class="btn xs primary" href="${esc(buildThresholdQueryUrl(a))}">${esc(t("alarm.view_curve"))}</a>`
          : "";
      const sevBadge =
        a.kind === "threshold"
          ? `<span class="badge ${a.severity === "critical" ? "danger" : "warn"}">${esc(t(a.severity === "critical" ? "sev.critical" : "sev.warn"))}</span>`
          : "";
      return `
        <div class="alarm-card">
          <div class="alarm-card-head">
            <strong>${esc(a.title)} ${sevBadge}</strong>
            <span class="mono text-muted">${esc(formatTime(a.time, true))}</span>
          </div>
          <div class="alarm-card-msg">${esc(a.message)}</div>
          <div class="alarm-card-foot">
            <div class="chip-row">
              ${curveBtn}
              <a class="btn xs" href="${locHref}">${esc(t("alarm.locate"))}</a>
            </div>
            ${
              isAcked
                ? `<span class="badge warn">${esc(t("alarm.acked"))}</span>`
                : `<button type="button" class="btn xs" data-ack-sig="${esc(a.sig)}" ${a.alarmId ? `data-threshold-alarm-id="${a.alarmId}"` : ""}>${esc(t("alarm.ack"))}</button>`
            }
          </div>
        </div>`;
    })
    .join("");
}

function syncAlarmsFromStatus(statusData) {
  const alarms = [];
  const items = statusData?.items || [];
  for (const item of items) {
    if (item.last_status === "error" && item.last_error) {
      alarms.push({
        kind: "sample",
        id: item.id,
        title: item.name,
        time: item.last_run_at,
        message: item.last_error,
        sig: `def:${item.id}:${item.last_error}`
      });
    }
  }
  const threshList = statusData?.threshold_alarms_recent || [];
  for (const ta of threshList) {
    alarms.push({
      kind: "threshold",
      alarmId: ta.id,
      id: ta.samp_id,
      samp_id: ta.samp_id,
      field: ta.field,
      min_value: ta.min_value,
      max_value: ta.max_value,
      severity: ta.severity || "warn",
      title: `${ta.samp_name} · ${ta.field}`,
      time: ta.time,
      message: ta.message,
      sig: `thresh:${ta.id}`
    });
  }
  const sched = statusData?.scheduler || {};
  if (!alarms.length && sched.failed > 0 && sched.last_error && !sched.last_success_at) {
    alarms.push({
      kind: "scheduler",
      id: null,
      title: t("alarm.scheduler_err"),
      time: sched.last_cycle_at,
      message: sched.last_error,
      sig: `sched:${sched.last_error}`
    });
  }
  if (statusData?.auth) {
    _applyAuthState(statusData.auth);
  }
  // 故障恢复后自动从已确认集合中移除归档
  const activeSigs = new Set(alarms.map((a) => a.sig));
  const acked = _getAckedSet();
  [...acked].forEach((sig) => {
    if (!activeSigs.has(sig)) acked.delete(sig);
  });
  _saveAckedSet(acked);
  _activeAlarms = alarms;
  renderAlarmUI();
}

async function pollAlarms() {
  try {
    const data = await api("/api/status");
    syncAlarmsFromStatus(data);
  } catch {}
}

/* ===================== 全站统一高质感侧边栏（6 项交互 + 双模式持久化）与指挥舱桥时钟 ===================== */
const SIDEBAR_MODE_KEY = "samp_sidebar_mode";
const SIDEBAR_HIDDEN_KEY = "samp_sidebar_hidden";
const SIDEBAR_RAIL_KEY = "samp_sidebar_rail";
const SIDEBAR_WIDTH_KEY = "samp_sidebar_width";
const SIDEBAR_ACC_KEY = "samp_sidebar_acc";
const SIDEBAR_ORDER_KEY = "samp_sidebar_order";
const SIDEBAR_DEFAULT_W = 204;
const SIDEBAR_MIN_W = 168;
const SIDEBAR_MAX_W = 340;

function syncSidebarHealthMini(statusCls) {
  const mini = $("btn-sidebar-health-mini");
  if (!mini) return;
  mini.classList.remove("ok", "warn", "danger");
  if (statusCls) mini.classList.add(statusCls);
}

function initPortalSidebar() {
  const sidebar = $("portal-sidebar");
  const edge = $("sidebar-edge-zone");
  if (!sidebar || sidebar.dataset.portalBound) return;
  sidebar.dataset.portalBound = "1";

  const root = document.documentElement;
  const navGroup = sidebar.querySelector(".portal-nav-group");
  const indicator = $("nav-indicator");
  const toggleBtn = $("btn-sidebar-toggle");
  const hideBtn = $("btn-sidebar-hide");
  const railBtn = $("btn-sidebar-rail");
  const resizer = $("portal-sidebar-resizer");
  const healthMiniBtn = $("btn-sidebar-health-mini");
  const modeButtons = [...sidebar.querySelectorAll("[data-sidebar-mode-btn]")];

  const getMode = () => (localStorage.getItem(SIDEBAR_MODE_KEY) === "docked" ? "docked" : "floating");
  const getDockedHidden = () => localStorage.getItem(SIDEBAR_HIDDEN_KEY) === "1";
  const getRail = () => localStorage.getItem(SIDEBAR_RAIL_KEY) === "1";
  const isRailActive = () => getMode() === "docked" && !getDockedHidden() && getRail();

  const clampW = (w) => Math.max(SIDEBAR_MIN_W, Math.min(SIDEBAR_MAX_W, Math.round(w)));
  const applySidebarWidth = (w, persist = false) => {
    const val = clampW(Number(w) || SIDEBAR_DEFAULT_W);
    root.style.setProperty("--sidebar-w", `${val}px`);
    if (persist) localStorage.setItem(SIDEBAR_WIDTH_KEY, String(val));
  };

  // 初始化持久化宽度
  const savedW = Number(localStorage.getItem(SIDEBAR_WIDTH_KEY));
  if (Number.isFinite(savedW) && savedW >= SIDEBAR_MIN_W) {
    applySidebarWidth(savedW, false);
  } else {
    applySidebarWidth(SIDEBAR_DEFAULT_W, false);
  }

  let hideTimer = null;
  let suppressUntil = 0;

  const cancelHide = () => {
    if (hideTimer) {
      clearTimeout(hideTimer);
      hideTimer = null;
    }
  };

  const notifyLayoutResize = () => {
    requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));
    setTimeout(() => window.dispatchEvent(new Event("resize")), 220);
  };

  /* ---------- ① 滑动指示器（GPU translate3d + ResizeObserver 校准） ---------- */
  const syncIndicator = (targetEl = null, instant = false) => {
    if (!navGroup || !indicator) return;
    const activeEl = targetEl || navGroup.querySelector(".portal-nav-item.active");
    if (!activeEl) {
      indicator.style.opacity = "0";
      return;
    }
    const group = activeEl.closest(".acc-group");
    const groupOpen = !group || group.classList.contains("is-open") || isRailActive();
    const itemRect = activeEl.getBoundingClientRect();
    if (!groupOpen || itemRect.height < 8) {
      indicator.style.opacity = "0";
      return;
    }
    const navRect = navGroup.getBoundingClientRect();
    const y = itemRect.top - navRect.top + navGroup.scrollTop + 4;
    const h = Math.max(16, itemRect.height - 8);
    if (instant) indicator.style.transition = "none";
    indicator.style.transform = `translate3d(0, ${Math.round(y)}px, 0)`;
    indicator.style.height = `${Math.round(h)}px`;
    indicator.style.opacity = "";
    indicator.classList.add("is-ready");
    if (instant) {
      indicator.getBoundingClientRect();
      indicator.style.transition = "";
    }
  };

  /* ---------- ④ 浮出式菜单（body 级 fixed 定位，防裁切 + 150ms 延迟关闭） ---------- */
  let flyoutEl = $("samp-sidebar-flyout");
  if (!flyoutEl) {
    flyoutEl = document.createElement("div");
    flyoutEl.id = "samp-sidebar-flyout";
    flyoutEl.className = "sidebar-flyout";
    flyoutEl.hidden = true;
    document.body.appendChild(flyoutEl);
  }
  let flyoutCloseTimer = null;

  const cancelFlyoutClose = () => {
    if (flyoutCloseTimer) {
      clearTimeout(flyoutCloseTimer);
      flyoutCloseTimer = null;
    }
  };

  const hideFlyoutImmediate = () => {
    cancelFlyoutClose();
    flyoutEl.classList.remove("open");
    flyoutEl.hidden = true;
  };

  const scheduleFlyoutClose = (delay = 150) => {
    cancelFlyoutClose();
    flyoutCloseTimer = setTimeout(hideFlyoutImmediate, delay);
  };

  const positionFlyout = (triggerEl) => {
    const r = triggerEl.getBoundingClientRect();
    flyoutEl.hidden = false;
    const fw = flyoutEl.offsetWidth;
    const fh = flyoutEl.offsetHeight;
    const top = Math.min(window.innerHeight - fh - 10, Math.max(60, r.top - 4));
    const left = Math.min(window.innerWidth - fw - 10, r.right + 8);
    flyoutEl.style.top = `${Math.round(top)}px`;
    flyoutEl.style.left = `${Math.round(left)}px`;
    requestAnimationFrame(() => flyoutEl.classList.add("open"));
  };

  const buildNavFlyoutHtml = (navItem) => {
    const href = navItem.getAttribute("href") || "/";
    const labelText = navItem.querySelector(".nav-label")?.textContent?.trim() || navItem.textContent.trim();
    const groupTitle = navItem.closest(".acc-group")?.querySelector(".acc-title")?.textContent?.trim() || "";
    const curPath = location.pathname;
    const curHash = location.hash;

    if (href === "/runtime") {
      const subLinks = [
        { href: "/runtime", label: t("rt.tab_status"), active: curPath === "/runtime" && (!curHash || curHash === "#status") },
        { href: "/runtime#logs", label: t("rt.tab_logs"), active: curPath === "/runtime" && curHash === "#logs" },
        { href: "/runtime#storage", label: t("rt.tab_storage"), active: curPath === "/runtime" && curHash === "#storage" },
        { href: "/runtime#alarms", label: t("rt.tab_alarms"), active: curPath === "/runtime" && curHash === "#alarms" }
      ];
      return (
        `<div class="flyout-head"><span>${esc(labelText)}</span><span class="flyout-group-tag">${esc(groupTitle)}</span></div>` +
        subLinks
          .map(
            (lk) =>
              `<a class="flyout-link${lk.active ? " active" : ""}" href="${lk.href}"><span>${esc(lk.label)}</span><span>▸</span></a>`
          )
          .join("")
      );
    }

    if (href === "/manual") {
      return (
        `<div class="flyout-head"><span>${esc(labelText)}</span><span class="flyout-group-tag">${esc(groupTitle)}</span></div>` +
        `<a class="flyout-link" href="/manual" target="_blank" rel="noopener"><span>${esc(t("manual.view_online"))}</span><span>↗</span></a>` +
        `<a class="flyout-link" href="/manual/download/html" download="SAMP软件说明书.html" data-export-file data-export-title="导出 SAMP 软件说明书 (HTML)" data-export-filename="SAMP软件说明书.html" data-export-mime="text/html;charset=utf-8"><span>${esc(t("manual.download_html"))}</span><span>↓</span></a>` +
        `<a class="flyout-link" href="/manual/download/pdf" download="SAMP软件说明书.pdf" data-export-file data-export-title="导出 SAMP 软件说明书 (PDF)" data-export-filename="SAMP软件说明书.pdf" data-export-mime="application/pdf"><span>${esc(t("manual.download_pdf"))}</span><span>↓</span></a>`
      );
    }

    const isActive = navItem.classList.contains("active");
    return (
      `<div class="flyout-head"><span>${esc(labelText)}</span><span class="flyout-group-tag">${esc(groupTitle)}</span></div>` +
      `<a class="flyout-link${isActive ? " active" : ""}" href="${esc(href)}"><span>${esc(labelText)}</span><span>↗</span></a>`
    );
  };

  const buildHealthFlyoutHtml = () => {
    const rows = [...sidebar.querySelectorAll(".sidebar-health .health-row")].map((row) => {
      const k = row.querySelector("span")?.textContent || "";
      const vEl = row.querySelector("strong");
      const v = vEl?.textContent || "—";
      const cls = vEl?.className || "";
      return `<div class="health-row"><span>${esc(k)}</span><strong class="${esc(cls)}">${esc(v)}</strong></div>`;
    });
    return `<div class="flyout-head"><span>${esc(t("sidebar.health_title"))}</span></div><div class="flyout-health-body">${rows.join("")}</div>`;
  };

  const openFlyout = (triggerEl, html) => {
    if (!isRailActive()) return;
    cancelFlyoutClose();
    flyoutEl.innerHTML = html;
    positionFlyout(triggerEl);
  };

  flyoutEl.addEventListener("mouseenter", cancelFlyoutClose);
  flyoutEl.addEventListener("mouseleave", () => scheduleFlyoutClose(150));
  flyoutEl.addEventListener("click", (event) => {
    const link = event.target.closest("a.flyout-link");
    if (link) {
      // 同页 hash 跳转（如 /runtime#logs / #storage）自动触发 tab 切换
      const url = new URL(link.href, location.origin);
      if (url.pathname === location.pathname && url.hash) {
        location.hash = url.hash;
        const tabName = url.hash.replace("#", "") || "status";
        document.querySelector(`#rt-tabs [data-tab="${tabName}"]`)?.click();
      }
      hideFlyoutImmediate();
    }
  });

  /* ---------- ② 折叠式侧边栏 + 双模式同步 ---------- */
  const syncRailButtonLabel = () => {
    if (!railBtn) return;
    const rail = getRail();
    const label = t(rail ? "sidebar.expand_rail" : "sidebar.collapse_rail");
    railBtn.title = label;
    railBtn.setAttribute("aria-label", label);
    railBtn.setAttribute("aria-pressed", rail ? "true" : "false");
  };

  const syncUI = (instantIndicator = false) => {
    const mode = getMode();
    const hidden = mode === "docked" ? getDockedHidden() : !sidebar.classList.contains("open");
    const rail = mode === "docked" && getRail();
    root.setAttribute("data-sidebar-mode", mode);
    root.setAttribute("data-sidebar-hidden", mode === "docked" && hidden ? "1" : "0");
    root.setAttribute("data-sidebar-rail", rail ? "1" : "0");
    modeButtons.forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.sidebarModeBtn === mode);
    });
    if (toggleBtn) {
      toggleBtn.classList.toggle("active", !hidden);
    }
    syncRailButtonLabel();
    if (!rail) hideFlyoutImmediate();
    requestAnimationFrame(() => syncIndicator(null, instantIndicator));
  };

  const openFloating = () => {
    if (getMode() !== "floating") return;
    if (Date.now() < suppressUntil) return;
    cancelHide();
    if (!sidebar.classList.contains("open")) {
      sidebar.classList.add("open");
      syncUI(true);
    }
  };

  const closeFloating = (withCooldown = false) => {
    cancelHide();
    if (withCooldown) suppressUntil = Date.now() + 360;
    if (sidebar.classList.contains("open")) {
      sidebar.classList.remove("open");
      syncUI(false);
    }
  };

  const scheduleHideFloating = (delay = 220) => {
    if (getMode() !== "floating") return;
    cancelHide();
    hideTimer = setTimeout(() => {
      sidebar.classList.remove("open");
      syncUI(false);
    }, delay);
  };

  const setMode = (nextMode) => {
    const mode = nextMode === "docked" ? "docked" : "floating";
    localStorage.setItem(SIDEBAR_MODE_KEY, mode);
    cancelHide();
    hideFlyoutImmediate();
    if (mode === "docked") {
      localStorage.setItem(SIDEBAR_HIDDEN_KEY, "0");
      sidebar.classList.remove("open");
    } else {
      sidebar.classList.add("open");
    }
    syncUI(true);
    notifyLayoutResize();
  };

  const setDockedHidden = (hidden) => {
    localStorage.setItem(SIDEBAR_HIDDEN_KEY, hidden ? "1" : "0");
    hideFlyoutImmediate();
    syncUI(true);
    notifyLayoutResize();
  };

  const setRail = (rail) => {
    localStorage.setItem(SIDEBAR_RAIL_KEY, rail ? "1" : "0");
    hideFlyoutImmediate();
    syncUI(false);
    notifyLayoutResize();
  };

  const hideSidebar = () => {
    if (getMode() === "docked") {
      setDockedHidden(true);
    } else {
      closeFloating(true);
    }
  };

  const toggleSidebar = () => {
    if (getMode() === "docked") {
      setDockedHidden(!getDockedHidden());
    } else if (sidebar.classList.contains("open")) {
      closeFloating(true);
    } else {
      suppressUntil = 0;
      openFloating();
    }
  };

  /* ---------- ③ 手风琴菜单（grid-template-rows 0fr -> 1fr + 记忆 + 激活组必展） ---------- */
  const readAccState = () => {
    try {
      return JSON.parse(localStorage.getItem(SIDEBAR_ACC_KEY) || "{}");
    } catch {
      return {};
    }
  };

  const saveAccState = () => {
    const map = {};
    sidebar.querySelectorAll(".acc-group[data-group-id]").forEach((grp) => {
      map[grp.dataset.groupId] = grp.classList.contains("is-open");
    });
    try {
      localStorage.setItem(SIDEBAR_ACC_KEY, JSON.stringify(map));
    } catch {}
  };

  const restoreAccordion = () => {
    const saved = readAccState();
    sidebar.querySelectorAll(".acc-group[data-group-id]").forEach((grp) => {
      const id = grp.dataset.groupId;
      const hasActive = Boolean(grp.querySelector(".portal-nav-item.active"));
      const shouldOpen = hasActive ? true : saved[id] !== false;
      grp.classList.toggle("is-open", shouldOpen);
      const head = grp.querySelector(".acc-head");
      if (head) head.setAttribute("aria-expanded", shouldOpen ? "true" : "false");
    });
  };

  /* ---------- ⑥ 拖拽排序（分组显式句柄拖拽 + 插入线 + Alt+↑/↓ 键盘微调 + 持久化） ---------- */
  const restoreGroupOrder = () => {
    if (!navGroup) return;
    try {
      const order = JSON.parse(localStorage.getItem(SIDEBAR_ORDER_KEY) || "[]");
      if (!Array.isArray(order) || !order.length) return;
      const byId = new Map();
      navGroup.querySelectorAll(".acc-group[data-group-id]").forEach((g) => byId.set(g.dataset.groupId, g));
      order.forEach((id) => {
        const grp = byId.get(id);
        if (grp) navGroup.appendChild(grp);
      });
    } catch {}
  };

  const saveGroupOrder = () => {
    if (!navGroup) return;
    const ids = [...navGroup.querySelectorAll(".acc-group[data-group-id]")].map((g) => g.dataset.groupId);
    try {
      localStorage.setItem(SIDEBAR_ORDER_KEY, JSON.stringify(ids));
    } catch {}
  };

  restoreGroupOrder();
  restoreAccordion();

  if (navGroup) {
    let draggedGroup = null;

    const clearDropMarks = () => {
      navGroup.querySelectorAll(".acc-group").forEach((g) => g.classList.remove("drop-before", "drop-after"));
    };

    navGroup.addEventListener("pointerdown", (event) => {
      const handle = event.target.closest(".acc-drag-handle");
      if (!handle) return;
      const grp = handle.closest(".acc-group");
      if (grp) grp.setAttribute("draggable", "true");
    });

    navGroup.addEventListener("pointerup", () => {
      navGroup.querySelectorAll(".acc-group[draggable='true']").forEach((g) => g.setAttribute("draggable", "false"));
    });

    navGroup.addEventListener("dragstart", (event) => {
      const grp = event.target.closest(".acc-group");
      if (!grp || grp.getAttribute("draggable") !== "true") {
        event.preventDefault();
        return;
      }
      draggedGroup = grp;
      grp.classList.add("is-dragging");
      if (event.dataTransfer) {
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData("text/plain", grp.dataset.groupId || "");
      }
    });

    navGroup.addEventListener("dragover", (event) => {
      if (!draggedGroup) return;
      const target = event.target.closest(".acc-group");
      if (!target || target === draggedGroup) {
        clearDropMarks();
        return;
      }
      event.preventDefault();
      if (event.dataTransfer) event.dataTransfer.dropEffect = "move";
      clearDropMarks();
      const rect = target.getBoundingClientRect();
      const before = event.clientY < rect.top + rect.height / 2;
      target.classList.add(before ? "drop-before" : "drop-after");
    });

    navGroup.addEventListener("dragleave", (event) => {
      if (!navGroup.contains(event.relatedTarget)) clearDropMarks();
    });

    navGroup.addEventListener("drop", (event) => {
      if (!draggedGroup) return;
      const target = event.target.closest(".acc-group");
      if (target && target !== draggedGroup) {
        event.preventDefault();
        const before = target.classList.contains("drop-before");
        if (before) navGroup.insertBefore(draggedGroup, target);
        else navGroup.insertBefore(draggedGroup, target.nextSibling);
        saveGroupOrder();
        requestAnimationFrame(() => syncIndicator(null, false));
      }
      clearDropMarks();
    });

    navGroup.addEventListener("dragend", () => {
      if (draggedGroup) {
        draggedGroup.classList.remove("is-dragging");
        draggedGroup.setAttribute("draggable", "false");
        draggedGroup = null;
      }
      clearDropMarks();
      requestAnimationFrame(() => syncIndicator(null, false));
    });

    // 手风琴点击 + Alt+↑/↓ 键盘微调顺序
    navGroup.addEventListener("click", (event) => {
      if (event.target.closest(".acc-drag-handle")) {
        event.preventDefault();
        return;
      }
      const head = event.target.closest(".acc-head");
      if (!head || isRailActive()) return;
      const grp = head.closest(".acc-group");
      if (!grp) return;
      const nextOpen = !grp.classList.contains("is-open");
      grp.classList.toggle("is-open", nextOpen);
      head.setAttribute("aria-expanded", nextOpen ? "true" : "false");
      saveAccState();
      requestAnimationFrame(() => syncIndicator(null, false));
    });

    navGroup.addEventListener("keydown", (event) => {
      if (!event.altKey || (event.key !== "ArrowUp" && event.key !== "ArrowDown")) return;
      const grp = event.target.closest(".acc-group");
      if (!grp) return;
      event.preventDefault();
      if (event.key === "ArrowUp" && grp.previousElementSibling?.classList.contains("acc-group")) {
        navGroup.insertBefore(grp, grp.previousElementSibling);
      } else if (event.key === "ArrowDown" && grp.nextElementSibling?.classList.contains("acc-group")) {
        navGroup.insertBefore(grp.nextElementSibling, grp);
      }
      saveGroupOrder();
      event.target.focus?.();
      requestAnimationFrame(() => syncIndicator(null, false));
    });

    navGroup.addEventListener("transitionend", (event) => {
      if (event.propertyName === "grid-template-rows") {
        syncIndicator(null, false);
      }
    });

    navGroup.addEventListener("scroll", () => syncIndicator(null, true), { passive: true });

    // 悬停导航项：滑动指示器跟手预览 + 图标轨模式下右侧弹出浮出菜单
    navGroup.querySelectorAll(".portal-nav-item").forEach((item) => {
      item.addEventListener("mouseenter", () => {
        syncIndicator(item, false);
        if (isRailActive()) openFlyout(item, buildNavFlyoutHtml(item));
      });
      item.addEventListener("mouseleave", () => {
        if (isRailActive()) scheduleFlyoutClose(150);
      });
      item.addEventListener("focus", () => {
        syncIndicator(item, false);
        if (isRailActive()) openFlyout(item, buildNavFlyoutHtml(item));
      });
    });

    navGroup.addEventListener("mouseleave", () => {
      syncIndicator(null, false);
    });

    if (window.ResizeObserver) {
      const ro = new ResizeObserver(() => syncIndicator(null, true));
      ro.observe(navGroup);
    }
  }

  // 图标轨底部健康微章悬停/点击弹出 4 项运行概览
  if (healthMiniBtn) {
    healthMiniBtn.addEventListener("mouseenter", () => {
      if (isRailActive()) openFlyout(healthMiniBtn, buildHealthFlyoutHtml());
    });
    healthMiniBtn.addEventListener("mouseleave", () => {
      if (isRailActive()) scheduleFlyoutClose(150);
    });
    healthMiniBtn.addEventListener("click", (event) => {
      event.stopPropagation();
      if (isRailActive()) openFlyout(healthMiniBtn, buildHealthFlyoutHtml());
    });
  }

  /* ---------- ⑤ 拖拽调整宽度（Pointer Events + 双击复位默认宽度） ---------- */
  if (resizer) {
    let draggingW = false;
    let startX = 0;
    let startW = SIDEBAR_DEFAULT_W;

    resizer.addEventListener("pointerdown", (event) => {
      if (event.button !== 0 || getMode() !== "docked" || getRail()) return;
      event.preventDefault();
      draggingW = true;
      startX = event.clientX;
      startW = sidebar.getBoundingClientRect().width;
      resizer.setPointerCapture?.(event.pointerId);
      resizer.classList.add("is-dragging");
      document.body.classList.add("is-resizing-col");
    });

    resizer.addEventListener("pointermove", (event) => {
      if (!draggingW) return;
      const nextW = clampW(startW + (event.clientX - startX));
      applySidebarWidth(nextW, false);
    });

    const endResize = (event) => {
      if (!draggingW) return;
      draggingW = false;
      resizer.releasePointerCapture?.(event.pointerId);
      resizer.classList.remove("is-dragging");
      document.body.classList.remove("is-resizing-col");
      const finalW = sidebar.getBoundingClientRect().width;
      applySidebarWidth(finalW, true);
      syncIndicator(null, true);
      notifyLayoutResize();
    };

    resizer.addEventListener("pointerup", endResize);
    resizer.addEventListener("pointercancel", endResize);
    resizer.addEventListener("dblclick", () => {
      applySidebarWidth(SIDEBAR_DEFAULT_W, true);
      syncIndicator(null, false);
      notifyLayoutResize();
    });
  }

  // 顶部与模式按钮绑定
  modeButtons.forEach((btn) => {
    btn.addEventListener("click", () => setMode(btn.dataset.sidebarModeBtn));
  });
  toggleBtn?.addEventListener("click", toggleSidebar);
  hideBtn?.addEventListener("click", hideSidebar);
  railBtn?.addEventListener("click", () => setRail(!getRail()));

  // 左边缘感应热区（悬浮模式滑出；内嵌已隐藏时点击一键恢复）
  if (edge) {
    edge.addEventListener("mouseenter", openFloating);
    edge.addEventListener("mouseleave", () => scheduleHideFloating(220));
    edge.addEventListener("click", () => {
      if (getMode() === "docked" && getDockedHidden()) {
        setDockedHidden(false);
      } else {
        suppressUntil = 0;
        openFloating();
      }
    });
  }

  sidebar.addEventListener("mouseenter", openFloating);
  sidebar.addEventListener("mouseleave", () => scheduleHideFloating(220));
  sidebar.addEventListener("focusin", openFloating);
  sidebar.addEventListener("focusout", (event) => {
    if (!sidebar.contains(event.relatedTarget)) scheduleHideFloating(160);
  });

  window.addEventListener("mousemove", (event) => {
    if (getMode() === "floating" && event.clientY >= 54 && event.clientX <= 14) {
      openFloating();
    }
  });
  window.addEventListener("resize", () => syncIndicator(null, true));
  document.addEventListener("mouseleave", () => scheduleHideFloating(160));
  document.addEventListener("click", (event) => {
    if (!flyoutEl.hidden && !flyoutEl.contains(event.target) && !sidebar.contains(event.target)) {
      hideFlyoutImmediate();
    }
  });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    if (!flyoutEl.hidden) {
      hideFlyoutImmediate();
      return;
    }
    if (document.querySelector(".drawer-backdrop.open, .modal-backdrop.open")) return;
    if (getMode() === "floating" && sidebar.classList.contains("open")) {
      closeFloating(true);
    }
  });

  onLangChange(syncRailButtonLabel);
  document.documentElement.dataset.sidebarInit = "1";
  syncUI(true);
  void sidebar.offsetWidth;
  requestAnimationFrame(() => {
    delete document.documentElement.dataset.sidebarInit;
  });
}

let _clockTimer = null;
function initBridgeClock() {
  const el = $("dash-clock");
  if (!el) return;
  const tick = () => {
    const now = new Date();
    el.textContent = `${pad2(now.getHours())}:${pad2(now.getMinutes())}:${pad2(now.getSeconds())}`;
  };
  tick();
  if (_clockTimer) clearInterval(_clockTimer);
  _clockTimer = setInterval(tick, 1000);
}

/* ===================== 全站顶栏全屏切换控制 ===================== */
const FULLSCREEN_ENTER_SVG =
  '<svg class="ico ico-xs" viewBox="0 0 24 24"><path d="M8 3H5a2 2 0 0 0-2 2v3"/><path d="M21 8V5a2 2 0 0 0-2-2h-3"/><path d="M3 16v3a2 2 0 0 0 2 2h3"/><path d="M16 21h3a2 2 0 0 0 2-2v-3"/></svg>';
const FULLSCREEN_EXIT_SVG =
  '<svg class="ico ico-xs" viewBox="0 0 24 24"><path d="M8 3v3a2 2 0 0 1-2 2H3"/><path d="M21 8h-3a2 2 0 0 1-2-2V3"/><path d="M3 16h3a2 2 0 0 1 2 2v3"/><path d="M16 21v-3a2 2 0 0 1 2-2h3"/></svg>';

function initFullscreenToggle() {
  const btn = $("btn-fullscreen");
  if (!btn || btn.dataset.fsBound) return;
  btn.dataset.fsBound = "1";

  const isFullscreen = () => Boolean(document.fullscreenElement || document.webkitFullscreenElement);

  const syncFullscreenUI = () => {
    const active = isFullscreen();
    const label = t(active ? "action.fullscreen_exit" : "action.fullscreen_enter");
    btn.classList.toggle("active", active);
    btn.innerHTML = active ? FULLSCREEN_EXIT_SVG : FULLSCREEN_ENTER_SVG;
    btn.title = label;
    btn.setAttribute("aria-label", label);
    btn.setAttribute("aria-pressed", active ? "true" : "false");
  };

  btn.addEventListener("click", async () => {
    try {
      if (isFullscreen()) {
        const exitFn = document.exitFullscreen || document.webkitExitFullscreen;
        if (exitFn) await exitFn.call(document);
      } else {
        const el = document.documentElement;
        const reqFn = el.requestFullscreen || el.webkitRequestFullscreen;
        if (reqFn) await reqFn.call(el);
      }
    } catch (err) {
      toast(err?.message || String(err), "error");
    } finally {
      syncFullscreenUI();
    }
  });

  const onFsChange = () => {
    syncFullscreenUI();
    requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));
    setTimeout(() => window.dispatchEvent(new Event("resize")), 180);
  };
  document.addEventListener("fullscreenchange", onFsChange);
  document.addEventListener("webkitfullscreenchange", onFsChange);
  onLangChange(syncFullscreenUI);
  syncFullscreenUI();
}

/* ===================== 顶栏 Web 连接巡检（对齐 SCADA workbench.js） ===================== */
let _connOk = null;

function renderConnStatus() {
  const node = $("web-conn-status");
  if (!node) return;
  if (_connOk === true) {
    node.className = "conn-status ok";
    node.textContent = t("conn.ok");
  } else if (_connOk === false) {
    node.className = "conn-status error";
    node.textContent = t("conn.err");
  } else {
    node.className = "conn-status";
    node.textContent = t("conn.checking");
  }
}

async function pollConnHealth() {
  const node = $("web-conn-status");
  if (!node) return;
  try {
    const res = await fetch("/api/health");
    const data = res.ok ? await res.json() : null;
    _connOk = Boolean(data && data.status === "ok");
    if (data && data.status === "ok" && !document.body.classList.contains("dash-body")) {
      const sched = data.scheduler || {};
      const sideSched = $("side-sched");
      if (sideSched) {
        if (!sched.enabled) {
          sideSched.textContent = t("state.disabled_sched");
          sideSched.className = "warn";
          syncSidebarHealthMini("warn");
        } else if (sched.last_error) {
          sideSched.textContent = t("state.error");
          sideSched.className = "danger";
          syncSidebarHealthMini("danger");
        } else {
          sideSched.textContent = t("state.running");
          sideSched.className = "ok";
          syncSidebarHealthMini("ok");
        }
      }
      const sideEnabled = $("side-enabled");
      if (sideEnabled && data.definitions !== undefined) {
        sideEnabled.textContent = `${data.enabled ?? 0} / ${data.definitions ?? 0}`;
      }
      const sideDbs = $("side-dbs");
      const dbCount = data.result_databases ?? data.result_dbs;
      if (sideDbs && dbCount !== undefined) {
        sideDbs.textContent = String(dbCount);
      }
      const sideSize = $("side-size");
      if (sideSize && data.result_size_bytes !== undefined) {
        sideSize.textContent = formatBytes(data.result_size_bytes);
      }
    }
  } catch {
    _connOk = false;
  }
  renderConnStatus();
}

function initChrome({ pollGlobalAlarms = true } = {}) {
  const urlQs = new URLSearchParams(location.search);
  const paramTheme = urlQs.get("theme");
  const paramSidebar = urlQs.get("sidebar");
  if (paramSidebar === "docked") {
    localStorage.setItem(SIDEBAR_MODE_KEY, "docked");
    localStorage.setItem(SIDEBAR_HIDDEN_KEY, "0");
    localStorage.setItem(SIDEBAR_RAIL_KEY, "0");
  } else if (paramSidebar === "rail") {
    localStorage.setItem(SIDEBAR_MODE_KEY, "docked");
    localStorage.setItem(SIDEBAR_HIDDEN_KEY, "0");
    localStorage.setItem(SIDEBAR_RAIL_KEY, "1");
  } else if (paramSidebar === "floating") {
    localStorage.setItem(SIDEBAR_MODE_KEY, "floating");
  }
  applyTheme(paramTheme && SUPPORTED_THEMES.includes(paramTheme) ? paramTheme : getTheme());
  initPortalSidebar();
  initBridgeClock();
  initFullscreenToggle();
  const topbar = document.querySelector(".portal-topbar, .workbench-topbar, .topbar");
  if (topbar && !$("top-progress")) {
    const bar = document.createElement("div");
    bar.id = "top-progress";
    bar.className = "top-progress";
    topbar.appendChild(bar);
  }
  const themeSelect = $("theme-select");
  const langSelect = $("lang-select");
  if (langSelect) {
    langSelect.value = getLang();
    langSelect.addEventListener("change", (event) => setLang(event.target.value));
  }
  if (themeSelect) {
    themeSelect.value = getTheme();
    themeSelect.addEventListener("change", (event) => applyTheme(event.target.value));
    initThemePicker(themeSelect, langSelect);
  }
  const pill = $("alarm-pill");
  if (pill) {
    pill.addEventListener("click", () => {
      const backdrop = _ensureAlarmDrawer();
      renderAlarmUI();
      backdrop.classList.add("open");
    });
  }
  // 全局快捷键：`/` 聚焦首个可见搜索框，`Esc` 关闭顶层模态框或告警抽屉
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      if ($("samp-confirm-backdrop")?.classList.contains("open")) return;
      const openModals = [...document.querySelectorAll(".modal-backdrop.open")];
      if (openModals.length) {
        openModals[openModals.length - 1].classList.remove("open");
        return;
      }
      const alarmDrawer = $("samp-alarm-backdrop");
      if (alarmDrawer?.classList.contains("open")) {
        alarmDrawer.classList.remove("open");
        return;
      }
      return;
    }
    if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey) return;
    const tag = (document.activeElement?.tagName || "").toUpperCase();
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
    if (document.querySelector(".drawer-backdrop.open, .modal-backdrop.open")) return;
    const target = [...document.querySelectorAll(".ctrl-search, input[type=search]")].find(
      (el) => el.offsetParent !== null && !el.disabled
    );
    if (target) {
      event.preventDefault();
      target.focus();
      target.select?.();
    }
  });
  applyI18nToDOM();
  syncThemePickerUI();
  initAuthControl();
  renderConnStatus();
  pollConnHealth();
  setInterval(() => {
    if (!document.hidden) pollConnHealth();
  }, 15000);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) {
      pollConnHealth();
      if (pollGlobalAlarms) pollAlarms();
    }
  });
  onLangChange(renderConnStatus);
  onLangChange(renderAuthPill);
  if (pollGlobalAlarms) {
    pollAlarms();
    setInterval(() => {
      if (!document.hidden) pollAlarms();
    }, 20000);
  }
}

/* ===================== 轻量访问控制（只读 / 管理员口令） ===================== */
let _authState = { enabled: false, has_password: false, authenticated: true, read_only: false };

function _applyAuthState(st) {
  if (!st || typeof st !== "object") return;
  const changed = _authState.read_only !== Boolean(st.read_only) || _authState.enabled !== Boolean(st.enabled);
  _authState = { ..._authState, ...st };
  document.documentElement.dataset.readOnly = _authState.read_only ? "1" : "0";
  renderAuthPill();
  if (changed) {
    window.dispatchEvent(new CustomEvent("samp:auth-changed", { detail: { ..._authState } }));
  }
}

function renderAuthPill() {
  const btn = $("auth-pill-btn");
  if (!btn) return;
  btn.classList.remove("is-readonly", "is-admin");
  if (!_authState.enabled) {
    btn.innerHTML = `<svg class="ico ico-xs" viewBox="0 0 24 24"><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 9.9-1"/></svg><span>${esc(t("auth.open"))}</span>`;
  } else if (_authState.read_only) {
    btn.classList.add("is-readonly");
    btn.innerHTML = `<svg class="ico ico-xs" viewBox="0 0 24 24"><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg><span>${esc(t("auth.readonly"))}</span>`;
  } else {
    btn.classList.add("is-admin");
    btn.innerHTML = `<svg class="ico ico-xs" viewBox="0 0 24 24"><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 9.9-1"/></svg><span>${esc(t("auth.admin"))}</span>`;
  }
}

function _ensureAuthModal() {
  let backdrop = $("samp-auth-backdrop");
  if (backdrop) return backdrop;
  backdrop = document.createElement("div");
  backdrop.id = "samp-auth-backdrop";
  backdrop.className = "modal-backdrop";
  backdrop.innerHTML = `
    <div class="modal modal-accent" role="dialog" aria-modal="true" style="max-width:380px">
      <div class="modal-head">
        <span id="auth-modal-title"></span>
        <button type="button" class="btn ghost xs" id="auth-modal-close">×</button>
      </div>
      <div class="modal-body auth-modal-grid">
        <div class="auth-section" id="auth-login-sec">
          <input type="password" id="auth-login-pw" class="ctrl" autocomplete="current-password">
          <button type="button" class="btn primary" id="auth-login-submit"></button>
        </div>
        <div class="auth-section" id="auth-logout-sec">
          <button type="button" class="btn" id="auth-logout-submit"></button>
        </div>
        <div class="auth-section" id="auth-cfg-sec">
          <label class="policy-check"><input type="checkbox" id="auth-cfg-enable"><span id="auth-cfg-enable-txt"></span></label>
          <input type="password" id="auth-cfg-new-pw" class="ctrl" autocomplete="new-password">
          <button type="button" class="btn primary" id="auth-cfg-submit"></button>
        </div>
      </div>
    </div>
  `;
  document.body.appendChild(backdrop);
  const close = () => backdrop.classList.remove("open");
  $("auth-modal-close").addEventListener("click", close);
  backdrop.addEventListener("click", (e) => {
    if (e.target === backdrop) close();
  });

  $("auth-login-submit").addEventListener("click", async () => {
    const pw = $("auth-login-pw").value;
    try {
      const res = await api("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password: pw })
      });
      _applyAuthState(res);
      $("auth-login-pw").value = "";
      toast(t("auth.logged_in"), "ok");
      close();
    } catch (err) {
      toast(err.message, "error");
    }
  });

  $("auth-login-pw").addEventListener("keydown", (e) => {
    if (e.key === "Enter") $("auth-login-submit").click();
  });

  $("auth-logout-submit").addEventListener("click", async () => {
    try {
      const res = await api("/api/auth/logout", { method: "POST" });
      _applyAuthState(res);
      toast(t("auth.logged_out"), "ok");
      close();
    } catch (err) {
      toast(err.message, "error");
    }
  });

  $("auth-cfg-submit").addEventListener("click", async () => {
    const enabled = $("auth-cfg-enable").checked;
    const newPw = $("auth-cfg-new-pw").value.trim();
    try {
      const res = await api("/api/auth/config", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled, new_password: newPw || null, read_only_default: true })
      });
      _applyAuthState(res);
      $("auth-cfg-new-pw").value = "";
      toast(t("auth.cfg_saved"), "ok");
      close();
    } catch (err) {
      toast(err.message, "error");
    }
  });

  return backdrop;
}

function openAuthModal() {
  const backdrop = _ensureAuthModal();
  $("auth-modal-title").textContent = t("auth.title");
  $("auth-login-pw").placeholder = t("auth.pw_ph");
  $("auth-login-submit").textContent = t("auth.login_btn");
  $("auth-logout-submit").textContent = t("auth.logout_btn");
  $("auth-cfg-enable-txt").textContent = t("auth.enable_label");
  $("auth-cfg-new-pw").placeholder = t("auth.new_pw_ph");
  $("auth-cfg-submit").textContent = t("auth.save_cfg");
  $("auth-cfg-enable").checked = Boolean(_authState.enabled);

  const isRO = Boolean(_authState.enabled && _authState.read_only);
  const isAdmin = Boolean(_authState.enabled && !_authState.read_only);
  $("auth-login-sec").classList.toggle("hidden", !isRO);
  $("auth-logout-sec").classList.toggle("hidden", !isAdmin);
  $("auth-cfg-sec").classList.toggle("hidden", isRO);

  backdrop.classList.add("open");
  if (isRO) setTimeout(() => $("auth-login-pw")?.focus(), 40);
}

async function initAuthControl() {
  const host = document.querySelector(".portal-right");
  if (host && !$("auth-pill-btn")) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.id = "auth-pill-btn";
    btn.className = "auth-pill";
    btn.addEventListener("click", openAuthModal);
    const controls = host.querySelector(".ui-global-controls");
    if (controls) host.insertBefore(btn, controls);
    else host.appendChild(btn);
  }
  renderAuthPill();
  try {
    const st = await api("/api/auth/status");
    _applyAuthState(st);
  } catch {}
}

/* ===================== HTTP 与全局在途进度条 ===================== */
let _inflight = 0;

function _updateTopProgress() {
  const bar = $("top-progress");
  if (!bar) return;
  bar.classList.toggle("active", _inflight > 0);
}

async function api(url, options = {}) {
  _inflight += 1;
  _updateTopProgress();
  try {
    const response = await fetch(url, options);
    let body = {};
    try {
      body = await response.json();
    } catch {
      body = {};
    }
    if (!response.ok) {
      if (response.status === 401 && body.code === "ADMIN_AUTH_REQUIRED") {
        _applyAuthState({ enabled: true, authenticated: false, read_only: true });
        openAuthModal();
      }
      throw new Error(body.detail || `HTTP ${response.status}`);
    }
    return body;
  } finally {
    _inflight = Math.max(0, _inflight - 1);
    _updateTopProgress();
  }
}

/* ===================== 轻量过滤条件客户端预检（与后端 safe_filter 语法对齐） ===================== */
const _FILTER_CLAUSE_RE =
  /^([A-Za-z_][A-Za-z0-9_]*)\s*(?:(=|==|!=|<>|>=|<=|>|<|contains|not\s+contains|like|not\s+like|~)\s*(.+)|(not\s+)?in\s*\(([^()]+)\)|is\s+(not\s+)?null)$/i;

function validateFilterExpr(expr) {
  const text = String(expr || "").trim();
  if (!text) return true;
  // 先检查全局括号配对（忽略引号内字符）
  let depth = 0;
  let quote = "";
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    if (quote) {
      if (ch === quote) quote = "";
      continue;
    }
    if (ch === "'" || ch === '"') {
      quote = ch;
    } else if (ch === "(") {
      depth += 1;
    } else if (ch === ")") {
      depth -= 1;
      if (depth < 0) return false;
    }
  }
  if (quote || depth !== 0) return false;
  // 按顶层 and / or 切分并检查每条原子子句格式
  const parts = text.split(/\s+(?:and|or)\s+/i);
  for (const raw of parts) {
    let clause = raw.trim();
    while (clause.startsWith("(") && clause.endsWith(")")) {
      clause = clause.slice(1, -1).trim();
    }
    clause = clause.replace(/^\(+/, "").replace(/\)+(?=\s*$)/, (m) => {
      // 保留 in (...) 尾部必需的右括号
      return /\bin\s*\([^)]*$/i.test(clause.slice(0, -m.length)) ? ")" : "";
    }).trim();
    if (!clause) return false;
    if (!_FILTER_CLAUSE_RE.test(clause)) return false;
  }
  return true;
}

let _toastTimer = null;
function toast(message, kind = "info") {
  const node = $("toast");
  if (!node) return;
  node.textContent = message;
  node.className = `toast show ${kind === true || kind === "error" ? "error" : kind === "ok" ? "ok" : ""}`;
  clearTimeout(_toastTimer);
  _toastTimer = setTimeout(() => node.classList.remove("show"), 3200);
}

/* ===================== 高危模态确认弹窗（默认聚焦取消，禁点遮罩误关） ===================== */
function confirmModal({ title, body, confirmText }) {
  return new Promise((resolve) => {
    let backdrop = $("samp-confirm-backdrop");
    if (!backdrop) {
      backdrop = document.createElement("div");
      backdrop.id = "samp-confirm-backdrop";
      backdrop.className = "modal-backdrop";
      backdrop.innerHTML = `
        <div class="modal" role="dialog" aria-modal="true">
          <div class="modal-head" id="samp-confirm-title"></div>
          <div class="modal-body" id="samp-confirm-body"></div>
          <div class="modal-foot">
            <button type="button" class="btn" id="samp-confirm-cancel"></button>
            <button type="button" class="btn danger-solid" id="samp-confirm-ok"></button>
          </div>
        </div>
      `;
      document.body.appendChild(backdrop);
    }
    const titleEl = $("samp-confirm-title");
    const bodyEl = $("samp-confirm-body");
    const cancelBtn = $("samp-confirm-cancel");
    const okBtn = $("samp-confirm-ok");

    titleEl.textContent = title || t("action.confirm");
    bodyEl.textContent = body || "";
    cancelBtn.textContent = t("action.cancel");
    okBtn.textContent = confirmText || t("action.delete");
    backdrop.classList.add("open");

    const cleanup = (answer) => {
      backdrop.classList.remove("open");
      cancelBtn.removeEventListener("click", onCancel);
      okBtn.removeEventListener("click", onOk);
      document.removeEventListener("keydown", onKey);
      resolve(answer);
    };
    const onCancel = () => cleanup(false);
    const onOk = () => cleanup(true);
    const onKey = (event) => {
      if (event.key === "Escape") cleanup(false);
    };
    cancelBtn.addEventListener("click", onCancel);
    okBtn.addEventListener("click", onOk);
    document.addEventListener("keydown", onKey);
    cancelBtn.focus();
  });
}

/* ===================== 时间与数值格式化 ===================== */
function pad2(n) {
  return String(n).padStart(2, "0");
}

function normalizeEpochMs(raw) {
  if (raw === null || raw === undefined || raw === "") return NaN;
  const num = Number(raw);
  if (!Number.isFinite(num) || num <= 0) return NaN;
  if (num >= 1e17) return Math.floor(num / 1e6);
  if (num >= 1e14) return Math.floor(num / 1e3);
  if (num >= 1e11) return Math.trunc(num);
  return Math.trunc(num * 1000);
}

function toLocalDateTimeInput(epochSeconds) {
  const ms = normalizeEpochMs(epochSeconds);
  const date = new Date(ms);
  return `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(date.getDate())}T${pad2(date.getHours())}:${pad2(date.getMinutes())}:${pad2(date.getSeconds())}`;
}

function parseDateTimeInput(value) {
  if (!value) return NaN;
  return Math.floor(new Date(value).getTime() / 1000);
}

function formatTime(epochValue, compact = false, includeMs = false) {
  if (epochValue === null || epochValue === undefined || epochValue === "") return t("empty.dash");
  const rawNum = Number(epochValue);
  const ms = normalizeEpochMs(epochValue);
  const date = new Date(ms);
  if (Number.isNaN(date.getTime())) return t("empty.dash");
  const datePart = `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(date.getDate())}`;
  const showMs = includeMs || (Number.isFinite(rawNum) && rawNum >= 1e11);
  const msPart = showMs ? `.${String(date.getMilliseconds()).padStart(3, "0")}` : "";
  const timePart = `${pad2(date.getHours())}:${pad2(date.getMinutes())}:${pad2(date.getSeconds())}${msPart}`;
  return compact ? `${pad2(date.getMonth() + 1)}-${pad2(date.getDate())} ${timePart}` : `${datePart} ${timePart}`;
}

function formatBytes(bytes) {
  if (bytes === null || bytes === undefined) return t("empty.dash");
  const n = Number(bytes);
  if (!Number.isFinite(n)) return t("empty.dash");
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  if (n < 1024 * 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(2)} MB`;
  return `${(n / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

function formatNumber(val) {
  if (val === null || val === undefined || val === "") return t("empty.dash");
  const num = Number(val);
  if (!Number.isFinite(num)) return String(val);
  if (Number.isInteger(num)) return String(num);
  return Number(num.toFixed(4)).toString();
}

function formatFixedPoint(unit, pt) {
  const mm = pad2(pt?.minute ?? 0);
  const ss = pad2(pt?.second ?? 0);
  if (unit === "hour") return `${mm}:${ss}`;
  const hh = pad2(pt?.hour ?? 0);
  if (unit === "day") return `${hh}:${mm}:${ss}`;
  if (unit === "week") return `${t(`fixed.w${pt?.weekday || 1}`)} ${hh}:${mm}:${ss}`;
  return `${pt?.day || 1}${t("fixed.day_suffix")} ${hh}:${mm}:${ss}`;
}

function formatStartModeSummary(item) {
  const mode = item?.start_mode || "periodic";
  const cfg = item?.schedule_config || {};
  if (mode === "fixed") {
    const unit = cfg.unit || "day";
    const pts = cfg.points || [];
    const unitLabel = t(`fixed.${unit}`);
    const formatted = pts.map((p) => formatFixedPoint(unit, p));
    const head = formatted[0] || t("empty.dash");
    const extra = formatted.length > 1 ? ` +${formatted.length - 1}` : "";
    return {
      mode,
      shortText: `${unitLabel} ${head}${extra}`,
      title: `${unitLabel}: ${formatted.join(", ")}`
    };
  }
  if (mode === "trigger") {
    const src = cfg.source || "builtin";
    const val = cfg.trigger_value ?? "1";
    if (src === "external") {
      const shortText = `${t("mode.trigger")} ${cfg.table || ""}.${cfg.column || ""}=${val}`;
      const title = `${cfg.database || ""}:${cfg.table || ""}.${cfg.column || ""}=${val}${cfg.filter ? ` (${cfg.filter})` : ""}`;
      return { mode, shortText, title };
    }
    return {
      mode,
      shortText: `${t("mode.trigger")} flag=${val}`,
      title: t("trig.api_hint", { name: item?.samp_name || item?.name || "point" })
    };
  }
  const sec = Number(item?.interval_seconds ?? 0);
  const text = sec > 0 ? `${sec}${t("unit.sec")}` : t("state.manual");
  return { mode: "periodic", shortText: text, title: text };
}

function checkedFields(container) {
  return [...container.querySelectorAll("input[type=checkbox]:checked")].map((input) => input.value);
}

function setAllFields(container, checked) {
  container.querySelectorAll("input[type=checkbox]").forEach((input) => {
    input.checked = checked;
  });
  container.dispatchEvent(new Event("change"));
}

function formatFieldTypeTag(rawType) {
  const upper = String(rawType || "").trim().toUpperCase();
  if (!upper) return "";
  if (upper.startsWith("INT")) return "INT";
  if (upper.startsWith("REAL") || upper.startsWith("FLOA") || upper.startsWith("DOUB")) return "REAL";
  if (upper.startsWith("TEXT") || upper.startsWith("CHAR") || upper.startsWith("CLOB") || upper.startsWith("STR")) return "TEXT";
  if (upper.startsWith("NUM") || upper.startsWith("DEC")) return "NUM";
  if (upper.startsWith("BLOB")) return "BLOB";
  return upper.slice(0, 6);
}

function renderFieldChecks(container, fields, checked, fieldTypes = {}, fieldLabels = {}, filterKeyword = "") {
  const kw = (filterKeyword || "").trim().toLowerCase();
  const list = (fields || []).filter((f) => f !== "row_key" && f !== "sample_time");
  if (!list.length) {
    container.innerHTML = `<span class="text-muted">${esc(t("empty.dash"))}</span>`;
    return;
  }
  const checkedSet = new Set(checked || []);
  container.innerHTML = list
    .map((field) => {
      const chn = fieldLabels[field] || "";
      const hidden = kw && !field.toLowerCase().includes(kw) && !chn.toLowerCase().includes(kw);
      const labelHtml = chn ? `<span class="field-chn">${esc(chn)}</span>` : "";
      const typeTag = formatFieldTypeTag(fieldTypes[field]);
      const fType = typeTag ? `<span class="field-type-tag">${esc(typeTag)}</span>` : "";
      return `<label class="field-pill ${hidden ? "hidden" : ""}" title="${esc(chn ? `${field} · ${chn}` : field)}"><input type="checkbox" value="${esc(field)}" ${checkedSet.has(field) ? "checked" : ""}><span>${esc(field)}</span>${labelHtml}${fType}</label>`;
    })
    .join("");
}

window.SAMP = {
  $,
  esc,
  safeRandomUUID,
  safeCopyText,
  t,
  ICONS,
  getLang,
  setLang,
  onLangChange,
  applyI18nToDOM,
  getTheme,
  applyTheme,
  onThemeChange,
  syncAlarmsFromStatus,
  buildThresholdQueryUrl,
  syncSidebarHealthMini,
  initChrome,
  api,
  validateFilterExpr,
  toast,
  confirmModal,
  toLocalDateTimeInput,
  parseDateTimeInput,
  formatTime,
  formatBytes,
  formatNumber,
  formatFixedPoint,
  formatStartModeSummary,
  checkedFields,
  setAllFields,
  renderFieldChecks
};
