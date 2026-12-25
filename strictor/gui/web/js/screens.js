/* Strictor Desktop UI — shell, onboarding, overview and chat screens. */
'use strict';

function st() { return (window.S && S.snap && S.snap.status) || null; }
function pol() { return (st() && st().policy) || {}; }
function cfg() { return (st() && st().config) || {}; }
function pstats(p) { return (S.snap && S.snap.stats && S.snap.stats[p]) || null; }
function leisureCats() { return (pol().categories || []).filter(c => c.kind === 'leisure'); }
function catById(id) { return (pol().categories || []).find(c => c.id === id) || null; }
function catLabel(id) { const c = catById(id); return c ? c.name : ({ offline: 'Нет связи с ИИ' }[id] || id || '—'); }
function quotaOf(cat) { return ((st() && st().quotas && st().quotas.categories) || {})[cat] || null; }
function effMode() { const s = st(); if (!s) return 'off'; return s.enabled ? s.mode : 'off'; }
function modeChip() {
  const m = effMode();
  if (m === 'strict') return { code: 'strict', label: 'СТРОГИЙ', bg: 'lime', fg: 'ink', title: 'Строгий режим' };
  if (m === 'off') return { code: 'off', label: 'ВЫКЛЮЧЕН', bg: 'red-soft', fg: 'red-text', title: 'Контроль выключен' };
  return { code: 'demo', label: 'МЯГКИЙ', bg: 'ink', fg: 'lime', title: 'Мягкий режим' };
}
function apiInfo() {
  const b = (S.snap && S.snap.balance) || {};
  if (b.text) return { dot: b.available === false || b.zero ? 'amber' : 'green', label: 'DeepSeek · онлайн', text: b.text, ok: b.available !== false && !b.zero };
  if (b.error) return { dot: 'amber', label: 'DeepSeek · нет связи', text: '—', ok: false };
  if (b.loading) return { dot: 'ink300', label: 'DeepSeek · проверка…', text: '—', ok: null };
  return { dot: 'ink300', label: 'DeepSeek · ключ не проверен', text: '—', ok: null };
}
function balanceText() { const b = (S.snap && S.snap.balance) || {}; return b.text || (b.loading ? 'Проверка…' : '—'); }
function nowTs() { return Date.now() / 1000 + (S.clockOffset || 0); }
function pendingOf() { return st() && st().pending || null; }
function allowanceText(a) {
  if (!a) return 'Запрещено · разрешение не настроено';
  const parts = [`${a.daily_minutes} мин/день`];
  parts.push(a.weekly_minutes != null ? `${a.weekly_minutes} мин/нед` : 'без недельного лимита');
  parts.push(a.session_minutes != null ? `сессия ≤ ${a.session_minutes}` : 'сессия без лимита');
  return parts.join(' · ');
}
function daysLabel(days) {
  if (days == null) return 'Любые';
  const d = [...days].sort((a, b) => a - b);
  if (!d.length) return '—';
  if (d.length === 7) return 'Пн–Вс';
  if (d.length === 5 && d.every(x => x < 5)) return 'Пн–Пт';
  return d.map(x => WEEKDAYS_SHORT[x]).join(', ');
}
function windowLabel(w) { return w && w.start && w.end ? `${w.start}–${w.end}` : 'Без окна'; }
function polWindow(a) { return a && a.window && a.window.start ? `${a.window.start}–${a.window.end}` : 'Без окна'; }

/* ===================================================================== SHELL */
function shellTitlebar(crumb) {
  const mc = modeChip();
  const pt = (S.snap && S.snap.platform) || {};
  const closeTitle = pt.tray ? 'Свернуть в трей' : 'Закрыть окно';
  return `<div class="titlebar">
    <div class="titlebar-drag pywebview-drag-region" data-action="tb-dblclick"></div>
    <div class="tb-left">
      <div class="tb-brand"><span class="tile bg-lime c-ink" style="border-radius:8px">${ms('S', 12)}</span><span class="tb-word">STRICTOR</span></div>
      ${crumb ? `<div class="tb-crumb"><span class="slash">/</span><span>${esc(crumb)}</span></div>` : ''}
    </div>
    <div class="tb-right">
      <span class="chip ${mc.code === 'off' ? 'md' : ''} bg-${mc.bg} c-${mc.fg}" style="height:24px;font-size:10px;padding:0 11px;letter-spacing:.02em">${mc.label}</span>
      <span class="tb-sep"></span>
      <button type="button" class="win-btn" data-action="win-min" title="Свернуть">${ms('remove')}</button>
      <button type="button" class="win-btn" data-action="win-max" title="Развернуть">${ms('crop_square')}</button>
      <button type="button" class="win-btn close" data-action="win-close" title="${attr(closeTitle)}">${ms('close')}</button>
    </div>
  </div>`;
}

function sidebar(active) {
  const s = st() || {};
  const p = s.pending || null;
  const tabs = [['overview', 'Обзор', 'home'], ['chat', 'Чат', 'chat_bubble'], ['rules', 'Правила', 'shield'], ['stats', 'Статистика', 'bar_chart'], ['more', 'Ещё', 'grid_view']];
  let pendingHtml = '';
  if (p) {
    pendingHtml = `<button type="button" class="side-pending" data-action="nav" data-route="pending">
      <div class="t">${ms('hourglass_top', 17)}<span>${p.can_confirm ? 'Можно подтвердить' : 'Отложено'}</span></div>
      <div class="s ellipsis">${esc(p.summary || 'Отложенное изменение')}</div>
      <div class="tm"><span class="js-timer" data-timer-target="${Number(p.not_before_ts)}" data-done="Готово">${fmtClock(p.remaining_seconds)}</span>${ms('chevron_right', 18, 'c-ink500')}</div>
    </button>`;
  }
  return `<aside class="sidebar">
    <div class="brand"><div class="logo">S</div><div><div class="name">STRICTOR</div><div class="sub">СТРАЖ ДИСЦИПЛИНЫ</div></div></div>
    <div class="nav-label">НАВИГАЦИЯ</div>
    <nav class="nav">${tabs.map(([key, label, ic]) => `<button type="button" class="nav-item ${active === key ? 'active' : ''}" data-action="nav" data-route="${key}">${ms(ic, 20)}<span>${label}</span></button>`).join('')}</nav>
    <div class="side-bottom">${pendingHtml}<div class="side-version">Strictor Desktop ${esc(S.boot.version)}</div></div>
  </aside>`;
}

function pageHead(o) {
  return `<div class="page-head">
    <div class="row top gap14">
      ${o.back ? `<button type="button" class="back-btn" data-action="back" title="Назад">${ms('arrow_back', 19)}</button>` : ''}
      <div class="grow">
        ${o.date ? `<div class="date">${esc(o.date)}</div>` : ''}
        <h1>${esc(o.title)}</h1>
        ${o.sub ? `<div class="sub">${esc(o.sub)}</div>` : ''}
      </div>
    </div>
    ${o.right ? `<div class="row gap8" style="flex:none;padding-top:2px">${o.right}</div>` : ''}
  </div>`;
}

function crumbFor(route) {
  const map = {
    overview: 'Обзор', chat: 'Чат', rules: 'Правила', stats: 'Статистика', more: 'Ещё',
    rule: 'Правила / Правило', hours: 'Правила / Защищённые часы', cooldown: 'Правила / Охлаждение',
    categories: 'Правила / Категории', trusted: 'Правила / Доверенные процессы', events: 'Статистика / События',
    mode: 'Ещё / Режим и контроль', pending: 'Правила / Отложенное изменение', apikey: 'Ещё / API-ключ и баланс',
    config: 'Ещё / Конфигурация', diagnostics: 'Ещё / Диагностика', about: 'Ещё / Обновление',
  };
  let c = map[route.name] || '';
  if (route.name === 'rule' && route.params && route.params.category) c = `Правила / Правило «${catLabel(route.params.category)}»`;
  return c;
}
function sidebarActive(route) {
  const n = route.name;
  if (n === 'overview') return 'overview';
  if (n === 'chat') return 'chat';
  if (n === 'stats' || n === 'events') return 'stats';
  if (['rules', 'rule', 'hours', 'cooldown', 'categories', 'trusted', 'pending'].includes(n)) return 'rules';
  return 'more';
}

