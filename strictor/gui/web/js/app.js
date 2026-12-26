/* Strictor Desktop UI — application state, routing, actions and event wiring. */
'use strict';

function defaultOnb() {
  return {
    step: 0, key: '', keyVisible: false, keyChecked: false, keyBusy: false, keyBalance: null, keyError: null,
    days: [0, 1, 2, 3, 4], start: '09:00', end: '18:00', extras: [], weekend: false, weekendStart: '10:00', weekendEnd: '18:00',
    cooldown: 24, starters: { gaming: false, entertainment: false, music: false }, autostart: true, busy: false, error: null,
  };
}

window.S = {
  boot: null, snap: null, screen: 'loading', route: { name: 'overview', params: {} }, routeStack: [],
  clockOffset: 0, toast: null, _toastTimer: null, _restoreScroll: null, _polling: false,
  onb: defaultOnb(), chat: { messages: [], history: [] },
  ui: {
    period: 'today', eventFilter: 'all', chatDraft: '', chatBusy: false,
    challenge: null, quoteDraft: '', quoteError: '', quoteBusy: false,
    modal: null, drawer: null, drawerBusy: false, drawerTimer: null,
    cooldownDraft: null, hoursDraft: null, catDraft: { name: '', kind: 'leisure' }, trustedDraft: '',
    maskedKey: null, keyForm: { open: false, value: '', busy: false, error: null }, keyCheckBusy: false,
    configData: null, configDraft: {}, configAll: false, cfgBusy: false,
    diag: null, diagBusy: false, aboutData: null, updateResult: null, updateBusy: false, updateInstalling: false,
    installBusy: false, installDone: null, installError: null, installAutostart: true,
    _drawerSeq: 0,
  },
};

async function call(name, ...args) {
  if (!window.pywebview || !window.pywebview.api || typeof window.pywebview.api[name] !== 'function') {
    throw new Error('Мост интерфейса ещё не готов');
  }
  return await window.pywebview.api[name](...args);
}
function errText(res, fallback = 'Не удалось выполнить действие') {
  if (res && res.error) return res.error.user || res.error.message || fallback;
  return fallback;
}
function loadingHtml(text) {
  return `<div class="loading-screen"><div class="loading-box"><div class="spinner"></div><div>${esc(text || 'Загружаем…')}</div></div></div>`;
}
function reportError(message, source, line, col) {
  try { call('client_log', 'error', String(message), String(source || ''), Number(line || 0), Number(col || 0)).catch(() => {}); } catch (e) { /* noop */ }
}
window.addEventListener('error', ev => reportError(ev.message, ev.filename, ev.lineno, ev.colno));
window.addEventListener('unhandledrejection', ev => reportError('unhandledrejection: ' + (ev.reason && (ev.reason.stack || ev.reason.message || ev.reason)), '', 0, 0));

/* ---------------------------------------------------------------- toast */
function showToast(text, tone = '', ms = 3600) {
  S.toast = { text, tone };
  if (S._toastTimer) clearTimeout(S._toastTimer);
  S._toastTimer = setTimeout(() => { S.toast = null; renderOverlayRoot(); }, ms);
  renderOverlayRoot();
}

/* ---------------------------------------------------------------- render */
function overlayOpen() { return !!(S.ui.challenge || S.ui.drawer || S.ui.modal); }
function renderRoute(r) {
  switch (r.name) {
    case 'overview': return overviewScreen();
    case 'chat': return chatScreen();
    case 'rules': return rulesScreen();
    case 'rule': return ruleScreen(r.params.category);
    case 'hours': return hoursScreen();
    case 'cooldown': return cooldownScreen();
    case 'categories': return categoriesScreen();
    case 'trusted': return trustedScreen();
    case 'pending': return pendingScreen();
    case 'mode': return modeScreen();
    case 'stats': return statsScreen();
    case 'events': return eventsScreen();
    case 'more': return moreScreen();
    case 'apikey': return apikeyScreen();
    case 'config': return configScreen();
    case 'diagnostics': return diagScreen();
    case 'about': return aboutScreen();
    default: return overviewScreen();
  }
}
function render() {
  const app = document.getElementById('app');
  if (!app) return;
  if (!S.boot) { app.innerHTML = loadingHtml('Запускаем Strictor…'); return; }
  if (S.screen === 'integrity') { app.innerHTML = renderIntegrity(S.boot.integrity_error || (S.snap && S.snap.integrity_error)); renderOverlayRoot(); return; }
  if (S.screen === 'install') { app.innerHTML = renderInstall(); renderOverlayRoot(); return; }
  if (S.screen === 'onboarding') { app.innerHTML = renderOnboarding(); renderOverlayRoot(); afterOnbRender(); return; }
  if (!S.snap) { app.innerHTML = loadingHtml('Читаем состояние Стража…'); return; }
  const r = S.route;
  const content = renderRoute(r);
  const active = sidebarActive(r);
  const isFill = r.name === 'chat';
  app.innerHTML = `${shellTitlebar()}<div class="workspace">${sidebar(active)}<main class="main"><div class="main-glow"></div><div class="main-scroll ${isFill ? 'fill' : ''}" id="main-scroll">${content}</div></main></div>`;
  renderOverlayRoot();
  const ms = document.getElementById('main-scroll');
  if (isFill) { scrollChat(false); const ci = document.getElementById('chat-input'); if (ci) autosizeChatInput(ci); }
  else if (S._restoreScroll != null && ms) { ms.scrollTop = S._restoreScroll; S._restoreScroll = null; }
  tickTimers();
}
function scrollChat(smooth) {
  const f = document.getElementById('chat-feed');
  if (f) f.scrollTop = f.scrollHeight;
}
function afterOnbRender() {
  const focusId = S._onbFocus;
  S._onbFocus = null;
  if (!focusId) return;
  const el = document.getElementById(focusId);
  if (el) { el.focus(); try { el.setSelectionRange(el.value.length, el.value.length); } catch (e) { /* noop */ } }
}

/* ---------------------------------------------------------------- routing */
const PARENT = { rule: 'rules', hours: 'rules', cooldown: 'rules', categories: 'rules', trusted: 'rules', pending: 'rules', events: 'more', mode: 'more', apikey: 'more', config: 'more', diagnostics: 'more', about: 'more' };
function clearTransient() {
  S.ui.modal = null; S.ui.drawer = null; S.ui.drawerBusy = false; S.ui.challenge = null;
  S.ui.quoteDraft = ''; S.ui.quoteError = ''; S.ui.quoteBusy = false;
}
function prepareRoute(name, params = {}) {
  if (name === 'hours') {
    const base = JSON.parse(JSON.stringify((pol().protected_hours || [])));
    S.ui.hoursDraft = base.length ? base : [{ days: [0, 1, 2, 3, 4], start: '09:00', end: '18:00' }];
    S.ui._hoursHash = JSON.stringify(base);
  } else if (name === 'cooldown') {
    S.ui.cooldownDraft = Number((((cfg().cooldowns) || {}).hours ?? 24));
  } else if (name === 'categories') {
    S.ui.catDraft = { name: '', kind: 'leisure' };
  } else if (name === 'trusted') {
    S.ui.trustedDraft = '';
  } else if (name === 'stats') {
    if (params.period) S.ui.period = params.period;
  } else if (name === 'config') {
    S.ui.configDraft = {}; S.ui.configAll = false; S.ui.configData = null;
  } else if (name === 'apikey') {
    S.ui.keyForm = { open: false, value: '', busy: false, error: null }; S.ui.maskedKey = null; S.ui.keyCheckBusy = false;
  } else if (name === 'diagnostics') {
    S.ui.diag = null;
  } else if (name === 'about') {
    S.ui.aboutData = null; S.ui.updateResult = null; S.ui.updateInstalling = false;
  }
}
function go(name, params = {}, opts = {}) {
  if (!opts.keepStack && S.route && (S.route.name !== name || JSON.stringify(S.route.params) !== JSON.stringify(params))) {
    S.routeStack.push({ name: S.route.name, params: S.route.params || {} });
    if (S.routeStack.length > 40) S.routeStack.shift();
  }
  if (opts.resetStack) S.routeStack = [];
  clearTransient();
  S.route = { name, params: params || {} };
  prepareRoute(name, params || {});
  render();
  loadRouteData(name);
}
async function loadRouteData(name) {
  const routeAt = S.route.name + ':' + JSON.stringify(S.route.params || {});
  if (name === 'apikey') {
    try { const r = await call('get_masked_key'); if (S.route.name === 'apikey') { S.ui.maskedKey = r.masked || '—'; render(); } } catch (e) { /* noop */ }
  } else if (name === 'config') {
    try { const r = await call('get_config_data'); if (S.route.name === 'config') { S.ui.configData = r.ok ? r : { fields: [], raw: '' }; render(); } } catch (e) { S.ui.configData = { fields: [], raw: '' }; render(); }
  } else if (name === 'diagnostics') {
    try { const r = await call('get_diagnostics', false); if (S.route.name === 'diagnostics') { S.ui.diag = r.ok ? r : null; render(); } } catch (e) { if (S.route.name === 'diagnostics') { S.ui.diag = null; render(); } }
  } else if (name === 'about') {
    try { const r = await call('get_about'); if (S.route.name === 'about') { S.ui.aboutData = r.ok ? r : null; render(); } } catch (e) { /* noop */ }
  }
}
function goBack() {
  clearTransient();
  const prev = S.routeStack.pop();
  if (prev) {
    S.route = prev; prepareRoute(prev.name, prev.params || {}); render(); loadRouteData(prev.name);
  } else {
    const target = PARENT[S.route.name] || 'overview';
    S.route = { name: target, params: {} }; prepareRoute(target, {}); render(); loadRouteData(target);
  }
}

