/* Strictor Desktop UI — formatting helpers, SVG charts and HTML component builders. */
'use strict';

const T = {
  ink: '#0B0E0C', ink700: '#2C332D', ink500: '#5F685F', ink400: '#8A938A', ink300: '#AEB5AD',
  lime: '#D7FF3F', limeDeep: '#B9EE1C', gold: '#D99A1F', amber: '#F2A900', red: '#E8324A',
  green: '#0E9F6E', lilac: '#B9A7FF', paper2: '#ECEFE8', line: '#E5E8E0', white: '#ffffff', overlay: '#0F0E0C',
};

const MONTHS_GEN = ['января','февраля','марта','апреля','мая','июня','июля','августа','сентября','октября','ноября','декабря'];
const MONTHS_SHORT = ['янв','фев','мар','апр','мая','июн','июл','авг','сен','окт','ноя','дек'];
const WEEKDAYS_FULL = ['воскресенье','понедельник','вторник','среда','четверг','пятница','суббота'];
const WEEKDAYS_SHORT = ['Пн','Вт','Ср','Чт','Пт','Сб','Вс'];
const WEEKDAYS_CAP = ['Вс','Пн','Вт','Ср','Чт','Пт','Сб'];

function esc(v) {
  return String(v == null ? '' : v).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
function attr(v) { return esc(v).replace(/\n/g, '&#10;'); }
function dataAttrs(obj) {
  if (!obj) return '';
  return Object.entries(obj).filter(([, v]) => v !== undefined && v !== null && v !== false)
    .map(([k, v]) => v === true ? ` data-${k}` : ` data-${k}="${attr(v)}"`).join('');
}
function pad2(n) { return String(n).padStart(2, '0'); }
function plural(n, one, few, many) {
  const a = Math.abs(n) % 100, b = a % 10;
  if (a > 10 && a < 20) return many;
  if (b > 1 && b < 5) return few;
  if (b === 1) return one;
  return many;
}
function num(n) { return String(Math.round(Number(n) || 0)).replace(/\B(?=(\d{3})+(?!\d))/g, '\u2009'); }

function fmtMin(sec, opts = {}) {
  const total = Math.max(0, Math.round((Number(sec) || 0) / 60));
  const h = Math.floor(total / 60), m = total % 60;
  if (opts.clock) return `${h}:${pad2(m)}`;
  if (h > 0) return opts.short ? `${h} ч ${pad2(m)} м` : `${h} ч ${pad2(m)} мин`;
  return `${m} мин`;
}
function fmtMinShort(sec) {
  const total = Math.max(0, Math.round((Number(sec) || 0) / 60));
  const h = Math.floor(total / 60), m = total % 60;
  return h > 0 ? `${h} ч ${pad2(m)} м` : `${m} мин`;
}
function fmtHours(sec) {
  const m = Math.round((Number(sec) || 0) / 60);
  const h = Math.floor(m / 60), r = m % 60;
  return h > 0 ? `${h} ч ${pad2(r)} мин` : `${r} мин`;
}
function fmtClock(sec) {
  const s = Math.max(0, Math.ceil(Number(sec) || 0));
  return `${pad2(Math.floor(s / 3600))}:${pad2(Math.floor((s % 3600) / 60))}:${pad2(s % 60)}`;
}
function fmtTime(ts) { const d = new Date(Number(ts) * 1000); return `${pad2(d.getHours())}:${pad2(d.getMinutes())}`; }
function fmtDateShort(ts) { const d = new Date(Number(ts) * 1000); return `${d.getDate()} ${MONTHS_SHORT[d.getMonth()]}, ${pad2(d.getHours())}:${pad2(d.getMinutes())}`; }
function fmtDateLong(ts) { const d = new Date(Number(ts) * 1000); return `${d.getDate()} ${MONTHS_GEN[d.getMonth()]} ${d.getFullYear()} · ${WEEKDAYS_CAP[d.getDay()]}`; }
function fmtTodayPill(nowTs) {
  const d = nowTs ? new Date(nowTs * 1000) : new Date();
  return `${d.getDate()} ${MONTHS_GEN[d.getMonth()]} ${d.getFullYear()} · ${WEEKDAYS_CAP[d.getDay()]}`;
}
function relDay(ts, nowTs) {
  const d = new Date(Number(ts) * 1000), n = new Date(Number(nowTs || Date.now() / 1000) * 1000);
  const same = d.toDateString() === n.toDateString();
  if (same) return `сегодня, ${fmtTime(ts)}`;
  const y = new Date(n); y.setDate(n.getDate() - 1);
  if (d.toDateString() === y.toDateString()) return `вчера, ${fmtTime(ts)}`;
  return fmtDateShort(ts);
}
function money(v) { return `≈ $${Number(v || 0).toFixed(4)}`; }
function clamp(v, a, b) { return Math.min(b, Math.max(a, v)); }

/* ---------- window controls: identical optical box for min / max / close ---------- */
function winGlyph(kind) {
  if (kind === 'min') return '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path d="M3 8h10" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>';
  if (kind === 'max') return '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><rect x="3" y="3" width="10" height="10" rx="1.2" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>';
  return '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path d="M3 3l10 10M13 3L3 13" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>';
}
function winBtn(action, kind, title, cls = '') {
  return `<button type="button" class="win-btn ${cls}" data-action="${esc(action)}" title="${attr(title)}">${winGlyph(kind)}</button>`;
}

/* ---------- icons & basic components ---------- */
function ms(name, size, cls = '', style = '') {
  return `<span class="ms ${cls}" style="${size ? `font-size:${size}px;` : ''}${style}" aria-hidden="true">${esc(name)}</span>`;
}
function chip(label, o = {}) {
  const cls = ['chip', o.lg ? 'lg' : '', o.md ? 'md' : '', o.outline ? 'outline' : '', o.cls || '', o.bg ? `bg-${o.bg}` : '', o.fg ? `c-${o.fg}` : ''].filter(Boolean).join(' ');
  const dot = o.dot ? `<span class="dot bg-${o.dot}" style="width:${o.dotSize || 7}px;height:${o.dotSize || 7}px"></span>` : '';
  const ic = o.icon ? ms(o.icon, o.iconSize || 15) : '';
  const act = o.action ? ` data-action="${esc(o.action)}"` : '';
  const attrs = dataAttrs(o.data);
  return `<${o.action ? 'button type="button"' : 'span'} class="${cls}${o.action ? ' clickable' : ''}"${act}${attrs} style="${o.style || ''}">${dot}${ic}<span>${esc(label)}</span></${o.action ? 'button' : 'span'}>`;
}
function tile(iconName, bg, fg, size = 42, o = {}) {
  const r = o.radius != null ? o.radius : Math.round(size * 0.33);
  const isz = o.iconSize || Math.round(size * 0.54);
  return `<span class="tile ${o.cls || ''}" style="width:${size}px;height:${size}px;border-radius:${o.circle ? '50%' : r + 'px'};background:var(--${bg});color:var(--${fg});${o.style || ''}">${ms(iconName, isz)}</span>`;
}
function cvar(name) { return `var(--${name})`; }

function btn(label, action, o = {}) {
  const variant = o.variant || 'primary';
  const cls = ['btn', variant, o.full ? 'full' : '', o.center ? 'center' : '', o.lg ? 'lg' : '', o.sm ? 'sm' : '', o.xs ? 'xs' : '', o.cls || ''].join(' ').trim();
  const circleVariants = variant === 'primary' || variant === 'lime' || variant === 'danger';
  const iconName = o.icon !== undefined ? o.icon : (o.center ? null : 'arrow_forward');
  let inner = '';
  if (!o.center && circleVariants && iconName) {
    inner = `<span>${esc(label)}</span><span class="trail">${ms(iconName, o.lg ? 19 : 17)}</span>`;
  } else if (iconName) {
    inner = `${ms(iconName, 18)}<span>${esc(label)}</span>`;
  } else {
    inner = `<span>${esc(label)}</span>`;
  }
  const attrs = `${action ? ` data-action="${esc(action)}"` : ''}${dataAttrs(o.data)}${o.disabled ? ' disabled' : ''}${o.id ? ` id="${esc(o.id)}"` : ''}${o.title ? ` title="${attr(o.title)}"` : ''}`;
  return `<button type="button" class="${cls}"${attrs}${o.style ? ` style="${o.style}"` : ''}>${inner}</button>`;
}
function iconBtn(iconName, action, o = {}) {
  const cls = ['icon-btn', o.cls || ''].join(' ').trim();
  return `<button type="button" class="${cls}"${action ? ` data-action="${esc(action)}"` : ''}${dataAttrs(o.data)}${o.title ? ` title="${attr(o.title)}"` : ''}${o.id ? ` id="${esc(o.id)}"` : ''} style="${o.style || ''}">${ms(iconName, o.iconSize || 19)}</button>`;
}
function toggle(on, action, o = {}) {
  return `<button type="button" class="toggle ${on ? 'on' : ''}" role="switch" aria-checked="${on ? 'true' : 'false'}"${o.action || action ? ` data-action="${esc(o.action || action)}"` : ''}${dataAttrs(o.data)}${o.disabled ? ' disabled' : ''}${o.title ? ` title="${attr(o.title)}"` : ''}></button>`;
}
function note(text, tone = 'amber', iconName = 'info', o = {}) {
  return `<div class="note ${tone} ${o.cls || ''}" style="${o.style || ''}">${iconName ? ms(iconName, o.iconSize || 17) : ''}<div class="grow ${o.pre ? 'pre' : ''}">${o.html ? text : esc(text)}</div></div>`;
}
function progress(pct, color = 'ink', o = {}) {
  const p = clamp(Number(pct) || 0, 0, 1) * 100;
  return `<div class="progress ${o.cls || ''}" style="${o.style || ''}"><div class="fill" style="width:${p}%;background:${o.hex || `var(--${color})`}"></div></div>`;
}
function segmented(options, current, action, o = {}) {
  return `<div class="segmented ${o.cls || ''}" style="${o.style || ''}">${options.map(op => `<button type="button" class="${String(op.value) === String(current) ? 'active' : ''}" data-action="${esc(action)}" data-value="${attr(op.value)}">${esc(op.label)}</button>`).join('')}</div>`;
}
function sectionLabel(text, right = '') {
  return `<div class="row between" style="margin:14px 2px 8px"><div class="caps">${esc(text.toUpperCase())}</div>${right || ''}</div>`;
}
function diffRow(label, oldV, newV, o = {}) {
  return `<div class="diff-row"><span class="lab">${esc(label)}</span><span class="vals">${oldV != null ? `<span class="old">${esc(oldV)}</span>${ms('arrow_forward', 13, 'arr')}` : ''}<span class="new" style="${o.color ? `color:${o.color}` : ''}">${esc(newV)}</span></span></div>`;
}
function checkLine(text, iconName = 'check_circle', color = 'green', size = 17) {
  return `<div class="check-line">${ms(iconName, size, `c-${color}`)}<div class="grow">${esc(text)}</div></div>`;
}
function avatar(size = 34) {
  return `<span class="avatar ${size >= 40 ? 'lg' : ''}" style="width:${size}px;height:${size}px;${size >= 40 ? '' : ''}">S</span>`;
}
function quoteMini(o = {}) {
  return `<div class="quote-dark" style="${o.style || ''}">
    <div class="c-gold b" style="font-size:9.5px;letter-spacing:.02em">${esc(o.kicker || 'МОМЕНТ ЯСНОСТИ')}</div>
    <div class="geo" style="font-size:${o.qsize || 18}px;line-height:1.36;margin-top:12px;color:var(--overlay-text);max-width:${o.statue ? '64%' : '100%'}">«${esc(o.quote || 'Часть исцеления — желание исцелиться.')}»</div>
    <div class="c-gold b" style="font-size:9.5px;margin-top:12px">— ${esc((o.author || 'СЕНЕКА').toUpperCase())}</div>
    ${o.statue ? `<img class="statue" src="img/${esc(o.statue)}" alt="">` : ''}
  </div>`;
}
function emptyState(iconName, title, text, actionHtml = '') {
  return `<div class="empty"><div style="display:flex;justify-content:center;margin-bottom:10px">${tile(iconName, 'paper2', 'ink400', 44)}</div><div class="b c-ink" style="font-size:13px">${esc(title)}</div><div class="mt4">${esc(text)}</div>${actionHtml ? `<div class="mt12">${actionHtml}</div>` : ''}</div>`;
}

/* ---------- charts ---------- */
function donutSvg(size, segments, track = '#EEF0EA', thickness = 26) {
  const total = segments.reduce((s, x) => s + Math.max(0, x.value), 0);
  const r = (size - thickness) / 2, cx = size / 2, cy = size / 2, C = 2 * Math.PI * r;
  let off = 0;
  let arcs = `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="${track}" stroke-width="${thickness}"/>`;
  if (total > 0) {
    const gap = segments.filter(s => s.value > 0).length > 1 ? 2.5 : 0;
    for (const s of segments) {
      if (s.value <= 0) continue;
      const frac = s.value / total;
      const sweep = frac * 360;
      if (sweep <= gap + 1) continue;
      const dash = Math.max(0.01, (frac * C) - (gap / 360) * C);
      arcs += `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="${s.color}" stroke-width="${thickness}" stroke-dasharray="${dash.toFixed(2)} ${(C - dash).toFixed(2)}" stroke-dashoffset="${(-off * C + (gap / 2 / 360) * C).toFixed(2)}" transform="rotate(-90 ${cx} ${cy})"/>`;
      off += frac;
    }
  }
  return `<svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" aria-hidden="true">${arcs}</svg>`;
}
function donutBlock(size, segments, centerValue, centerUnit, track = '#EEF0EA', thickness = 25) {
  return `<div class="donut-wrap" style="width:${size}px;height:${size}px">${donutSvg(size, segments, track, thickness)}<div class="donut-center"><div class="v" style="font-size:${Math.round(size * 0.19)}px">${esc(centerValue)}</div><div class="u">${esc(centerUnit)}</div></div></div>`;
}

/* ---------- labels / icons for domain ---------- */
const CAT_STYLE = {
  gaming: { icon: 'sports_esports', bg: 'lime-soft', fg: 'ink', color: T.lime },
  entertainment: { icon: 'smart_display', bg: 'red-soft', fg: 'red-text', color: T.ink },
  music: { icon: 'music_note', bg: 'amber-soft', fg: 'amber-text', color: T.gold },
  education: { icon: 'school', bg: 'lilac-soft', fg: 'lilac-text', color: T.lilac },
  work: { icon: 'work', bg: 'sky-soft', fg: 'sky-text', color: '#7CC4F5' },
  communication: { icon: 'forum', bg: 'green-soft', fg: 'green-text', color: T.green },
  neutral: { icon: 'category', bg: 'paper2', fg: 'ink500', color: T.ink300 },
};
function catStyle(id) {
  if (CAT_STYLE[id]) return CAT_STYLE[id];
  const palette = [
    { icon: 'category', bg: 'lime-soft', fg: 'ink', color: T.limeDeep },
    { icon: 'category', bg: 'lilac-soft', fg: 'lilac-text', color: T.lilac },
    { icon: 'category', bg: 'sky-soft', fg: 'sky-text', color: '#7CC4F5' },
    { icon: 'category', bg: 'amber-soft', fg: 'amber-text', color: T.gold },
  ];
  let h = 0; for (const ch of String(id)) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return palette[h % palette.length];
}
function verdictInfo(decision) {
  const d = String(decision || '');
  if (d === 'allow' || d === 'permitted' || d === 'allowed') return { label: 'Разрешено', bg: 'green-soft', fg: 'green-text', color: T.green, icon: 'check_circle' };
  if (d === 'block' || d === 'prohibited' || d === 'blocked') return { label: 'Запрещено', bg: 'red-soft', fg: 'red-text', color: T.red, icon: 'block' };
  if (d === 'skipped') return { label: 'Пропущено', bg: 'paper2', fg: 'ink500', color: T.ink400, icon: 'skip_next' };
  if (d === 'offline') return { label: 'Офлайн', bg: 'amber-soft', fg: 'amber-text', color: T.amber, icon: 'cloud_off' };
  return { label: 'Нет данных', bg: 'paper2', fg: 'ink500', color: T.ink400, icon: 'visibility_off' };
}
const REASON_TEXT = {
  daily_limit: 'Дневной лимит исчерпан', weekly_limit: 'Недельный лимит исчерпан', session_limit: 'Лимит сессии',
  protected_hours: 'Защищённые часы', no_allowance: 'Нет разрешения', deny_rule: 'Запрещено правилом',
  rest_day: 'День отдыха', outside_window: 'Вне окна доступа', day_not_allowed: 'День не разрешён',
  max_days_per_week: 'Лимит дней в неделю', offline_lock: 'DeepSeek API недоступен', low_confidence: 'Недостаточно уверенности',
};
function reasonText(code) { return REASON_TEXT[code] || code || ''; }
function eventMeta(ev) {
  const k = String(ev.kind || '');
  const t = Number(ev.ts || 0);
  const cat = ev.category_label || '';
  const rawReason = ev.reason || '';
  const reason = reasonText(rawReason);
  const details = ev.details || '';
  const map = {
    blocked: { icon: 'block', bg: 'red-soft', fg: 'red-text', title: cat ? `Блокировка · ${cat}` : 'Блокировка', sub: reason || details || ev.title || ev.app || 'Действие ограничено правилом', chip: 'Запрещено' },
    offline_block: { icon: 'cloud_off', bg: 'amber-soft', fg: 'amber-text', title: 'Офлайн-блокировка', sub: reason || details || 'DeepSeek API недоступен', chip: 'Офлайн' },
    policy_applied_demo: { icon: 'bolt', bg: 'lime-soft', fg: 'ink', title: 'Правило применено (мягкий режим)', sub: reason || 'Изменение применено сразу', chip: 'Мягкий' },
    policy_applied: { icon: 'check_circle', bg: 'green-soft', fg: 'green-text', title: 'Правило применено', sub: reason || 'Изменение вступило в силу', chip: 'Применено' },
    policy_pending: { icon: 'hourglass_top', bg: 'amber-soft', fg: 'amber-text', title: 'Отложенное изменение', sub: reason || 'Ожидает охлаждения и подтверждения', chip: 'Ожидает' },
    pending_confirmed: { icon: 'verified_user', bg: 'green-soft', fg: 'green-text', title: 'Подтверждено', sub: reason || 'Изменение применено', chip: 'Подтверждение' },
    pending_cancelled: { icon: 'cancel', bg: 'amber-soft', fg: 'amber-text', title: 'Изменение отменено', sub: reason || 'Отложенное изменение снято', chip: 'Отмена' },
    change_rejected: { icon: 'block', bg: 'red-soft', fg: 'red-text', title: 'Изменение отклонено', sub: reason || 'Страж отклонил послабление', chip: 'Отказ' },
    mode_changed: { icon: 'shield', bg: 'lime-soft', fg: 'ink', title: 'Смена режима', sub: details ? `Режим: ${details === 'strict' ? 'строгий' : 'мягкий'}` : (reason || 'Режим изменён'), chip: 'Режим' },
    control_off: { icon: 'power_settings_new', bg: 'red-soft', fg: 'red-text', title: 'Контроль выключен', sub: reason || 'Мониторинг остановлен', chip: 'Выкл' },
    control_on: { icon: 'power_settings_new', bg: 'green-soft', fg: 'green-text', title: 'Контроль включён', sub: reason || 'Запуск в мягком режиме', chip: 'Вкл' },
    setup_completed: { icon: 'verified_user', bg: 'lime-soft', fg: 'ink', title: 'Настройка завершена', sub: reason || 'Strictor готов к работе', chip: 'Старт' },
    overlay_minimize: { icon: 'vertical_align_bottom', bg: 'amber-soft', fg: 'amber-text', title: 'Оверлей свёрнут', sub: ev.title || ev.app || 'Повторная проверка позже', chip: 'Свернуть' },
    overlay_kill: { icon: 'close', bg: 'red-soft', fg: 'red-text', title: 'Процесс завершён', sub: ev.title || ev.app || '', chip: 'Закрыто' },
    overlay_close_tab: { icon: 'tab_close', bg: 'red-soft', fg: 'red-text', title: 'Вкладка закрыта', sub: ev.title || ev.app || '', chip: 'Закрыто' },
    api_error: { icon: 'cloud_off', bg: 'amber-soft', fg: 'amber-text', title: 'Ошибка DeepSeek API', sub: details || 'Проверьте подключение', chip: 'API' },
    api_restored: { icon: 'cloud_done', bg: 'green-soft', fg: 'green-text', title: 'Связь с ИИ восстановлена', sub: details || '', chip: 'API' },
  };
  return Object.assign({ icon: 'info', bg: 'paper2', fg: 'ink500', title: k || 'Событие', sub: reason || details || '', chip: '' }, map[k] || {});
}
function eventRow(ev, nowTs, o = {}) {
  const m = eventMeta(ev);
  const tm = o.fullTime ? fmtDateShort(ev.ts) : relDay(ev.ts, nowTs).replace('сегодня, ', '');
  return `<div class="event-row" style="${o.style || ''}">
    ${tile(m.icon, m.bg, m.fg, 36, {radius: 12, iconSize: 20})}
    <div class="grow"><div class="ttl ellipsis">${esc(m.title)}</div><div class="sub ellipsis" title="${attr(m.sub)}">${esc(m.sub)}</div></div>
    ${o.chip !== false && m.chip ? chip(m.chip, { bg: m.bg, fg: m.fg }) : ''}
    <span class="time">${esc(tm)}</span>
  </div>`;
}

/* ---------- onboarding schedule helpers ---------- */
function parseInterval(iv) {
  const [sh, sm] = String(iv.start || '0:0').split(':').map(Number);
  const [eh, em] = String(iv.end || '0:0').split(':').map(Number);
  const s = ((Number.isFinite(sh) ? sh : 0) * 60 + (Number.isFinite(sm) ? sm : 0) + 1440) % 1440;
  const e = ((Number.isFinite(eh) ? eh : 0) * 60 + (Number.isFinite(em) ? em : 0) + 1440) % 1440;
  let d = e - s; if (d <= 0) d += 1440;
  if (s === e) d = 0;
  return { s, e: s + d };
}
/* Minutes per day covered by a list of intervals, overlapping parts counted once. */
function mergedDaySegments(schedule, day) {
  const ranges = [];
  for (const iv of schedule || []) {
    if (!(iv.days || []).includes(day)) continue;
    if (iv.start === iv.end) continue;
    const { s, e } = parseInterval(iv);
    if (e <= 1440) ranges.push([s, e]);
    else { ranges.push([s, 1440], [0, e - 1440]); }
  }
  ranges.sort((a, b) => a[0] - b[0]);
  const out = [];
  for (const r of ranges) {
    const last = out[out.length - 1];
    if (last && r[0] <= last[1]) last[1] = Math.max(last[1], r[1]);
    else out.push([r[0], r[1]]);
  }
  return out;
}
function scheduleHours(schedule) {
  let total = 0;
  for (let day = 0; day < 7; day++) for (const [s, e] of mergedDaySegments(schedule, day)) total += e - s;
  return total / 60;
}
function scheduleText(schedule) {
  const ivs = schedule || [];
  if (!ivs.length) return 'Без защищённых часов';
  const first = ivs[0];
  const days = first.days || [];
  const dayLabel = days.length === 7 ? 'Пн–Вс' : days.length === 5 && days.every(d => d < 5) ? 'Пн–Пт' : days.map(d => WEEKDAYS_SHORT[d]).join(', ');
  return `${dayLabel} · ${first.start}–${first.end}${ivs.length > 1 ? ` · ещё ${ivs.length - 1}` : ''}`;
}

/* ---------- markdown-ish minimal for release notes ---------- */
function plainLines(text) {
  return esc(String(text || '').slice(0, 800));
}