function renderInstall() {
  const pt = (S.boot && S.boot.platform) || {};
  const done = S.ui.installDone;
  const busy = !!S.ui.installBusy;
  const dest = (done && done.install_dir) || pt.install_dir || 'AppData\\Local\\Programs\\Strictor';
  const err = S.ui.installError;
  const side = `<div class="hero-lime install-side">
      <div class="row between">${tile('S', 'ink', 'lime', 46, { radius: 15, iconSize: 22, cls: 'unb' })}${chip('DESKTOP', { bg: 'ink', fg: 'lime', md: true })}</div>
      <div>
        <div class="eb" style="font-size:25px;line-height:1.22">Дисциплина<br>без лишних слов.</div>
        <div class="med fs12" style="color:#27301B;margin-top:10px;line-height:1.5">Тот же Страж, что в мобильном приложении: правила, лимиты, ИИ-чат, статистика и оверлей «Момент ясности».</div>
        <div class="row wrap gap8 mt14">${chip('DeepSeek Vision', { bg: 'ink', fg: 'lime' })}${chip('Правила локально', { bg: 'white', fg: 'ink' })}${chip('Охлаждение и подтверждение', { bg: 'white', fg: 'ink' })}</div>
      </div>
    </div>`;
  const body = done ? `
    <div class="hero-lime" style="padding:28px 30px;border-radius:30px">
      ${tile('check_circle', 'ink', 'lime', 52, { radius: 17, iconSize: 28 })}
      <div class="eb" style="font-size:29px;margin-top:16px">Strictor установлен</div>
      <div class="med fs13" style="color:#27301B;margin-top:10px;line-height:1.55;max-width:560px">Приложение готово к запуску. Ярлык «Strictor» появился в меню «Пуск»${done.autostart ? ', автозапуск при входе включён' : ''}.</div>
      <div class="row wrap gap8 mt16">${chip('Меню «Пуск»', { bg: 'white', fg: 'ink', icon: 'apps', lg: true, iconSize: 16 })}${done.autostart ? chip('Автозапуск', { bg: 'white', fg: 'ink', icon: 'rocket_launch', lg: true, iconSize: 16 }) : ''}${chip('Удаление из меню «Пуск»', { bg: 'white', fg: 'ink', icon: 'delete', lg: true, iconSize: 16 })}</div>
    </div>
    <div class="card mt14" style="padding:16px 20px;border-radius:22px">
      <div class="row gap10">${ms('folder', 18, 'c-ink500')}<span class="sb fs115 c-ink500">Каталог установки</span><span class="sb fs115 pre grow" style="text-align:right">${esc(dest)}</span></div>
    </div>
    <div class="mt16">${btn('Запустить Strictor', 'install-launch', { variant: 'primary', lg: true, full: true })}</div>
    <div class="page-foot-note" style="text-align:center">Установленная копия запустится отдельно — это окно закроется.</div>`
  : `
    <div>
      ${chip('УСТАНОВКА · WINDOWS 10/11', { bg: 'lime-wash', fg: 'ink', icon: 'install_desktop', lg: true, outline: true, cls: 'sb' })}
      <h1>Установить<br>Strictor Desktop?</h1>
      <div class="med" style="font-size:14px;line-height:1.55;color:var(--ink500);max-width:440px;margin-top:16px">Приложение установится для текущего пользователя — без прав администратора. После установки Strictor появится в меню «Пуск» и сможет запускаться вместе с Windows.</div>
      <div class="card mt16" style="padding:14px 16px;border-radius:20px;display:flex;gap:12px;align-items:center">
        ${tile('folder', 'sky-soft', 'sky-text', 38, { radius: 12, iconSize: 20 })}
        <div class="grow"><div class="b fs125">Каталог установки</div><div class="med fs105 muted pre" style="margin-top:3px">${esc(dest)}</div></div>
      </div>
      <div class="card mt12" style="padding:4px 16px;border-radius:20px">
        <div class="row gap12" style="padding:10px 0;border-bottom:1px solid var(--line-soft)">${tile('rocket_launch', 'lime-wash', 'ink', 34, { radius: 11, iconSize: 18 })}<div class="grow"><div class="b fs125">Запускать при входе в Windows</div><div class="med fs105 muted" style="margin-top:2px">Страж запускается вместе с Windows и сразу следит за экраном</div></div>${toggle(!!S.ui.installAutostart, 'install-toggle-autostart')}</div>
        <div class="row gap12" style="padding:10px 0">${tile('delete', 'red-soft', 'red-text', 34, { radius: 11, iconSize: 18 })}<div class="grow"><div class="b fs125">Удаление — из меню «Пуск»</div><div class="med fs105 muted" style="margin-top:2px">Правила, статистика и ключ API сохранятся</div></div></div>
      </div>
      ${err ? `<div class="mt12">${note(err, 'red', 'error')}</div>` : ''}
      <div class="mt16">${btn(busy ? 'Устанавливаем…' : 'Установить', 'install-run', { variant: 'primary', lg: true, full: true, disabled: busy })}</div>
      <button type="button" class="btn link" style="display:flex;margin:10px auto 0" data-action="win-close" ${busy ? 'disabled' : ''}>Не сейчас</button>
      <div class="page-foot-note" style="text-align:center">Strictor Desktop ${esc((S.boot && S.boot.version) || '')} · без прав администратора</div>
    </div>
    ${side}`;
  return `<div class="onb-root">${onbBar('УСТАНОВКА')}<div class="onb-glow"></div><div class="onb-body"><div class="install-wrap">${done ? `<div style="width:620px;max-width:100%">${body}</div>` : `<div class="install-grid">${body}</div>`}</div></div></div>`;
}

function renderIntegrity(error) {
  return `<div class="app-root">
    ${onbBar('Ошибка')}
    <div class="onb-glow"></div>
    <div class="onb-body" style="padding:36px 0 30px;display:flex;justify-content:center">
      <div style="width:900px;max-width:calc(100vw - 80px)">
        <div class="hero-lime" style="padding:26px 28px;border-radius:32px">
          <span class="chip bg-red-soft c-red-text lg"><span class="dot bg-red"></span>ОШИБКА</span>
          <div style="font-size:31px;font-weight:800;margin-top:16px">Файлы состояния повреждены</div>
          <div class="sb" style="font-size:13px;color:#27301B;margin-top:10px;line-height:1.5">Strictor не может безопасно продолжить работу с повреждёнными файлами правил и настроек.</div>
        </div>
        <div class="card mt16" style="padding:22px 24px"><div class="row gap10">${tile('error', 'red-soft', 'red-text', 40, {iconSize: 22})}<div><div class="eb" style="font-size:14px">Что случилось</div><div class="muted med fs115 mt6">Файлы правил или настроек повреждены либо были изменены.</div></div></div></div>
        <div class="card mt14" style="padding:22px 24px">
          <div class="eb" style="font-size:14px">Что делать</div>
          <div class="muted med fs12 mt8" style="line-height:1.55">Переустановите Strictor с очисткой данных и пройдите мастер настройки заново — это удалит локальные правила, статистику и сохранённый ключ API.</div>
        </div>
        <div class="row gap12 mt18">
          ${btn('Открыть диагностику', 'integrity-diag', { variant: 'primary', center: true, full: true, icon: null })}
        </div>
      </div>
    </div>
  </div>`;
}