/* ---------------------------------------------------------------- snapshot */
async function refreshSnapshot(triggerBalance) {
  try {
    const res = await call('get_snapshot');
    if (!res || res.ok === false) return false;
    if (res.configured === false && res.state === 'integrity') {
      S.boot.state = 'integrity'; S.boot.integrity_error = res.integrity_error || S.boot.integrity_error; S.screen = 'integrity'; return false;
    }
    if (res.configured === false && (res.state === 'fresh' || res.configured === false && !res.status)) {
      if (S.screen !== 'onboarding') { S.screen = 'onboarding'; S.onb = defaultOnb(); S.boot.state = 'fresh'; }
      return false;
    }
    if (!res.status) return false;
    S.snap = res;
    S.clockOffset = Number(res.now_ts || Date.now() / 1000) - Date.now() / 1000;
    if (S.screen !== 'app') S.screen = 'app';
    return true;
  } catch (e) {
    reportError('snapshot failed: ' + (e && e.message ? e.message : e));
    return false;
  }
}
async function pollSnapshot() {
  if (!S.boot || S.boot.state !== 'configured' || S.screen !== 'app') return;
  if (overlayOpen()) return;
  const ae = document.activeElement;
  if (ae && ['INPUT', 'TEXTAREA', 'SELECT'].includes(ae.tagName)) return;
  if (['config', 'hours', 'cooldown', 'categories', 'trusted', 'apikey'].includes(S.route.name)) {
    // keep drafts; only refresh silently
    const ok = await refreshSnapshot(false); return;
  }
  const ms = document.getElementById('main-scroll'); const st_ = ms ? ms.scrollTop : null;
  const ok = await refreshSnapshot(false);
  if (ok) { S._restoreScroll = st_; render(); }
}

/* ---------------------------------------------------------------- timers */
let zeroRefreshScheduled = false;
function scheduleZeroRefresh() {
  if (zeroRefreshScheduled) return; zeroRefreshScheduled = true;
  setTimeout(async () => {
    zeroRefreshScheduled = false;
    await refreshSnapshot(true);
    if (!overlayOpen()) { const ms = document.getElementById('main-scroll'); const st_ = ms ? ms.scrollTop : null; S._restoreScroll = st_; render(); }
  }, 600);
}
function tickTimers() {
  const now = nowTs();
  document.querySelectorAll('[data-timer-target]').forEach(el => {
    const target = Number(el.dataset.timerTarget || 0); const rem = Math.max(0, target - now);
    const txt = rem > 0 ? fmtClock(rem) : (el.dataset.done || '00:00:00');
    if (el.textContent !== txt) el.textContent = txt;
    if (rem <= 0 && !el.dataset.fired) { el.dataset.fired = '1'; scheduleZeroRefresh(); }
  });
  const p = pendingOf();
  if (p) {
    const rem = Math.max(0, Number(p.not_before_ts) - now);
    const sub = document.querySelector('[data-pending-sub]');
    if (sub && !p.can_confirm) sub.textContent = `До подтверждения ${fmtClock(rem)} · ${fmtDateShort(p.not_before_ts)}`;
  }
  // auto-refresh pending state when cooldown hits zero
  if (p && !p.can_confirm && Number(p.not_before_ts) - now <= 0) scheduleZeroRefresh();
}

/* ---------------------------------------------------------------- shared flows */
function openChallenge(ch) {
  S.ui.challenge = ch; S.ui.quoteDraft = ''; S.ui.quoteError = ''; S.ui.quoteBusy = false;
  S.ui.modal = null; S.ui.drawer = null; S.ui.drawerBusy = false;
  renderOverlayRoot();
  setTimeout(() => { const el = document.getElementById('quote-input'); if (el) el.focus(); }, 60);
}
function closeChallenge() {
  S.ui.challenge = null; S.ui.quoteDraft = ''; S.ui.quoteError = ''; S.ui.quoteBusy = false;
  renderOverlayRoot();
}
async function handleMutationResponse(res, opts = {}) {
  if (res && res.needs_quote && res.challenge) { S.ui.modal = null; openChallenge(res.challenge); return { needs_quote: true }; }
  if (!res || !res.ok) { showToast(errText(res), 'error', 4600); return res; }
  const r = res.result || {};
  await onMutationResult(r, opts);
  return res;
}
async function onMutationResult(r, opts = {}) {
  const outcome = r.outcome || '';
  await refreshSnapshot(true);
  if (outcome === 'pending') {
    if (opts.resetDraft) resetDraftForRoute(opts.resetDraft);
    showToast(r.summary ? `Отложено: ${r.summary}` : 'Изменение отложено до подтверждения', 'warn', 4200);
    if (opts.goPending !== false) go('pending');
    else render();
  } else if (outcome === 'applied') {
    if (opts.resetDraft) resetDraftForRoute(opts.resetDraft);
    if (opts.appliedModal) { S.ui.modal = { type: 'applied', result: r }; render(); renderOverlayRoot(); }
    else { showToast(r.summary ? `Применено: ${r.summary}` : 'Изменение применено', '', 3600); render(); }
  } else if (outcome === 'cancelled') {
    showToast('Отложенное изменение отменено', '', 3200); render();
  } else if (outcome === 'noop') {
    showToast(r.summary || 'Изменений нет', '', 2800);
    if (opts.resetDraft) resetDraftForRoute(opts.resetDraft);
    if (opts.appliedModal) { S.ui.modal = { type: 'applied', result: r }; render(); renderOverlayRoot(); } else render();
  } else {
    if (opts.message) showToast(opts.message, '', 3200);
    render();
  }
}
function resetDraftForRoute(routeName) {
  if (routeName === 'hours') { S.ui.hoursDraft = null; if (S.route.name === 'hours') prepareRoute('hours'); }
  else if (routeName === 'cooldown') { S.ui.cooldownDraft = null; if (S.route.name === 'cooldown') prepareRoute('cooldown'); }
  else if (routeName === 'config') { S.ui.configDraft = {}; }
  else if (routeName === 'trusted') { S.ui.trustedDraft = ''; }
  else if (routeName === 'categories') { S.ui.catDraft = { name: '', kind: 'leisure' }; }
}
async function applyOps(ops, summary, opts = {}) {
  const res = await call('apply_ops', ops, summary);
  return await handleMutationResponse(res, opts);
}