/* ===================================================================== ONBOARDING */
function onbBar(meta, rightMeta) {
  const pt = (S.boot && S.boot.platform) || {};
  return `<div class="onb-bar">
    <div class="titlebar-drag pywebview-drag-region"></div>
    <div class="row gap10" style="position:relative;z-index:1;pointer-events:none">
      <span class="tile bg-lime c-ink" style="width:26px;height:26px;border-radius:9px">${ms('S', 13)}</span>
      <span class="unb" style="font-size:13px">STRICTOR</span>
      <span class="b c-ink400" style="font-size:9px;letter-spacing:.03em;margin-left:2px">DESKTOP</span>
    </div>
    <div class="row gap8" style="margin-left:auto;position:relative;z-index:1">
      ${rightMeta ? `<span class="meta" style="margin-right:20px">${esc(rightMeta)}</span>` : (meta ? `<span class="meta" style="margin-right:24px">${esc(meta)}</span>` : '')}
      <button type="button" class="win-btn" data-action="win-min" title="Свернуть">${ms('remove')}</button>
      <button type="button" class="win-btn" data-action="win-max" title="Развернуть">${ms('crop_square')}</button>
      <button type="button" class="win-btn close" data-action="win-close" title="${pt.tray ? 'Свернуть в трей' : 'Закрыть окно'}">${ms('close')}</button>
    </div>
  </div>`;
}

function onbSchedule() {
  const o = S.onb;
  const out = [];
  const mainDays = [...o.days].sort((a, b) => a - b);
  if (mainDays.length) out.push({ days: mainDays, start: o.start, end: o.end });
  for (const ex of o.extras || []) if (ex.days && ex.days.length) out.push({ days: [...ex.days].sort((a, b) => a - b), start: ex.start, end: ex.end });
  if (o.weekend) out.push({ days: [5, 6], start: o.weekendStart, end: o.weekendEnd });
  return out;
}
function onbKeyValid() { return !!S.onb.keyChecked && !!S.onb.key.trim(); }

function onbSteps(step) {
  return `<div class="onb-steps">${[1, 2, 3, 4].map(i => `<span class="bar ${i <= step ? 'on' : ''}"></span>`).join('')}<span class="b c-ink500 fs115" style="margin-left:8px">Шаг ${step} из 4</span></div>`;
}
function onbBack(step) {
  return `<div class="row gap12"><button type="button" class="back-btn" data-action="onb-back">${ms('arrow_back', 19)}</button>${onbSteps(step)}</div>`;
}

function renderOnbWelcome() {
  return `<div class="onb-welcome">
    <div>
      ${chip('СТРАЖ ДИСЦИПЛИНЫ', { bg: 'lime-wash', fg: 'ink', icon: 'verified_user', lg: true, outline: true, cls: 'sb' })}
      <h1>Дисциплина<br>без лишних слов.</h1>
      <div class="med" style="font-size:15.5px;line-height:1.5;color:var(--ink500);max-width:560px;margin-top:26px">Strictor следит за тем, что происходит на экране, и возвращает к работе, когда вы теряете фокус.</div>
      <div class="row wrap gap8" style="margin-top:26px">
        ${chip('Правила локально', { bg: 'white', fg: 'ink', icon: 'lock', lg: true, outline: true, iconSize: 16 })}
        ${chip('ИИ-проверка', { bg: 'white', fg: 'ink', icon: 'auto_awesome', lg: true, outline: true, iconSize: 16 })}
        ${chip('Строгий режим', { bg: 'white', fg: 'ink', icon: 'shield', lg: true, outline: true, iconSize: 16 })}
      </div>
      <div style="margin-top:30px;width:430px;max-width:100%">${btn('Настроить за 2 минуты', 'onb-start', { variant: 'primary', lg: true, full: true })}</div>
      <button type="button" class="btn link" style="display:flex;margin:14px auto 0" data-action="onb-start">У меня уже есть ключ</button>
      <div class="dim fs115 med" style="margin-top:56px">4 шага · 2 минуты · можно выйти в любой момент</div>
    </div>
    <div class="onb-hero">
      <div style="position:absolute;left:26px;top:26px;display:flex;flex-direction:column;gap:10px;z-index:2">
        ${chip('DeepSeek Vision', { bg: 'ink', fg: 'lime', icon: 'auto_awesome', lg: true, iconSize: 16 })}
        ${chip('Пауза и подтверждение', { bg: 'white', fg: 'ink', icon: 'hourglass_top', lg: true, iconSize: 16 })}
      </div>
      <img class="statue" src="img/statue_discobolus_ink.png" alt="">
      <div class="float-card" style="left:26px;bottom:26px;width:306px">
        ${tile('bolt', 'lime', 'ink', 46, {radius: 15, iconSize: 24})}
        <div><div class="eb fs15">Ты решаешь.</div><div class="sb fs12 muted" style="margin-top:2px">Страж напоминает.</div></div>
      </div>
      <div class="float-card" style="left:196px;bottom:140px;width:250px">
        ${tile('lock', 'lime-soft', 'ink', 46, {radius: 15, iconSize: 22})}
        <div><div class="eb fs135">Правила локально</div><div class="med fs11 muted" style="margin-top:2px">Не покидают устройство</div></div>
      </div>
    </div>
  </div>`;
}

function renderOnbKey() {
  const o = S.onb;
  const b = o.keyBalance;
  const right = `<div style="position:relative;display:flex;flex-direction:column;gap:14px">
    <div class="quote-dark" style="height:450px;padding:22px 24px;border-radius:26px">
      <img class="statue" src="img/statue_augustus.png" alt="" style="height:82%;right:44px;bottom:22px">
      <div class="c-gold b" style="font-size:10px">МОМЕНТ ЯСНОСТИ</div>
      <div class="geo" style="font-size:24px;line-height:1.4;max-width:360px;margin-top:22px;color:var(--overlay-text)">«У тебя есть власть над своим умом, а не над внешними событиями. Осознай это — и обретёшь силу.»</div>
      <div class="c-gold b" style="font-size:10px;margin-top:22px">— МАРК АВРЕЛИЙ</div>
    </div>
    <div class="card" style="padding:20px 24px;border-radius:24px">
      <div class="eb fs15">Что получит Страж</div>
      <div class="mt12">
        ${['visibility|Видит активное окно и контент', 'auto_awesome|Проверяет смысл через DeepSeek Vision', 'verified_user|Не отправляет доверенные процессы в ИИ'].map(s => { const [ic, t] = s.split('|'); return `<div class="row gap10" style="padding:5px 0">${tile(ic, 'lime-wash', 'ink', 32, {radius: 10, iconSize: 17})}<span class="sb fs125">${t}</span></div>`; }).join('')}
      </div>
    </div>
  </div>`;
  const okBlock = b ? `<div class="row between gap12" style="margin-top:14px"><span class="row gap6 c-green-text b fs12">${ms('check_circle', 17, 'c-green')}Ключ проверен</span><span class="b fs12">Баланс ${esc(b.balance_text)}</span></div>
    <div class="card mt12" style="padding:16px 18px;border-radius:22px;box-shadow:0 4px 14px rgba(11,14,12,.035);display:flex;align-items:center;gap:12px">
      ${tile('gpp_good', 'green-soft', 'green-text', 46, {radius: 15, iconSize: 24})}
      <div class="grow"><div class="eb fs14">Ключ действителен</div><div class="med fs115 muted" style="margin-top:2px">DeepSeek API отвечает · баланс ${b.available ? 'доступен' : 'недостаточен'}</div></div>
      <div style="text-align:right"><div class="eb" style="font-size:24px">${esc(b.balance_text.split(' ')[0] || '—')}</div><div class="b c-ink400 fs10" style="margin-top:2px">${esc(b.balance_text.split(' ').slice(1).join(' ') || 'баланс')} · баланс</div></div>
    </div>` : '';
  return `<div class="onb-wizard">
    <div class="left">
      ${onbBack(1)}
      <h1>Подключите DeepSeek</h1>
      <div class="lead">Ключ нужен, чтобы Страж понимал, что происходит на экране. Проверим его сразу.</div>
      <div class="form-label" style="margin-top:26px">API-КЛЮЧ</div>
      <div class="field ${o.keyError ? 'error' : ''}" style="height:58px;border-radius:18px;border-color:var(--ink);border-width:1.5px">
        ${ms('key', 19)}
        <input id="onb-key-input" type="${o.keyVisible ? 'text' : 'password'}" value="${attr(o.key)}" placeholder="sk-..." autocomplete="off" spellcheck="false" data-onb-input="key" style="font-size:15px;font-weight:600">
        <button type="button" class="icon-btn nb" style="width:34px;height:34px" data-action="onb-key-toggle" title="Показать ключ">${ms(o.keyVisible ? 'visibility_off' : 'visibility', 19)}</button>
      </div>
      ${o.keyError ? `<div class="row gap6 c-red-text sb fs115" style="margin-top:10px">${ms('error', 16)}<span>${esc(o.keyError)}</span></div>` : ''}
      ${okBlock}
      <button type="button" class="row gap10 between" style="width:100%;border:0;background:var(--paper2);border-radius:18px;padding:13px 16px;margin-top:14px;cursor:pointer" data-action="open-url" data-url="https://platform.deepseek.com/api_keys">
        <span class="row gap8 sb fs13">${ms('open_in_new', 19, 'c-ink500')}Где взять ключ? <span class="med c-ink500 fs12">platform.deepseek.com → API keys</span></span>${ms('chevron_right', 20, 'c-ink500')}
      </button>
      <div class="row gap8" style="background:var(--paper2);border-radius:16px;padding:12px 14px;margin-top:12px">${ms('lock', 17, 'c-ink500')}<span class="sb fs115 c-ink500">Ключ хранится только на этом устройстве.</span></div>
      <div class="mt20">${btn(o.keyBusy ? 'Проверяем…' : 'Продолжить', 'onb-next', { variant: 'primary', lg: true, full: true, disabled: !o.key.trim() || o.keyBusy })}</div>
      <button type="button" class="btn link" style="display:flex;margin:12px auto 0" data-action="onb-key-check" ${o.keyBusy || !o.key.trim() ? 'disabled' : ''}>${ms('refresh', 16)}Проверить ещё раз</button>
      <div class="page-foot-note">Нажимая «Продолжить», вы сохраняете ключ только после успешной проверки баланса.</div>
    </div>
    ${right}
  </div>`;
}

function renderOnbHours() {
  const o = S.onb;
  const sched = onbSchedule();
  const hours = scheduleHours(sched);
  const activeDays = new Set(); sched.forEach(iv => iv.days.forEach(d => activeDays.add(d)));
  const totalMin = Math.round(hours * 60);
  const right = `<div class="card onb-form" style="min-height:660px;display:flex;flex-direction:column">
    <div class="caps">РАСПИСАНИЕ</div>
    <h2>Дни недели</h2>
    <div class="day-grid mt16" style="gap:7px">${WEEKDAYS_SHORT.map((d, i) => `<button type="button" class="day-pill ${o.days.includes(i) ? 'on' : ''}" data-action="onb-day" data-day="${i}">${d}</button>`).join('')}</div>
    <div class="row between mt12"><span class="row gap6 sb fs115 c-ink500"><span class="dot bg-lime-deep"></span>${o.days.length} ${plural(o.days.length, 'активный день', 'активных дня', 'активных дней')}</span><span class="b fs12">${hours > 0 ? `${Math.round(hours * 10) / 10} ч в неделю` : 'без защиты'}</span></div>
    <div class="divider"></div>
    <div class="form-label" style="margin-bottom:6px">ИНТЕРВАЛЫ</div>
    <div class="int-row" style="margin-top:0">
      ${tile('schedule', 'lime-soft', 'ink', 40, {radius: 13, iconSize: 22})}
      <div class="grow"><div class="sb fs115 c-ink500">Будни и выбранные дни</div><div class="row gap6 mt4"><input class="int-time" data-onb-time="start" value="${attr(o.start)}" maxlength="5" placeholder="09:00"><span class="dim">—</span><input class="int-time" data-onb-time="end" value="${attr(o.end)}" maxlength="5" placeholder="18:00"></div></div>
    </div>
    ${(o.extras || []).map((ex, idx) => `<div class="int-row">
      ${tile('schedule', 'lime-soft', 'ink', 40, {radius: 13, iconSize: 22})}
      <div class="grow"><div class="sb fs115 c-ink500">Дополнительный интервал</div><div class="row gap6 mt4"><input class="int-time" data-onb-extra="start" data-idx="${idx}" value="${attr(ex.start)}" maxlength="5"><span class="dim">—</span><input class="int-time" data-onb-extra="end" data-idx="${idx}" value="${attr(ex.end)}" maxlength="5"></div></div>
      <button type="button" class="icon-btn nb" data-action="onb-extra-del" data-idx="${idx}" title="Удалить интервал">${ms('delete', 18, 'c-ink400')}</button>
    </div>`).join('')}
    <button type="button" class="row gap8 center sb fs125" style="height:48px;border-radius:16px;background:var(--lime-wash);border:1px solid var(--line);margin-top:12px;cursor:pointer" data-action="onb-extra-add">${ms('add', 19)}Добавить интервал</button>
    <div class="divider"></div>
    <div class="row between"><div><div class="b fs135">Защита по выходным</div><div class="med fs115 muted" style="margin-top:2px">Сб и Вс · <input class="int-time inline-time" data-onb-time="weekendStart" value="${attr(o.weekendStart)}" maxlength="5"> — <input class="int-time inline-time" data-onb-time="weekendEnd" value="${attr(o.weekendEnd)}" maxlength="5"></div></div>${toggle(!!o.weekend, 'onb-weekend')}</div>
    <div style="margin-top:18px">${note('Сокращение или сдвиг интервала — послабление: пауза ' + (o.cooldown || 24) + ' ч и подтверждение. Ужесточения действуют сразу.', 'amber', 'hourglass_top')}</div>
    <div style="margin-top:10px">${note('В строгом режиме новое расписание сохранится только после охлаждения и подтверждения. В мягком — сразу.', 'gray', 'info')}</div>
    <div style="margin-top:auto;padding-top:18px">${btn('Продолжить', 'onb-next', { variant: 'primary', lg: true, full: true })}</div>
  </div>`;
  return `<div class="onb-wizard">
    <div class="left">
      ${onbBack(2)}
      <h1>Когда работать<br>особенно важно</h1>
      <div class="lead">В защищённые часы контролируемые категории запрещены — даже с разрешением. Это время принадлежит работе и учёбе.</div>
      <div class="hero-lime mt24" style="padding:22px 24px;border-radius:28px">
        ${tile('lock_clock', 'ink', 'lime', 42, {radius: 14, iconSize: 23})}
        <div class="eb" style="font-size:17.5px;margin-top:16px">Защита — это заранее принятое решение</div>
        <div class="med" style="font-size:12px;color:#27301B;margin-top:8px;line-height:1.45;max-width:460px">В это время Страж не даёт отвлечься: игры, развлечения и музыка закрыты, даже если лимит ещё не исчерпан.</div>
      </div>
      <div class="caps" style="margin:22px 2px 10px">ПОД ЗАЩИТОЙ</div>
      <div class="row gap10">${[['sports_esports', 'Игры'], ['smart_display', 'Развлечения'], ['music_note', 'Музыка']].map(([ic, n]) => `<div class="card soft" style="flex:1;display:flex;align-items:center;gap:10px;padding:10px 12px;border-radius:18px">${tile(ic, 'lime-soft', 'ink', 34, {radius: 11, iconSize: 19})}<span class="b fs125">${n}</span></div>`).join('')}</div>
      <div class="med fs12 muted mt16" style="line-height:1.5">Образование, работа и общение разрешены всегда — в том числе в защищённые часы. Исключение действует и для защищённых часов, и для лимитов.</div>
    </div>
    ${right}
  </div>`;
}