/* ---------------------------------------------------------------- onboarding */
function syncOnbKeyButton() {
  const busy = !!S.onb.keyBusy; const has = !!String(S.onb.key || '').trim();
  const b = document.querySelector('[data-action="onb-next"]');
  if (b) b.disabled = !has || busy;
  const c = document.querySelector('[data-action="onb-key-check"]');
  if (c) c.disabled = !has || busy;
}
async function onbCheckKey() {
  const key = (S.onb.key || '').trim();
  if (!key || S.onb.keyBusy) return false;
  S.onb.keyBusy = true; S.onb.keyError = null; render();
  const res = await call('setup_check_key', key);
  S.onb.keyBusy = false;
  if (res && res.ok) { S.onb.keyChecked = true; S.onb.keyBalance = res; S.onb.keyError = null; }
  else { S.onb.keyChecked = false; S.onb.keyBalance = null; S.onb.keyError = errText(res, 'Не удалось проверить ключ'); }
  S._onbFocus = 'onb-key-input'; render();
  return !!(res && res.ok);
}
function validTime(t) { return /^([01]\d|2[0-3]):[0-5]\d$/.test(String(t || '').trim()); }
async function onbFinish(later) {
  const o = S.onb;
  if (o.busy) return;
  const sched = later ? [] : onbSchedule();
  if (!later) {
    for (const iv of sched) {
      if (!validTime(iv.start) || !validTime(iv.end) || iv.start === iv.end) { showToast('Проверьте интервалы: формат ЧЧ:ММ, начало и конец не должны совпадать.', 'error', 4600); return; }
    }
  }
  if (!later) { /* nothing */ }
  o.busy = true; o.error = null; render();
  const payload = { api_key: o.key.trim(), key_checked: !!o.keyChecked, schedule: sched, cooldown_hours: Number(o.cooldown), starters: later ? {} : { ...o.starters }, autostart: !!o.autostart };
  const res = await call('setup_finish', payload);
  o.busy = false;
  if (!res || !res.ok) { o.error = errText(res, 'Не удалось сохранить настройки'); showToast(o.error, 'error', 4600); render(); return; }
  S.boot.state = 'configured';
  S.screen = 'app'; S.route = { name: 'overview', params: {} }; S.routeStack = [];
  await refreshSnapshot(true);
  render(); startPolling();
  showToast('Strictor запущен в мягком режиме. Строгий режим можно включить позже.', '', 4200);
}

/* ---------------------------------------------------------------- chat */
async function sendChat(rawText) {
  const text = String(rawText != null ? rawText : (S.ui.chatDraft || '')).trim();
  if (!text || S.ui.chatBusy) return;
  if (S.route.name !== 'chat') { S.ui.chatDraft = ''; go('chat'); }
  S.ui.chatDraft = ''; S.ui.chatBusy = true;
  S.chat.messages.push({ role: 'user', text });
  render(); scrollChat(true);
  let res;
  try { res = await call('chat_send', text, S.chat.history); }
  catch (e) { res = { ok: false, error: { user: 'Ошибка связи с интерфейсом: ' + (e && e.message ? e.message : e) } }; }
  S.ui.chatBusy = false;
  if (!res || !res.ok) {
    S.chat.messages.push({ role: 'guardian', text: errText(res, 'Страж не смог ответить.') });
    if (S.route.name === 'chat') { render(); scrollChat(true); } else render();
    return;
  }
  if (res.needs_quote && res.challenge) {
    S.chat.messages.push({ role: 'guardian', text: 'Чтобы применить изменение, подтвердите его в окне подтверждения.' });
    if (res.challenge.kind === 'pending_confirm') { S.route.name = 'pending'; S.route.params = {}; }
    openChallenge(res.challenge);
    render();
    return;
  }
  const r = res.result || {};
  const reply = r.reply || res.reply || '…';
  S.chat.messages.push({ role: 'guardian', text: reply, result: r });
  if (r.used_ai !== false) {
    S.chat.history.push({ role: 'user', content: text });
    S.chat.history.push({ role: 'assistant', content: reply });
    if (S.chat.history.length > 24) S.chat.history = S.chat.history.slice(-24);
  }
  await refreshSnapshot(true);
  if (S.route.name !== 'chat') { S._restoreScroll = null; render(); } else { render(); scrollChat(true); }
}

/* ---------------------------------------------------------------- drawers */
function openAllowanceDrawer(category, param) {
  const a = (pol().allowances || {})[category] || null;
  const isNew = !a;
  const orig = a ? {
    daily_minutes: Number(a.daily_minutes), weekly_minutes: a.weekly_minutes ?? null, session_minutes: a.session_minutes ?? null,
    max_days_per_week: a.max_days_per_week ?? null, rest_days_between: a.rest_days_between ?? 0,
    allowed_days: a.allowed_days == null ? null : [...a.allowed_days], window: a.window ? { ...a.window } : null, note: a.note || '',
  } : { daily_minutes: 60, weekly_minutes: null, session_minutes: null, max_days_per_week: null, rest_days_between: 0, allowed_days: null, window: null, note: '' };
  S.ui.drawer = { type: 'allowance', category, isNew, orig: isNew ? null : JSON.parse(JSON.stringify(orig)), values: JSON.parse(JSON.stringify(orig)), preview: null, no_change_text: 'Значения не изменились.' };
  S.ui.drawerBusy = false; S.ui.modal = null;
  renderOverlayRoot(); refreshDrawerPreview();
}
function openDenyDrawer(prefillCategory) {
  S.ui.drawer = { type: 'deny', values: { category: prefillCategory || 'any_leisure', text: '', content_hint: '', days: null, window: null }, preview: null, no_change_text: 'Заполните текст правила.' };
  S.ui.drawerBusy = false; S.ui.modal = null;
  renderOverlayRoot();
  setTimeout(() => { const el = document.querySelector('[data-deny-field="text"]'); if (el) el.focus(); }, 60);
}
function intOrNull(v) { if (v === '' || v == null) return null; const n = parseInt(v, 10); return Number.isFinite(n) ? n : null; }
function buildAllowanceOp(dr) {
  const v = dr.values; const daily = parseInt(v.daily_minutes, 10);
  if (!Number.isFinite(daily) || daily < 1) return { error: 'Дневной лимит должен быть целым числом от 1 до 1440 минут.' };
  const op = { op: 'set_allowance', category: dr.category, daily_minutes: daily, weekly_minutes: intOrNull(v.weekly_minutes), session_minutes: intOrNull(v.session_minutes), max_days_per_week: intOrNull(v.max_days_per_week), rest_days_between: Number.isFinite(parseInt(v.rest_days_between, 10)) ? parseInt(v.rest_days_between, 10) : 0, allowed_days: v.allowed_days, window: v.window && (v.window.start || v.window.end) ? { start: String(v.window.start || '').trim(), end: String(v.window.end || '').trim() } : null, note: String(v.note || '').trim() };
  return { op };
}
function buildDenyOp(dr) {
  const v = dr.values; const text = String(v.text || '').trim();
  if (!text) return { error: 'Введите текст правила-запрета.' };
  return { op: { op: 'add_deny', category: v.category || 'any_leisure', days: v.days, window: v.window && (v.window.start || v.window.end) ? { start: String(v.window.start || '').trim(), end: String(v.window.end || '').trim() } : null, content_hint: String(v.content_hint || '').trim(), text } };
}
function scheduleDrawerPreview() {
  if (!S.ui.drawer) return;
  if (S.ui.drawerTimer) clearTimeout(S.ui.drawerTimer);
  S.ui.drawerTimer = setTimeout(refreshDrawerPreview, 140);
}
async function refreshDrawerPreview() {
  const dr = S.ui.drawer; if (!dr) return;
  const seq = ++S.ui._drawerSeq;
  let ops = [], localErr = null;
  if (dr.type === 'allowance') { const b = buildAllowanceOp(dr); if (b.error) localErr = b.error; else ops = [b.op]; }
  else if (dr.type === 'deny') { const b = buildDenyOp(dr); if (b.error) localErr = b.error; else ops = [b.op]; }
  let pv;
  if (localErr) pv = { valid: false, issues: [localErr], effect_lines: [], has_changes: false, requires_cooling: false, cooldown_hours: 0 };
  else {
    try { pv = await call('preview_ops', ops); } catch (e) { pv = { valid: false, issues: ['Не удалось проверить изменение: ' + (e && e.message ? e.message : e)], effect_lines: [], has_changes: false }; }
    if (dr.type === 'deny' && pv.valid) { pv.has_changes = true; if (!pv.effect_lines || !pv.effect_lines.length) pv.effect_lines = [`Правило-запрет будет добавлено: «${String(dr.values.text || '').trim().slice(0, 80)}»`]; }
  }
  if (seq !== S.ui._drawerSeq || S.ui.drawer !== dr) return;
  dr.preview = pv;
  const box = document.getElementById('drawer-preview');
  if (box) box.innerHTML = drawerPreviewHtml();
  updateDrawerFooter();
}
function updateDrawerFooter() {
  const b = document.querySelector('[data-action="drawer-save"]'); if (!b) return;
  const pv = S.ui.drawer && S.ui.drawer.preview;
  b.disabled = !!S.ui.drawerBusy || !!(pv && !pv.valid);
  const span = b.querySelector('span'); if (span) span.textContent = drawerLabel();
}
function syncDrawerDailyUi() {
  const dr = S.ui.drawer; if (!dr || dr.type !== 'allowance') return;
  const daily = clamp(parseInt(dr.values.daily_minutes, 10) || 0, 0, 1440);
  const sv = clamp(daily, 30, 240); const frac = (sv - 30) / 210;
  const big = document.getElementById('dr-big'); if (big) big.textContent = String(daily);
  const fill = document.getElementById('dr-slider-fill'); if (fill) fill.style.width = (frac * 100) + '%';
  const thumb = document.getElementById('dr-slider-thumb'); if (thumb) thumb.style.left = (frac * 100) + '%';
  const sl = document.querySelector('[data-dr-slider]'); if (sl) sl.value = String(sv);
  const num = document.querySelector('[data-dr-num="daily_minutes"]'); if (num && document.activeElement !== num) num.value = String(daily);
}
async function saveDrawer() {
  const dr = S.ui.drawer; if (!dr || S.ui.drawerBusy) return;
  const b = dr.type === 'allowance' ? buildAllowanceOp(dr) : buildDenyOp(dr);
  if (b.error) { showToast(b.error, 'error', 3800); return; }
  if (dr.preview && !dr.preview.valid) { showToast((dr.preview.issues || ['Проверьте параметры'])[0], 'error', 4200); return; }
  S.ui.drawerBusy = true; updateDrawerFooter();
  const drName = (catById(dr.category) || {}).name || dr.category;
  const summary = dr.type === 'allowance' ? `Правило «${drName}»: ${dr.values.daily_minutes} мин/день` : `Запрет: ${String(dr.values.text || '').trim().slice(0, 60)}`;
  let res;
  try { res = await call('apply_ops', [b.op], summary); } catch (e) { res = { ok: false, error: { user: 'Ошибка: ' + (e && e.message ? e.message : e) } }; }
  S.ui.drawerBusy = false;
  if (res && res.needs_quote && res.challenge) { S.ui.drawer = null; openChallenge(res.challenge); return; }
  if (!res || !res.ok) { showToast(errText(res), 'error', 4400); updateDrawerFooter(); return; }
  const r = res.result || {};
  S.ui.drawer = null;
  await refreshSnapshot(true);
  if (r.outcome === 'pending') { showToast(r.summary ? `Отложено: ${r.summary}` : 'Изменение отложено', 'warn', 4000); go('pending'); return; }
  if (r.outcome === 'noop') { showToast(r.summary || 'Значения не изменились', '', 2600); render(); return; }
  showToast(r.summary ? `Применено: ${r.summary}` : 'Изменение применено', '', 3400);
  if (S.route.name === 'hours') prepareRoute('hours');
  render();
}