function renderOnbCooldown() {
  const o = S.onb;
  const presets = [6, 24, 48, 72];
  const right = `<div>
    <div class="card onb-form" style="min-height:600px">
      <div class="caps">ОХЛАЖДЕНИЕ</div>
      <h2>Длительность паузы</h2>
      <div style="background:var(--paper);border-radius:22px;padding:24px;margin-top:20px;display:flex;align-items:center;gap:14px">
        <button type="button" class="step-btn" data-action="onb-cd-dec" title="Меньше">${ms('remove', 24)}</button>
        <div class="row" style="align-items:baseline;gap:8px;min-width:150px;justify-content:center"><span class="eb" style="font-size:52px;line-height:1">${o.cooldown}</span><span class="eb fs24 c-ink500">ч</span></div>
        <button type="button" class="step-btn plus" data-action="onb-cd-inc" title="Больше">${ms('add', 24)}</button>
        <div class="sb fs12 muted" style="margin-left:12px;line-height:1.4">часов<br>пауза</div>
      </div>
      <div class="row wrap gap8 mt16">${presets.map(p => `<button type="button" class="chip lg ${p === o.cooldown ? 'bg-ink c-lime' : 'bg-white c-ink500 outline'}" style="height:38px;border-radius:19px;padding:0 22px;font-size:12px;cursor:pointer" data-action="onb-cd-set" data-value="${p}">${p} ч</button>`).join('')}</div>
      <div class="mt16">${note('Одновременно — только одно изменение. Увеличение охлаждения — ужесточение, применяется сразу.', 'green', 'bolt')}</div>
      <div class="mt10">${note('После паузы изменение вступает в силу только после подтверждения.', 'amber', 'hourglass_top')}</div>
      <div class="mt20">${btn('Продолжить', 'onb-next', { variant: 'primary', lg: true, full: true })}</div>
    </div>
    <div class="quote-dark mt14" style="height:80px;display:flex;align-items:center;justify-content:space-between;padding:0 24px;border-radius:22px">
      <div class="geo" style="font-size:18px;color:var(--overlay-text)">«Часть исцеления — желание исцелиться.»</div><div class="c-gold b fs10">СЕНЕКА</div>
    </div>
  </div>`;
  return `<div class="onb-wizard">
    <div class="left">
      ${onbBack(3)}
      <h1>Пауза перед<br>послаблением</h1>
      <div class="lead">Ужесточения действуют сразу. Любое послабление ждёт охлаждения и подтверждения.</div>
      <div class="card mt24" style="padding:22px 24px;border-radius:24px">
        <div class="eb fs15">Что ждёт охлаждения</div>
        <div class="mt8">${[['tune', 'Правила и лимиты'], ['schedule', 'Защищённые часы'], ['settings', 'Параметры'], ['logout', 'Выход из строгого режима']].map(([ic, t]) => `<div class="row gap12" style="padding:8px 0"><div class="grow row gap12">${tile(ic, 'amber-soft', 'amber-text', 38, {radius: 13, iconSize: 21})}<span class="sb fs13">${t}</span></div>${ms('hourglass_bottom', 18, 'c-ink400')}</div>`).join('')}</div>
      </div>
      <div class="mt16">${note('Одновременно — только одно изменение. Уменьшение охлаждения — тоже послабление: пауза по старому значению.', 'gray', 'info')}</div>
    </div>
    ${right}
  </div>`;
}

function renderOnbWindows() {
  const o = S.onb;
  const pt = (S.boot && S.boot.platform) || {};
  const installed = !!(pt.installed || pt.installed_running);
  const rows = [
    ['Установка', pt.installed_running ? 'Ярлык в меню «Пуск» и автозагрузка готовы' : (installed ? 'Strictor установлен' : 'Strictor работает без установки'), true],
    ['Удаление', 'Из меню «Пуск» или настроек приложения · данные сохраняются', true],
  ];
  const right = `<div class="card onb-form" style="min-height:660px;display:flex;flex-direction:column">
    <div class="caps">ГОТОВНОСТЬ WINDOWS</div>
    <h2>Компоненты системы</h2>
    <div class="mt14">
      <div class="row gap12" style="padding:12px 0;border-bottom:1px solid var(--line-soft)">
        ${tile('rocket_launch', 'lime-wash', 'ink', 40, {radius: 13, iconSize: 21})}
        <div class="grow"><div class="sb fs13">Автозапуск при входе</div><div class="med fs11 muted" style="margin-top:3px">${o.autostart ? 'Страж будет запускаться вместе с Windows' : 'Запуск вручную из меню «Пуск»'}</div></div>
        ${toggle(!!o.autostart, 'onb-autostart')}
      </div>
      ${rows.map(([t, s, ok], i) => `<div class="row gap12" style="padding:12px 0;${i < rows.length - 1 ? 'border-bottom:1px solid var(--line-soft)' : ''}">${tile(ok ? 'verified_user' : 'info', 'lime-wash', 'ink', 40, {radius: 13, iconSize: 21})}<div class="grow"><div class="sb fs13">${t}</div><div class="med fs11 muted" style="margin-top:3px">${esc(s)}</div></div>${ok ? ms('check_circle', 22, 'c-green') : ms('info', 22, 'c-ink400')}</div>`).join('')}
    </div>
    <div style="margin-top:auto;padding-top:18px">${btn('Продолжить', 'onb-next', { variant: 'primary', lg: true, full: true })}</div>
  </div>`;
  return `<div class="onb-wizard">
    <div class="left">
      ${onbBack(4)}
      <h1>Страж готов к работе</h1>
      <div class="lead">Осталось проверить, как запускать Strictor и что с ним делать при необходимости.</div>
      <div class="hero-lime mt24" style="padding:22px 24px;border-radius:28px">
        ${tile('shield', 'ink', 'lime', 44, {radius: 15, iconSize: 24})}
        <div class="eb" style="font-size:18px;margin-top:14px">Всё готово</div>
        <div class="med fs12" style="color:#27301B;margin-top:8px;line-height:1.45;max-width:460px">Strictor следит за экраном и не даёт отвлечься. Правила и статистика остаются на этом устройстве.</div>
      </div>
    </div>
    ${right}
  </div>`;
}

function renderOnbStart() {
  const o = S.onb;
  const sched = onbSchedule();
  const starters = [['gaming', 'Игры', 'Игры и игровые сервисы', 'sports_esports', 'lime-soft', 'ink'], ['entertainment', 'Развлечения', 'Видео, соцсети, стриминг', 'smart_display', 'red-soft', 'red-text'], ['music', 'Музыка', 'Музыка, плееры, плейлисты', 'music_note', 'amber-soft', 'amber-text']];
  const pt = (S.boot && S.boot.platform) || {};
  const bal = onbBalanceText();
  const right = `<div>
    <div class="hero-lime" style="padding:24px 26px;border-radius:28px;min-height:310px">
      ${tile('verified_user', 'ink', 'lime', 44, {radius: 15, iconSize: 24})}
      <div class="eb" style="font-size:25px;margin-top:14px">Всё готово к старту</div>
      <div class="sb fs12" style="color:#35411F;margin-top:6px">4 из 4 шагов · настройки можно изменить позже</div>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:18px">
        ${[['API-ключ', bal], ['Часы', sched.length ? `${Math.round(scheduleHours(sched) * 10) / 10} ч/нед` : 'без защиты'], ['Охлаждение', `${o.cooldown} ч`], ['Автозапуск', o.autostart ? 'включён' : 'выключен']].map(([t1, t2]) => `<div class="row gap8" style="background:#fff;border-radius:18px;padding:12px 14px;box-shadow:0 3px 10px rgba(11,14,12,.05)">${ms('check_circle', 19, 'c-green')}<span class="sb fs115 c-ink500 grow">${t1}</span><span class="b fs115">${esc(t2)}</span></div>`).join('')}
      </div>
    </div>
    <div class="hero-dark mt14" style="padding:18px 20px;border-radius:24px;display:flex;gap:14px;align-items:center">
      ${tile('bolt', 'lime', 'ink', 46, {radius: 15, iconSize: 25})}
      <div><div class="eb fs15">Запуск в мягком режиме</div><div class="med fs115" style="color:#C9D4C1;margin-top:3px">Изменения применяются сразу — без охлаждения и подтверждения. Строгий режим можно включить позже.</div></div>
    </div>
    <div class="mt14">${btn(o.busy ? 'Запускаем…' : 'Запустить в мягком режиме', 'onb-finish', { variant: 'lime', lg: true, full: true, disabled: o.busy })}</div>
    <button type="button" class="btn link" style="display:flex;margin:12px auto 0" data-action="onb-finish-later" ${o.busy ? 'disabled' : ''}>Настрою разрешения позже</button>
    <div class="quote-dark mt18" style="height:172px;padding:20px 24px;border-radius:26px">
      <div class="c-gold b fs10">МОМЕНТ ЯСНОСТИ</div>
      <div class="geo" style="font-size:20px;margin-top:12px;color:var(--overlay-text);line-height:1.4">«Часть исцеления — желание исцелиться.»</div>
      <div class="c-gold b fs10" style="margin-top:12px">— СЕНЕКА</div>
    </div>
  </div>`;
  return `<div class="onb-wizard">
    <div class="left">
      ${onbBack(4)}
      <h1>С чего начнём?</h1>
      <div class="lead">Стартовые разрешения для игр, развлечений и музыки. Позже их можно изменить в разделе «Правила».</div>
      <div class="mt18">${starters.map(([id, name, sub, ic, bg, fg]) => `<div class="start-card">
        ${tile(ic, bg, fg, 42, {radius: 14, iconSize: 23})}
        <div class="grow"><div class="row between"><div><div class="eb fs14">${name}</div><div class="med fs115 muted" style="margin-top:2px">${sub}</div></div>${toggle(!!o.starters[id], 'onb-starter', { data: { starter: id } })}</div>
          <div class="row gap8" style="margin-top:8px">${chip('Запрещено', { bg: 'paper2', fg: 'ink500' })}${chip('0 мин/день', { bg: 'paper2', fg: 'ink500' })}<span class="grow"></span><span class="sb c-ink400 fs105">${o.starters[id] ? 'если включить — 60 мин/день' : 'рекомендуемый старт'}</span></div>
        </div></div>`).join('')}</div>
      <div class="mt14">${note('Все запреты — рекомендуемый старт. Разрешить можно в любой момент; стартовый лимит — 60 мин/день.', 'gray', 'info')}</div>
      ${o.error ? `<div class="mt10">${note(o.error, 'red', 'error')}</div>` : ''}
    </div>
    ${right}
  </div>`;
}
function onbBalanceText() {
  const b = S.onb.keyBalance;
  return b && b.balance_text ? b.balance_text : 'проверен';
}

function renderOnboarding() {
  const step = S.onb.step;
  const metas = ['4 ШАГА · 2 МИНУТЫ', 'ШАГ 1 ИЗ 4', 'ШАГ 2 ИЗ 4', 'ШАГ 3 ИЗ 4', 'ШАГ 4 ИЗ 4', 'ШАГ 4 ИЗ 4'];
  const body = step === 0 ? renderOnbWelcome() : step === 1 ? renderOnbKey() : step === 2 ? renderOnbHours() : step === 3 ? renderOnbCooldown() : step === 4 ? renderOnbWindows() : renderOnbStart();
  return `<div class="onb-root">${onbBar(metas[step] || '')}<div class="onb-glow"></div><div class="onb-body">${body}</div></div>`;
}

/* ===================================================================== OVERVIEW */
function heroStatusBlock(eff) {
  const bal = balanceText();
  if (eff === 'off') {
    return `<div class="hero-white hero-status" style="min-height:224px">
      <div class="row between">${chip('Контроль выключен', { bg: 'red-soft', fg: 'red-text', dot: 'red', md: true, pad: 12 })}${chip('МЯГКИЙ', { bg: 'paper2', fg: 'ink500', md: true })}</div>
      <div class="hero-title">Страж отдыхает</div>
      <div class="hero-sub">Мониторинг остановлен. Правила и лимиты сохранены.</div>
      <div class="mt18">${btn('Включить контроль', 'control-on', { variant: 'lime', center: false, icon: 'arrow_forward', cls: 'lg', style: 'height:46px;border-radius:23px;font-size:13.5px;padding-left:16px' })}</div>
    </div>`;
  }
  const strict = eff === 'strict';
  return `<div class="${strict ? 'hero-dark' : 'hero-lime'} hero-status" style="min-height:${strict ? 212 : 224}px">
    <div class="row between">
      ${chip('Контроль включён', strict ? { bg: 'ink700', fg: 'white', dot: 'green', md: true, style: 'background:#1D2614' } : { bg: 'white', fg: 'ink', dot: 'green', md: true })}
      ${chip(strict ? 'СТРОГИЙ' : 'МЯГКИЙ', strict ? { bg: 'lime', fg: 'ink', md: true } : { bg: 'ink', fg: 'lime', md: true })}
    </div>
    <div class="hero-title">${strict ? 'Строгий режим' : 'Страж на посту'}</div>
    <div class="hero-sub">${strict ? 'Послабления — через паузу, Стража и подтверждение.' : 'Следит за экраном и бережёт ваше время.'}</div>
    <div class="hero-bottom">
      <div><div class="bal-label" style="${strict ? 'color:var(--lime)' : ''}">Баланс DeepSeek</div><div class="bal-value" style="${strict ? 'color:#fff' : ''}">${esc(bal)}</div></div>
    </div>
  </div>`;
}

function overviewLimitsCard() {
  const s = st();
  const off = !s.enabled;
  const cats = leisureCats();
  const rows = cats.map(c => {
    const q = quotaOf(c.id) || {};
    const a = q.allowance || (pol().allowances || {})[c.id] || null;
    const cs = catStyle(c.id);
    const used = Number(q.daily_used_sec || 0), limit = a ? Number(a.daily_minutes) * 60 : 0;
    const pct = limit > 0 ? clamp(used / limit, 0, 1) : 0;
    const full = a && limit > 0 && used >= limit;
    const uc = !a ? 'red-text' : full ? 'red-text' : 'ink';
    const bc = !a ? 'ink300' : full ? 'red' : (c.id === 'music' ? 'amber' : c.id === 'entertainment' ? 'ink' : 'ink');
    const sub = a ? allowanceText(a) : 'Запрещено · разрешение не настроено';
    const usage = !a ? 'Запрещено' : `${Math.round(used / 60)} / ${Math.round(limit / 60)} мин`;
    return `<div class="limit-row ${off ? 'off' : ''} clickable" data-action="nav" data-route="rule" data-category="${esc(c.id)}" style="${off ? 'opacity:.62' : ''}">
      ${tile(cs.icon, cs.bg, cs.fg, 42, {radius: 14, iconSize: 23})}
      <div class="grow">
        <div class="row between gap8"><div><div class="nm">${esc(c.name)}</div><div class="sub">${esc(sub)}</div></div><div class="usage c-${off ? 'ink400' : uc}">${esc(usage)}</div></div>
        <div class="mt10">${progress(off ? 0 : pct, bc, { cls: '' })}</div>
      </div>
    </div>`;
  }).join('');
  return `<div class="card" style="padding:20px 22px;border-radius:24px">
    <div class="row between"><div class="eb fs16">Лимиты на сегодня</div><button type="button" class="btn link" data-action="nav" data-route="rules">Все правила ${ms('chevron_right', 16)}</button></div>
    ${cats.length ? rows : emptyState('category', 'Контролируемых категорий нет', 'Добавьте категорию в разделе «Правила → Категории».')}
  </div>`;
}