/* ---------------------------------------------------------------- extra loaders/actions */
async function loadDiagnostics(force) {
  S.ui.diagBusy = true; if (S.route.name === 'diagnostics' && S.ui.diag) render();
  try { const r = await call('get_diagnostics', !!force); if (S.route.name === 'diagnostics') { S.ui.diag = r.ok ? r : S.ui.diag; } }
  catch (e) { showToast('Не удалось получить диагностику: ' + (e && e.message ? e.message : e), 'error', 4200); }
  S.ui.diagBusy = false;
  if (S.route.name === 'diagnostics') render();
}
async function runKeyCheck() {
  if (S.ui.keyCheckBusy) return;
  S.ui.keyCheckBusy = true; if (S.route.name === 'apikey') render();
  const res = await call('check_key');
  S.ui.keyCheckBusy = false;
  await refreshSnapshot(true);
  if (res && res.ok) showToast(`Ключ действителен. Баланс: ${res.balance_text}`, '', 3600);
  else showToast(errText(res, 'Не удалось проверить ключ'), 'error', 4600);
  if (S.route.name === 'apikey') render(); else render();
}
function cfgDraftValue(f) { return Object.prototype.hasOwnProperty.call(S.ui.configDraft || {}, f.key) ? S.ui.configDraft[f.key] : f.value; }
function cfgChanges() {
  const fields = (S.ui.configData && S.ui.configData.fields) || [];
  const out = {};
  for (const f of fields) {
    if (!Object.prototype.hasOwnProperty.call(S.ui.configDraft || {}, f.key)) continue;
    const v = S.ui.configDraft[f.key];
    if (String(v) !== String(f.value)) out[f.key] = v;
  }
  return out;
}
async function applyConfigFromDraft() {
  const changes = cfgChanges(); const keys = Object.keys(changes);
  if (!keys.length) { showToast('Изменений нет', '', 2400); return; }
  if (S.ui.cfgBusy) return;
  S.ui.cfgBusy = true; render();
  let prev;
  try { prev = await call('preview_config_changes', changes); } catch (e) { prev = { ok: false, error: { user: 'Ошибка: ' + (e && e.message ? e.message : e) } }; }
  if (!prev || !prev.ok) { S.ui.cfgBusy = false; showToast(errText(prev), 'error', 4400); render(); return; }
  if (!prev.valid) { S.ui.cfgBusy = false; showToast((prev.issues || ['Некорректные значения']).join('; '), 'error', 5000); render(); return; }
  const fields = (S.ui.configData && S.ui.configData.fields) || [];
  const labels = keys.map(k => (fields.find(f => f.key === k) || {}).label || k);
  const summary = 'Конфигурация: ' + labels.slice(0, 3).join(', ') + (labels.length > 3 ? ` и ещё ${labels.length - 3}` : '');
  let res;
  try { res = await call('apply_config_changes', changes, summary); } catch (e) { res = { ok: false, error: { user: 'Ошибка: ' + (e && e.message ? e.message : e) } }; }
  S.ui.cfgBusy = false;
  if (res && res.needs_quote && res.challenge) { openChallenge(res.challenge); render(); return; }
  if (!res || !res.ok) { showToast(errText(res), 'error', 4600); render(); return; }
  const r = res.result || {};
  S.ui.configDraft = {};
  await refreshSnapshot(true);
  if (r.outcome === 'pending') { showToast(r.summary ? `Отложено: ${r.summary}` : 'Изменение отложено', 'warn', 4000); go('pending'); return; }
  showToast(r.outcome === 'noop' ? 'Изменений нет' : (r.summary ? `Применено: ${r.summary}` : 'Конфигурация применена'), '', 3600);
  // reload config data
  try { const data = await call('get_config_data'); if (S.route.name === 'config') S.ui.configData = data.ok ? data : S.ui.configData; } catch (e) { /* noop */ }
  render();
}
async function copyText(text, okMsg) {
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) { await navigator.clipboard.writeText(text); showToast(okMsg || 'Скопировано', '', 2400); return; }
  } catch (e) { /* fallback */ }
  try {
    const ta = document.createElement('textarea'); ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0'; document.body.appendChild(ta); ta.focus(); ta.select(); const ok = document.execCommand('copy'); document.body.removeChild(ta); showToast(ok ? (okMsg || 'Скопировано') : 'Не удалось скопировать', ok ? '' : 'error', 2400);
  } catch (e) { showToast('Не удалось скопировать', 'error', 2600); }
}
function diagReportText(d) {
  const lines = [`Strictor Desktop ${S.boot.version} · диагностика ${new Date().toLocaleString('ru-RU')}`, `Каталог данных: ${S.boot.data_dir}`, `Сводка: ${d.summary.label} (${d.summary.ok} из ${d.summary.total})`, ''];
  for (const c of d.checks || []) lines.push(`[${c.status === 'ok' ? 'OK' : c.status === 'warn' ? 'WARN' : c.status === 'error' ? 'FAIL' : '…'}] ${c.title}: ${c.sub}`);
  lines.push('', 'Среда:'); for (const [k, v] of d.env || []) lines.push(`  ${k}: ${v}`);
  return lines.join('\n');
}
/* ---------------------------------------------------------------- event: window resize/maximize */
function setWindowMaximized(max) {
  document.body.classList.toggle('window-maximized', !!max);
}
(function initWindowResize() {
  const root = document.getElementById('window-resize-root');
  if (!root) return;
  let gesture = Date.now();
  let seq = 0;
  root.addEventListener('pointerdown', (e) => {
    if (e.button !== 0 || !e.target || !e.target.closest) return;
    const handle = e.target.closest('.win-resize');
    if (!handle) return;
    e.preventDefault();
    const g = ++gesture;
    const direction = handle.dataset.resize || '';
    const startX = Number(e.screenX || 0);
    const startY = Number(e.screenY || 0);
    let lastX = startX, lastY = startY;
    let finished = false;
    const pid = e.pointerId;
    try { handle.setPointerCapture(pid); } catch (_) { /* noop */ }
    const end = (ev) => {
      if (finished) return;
      if (ev && ev.pointerId !== undefined && ev.pointerId !== pid) return;
      finished = true;
      handle.removeEventListener('pointermove', onMove);
      handle.removeEventListener('pointerup', end);
      handle.removeEventListener('pointercancel', end);
      handle.removeEventListener('lostpointercapture', end);
      call('win_resize_end').catch(() => {});
    };
    const onMove = (ev) => {
      if (ev.pointerId !== pid) return;
      const x = Number(ev.screenX || 0);
      const y = Number(ev.screenY || 0);
      if (x === lastX && y === lastY) return;
      lastX = x; lastY = y;
      call('win_resize_move', g, ++seq, direction, startX, startY, x, y).catch(() => {});
    };
    handle.addEventListener('pointermove', onMove);
    handle.addEventListener('pointerup', end);
    handle.addEventListener('pointercancel', end);
    handle.addEventListener('lostpointercapture', end);
  });
})();
let titlebarPress = null;
document.addEventListener('mousedown', (e) => {
  if (e.button === 0 && e.target && e.target.closest && e.target.closest('.pywebview-drag-region')) {
    titlebarPress = { x: Number(e.screenX || 0), y: Number(e.screenY || 0) };
  }
});
document.addEventListener('mousemove', (e) => {
  if (!titlebarPress) return;
  if (Math.abs(Number(e.screenX || 0) - titlebarPress.x) + Math.abs(Number(e.screenY || 0) - titlebarPress.y) > 3) {
    setWindowMaximized(false);
    titlebarPress = null;
  }
});
document.addEventListener('mouseup', () => { titlebarPress = null; });
/* ---------------------------------------------------------------- event: click */
document.addEventListener('dblclick', (e) => {
  if (e.target && e.target.closest && e.target.closest('.titlebar-drag')) {
    call('win_toggle_max').then((r) => { if (r && r.ok) setWindowMaximized(r.maximized); }).catch(() => {});
  }
});
document.addEventListener('click', async (e) => {
  const el = e.target.closest('[data-action]');
  if (!el) return;
  const action = el.dataset.action;
  if (action === 'modal-scrim' && e.target !== el) return;
  if (action === 'drawer-scrim' && e.target !== el) return;
  if (action === 'tb-dblclick') return;
  if (action === 'toast-close') { S.toast = null; if (S._toastTimer) clearTimeout(S._toastTimer); renderOverlayRoot(); return; }
  try {
    await handleAction(action, el, e);
  } catch (err) {
    reportError('action ' + action + ' failed: ' + (err && err.stack ? err.stack : err), '', 0, 0);
    showToast('Ошибка интерфейса: ' + (err && err.message ? err.message : err), 'error', 5000);
  }
});

async function handleAction(action, el, e) {
  const d = el.dataset;
  switch (action) {
    /* window */
    case 'win-min': await call('win_minimize'); return;
    case 'win-max': { const r = await call('win_toggle_max'); if (r && r.ok) setWindowMaximized(r.maximized); return; }
    case 'win-close': await call('win_close'); return;
    case 'tray-min': {
      const tray = S.snap && S.snap.platform && S.snap.platform.tray;
      if (tray) await call('win_close'); else showToast('Трей недоступен в этом запуске — окно останется открытым. Выйти можно через «Выйти из интерфейса».', 'warn', 4600);
      return;
    }
    /* navigation */
    case 'nav': {
      const route = d.route; const params = {}; if (d.category) params.category = d.category;
      if (route === 'validate') return;
      go(route, params); return;
    }
    case 'back': goBack(); return;
    /* modal */
    case 'modal-close': S.ui.modal = null; renderOverlayRoot(); return;
    case 'modal-scrim': S.ui.modal = null; renderOverlayRoot(); return;
    case 'modal-confirm': await handleModalConfirm(d.kind, el); return;
    /* quote */
    case 'quote-cancel': {
      const ch = S.ui.challenge;
      if (ch && !S.ui.quoteBusy) { try { await call('quote_cancel', ch.id); } catch (err) { /* noop */ } closeChallenge(); }
      return;
    }
    case 'quote-submit': await submitQuote(); return;
    /* onboarding */
    case 'onb-start': S.onb.step = 1; S._onbFocus = 'onb-key-input'; render(); return;
    case 'onb-back': if (S.onb.step > 0) { S.onb.step -= 1; render(); } return;
    case 'onb-key-toggle': S.onb.keyVisible = !S.onb.keyVisible; S._onbFocus = 'onb-key-input'; render(); return;
    case 'onb-key-check': await onbCheckKey(); return;
    case 'onb-day': { const i = Number(d.day); const arr = S.onb.days; const pos = arr.indexOf(i); if (pos >= 0) arr.splice(pos, 1); else { arr.push(i); arr.sort((a, b) => a - b); } render(); return; }
    case 'onb-weekend': S.onb.weekend = !S.onb.weekend; render(); return;
    case 'onb-extra-add': (S.onb.extras = S.onb.extras || []).push({ days: [5, 6], start: '10:00', end: '18:00' }); render(); return;
    case 'onb-extra-del': S.onb.extras.splice(Number(d.idx), 1); render(); return;
    case 'onb-cd-dec': S.onb.cooldown = clamp(Number(S.onb.cooldown) - 1, 0, 720); render(); return;
    case 'onb-cd-inc': S.onb.cooldown = clamp(Number(S.onb.cooldown) + 1, 0, 720); render(); return;
    case 'onb-cd-set': S.onb.cooldown = clamp(Number(d.value), 0, 720); render(); return;
    case 'onb-starter': { const id = d.starter; S.onb.starters[id] = !S.onb.starters[id]; render(); return; }
    case 'onb-autostart': S.onb.autostart = !S.onb.autostart; render(); return;
    /* installer */
    case 'install-toggle-autostart': S.ui.installAutostart = !S.ui.installAutostart; render(); return;
    case 'install-run': {
      if (S.ui.installBusy) return;
      S.ui.installBusy = true; S.ui.installError = null; render();
      let res;
      try { res = await call('install_app', !!S.ui.installAutostart); }
      catch (err) { res = { ok: false, error: { user: 'Ошибка установки: ' + (err && err.message ? err.message : err) } }; }
      S.ui.installBusy = false;
      if (res && res.ok) {
        S.ui.installDone = res;
        S.boot.platform = Object.assign({}, S.boot.platform || {}, { installed: true, installed_running: false, install_dir: res.install_dir, autostart: res.autostart });
      } else {
        S.ui.installError = errText(res, 'Не удалось установить Strictor');
      }
      render(); return;
    }
    case 'install-launch': await call('install_launch'); return;
    case 'onb-next': {
      const step = S.onb.step;
      if (step === 1) { if (!S.onb.keyChecked) { const ok = await onbCheckKey(); if (!ok) return; } S.onb.step = 2; render(); }
      else if (step === 2) {
        const sched = onbSchedule();
        for (const iv of sched) if (!validTime(iv.start) || !validTime(iv.end) || iv.start === iv.end) { showToast('Проверьте интервалы: формат ЧЧ:ММ, начало и конец не должны совпадать.', 'error', 4600); return; }
        if (!sched.length) { /* allowed: no protected hours */ }
        S.onb.step = 3; render();
      }
      else if (step === 3) { S.onb.step = 4; render(); }
      else if (step === 4) { S.onb.step = 5; render(); }
      return;
    }
    case 'onb-finish': await onbFinish(false); return;
    case 'onb-finish-later': await onbFinish(true); return;
    /* integrity */
    case 'integrity-diag': showToast('Файлы состояния повреждены. Переустановите Strictor с очисткой данных.', 'warn', 5600); return;
    case 'open-data-dir': { const r = await call('open_data_dir'); if (!r || !r.ok) showToast(errText(r, 'Не удалось открыть каталог'), 'error', 3600); return; }
    case 'open-url': { const r = await call('open_url', d.url || ''); if (!r || !r.ok) showToast(errText(r, 'Не удалось открыть ссылку'), 'error', 3600); return; }
    /* overview / mode */
    case 'control-on': await handleMutationResponse(await call('control_on'), {}); return;
    case 'ask-strict': if (effMode() === 'strict') { showToast('Строгий режим уже включён', '', 2400); return; } S.ui.modal = { type: 'enable-strict' }; renderOverlayRoot(); return;
    case 'ask-demo': if (effMode() !== 'strict') { showToast('Мягкий режим уже активен', '', 2400); return; } S.ui.modal = { type: 'exit-strict' }; renderOverlayRoot(); return;
    case 'ask-off': if (effMode() === 'off') { showToast('Контроль уже выключен', '', 2400); return; } S.ui.modal = { type: effMode() === 'strict' ? 'disable-strict' : 'disable-demo' }; renderOverlayRoot(); return;
    case 'mode-toggle': if (st().enabled) { S.ui.modal = { type: effMode() === 'strict' ? 'disable-strict' : 'disable-demo' }; renderOverlayRoot(); } else await handleMutationResponse(await call('control_on'), {}); return;
    case 'monitor-detail': S.ui.modal = { type: 'lastcheck' }; renderOverlayRoot(); return;
    case 'ask-exit': S.ui.modal = { type: 'exit-app' }; renderOverlayRoot(); return;
    /* chat */
    case 'chat-clear': if (S.ui.chatBusy) return; S.chat = { messages: [], history: [] }; S.ui.chatDraft = ''; render(); return;
    case 'chat-prompt': await sendChat(d.text); return;
    case 'chat-send': await sendChat(S.ui.chatDraft); return;
    /* pending */
    case 'pending-confirm': {
      const p = pendingOf(); if (!p) return;
      const res = await call('confirm_pending_request', p.id || '');
      if (res && res.needs_quote && res.challenge) { openChallenge(res.challenge); return; }
      showToast(errText(res, 'Не удалось подготовить подтверждение'), 'error', 4200); return;
    }
    case 'pending-cancel': S.ui.modal = { type: 'cancel-pending' }; renderOverlayRoot(); return;
    /* rules */
    case 'rule-edit-daily': openAllowanceDrawer(S.route.params.category, 'daily'); return;
    case 'rule-edit-param': openAllowanceDrawer(S.route.params.category, d.param || 'daily'); return;
    case 'rule-revoke': {
      const cat = S.route.params.category; const nm = catLabel(cat);
      S.ui.modal = { type: 'revoke-allowance', category: cat, name: nm }; renderOverlayRoot();
      return;
    }
    case 'deny-add': openDenyDrawer(d.category || 'any_leisure'); return;
    case 'deny-remove': {
      const rule = (pol().deny_rules || []).find(r => r.id === d.id);
      await applyOps([{ op: 'remove_deny', id: d.id }], `Удаление запрета${rule && rule.text ? ` «${rule.text}»` : ''}`, { goPending: true });
      return;
    }
    /* hours */
    case 'hours-add': S.ui.hoursDraft.push({ days: [0, 1, 2, 3, 4], start: '09:00', end: '18:00' }); render(); return;
    case 'hours-del': S.ui.hoursDraft.splice(Number(d.idx), 1); render(); return;
    case 'hours-day': {
      const iv = S.ui.hoursDraft[Number(d.idx)]; const day = Number(d.day); if (!iv) return;
      const pos = iv.days.indexOf(day); if (pos >= 0) iv.days.splice(pos, 1); else iv.days.push(day); iv.days.sort((a, b) => a - b); render(); return;
    }
    case 'hours-save': {
      const sched = S.ui.hoursDraft.filter(iv => iv.days.length).map(iv => ({ days: [...iv.days].sort((a, b) => a - b), start: String(iv.start || '').trim(), end: String(iv.end || '').trim() }));
      for (const iv of sched) if (!validTime(iv.start) || !validTime(iv.end) || iv.start === iv.end) { showToast('Проверьте время интервалов: формат ЧЧ:ММ, начало и конец не должны совпадать.', 'error', 4600); return; }
      const res = await call('apply_ops', [{ op: 'set_protected_hours', schedule: sched }], `Защищённые часы: ${scheduleText(sched)}`);
      await handleMutationResponse(res, { resetDraft: 'hours', goPending: true, appliedModal: false, message: '' });
      return;
    }
    /* cooldown */
    case 'cd-dec': S.ui.cooldownDraft = clamp(Number(S.ui.cooldownDraft ?? 24) - 1, 0, 720); render(); return;
    case 'cd-inc': S.ui.cooldownDraft = clamp(Number(S.ui.cooldownDraft ?? 24) + 1, 0, 720); render(); return;
    case 'cd-set': S.ui.cooldownDraft = clamp(Number(d.value), 0, 720); render(); return;
    case 'cd-save': {
      const val = Number(S.ui.cooldownDraft); if (!Number.isFinite(val) || val < 0 || val > 720) { showToast('Охлаждение должно быть целым числом 0–720 ч.', 'error', 3600); return; }
      const res = await call('apply_ops', [{ op: 'set_config', key: 'cooldowns.hours', value: val }], `Охлаждение: ${val} ч`);
      await handleMutationResponse(res, { resetDraft: 'cooldown', goPending: true });
      return;
    }
    /* categories */
    case 'cat-kind': S.ui.catDraft.kind = d.value; render(); return;
    case 'cat-add': {
      const name = String((S.ui.catDraft.name || '')).trim(); if (!name) { showToast('Введите название категории', 'error', 2800); return; }
      const kind = S.ui.catDraft.kind || 'leisure';
      const res = await call('apply_ops', [{ op: 'add_category', name, kind }], `Новая категория «${name}»`);
      await handleMutationResponse(res, { resetDraft: 'categories', goPending: true });
      return;
    }
    case 'cat-del': {
      const c = catById(d.id); if (!c) return;
      const res = await call('apply_ops', [{ op: 'remove_category', id: c.id }], `Удаление категории «${c.name}»`);
      await handleMutationResponse(res, { goPending: true });
      return;
    }
    /* trusted */
    case 'trusted-add': {
      const entry = String(S.ui.trustedDraft || '').trim().toLowerCase(); if (!entry) return;
      const list = (((cfg().monitor || {}).trusted_processes) || []).slice();
      if (list.some(x => x === entry)) { showToast('Этот процесс уже в списке доверенных', 'warn', 3000); return; }
      const res = await call('apply_ops', [{ op: 'set_config', key: 'monitor.trusted_processes', value: [...list, entry] }], `Доверенный процесс ${entry}`);
      S.ui.trustedDraft = '';
      await handleMutationResponse(res, { resetDraft: 'trusted', goPending: true });
      return;
    }
    case 'trusted-remove': {
      const list = (((cfg().monitor || {}).trusted_processes) || []).slice(); const idx = Number(d.idx); const name = list[idx]; if (!name) return;
      const next = list.filter((_, i) => i !== idx);
      const res = await call('apply_ops', [{ op: 'set_config', key: 'monitor.trusted_processes', value: next }], `Удаление из доверенных: ${name}`);
      await handleMutationResponse(res, { resetDraft: 'trusted', goPending: true });
      return;
    }
    /* stats / events */
    case 'stats-period': S.ui.period = d.value; render(); return;
    case 'events-filter': S.ui.eventFilter = d.value; render(); return;
    case 'events-ask-ai': { S.ui.chatDraft = 'Почему сегодня столько блокировок развлечений?'; go('chat'); return; }
    /* api key */
    case 'key-check': await runKeyCheck(); return;
    case 'key-form-toggle': { const f = S.ui.keyForm; S.ui.keyForm = { open: !f.open, value: '', busy: false, error: null }; render(); setTimeout(() => { const el = document.querySelector('[data-key-input]'); if (el) el.focus(); }, 40); return; }
    case 'key-save': {
      const f = S.ui.keyForm; if (!f || f.busy) return; const key = String(f.value || '').trim(); if (!key) { f.error = 'Введите новый API-ключ DeepSeek.'; render(); return; }
      f.busy = true; f.error = null; render();
      const res = await call('set_api_key', key);
      if (res && res.ok) {
        S.ui.keyForm = { open: false, value: '', busy: false, error: null };
        await refreshSnapshot(true);
        try { const m = await call('get_masked_key'); S.ui.maskedKey = m.masked || '—'; } catch (err) { /* noop */ }
        showToast(`Ключ сохранён и проверен. Баланс: ${res.balance_text}`, '', 4000);
        render();
      } else {
        S.ui.keyForm = { open: true, value: key, busy: false, error: errText(res, 'Ключ не принят') };
        render();
      }
      return;
    }
    /* config */
    case 'cfg-all': S.ui.configAll = !S.ui.configAll; render(); return;
    case 'cfg-reset': S.ui.configDraft = {}; render(); return;
    case 'cfg-apply': await applyConfigFromDraft(); return;
    case 'cfg-bool': {
      const key = d.key; const f = ((S.ui.configData && S.ui.configData.fields) || []).find(x => x.key === key); if (!f) return;
      S.ui.configDraft[key] = !!!cfgDraftValue(f); render(); return;
    }
    /* diagnostics / about */
    case 'diag-refresh': await loadDiagnostics(true); return;
    case 'diag-copy': if (S.ui.diag) await copyText(diagReportText(S.ui.diag), 'Отчёт скопирован в буфер обмена'); return;
    case 'update-check': {
      if (S.ui.updateBusy || S.ui.updateInstalling) return; S.ui.updateBusy = true; S.ui.updateResult = null; render();
      let res;
      try { res = await call('check_updates'); } catch (err) { res = { ok: false, error: { user: 'Не удалось проверить обновления: ' + (err && err.message ? err.message : err) } }; }
      S.ui.updateBusy = false; S.ui.updateResult = res || { ok: false, error: { user: 'Нет ответа' } };
      render();
      if (res && res.ok) showToast(res.newer ? `Доступна новая версия ${res.latest}` : `Установлена актуальная версия ${S.boot.version}`, res.newer ? 'warn' : '', 3800);
      else showToast(errText(res, 'Не удалось проверить обновления'), 'error', 4400);
      return;
    }
    case 'update-install': {
      if (S.ui.updateBusy || S.ui.updateInstalling) return;
      S.ui.updateInstalling = true; render();
      let res;
      try { res = await call('install_update'); } catch (err) { res = { ok: false, error: { user: 'Ошибка установки обновления: ' + (err && err.message ? err.message : err) } }; }
      if (res && res.ok) {
        if (res.up_to_date) {
          S.ui.updateInstalling = false;
          S.ui.updateResult = { ok: true, latest: res.latest, newer: false, can_install: true };
          render(); showToast(`Установлена актуальная версия ${S.boot.version}`, '', 3200);
          return;
        }
        S.ui.updateResult = res;
        showToast(`Обновление ${res.version || ''} скачано. Устанавливаем и перезапускаем Strictor…`, '', 7000);
        render();
        return;
      }
      S.ui.updateInstalling = false;
      S.ui.updateResult = res || { ok: false, error: { user: 'Не удалось установить обновление' } };
      render(); showToast(errText(res, 'Не удалось установить обновление'), 'error', 5200);
      return;
    }
    case 'open-releases': {
      const repo = (((cfg().updates) || {}).repo) || '';
      if (!repo || !repo.includes('/') || repo.includes('your-github-username')) { showToast('Обновления пока не настроены.', 'warn', 4200); return; }
      const url = `https://github.com/${repo}/releases`;
      const r = await call('open_url', url); if (!r || !r.ok) showToast(errText(r, 'Не удалось открыть ссылку'), 'error', 3600);
      return;
    }
    /* drawer */
    case 'drawer-close': if (S.ui.drawerBusy) return; S.ui.drawer = null; renderOverlayRoot(); return;
    case 'drawer-scrim': if (S.ui.drawerBusy) return; S.ui.drawer = null; renderOverlayRoot(); return;
    case 'drawer-save': await saveDrawer(); return;
    case 'drawer-day': {
      const dr = S.ui.drawer; if (!dr) return; const day = Number(d.day);
      if (d.field === 'deny-days') {
        let arr = dr.values.days == null ? [0, 1, 2, 3, 4, 5, 6] : [...dr.values.days];
        const pos = arr.indexOf(day); if (pos >= 0) arr.splice(pos, 1); else arr.push(day);
        arr.sort((a, b) => a - b); dr.values.days = arr.length === 7 ? null : arr;
        el.classList.toggle('on', arr.includes(day));
      } else {
        let arr = dr.values.allowed_days == null ? [0, 1, 2, 3, 4, 5, 6] : [...dr.values.allowed_days];
        const pos = arr.indexOf(day); if (pos >= 0) arr.splice(pos, 1); else arr.push(day);
        arr.sort((a, b) => a - b); dr.values.allowed_days = arr.length === 7 ? null : arr;
        el.classList.toggle('on', arr.includes(day));
      }
      scheduleDrawerPreview();
      return;
    }
    default: return;
  }
}