function lastCheckCard() {
  const s = st();
  const mon = s.monitor;
  if (!mon || (!mon.decision && !mon.category && !mon.process && !mon.title)) {
    return `<div class="card" style="padding:20px 22px;border-radius:24px">
      <div class="row between"><div class="eb fs15">Последняя проверка</div>${chip('Нет данных', { bg: 'paper2', fg: 'ink500' })}</div>
      ${emptyState('visibility_off', 'Проверок пока нет', S.snap.agent_alive ? 'Страж ещё не оценивал активные окна.' : 'Мониторинг сейчас не работает.')}
    </div>`;
  }
  const vi = verdictInfo(mon.verdict || mon.decision);
  const cs = catStyle(mon.category || 'neutral');
  const title = mon.title || mon.process || mon.activity || 'Активное окно';
  const sub = mon.reason_text || mon.activity || mon.verdict_reason || '—';
  const cat = mon.category ? chip(mon.category_label || catLabel(mon.category), { bg: cs.bg, fg: cs.fg }) : '<span class="muted">—</span>';
  return `<div class="card" style="padding:20px 22px;border-radius:24px">
    <div class="row between"><div class="eb fs15">Последняя проверка</div>${chip(vi.label, { bg: vi.bg, fg: vi.fg })}</div>
    <div class="row gap12 mt14">
      ${tile(cs.icon, vi.bg, vi.fg, 46, {radius: 15, iconSize: 25})}
      <div class="grow"><div class="eb fs14 ellipsis" title="${attr(title)}">${esc(title)}</div><div class="med fs115 muted mt4" style="line-height:1.35;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden">${esc(sub)}</div></div>
      <div class="b c-ink400 fs105 nowrap">${mon.updated_ts ? fmtTime(mon.updated_ts) : ''}</div>
    </div>
    <div class="divider"></div>
    <div class="col gap10">
      <div class="kv"><span class="k">Категория</span><span class="v">${cat}</span></div>
    </div>
    ${mon.process ? `<div class="muted fs105 med" style="margin-top:10px">${esc(mon.process)}${mon.activity ? ' · ' + esc(String(mon.activity).slice(0, 80)) : ''}</div>` : ''}
    <div class="mt14">${btn('Детали проверки', 'monitor-detail', { variant: 'secondary', full: true, center: true, sm: true, icon: 'arrow_forward' })}</div>
  </div>`;
}

function overviewScreen() {
  const s = st();
  const eff = effMode();
  const p = s.pending;
  let pendingBanner = '';
  if (p) {
    pendingBanner = `<button type="button" class="banner-row amber" data-action="nav" data-route="pending">
      ${tile('hourglass_top', 'amber-soft', 'amber-text', 40, { radius: 13, iconSize: 22, style: 'background:#FFE3A8' })}
      <div class="grow"><div class="ttl">${p.can_confirm ? 'Можно подтвердить: ' : 'Отложено: '}${esc(p.summary)}</div>
      <div class="sub"><span data-pending-sub>${p.can_confirm ? 'Охлаждение завершено — осталось подтвердить изменение' : `До подтверждения ${fmtClock(p.remaining_seconds)} · ${fmtDateShort(p.not_before_ts)}`}</span></div></div>
      ${ms('chevron_right', 20, 'c-ink500')}
    </button>`;
  }
  const hint = p
    ? `<button type="button" class="banner-row lime" data-action="nav" data-route="pending">${tile('auto_awesome', 'lime', 'ink', 36, { radius: 12, iconSize: 20 })}<div class="grow"><div class="ttl">Одно изменение за раз</div><div class="sub">Завершите или отмените отложенное — таймер уже идёт</div></div>${ms('chevron_right', 20, 'c-ink500')}</button>`
    : `<button type="button" class="banner-row lime" data-action="nav" data-route="chat">${tile('auto_awesome', 'lime', 'ink', 36, { radius: 12, iconSize: 20 })}<div class="grow"><div class="ttl">Хотите изменить лимит?</div><div class="sub">Скажите об этом в чате</div></div>${ms('chevron_right', 20, 'c-ink500')}</button>`;
  return `<div class="screen">
    ${pageHead({ title: 'Обзор' })}
    <div class="two-col">
      <div class="stack gap16">
        ${heroStatusBlock(eff)}
        ${pendingBanner}
        ${overviewLimitsCard()}
        ${hint}
      </div>
      <div class="stack gap14">
        ${lastCheckCard()}
      </div>
    </div>
  </div>`;
}

/* ===================================================================== CHAT */
function chatResultCard(res) {
  const kind = res.status_kind || (res.pending ? 'pending' : (res.policy_changed || res.state_changed ? 'ok' : ''));
  const lines = res.effect_lines || [];
  const ops = Array.isArray(res.ops) ? res.ops : [];
  if (res.error_text || res.status_code === 'ai_error' || res.status_code === 'guardian_unavailable') {
    return `<div class="chat-card red"><div class="hd">${tile('cloud_off', 'red-soft', 'red-text', 38, { radius: 13, iconSize: 21 })}<div><div class="ttl c-red-text">Страж недоступен</div><div class="sub">${res.status_code === 'guardian_unavailable' ? 'Проверка Стража не удалась — изменение не применено' : 'DeepSeek API не ответил — изменение не применено'}</div></div></div>
      <div class="body mt10 fs125 med">${esc(res.error_text || 'Проверьте подключение к интернету и API-ключ.')}</div></div>`;
  }
  if (kind === 'pending' || res.status_code === 'pending_created') {
    const p = res.pending || (res.status_params && res.status_params.pending) || null;
    const rows = lines.length ? lines.map(l => `<div class="diff-row"><span class="lab">${esc(l)}</span></div>`).join('') : '';
    return `<div class="chat-card amber">
      <div class="hd">${tile('sports_esports', 'lime-soft', 'ink', 38, { radius: 13, iconSize: 21 })}<div class="grow"><div class="ttl">${esc(res.summary || 'Изменение')}</div><div class="sub">Изменение от ИИ</div></div>${chip('Послабление', { bg: 'amber-soft', fg: 'amber-text' })}</div>
      <div class="body"><div class="divider"></div>${rows}
        <div class="note amber mt10">${ms('hourglass_top', 17)}<div class="grow">Охлаждение ${p ? Math.round(p.cooldown_hours || ((st().cooldowns || {}).hours || 0)) : (st().cooldowns || {}).hours} ч${p ? ` · до ${fmtDateShort(p.not_before_ts)}` : ''}</div></div>
        <div class="mt12 row gap10 wrap">${btn('К подтверждению', 'nav', { variant: 'primary', data: { route: 'pending' }, sm: true, full: false })}</div>
        <div class="row gap6 c-ink500 med fs115 mt10">${ms('info', 15)}<span>Правила пока не изменены · подтверждение — после паузы</span></div>
      </div></div>`;
  }
  if (kind === 'reject' || kind === 'error') {
    const title = res.status_code === 'guardian_rejected' ? 'Страж отклонил изменение' : res.status_code === 'pending_exists' ? 'Уже есть отложенное изменение' : 'Изменение не применено';
    const reason = res.guardian_reason || (res.issues_text && res.issues_text[0]) || (res.status_params && res.status_params.reason) || '';
    const detail = (res.issues_text || []).map(t => `<div class="mt6">${esc(t)}</div>`).join('');
    return `<div class="chat-card red">
      <div class="hd">${tile('block', 'red-soft', 'red-text', 38, { radius: 13, iconSize: 21 })}<div><div class="ttl c-red-text">${esc(title)}</div><div class="sub">Послабление не создано · правила не изменены</div></div></div>
      <div class="body mt10 fs125 med c-ink700" style="line-height:1.5">${reason ? esc(reason) : 'Проверьте формулировку и попробуйте ещё раз.'}${detail ? `<div class="muted">${detail}</div>` : ''}</div>
      <div class="body mt10 row gap6 c-ink500 fs115 sb">${ms('lightbulb', 16, 'c-amber-text')}<span>Попробуйте конкретнее: «Разреши YouTube 1 час в день»</span></div>
    </div>`;
  }
  if (kind === 'ok' && (res.policy_changed || res.state_changed || res.status_code === 'applied' || res.status_code === 'applied_demo' || res.status_code === 'no_changes' || (res.effects && res.effects.length))) {
    const demo = res.status_code === 'applied_demo' || (!res.status_code && effMode() === 'demo');
    const noChanges = res.status_code === 'no_changes' || (!res.policy_changed && !res.state_changed && !lines.length);
    if (noChanges) {
      return `<div class="chat-card"><div class="hd">${tile('info', 'paper2', 'ink500', 38, { radius: 13, iconSize: 21 })}<div><div class="ttl">Правила не изменились</div><div class="sub">${esc(res.summary || 'Запрос не потребовал изменений')}</div></div></div></div>`;
    }
    return `<div class="chat-card green">
      <div class="hd">${tile('check_circle', 'green-soft', 'green-text', 38, { radius: 13, iconSize: 23 })}<div><div class="ttl c-green-text">Применено${demo ? ' · мягкий режим' : ''}</div><div class="sub">${esc(res.summary || 'Изменение вступило в силу')}</div></div></div>
      ${lines.length ? `<div class="body"><div class="divider" style="border-color:#D3EEE0"></div>${lines.map(l => `<div class="diff-row"><span class="lab">${esc(l)}</span><span class="new">${ms('check', 15)}</span></div>`).join('')}</div>` : ''}
      <div class="body mt10 row gap6 c-ink500 med fs115">${ms('info', 15)}<span>${res.used_ai ? 'Применено сразу · токены чата учтены' : 'Локальная команда · 0 токенов'}</span></div>
    </div>`;
  }
  return '';
}