async function handleModalConfirm(kind, el) {
  if (kind === 'revoke-allowance') {
    const cat = (el && el.dataset && el.dataset.category) || S.route.params.category || '';
    S.ui.modal = null; renderOverlayRoot();
    await applyOps([{ op: 'remove_allowance', category: cat }], `Отзыв разрешения «${catLabel(cat)}»`, { resetDraft: null, goPending: true });
    return;
  }
  if (kind === 'enable-strict') { S.ui.modal = null; renderOverlayRoot(); const res = await call('set_mode', 'strict'); await handleMutationResponse(res, { goPending: false }); return; }
  if (kind === 'disable-demo') { S.ui.modal = null; renderOverlayRoot(); const res = await call('control_off'); await handleMutationResponse(res, { goPending: false }); return; }
  if (kind === 'exit-strict' || kind === 'disable-strict') {
    S.ui.modal = null; renderOverlayRoot();
    const res = kind === 'exit-strict' ? await call('set_mode', 'demo') : await call('control_off');
    await handleMutationResponse(res, { goPending: true });
    return;
  }
  if (kind === 'cancel-pending') { S.ui.modal = null; renderOverlayRoot(); const res = await call('cancel_pending'); await handleMutationResponse(res, { goPending: false }); return; }
  if (kind === 'exit-app') { S.ui.modal = null; renderOverlayRoot(); await call('win_exit'); return; }
  if (kind === 'applied-rules') { S.ui.modal = null; renderOverlayRoot(); go('rules'); return; }
}

async function submitQuote() {
  const ch = S.ui.challenge; if (!ch || S.ui.quoteBusy) return;
  const typed = String(S.ui.quoteDraft || '').trim(); if (!typed) return;
  S.ui.quoteBusy = true; renderOverlayRoot();
  let res;
  try { res = await call('quote_submit', ch.id, typed); } catch (e) { res = { ok: false, error: { user: 'Ошибка проверки подтверждения: ' + (e && e.message ? e.message : e) } }; }
  S.ui.quoteBusy = false;
  if (!res || !res.ok) { S.ui.quoteError = errText(res, 'Не удалось проверить подтверждение'); renderOverlayRoot(); return; }
  if (!res.matched) {
    if (res.exhausted) { closeChallenge(); showToast('Попытки исчерпаны. Действие отменено.', 'error', 4600); await refreshSnapshot(true); render(); return; }
    S.ui.challenge = { ...ch, attempts_left: res.attempts_left, attempt: res.attempt || ((ch.attempt || 1) + 1) };
    S.ui.quoteError = (res.error && res.error.user) || 'Текст подтверждения не совпал.'; S.ui.quoteDraft = '';
    renderOverlayRoot(); setTimeout(() => { const el = document.getElementById('quote-input'); if (el) el.focus(); }, 40);
    return;
  }
  // matched and executed
  const kind = ch.kind; const r = res.result || {};
  closeChallenge();
  await refreshSnapshot(true);
  if (kind === 'pending_confirm') {
    S.ui.modal = { type: 'applied', result: { summary: r.summary || ch.summary || 'Отложенное изменение применено', effect_lines: r.effect_lines || [] } };
    if (S.route.name === 'pending') { S.route = { name: 'rules', params: {} }; S.routeStack = []; prepareRoute('rules', {}); }
    render();
    return;
  }
  if (r.outcome === 'pending') {
    resetDraftForRoute(kind === 'apply_config' ? 'config' : '');
    if (S.route.name === 'config') prepareRoute('config');
    showToast(r.summary ? `Отложено: ${r.summary}` : 'Изменение отложено до подтверждения', 'warn', 4200);
    go('pending'); return;
  }
  if (kind === 'apply_config') { S.ui.configDraft = {}; }
  if (kind === 'apply_ops' && (S.route.name === 'hours' || S.route.name === 'cooldown' || S.route.name === 'trusted')) { resetDraftForRoute(S.route.name); }
  if (S.route.name === 'config') { try { const data = await call('get_config_data'); S.ui.configData = data.ok ? data : S.ui.configData; } catch (e) { /* noop */ } }
  if (S.route.name === 'apikey') S.ui.maskedKey = null;
  showToast(r.summary ? `Применено: ${r.summary}` : 'Изменение применено', '', 3600);
  render();
  if (S.route.name === 'apikey') loadRouteData('apikey');
}