function chatRightPanel() {
  const s = st();
  const p = s.pending;
  const mc = modeChip();
  const cool = ((s.config || {}).cooldowns || {}).hours;
  const pendVal = p ? (p.can_confirm ? 'готово' : fmtClock(p.remaining_seconds)) : 'нет';
  const cmds = [
    ['/pending', 'Отложенное изменение', 'hourglass_top', 'amber-soft', 'amber-text', pendVal, !!p, '/pending'],
    ['/confirm', 'Подтвердить', 'check_circle', 'green-soft', 'green-text', p ? (p.can_confirm ? 'сейчас' : 'после паузы') : '—', false, '/confirm'],
    ['/cancel', 'Отменить изменение', 'cancel', 'red-soft', 'red-text', '', false, '/cancel'],
    ['/mode', 'Текущий режим', 'shield', 'lilac-soft', 'lilac-text', mc.label, false, '/mode'],
  ];
  return `<div class="chat-right">
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">Локальные команды</div>
      <div class="med fs11 muted mt4">Без обращения к ИИ и токенов</div>
      <div class="mt10">${cmds.map(([code, title, ic, bg, fg, val, hl, send]) => `<button type="button" class="cmd-row ${hl ? 'hl' : ''}" data-action="chat-cmd" data-cmd="${esc(send)}">${tile(ic, bg, fg, 32, { radius: 11, iconSize: 18 })}<div class="grow"><div class="code">${code}</div><div class="nm">${title}</div></div>${val ? `<span class="val ${p && code === '/pending' && !p.can_confirm ? 'timer' : ''}" ${p && code === '/pending' ? 'data-cmd-timer' : ''}>${esc(val)}</span>` : ''}</button>`).join('')}</div>
      <div class="divider" style="margin-bottom:8px"></div>
      <div class="row gap6 c-ink400 sb fs105">${ms('offline_bolt', 15)}<span>Работают офлайн · 0 токенов</span></div>
    </div>
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">Как это работает</div>
      <div class="mt10">${[['auto_awesome', 'lime-soft', 'ink', 'Страж проверяет последствия'], ['bolt', 'green-soft', 'green-text', 'Ужесточения — сразу'], ['hourglass_top', 'amber-soft', 'amber-text', 'Послабления — пауза и подтверждение']].map(([ic, bg, fg, t]) => `<div class="row gap10" style="padding:5px 0">${tile(ic, bg, fg, 32, { radius: 11, iconSize: 18 })}<span class="sb fs12">${t}</span></div>`).join('')}</div>
      <div class="med fs11 muted" style="margin-top:10px">Одно изменение за раз: новое ждёт завершения текущего.</div>
    </div>
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">Контекст</div>
      <div class="col gap10 mt12">
        <div class="kv"><span class="k">Режим</span><span class="v">${chip(mc.label, { bg: mc.bg, fg: mc.fg })}</span></div>
        <div class="kv"><span class="k">Охлаждение</span><span class="v">${cool != null ? cool + ' ч' : '—'}</span></div>
        <div class="kv"><span class="k">Отложенное</span><span class="v" style="${p ? 'color:var(--amber-text)' : 'color:var(--ink400)'}">${p ? 'ожидает' : 'нет'}</span></div>
      </div>
    </div>
  </div>`;
}

function chatScreen() {
  const s = st();
  const mc = modeChip();
  const ai = apiInfo();
  const msgs = S.chat.messages;
  const prompts = [['sports_esports', 'lime-soft', 'ink', 'Разреши игры 2 часа раз в два дня'], ['block', 'red-soft', 'red-text', 'Запрети шортсы по утрам'], ['hourglass_top', 'amber-soft', 'amber-text', 'Увеличь охлаждение до 48 часов'], ['speed', 'lilac-soft', 'lilac-text', 'Сделай интервал проверки 0,5 с']];
  let feed = '';
  if (!msgs.length) {
    feed = `<div class="msg-guardian">${avatar(40)}<div class="bubble" style="max-width:560px">Привет! Я помогу настроить правила словами. Напишите, что изменить, — проверю последствия и подготовлю изменение.</div></div>
      <div class="caps" style="margin:14px 2px 0">ПОПРОБУЙТЕ СПРОСИТЬ</div>
      <div class="chat-prompts" style="margin-top:0">${prompts.map(([ic, bg, fg, text]) => `<button type="button" class="prompt-btn" data-action="chat-prompt" data-text="${attr(text)}">${tile(ic, bg, fg, 32, { radius: 11, iconSize: 18 })}<span>${text}</span>${ms('arrow_forward', 17, 'arr')}</button>`).join('')}</div>`;
  } else {
    feed = msgs.map(m => {
      if (m.role === 'user') return `<div class="msg-user">${esc(m.text)}</div>`;
      return `<div class="msg-guardian">${avatar(34)}<div class="grow" style="min-width:0"><div class="bubble" style="display:inline-block;max-width:560px">${esc(m.text)}</div>${m.result ? chatResultCard(m.result) : ''}</div></div>`;
    }).join('');
  }
  const busy = S.ui.chatBusy;
  return `<div class="chat-page">
    <div class="chat-head">
      <div class="row between">
        <div><h1 style="margin:0;font-size:26px;font-weight:800">Чат со Стражем</h1>
          <div class="row gap8 mt10">${chip(mc.label, { bg: mc.bg, fg: mc.fg })}${chip(ai.label, { bg: 'white', fg: 'ink500', dot: ai.dot, pdot: true, outline: true, cls: 'sb', dotSize: 6 })}</div></div>
        <div class="row gap8">${iconBtn('history', 'chat-clear', { title: 'Очистить историю чата' })}</div>
      </div>
    </div>
    <div class="chat-cols">
      <div class="chat-left">
        <div class="chat-feed" id="chat-feed">${feed}${busy ? `<div class="msg-guardian">${avatar(34)}<div class="bubble"><span class="busy-dot"></span> <span class="busy-dot" style="animation-delay:.15s;margin-left:4px"></span> <span class="busy-dot" style="animation-delay:.3s;margin-left:4px"></span> <span class="muted" style="margin-left:8px">Страж думает…</span></div></div>` : ''}</div>
        <div class="chat-dock">
          <div class="chat-hint">Опишите изменение словами</div>
          <div class="input-dock">
            ${tile('bolt', 'lime-soft', 'ink', 36, { radius: 12, iconSize: 20 })}
            <input id="chat-input" type="text" placeholder="${S.chat.messages.length ? 'Опишите изменение…' : 'Опишите изменение…'}" value="${attr(S.ui.chatDraft || '')}" data-chat-input autocomplete="off" ${busy ? 'disabled' : ''}>
            <button type="button" class="send-btn" data-action="chat-send" title="Отправить" ${busy || !(S.ui.chatDraft || '').trim() ? 'disabled' : ''}>${ms('arrow_upward', 21)}</button>
          </div>
        </div>
      </div>
      ${chatRightPanel()}
    </div>
  </div>`;
}

Object.assign(window, {
  st, pol, cfg, pstats, leisureCats, catById, catLabel, quotaOf, effMode, modeChip, apiInfo, balanceText, nowTs,
  pendingOf, allowanceText, daysLabel, polWindow, shellTitlebar, sidebar, pageHead, crumbFor, sidebarActive,
  renderIntegrity, renderInstall, onbBar, onbSchedule, renderOnboarding, overviewScreen, chatScreen, heroStatusBlock,
  chatRightPanel, chatResultCard, lastCheckCard, overviewLimitsCard, onbBalanceText,
});