/* ---------------------------------------------------------------- event: input/change */
function autosizeChatInput(el) {
  if (!el) return;
  el.style.height = 'auto';
  const max = 132;
  el.style.height = Math.min(el.scrollHeight, max) + 'px';
  el.style.overflowY = el.scrollHeight > max ? 'auto' : 'hidden';
}
function syncChatSendBtn() {
  const b = document.querySelector('[data-action="chat-send"]'); if (b) b.disabled = !S.ui.chatBusy && !String(S.ui.chatDraft || '').trim();
}
function syncCatAddBtn() {
  const b = document.querySelector('[data-action="cat-add"]'); if (b) b.disabled = !String((S.ui.catDraft && S.ui.catDraft.name) || '').trim();
}
function syncTrustedAddBtn() {
  const b = document.querySelector('[data-action="trusted-add"]'); if (b) b.disabled = !String(S.ui.trustedDraft || '').trim();
}
function syncKeySaveBtn() {
  const b = document.querySelector('[data-action="key-save"]'); if (b && S.ui.keyForm) b.disabled = !!S.ui.keyForm.busy || !String(S.ui.keyForm.value || '').trim();
}
function syncQuoteUi() {
  const ch = S.ui.challenge; if (!ch) return;
  const cnt = document.getElementById('quote-count'); if (cnt) cnt.textContent = String(String(S.ui.quoteDraft || '').length);
  const b = document.querySelector('[data-action="quote-submit"]'); if (b) b.disabled = !!S.ui.quoteBusy || !String(S.ui.quoteDraft || '').trim();
}
document.addEventListener('input', (e) => {
  const t = e.target; if (!t || !t.dataset) return;
  const d = t.dataset;
  if (d.onbInput === 'key') { S.onb.key = t.value; if (S.onb.keyChecked || S.onb.keyError) { S.onb.keyChecked = false; S.onb.keyBalance = null; S.onb.keyError = null; } syncOnbKeyButton(); return; }
  if (d.onbTime) { S.onb[d.onbTime] = t.value; return; }
  if (d.onbExtra) { const ex = (S.onb.extras || [])[Number(d.idx)]; if (ex) ex[d.onbExtra] = t.value; return; }
  if (t.matches('[data-chat-input]')) { S.ui.chatDraft = t.value; autosizeChatInput(t); syncChatSendBtn(); return; }
  if (t.id === 'quote-input') { S.ui.quoteDraft = t.value; syncQuoteUi(); return; }
  if (d.drSlider !== undefined) {
    const dr = S.ui.drawer; if (!dr) return; dr.values.daily_minutes = Number(t.value); syncDrawerDailyUi(); scheduleDrawerPreview(); return;
  }
  if (d.drNum !== undefined) {
    const dr = S.ui.drawer; if (!dr) return; const k = d.drNum;
    if (k === 'daily_minutes') { dr.values.daily_minutes = t.value === '' ? '' : Number(t.value); syncDrawerDailyUi(); }
    else if (k === 'rest_days_between') dr.values.rest_days_between = t.value === '' ? 0 : Number(t.value);
    else dr.values[k] = t.value === '' ? null : Number(t.value);
    scheduleDrawerPreview(); return;
  }
  if (d.drField !== undefined) { const dr = S.ui.drawer; if (dr) dr.values[d.drField] = t.value; scheduleDrawerPreview(); return; }
  if (d.drWin !== undefined) { const dr = S.ui.drawer; if (dr) { dr.values.window = dr.values.window || { start: '', end: '' }; dr.values.window[d.drWin] = t.value; scheduleDrawerPreview(); } return; }
  if (d.diff !== undefined) { /* unused */ }
  if (d.denyField !== undefined) { const dr = S.ui.drawer; if (dr) dr.values[d.denyField] = t.value; scheduleDrawerPreview(); return; }
  if (d.denyWin !== undefined) { const dr = S.ui.drawer; if (dr) { dr.values.window = dr.values.window || { start: '', end: '' }; dr.values.window[d.denyWin] = t.value; scheduleDrawerPreview(); } return; }
  if (d.catInput === 'name') { S.ui.catDraft.name = t.value; syncCatAddBtn(); return; }
  if (d.trustedInput !== undefined) { S.ui.trustedDraft = t.value; syncTrustedAddBtn(); return; }
  if (d.keyInput !== undefined) { if (S.ui.keyForm) S.ui.keyForm.value = t.value; syncKeySaveBtn(); return; }
  if (d.cfgKey !== undefined) { /* handled on change */ return; }
});
document.addEventListener('change', async (e) => {
  const t = e.target; if (!t || !t.dataset) return;
  const d = t.dataset;
  if (d.onbTime || d.onbExtra) { render(); return; }
  if (d.cfgKey !== undefined) {
    const key = d.cfgKey; const f = ((S.ui.configData && S.ui.configData.fields) || []).find(x => x.key === key); if (!f) return;
    let v;
    if (f.type === 'int' || f.type === 'float') v = t.value === '' ? f.value : Number(t.value);
    else v = t.value;
    if (String(v) === String(f.value)) delete S.ui.configDraft[key]; else S.ui.configDraft[key] = v;
    render(); return;
  }
  if (d.hoursField !== undefined) { const iv = S.ui.hoursDraft[Number(d.idx)]; if (iv) iv[d.hoursField] = t.value; return; }
  if (d.denyField === 'category') { if (S.ui.drawer) S.ui.drawer.values.category = t.value; scheduleDrawerPreview(); return; }
});
document.addEventListener('keydown', (e) => {
  const t = e.target;
  if (e.key === 'Escape') {
    if (S.ui.challenge) { if (!S.ui.quoteBusy) handleAction('quote-cancel', document.createElement('span')); return; }
    if (S.ui.drawer) { if (!S.ui.drawerBusy) { S.ui.drawer = null; renderOverlayRoot(); } return; }
    if (S.ui.modal) { S.ui.modal = null; renderOverlayRoot(); return; }
    return;
  }
  const tag = t && t.tagName;
  const typing = tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || (t && t.isContentEditable);
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
    if (t && t.id === 'quote-input' && S.ui.challenge && !S.ui.quoteBusy && String(S.ui.quoteDraft || '').trim()) { e.preventDefault(); submitQuote(); return; }
    if (t && t.dataset && t.dataset.chatInput !== undefined && !S.ui.chatBusy) { e.preventDefault(); sendChat(S.ui.chatDraft); return; }
  }
});

/* ---------------------------------------------------------------- polling */
let pollTimer = null, tickTimer = null;
function startPolling() {
  if (S._polling) return; S._polling = true;
  if (pollTimer) clearInterval(pollTimer);
  if (tickTimer) clearInterval(tickTimer);
  pollTimer = setInterval(pollSnapshot, 3000);
  tickTimer = setInterval(tickTimers, 250);
}

/* ---------------------------------------------------------------- boot */
async function bootApp() {
  const app = document.getElementById('app');
  app.innerHTML = loadingHtml('Запускаем Strictor…');
  let boot;
  try { boot = await call('get_bootstrap'); } catch (e) { app.innerHTML = loadingHtml('Не удалось подключиться к интерфейсу: ' + (e && e.message ? e.message : e)); return; }
  if (!boot || !boot.ok) { app.innerHTML = loadingHtml('Ошибка запуска: ' + errText(boot)); return; }
  S.boot = boot;
  if (boot.state === 'install') { S.screen = 'install'; render(); return; }
  if (boot.state === 'fresh') { S.screen = 'onboarding'; S.onb = defaultOnb(); render(); return; }
  if (boot.state === 'integrity') { S.screen = 'integrity'; render(); return; }
  S.boot.state = 'configured';
  app.innerHTML = loadingHtml('Читаем состояние Стража…');
  const ok = await refreshSnapshot(true);
  if (!ok) {
    if (S.screen === 'onboarding') { render(); return; }
    if (S.screen === 'integrity') { render(); return; }
    app.innerHTML = loadingHtml('Не удалось прочитать данные. Переустановите Strictor с очисткой данных.');
    return;
  }
  S.screen = 'app'; S.route = { name: 'overview', params: {} };
  render();
  startPolling();
}
function onPywebviewReady() {
  call('client_log', 'info', 'UI ready ' + window.innerWidth + 'x' + window.innerHeight, 'app.js', 0).catch(() => {});
  bootApp();
}
if (window.pywebview && window.pywebview.api) { setTimeout(onPywebviewReady, 0); }
else { window.addEventListener('pywebviewready', onPywebviewReady, { once: true }); setTimeout(() => { if (!S.boot) { const app = document.getElementById('app'); if (app && !app.innerHTML) app.innerHTML = loadingHtml('Ожидаем окно…'); } }, 1500); }
