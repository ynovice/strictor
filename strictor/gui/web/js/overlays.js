/* Strictor Desktop UI — dialogs, drawers, confirmation quote, toasts. */
'use strict';

function modalHtml() {
  const m = S.ui.modal;
  if (!m) return '';
  const s = st();
  const cool = ((((s || {}).config || {}).cooldowns) || {}).hours ?? 24;
  const closeBtn = `<button type="button" class="dialog-close" data-action="modal-close" title="Закрыть">${ms('close', 19)}</button>`;
  let body = '';
  if (m.type === 'enable-strict') {
    body = `${tile('lock', 'lime', 'ink', 46, { radius: 15, iconSize: 24 })}${closeBtn}
      <h2>Включить строгий режим?</h2>
      <div class="dialog-text">Это ужесточение — применится сразу. Вернуть мягкий режим или выключить контроль можно будет только через охлаждение ${cool} ч и цитату.</div>
      <div class="panel mt16">${checkLine('Правила и лимиты останутся прежними')}${checkLine('Послабления — через Стража, паузу и цитату', 'hourglass_top', 'amber-text')}</div>
      <div class="dialog-actions">${btn('Включить строгий режим', 'modal-confirm', { variant: 'primary', full: true, lg: true, data: { kind: 'enable-strict' } })}${btn('Остаться в мягком', 'modal-close', { variant: 'secondary', full: true, center: true, icon: null })}</div>`;
  } else if (m.type === 'disable-demo') {
    body = `${tile('power_settings_new', 'red-soft', 'red-text', 46, { radius: 15, iconSize: 25 })}${closeBtn}
      <h2>Выключить контроль?</h2>
      <div class="dialog-text">Мониторинг и оверлеи остановятся сразу. Включить контроль можно одним нажатием.</div>
      <div class="mt14">${note('При следующем включении откроется мягкий режим с прежними правилами и лимитами.', 'gray', 'info')}</div>
      <div class="dialog-actions">${btn('Выключить контроль', 'modal-confirm', { variant: 'danger', full: true, lg: true, data: { kind: 'disable-demo' }, icon: 'power_settings_new' })}${btn('Оставить включённым', 'modal-close', { variant: 'secondary', full: true, center: true, icon: null })}</div>`;
  } else if (m.type === 'exit-strict' || m.type === 'disable-strict') {
    const title = m.type === 'exit-strict' ? 'Выход из строгого режима' : 'Выключить контроль?';
    const text = m.type === 'exit-strict' ? `Это послабление. Контроль продолжит работать по текущим правилам ещё ${cool} ч, затем нужно будет ввести стоическую цитату.` : `Это послабление. Контроль продолжит работать в строгом режиме ещё ${cool} ч, затем нужно будет ввести стоическую цитату и подтвердить выключение.`;
    const sub = m.type === 'exit-strict' ? 'Переход в мягкий режим · после паузы — цитата' : 'Выключение контроля · после паузы — цитата';
    const lab = m.type === 'exit-strict' ? 'Запросить выход в мягкий режим' : 'Запросить выключение';
    body = `${tile('hourglass_top', 'amber-soft', 'amber-text', 46, { radius: 15, iconSize: 25 })}${closeBtn}
      <h2>${title}</h2>
      <div class="dialog-text">${text}</div>
      <div class="note amber mt16" style="padding:14px 16px">${tile('hourglass_bottom', 'amber-soft', 'amber-text', 40, { radius: 13, iconSize: 22, style: 'background:#FFE3A8' })}<div class="grow" style="margin-left:4px"><div class="b fs13" style="color:var(--ink)">Будет отложено на ${cool} ч</div><div class="sb fs11" style="margin-top:2px">${sub}</div></div></div>
      <div class="dialog-actions">${btn(lab, 'modal-confirm', { variant: 'primary', full: true, lg: true, data: { kind: m.type } })}${btn(m.type === 'exit-strict' ? 'Остаться в строгом' : 'Остаться включённым', 'modal-close', { variant: 'secondary', full: true, center: true, icon: null })}</div>`;
  } else if (m.type === 'cancel-pending') {
    const p = pendingOf() || {};
    body = `${tile('delete', 'red-soft', 'red-text', 46, { radius: 15, iconSize: 24 })}${closeBtn}
      <h2>Отменить отложенное изменение?</h2>
      <div class="dialog-text">«${esc(p.summary || 'Изменение')}» будет удалено из ожидания. Действующие правила не изменятся.</div>
      <div class="note amber mt16" style="padding:14px 16px">${tile('hourglass_top', 'amber-soft', 'amber-text', 40, { radius: 13, iconSize: 22, style: 'background:#FFE3A8' })}<div class="grow" style="margin-left:4px"><div class="b" style="font-size:10.5px">Ожидает подтверждения</div><div class="b fs12 mt4" style="color:var(--ink)">${esc((p.summary || 'Изменение').slice(0, 70))}${p.can_confirm ? '' : ' · ' + fmtClock(p.remaining_seconds)}</div></div></div>
      <div class="dialog-actions">${btn('Оставить как есть', 'modal-close', { variant: 'primary', full: true, lg: true })}${btn('Отменить изменение', 'modal-confirm', { variant: 'danger-soft', full: true, center: true, data: { kind: 'cancel-pending' } })}</div>`;
  } else if (m.type === 'applied') {
    const r = m.result || {};
    const lines = r.effect_lines || [];
    body = `${tile('check', 'lime', 'ink', 46, { radius: 15, iconSize: 26, circle: true })}${closeBtn}
      <h2>Изменение применено</h2>
      <div class="dialog-text">${esc(r.summary || 'Новое правило вступило в силу.')}</div>
      ${lines.length ? `<div class="panel mt16" style="display:flex;flex-direction:column;gap:8px">${lines.map(l => `<div class="row gap8"><span class="c-green-text">${ms('check_circle', 17, 'c-green')}</span><span class="sb fs12 c-ink700">${esc(l)}</span></div>`).join('')}</div>` : ''}
      <div class="dialog-actions">${btn('К правилам', 'modal-confirm', { variant: 'primary', full: true, lg: true, data: { kind: 'applied-rules' } })}${btn('Остаться здесь', 'modal-close', { variant: 'secondary', full: true, center: true, icon: null })}</div>`;
  } else if (m.type === 'lastcheck') {
    const mon = s && s.monitor;
    const rows = mon ? [['Приложение', mon.process || '—'], ['Заголовок окна', mon.title || '—'], ['Активность', mon.activity || '—'], ['Категория', mon.category_label || mon.category || '—'], ['Вердикт', mon.verdict || mon.decision || '—'], ['Причина решения', mon.reason_text || '—'], ['Время решения', mon.updated_ts ? fmtDateShort(mon.updated_ts) : '—']] : [];
    body = `${tile('fact_check', 'lime-soft', 'ink', 46, { radius: 15, iconSize: 25 })}${closeBtn}<h2>Детали последней проверки</h2>
      <div class="dialog-text">Данные решения Стража по последнему активному окну.</div>
      <div class="panel mt16" style="display:flex;flex-direction:column;gap:9px;max-height:380px;overflow:auto">${rows.map(([k, v]) => `<div class="kv"><span class="k">${esc(k)}</span><span class="v" style="max-width:330px">${esc(v)}</span></div>`).join('') || '<div class="muted">Нет данных проверки.</div>'}</div>
      <div class="dialog-actions">${btn('Закрыть', 'modal-close', { variant: 'secondary', full: true, center: true, icon: null })}</div>`;
  } else if (m.type === 'exit-app') {
    body = `${tile('keyboard_arrow_down', 'amber-soft', 'amber-text', 46, { radius: 15, iconSize: 26 })}${closeBtn}
      <h2>Выйти из интерфейса?</h2>
      <div class="dialog-text">Окно закроется, но Страж продолжит работать в фоне и следить за экраном. Открыть интерфейс снова можно из трея или ярлыка <b>Strictor</b> в меню «Пуск».</div>
      <div class="dialog-actions">${btn('Выйти из интерфейса', 'modal-confirm', { variant: 'danger', full: true, lg: true, data: { kind: 'exit-app' } })}${btn('Остаться', 'modal-close', { variant: 'secondary', full: true, center: true, icon: null })}</div>`;
  } else if (m.type === 'revoke-allowance') {
    const strict = effMode() === 'strict';
    body = `${tile('block', 'red-soft', 'red-text', 46, { radius: 15, iconSize: 24 })}${closeBtn}
      <h2>Отозвать разрешение «${esc(m.name || 'категория')}»?</h2>
      <div class="dialog-text">Категория станет полностью запрещена — даже вне защищённых часов и в пределах прежних лимитов.</div>
      <div class="mt14">${note('Отзыв разрешения — ужесточение: запрет вступает в силу сразу, без паузы и цитаты — и в мягком режиме, и в строгом.', strict ? 'amber' : 'gray', strict ? 'bolt' : 'info')}</div>
      <div class="dialog-actions">${btn('Отозвать разрешение', 'modal-confirm', { variant: 'danger', full: true, lg: true, data: { kind: 'revoke-allowance', category: m.category }, icon: 'block' })}${btn('Оставить разрешение', 'modal-close', { variant: 'secondary', full: true, center: true, icon: null })}</div>`;
  } else if (m.type === 'uninstall') {
    const purge = !!S.ui.uninstallPurge;
    body = `${tile('delete', 'red-soft', 'red-text', 46, { radius: 15, iconSize: 24 })}${closeBtn}
      <h2>Удалить Strictor?</h2>
      <div class="dialog-text">Приложение, ярлыки в меню «Пуск» и автозапуск будут удалены. Фоновый Страж остановится.</div>
      <div class="panel mt16" style="display:flex;align-items:center;gap:12px;padding:14px 16px">
        <div class="grow"><div class="b fs125">Также удалить данные и API-ключ</div><div class="med fs11 muted" style="margin-top:3px">Правила, статистика и сохранённый ключ будут удалены без возможности восстановления</div></div>
        ${toggle(purge, 'uninstall-purge-toggle')}
      </div>
      <div class="dialog-actions">${btn('Удалить Strictor', 'modal-confirm', { variant: 'danger', full: true, lg: true, data: { kind: 'uninstall-app' }, icon: 'delete' })}${btn('Отмена', 'modal-close', { variant: 'secondary', full: true, center: true, icon: null })}</div>`;
  } else if (m.type === 'confirm') {
    body = `${tile(m.icon || 'info', 'amber-soft', 'amber-text', 46, { radius: 15, iconSize: 25 })}${closeBtn}<h2>${esc(m.title || 'Подтвердить действие?')}</h2><div class="dialog-text">${esc(m.text || '')}</div>
      <div class="dialog-actions">${btn(m.confirmLabel || 'Подтвердить', 'modal-confirm', { variant: m.danger ? 'danger' : 'primary', full: true, lg: true, data: { kind: m.kind } })}${btn(m.cancelLabel || 'Отмена', 'modal-close', { variant: 'secondary', full: true, center: true, icon: null })}</div>`;
  }
  return `<div class="scrim" data-action="modal-scrim"><div class="dialog" role="dialog" aria-modal="true" data-stop="1">${body}</div></div>`;
}

function quoteHtml() {
  const ch = S.ui.challenge;
  if (!ch) return '';
  const err = S.ui.quoteError || '';
  const draft = S.ui.quoteDraft || '';
  const iconName = ch.kind === 'pending_confirm' ? 'edit_note' : ch.kind === 'apply_config' ? 'tune' : 'lock';
  const bg = ch.kind === 'pending_confirm' ? 'lime' : 'lime';
  return `<div class="scrim"><div class="dialog" role="dialog" aria-modal="true" style="width:600px">
    <button type="button" class="dialog-close" data-action="quote-cancel" title="Отмена">${ms('close', 19)}</button>
    ${tile(iconName, bg, 'ink', 46, { radius: 15, iconSize: 24 })}
    <h2>${esc(ch.title || 'Подтвердите изменение')}</h2>
    <div class="dialog-text">${esc(ch.summary || 'Чтобы применить изменение, перепечатайте цитату стоиков.')}</div>
    <div class="quote-dark mt14" style="padding:20px 22px;border-radius:22px">
      <div class="c-gold b" style="font-size:10px">МОМЕНТ ЯСНОСТИ</div>
      <div class="geo quote-lines" style="font-size:22px;line-height:1.42;color:var(--overlay-text);margin-top:12px;user-select:text">«${esc(ch.quote.text)}»</div>
      <div class="c-gold b" style="font-size:10px;margin-top:14px">— ${esc(ch.quote.author.toUpperCase())}</div>
    </div>
    <div class="row between mt14" style="margin-bottom:8px"><span class="caps">ПЕРЕПЕЧИТАЙТЕ ЦИТАТУ</span><span class="b fs115" style="color:${err ? 'var(--red-text)' : 'var(--ink500)'}">Попытка ${ch.attempt || 1} из ${ch.max_attempts || 5}</span></div>
    <textarea id="quote-input" class="quote-input ${err ? 'error' : ''}" placeholder="Начните вводить цитату…" spellcheck="false" autocomplete="off" ${S.ui.quoteBusy ? 'disabled' : ''}>${esc(draft)}</textarea>
    <div class="row between mt10" style="min-height:20px">
      <div class="row gap6 sb fs115" style="color:${err ? 'var(--red-text)' : 'var(--ink500)'}">${err ? ms('error', 17, 'c-red') : ms('info', 17, 'c-ink400')}<span id="quote-error">${esc(err || 'Регистр, знаки и пробелы не важны')}</span></div>
      <span class="med fs115 c-ink400"><span id="quote-count">${draft.length}</span> / ${ch.quote.text.length}</span>
    </div>
    <div class="dialog-actions" style="margin-top:16px">
      ${btn(S.ui.quoteBusy ? 'Проверяем…' : 'Подтвердить', 'quote-submit', { variant: 'primary', full: true, lg: true, icon: 'check', center: true, disabled: !!S.ui.quoteBusy || !draft.trim() })}
      ${btn('Отмена', 'quote-cancel', { variant: 'secondary', full: true, center: true, icon: null, disabled: !!S.ui.quoteBusy })}
    </div>
    <div class="med fs105 c-ink400" style="text-align:center;margin-top:10px">${ch.kind === 'pending_confirm' ? 'После верной цитаты отложенное изменение вступит в силу.' : 'Подтверждение не расходует токены DeepSeek.'}</div>
  </div></div>`;
}

function drawerPreviewHtml() {
  const dr = S.ui.drawer;
  if (!dr) return '';
  const pv = dr.preview;
  if (!pv) return `<div class="med fs115 muted">Проверяем последствия…</div>`;
  if (!pv.valid) return `<div class="note red">${ms('error', 17)}<div class="grow">${esc((pv.issues || ['Проверьте параметры']).join('; '))}</div></div>`;
  if (!pv.has_changes) return `<div class="note gray">${ms('info', 17)}<div class="grow">${esc(pv.no_change_text || 'Значения не изменились.')}</div></div>`;
  const cd = Math.round(Number(pv.cooldown_hours) || 0);
  return `${pv.requires_cooling ? `<div class="note amber mb8">${ms('hourglass_top', 17)}<div class="grow"><b>Послабление.</b> ${cd > 0 ? `В строгом режиме изменение ждёт ${cd} ч и подтверждения цитатой.` : 'В строгом режиме изменение ждёт подтверждения цитатой.'}</div></div>` : ''}
    ${(pv.effect_lines || []).map(l => `<div class="check-line">${ms(pv.requires_cooling ? 'hourglass_bottom' : 'bolt', 16, pv.requires_cooling ? 'c-amber-text' : 'c-green-text')}<div class="grow">${esc(l)}</div></div>`).join('')}`;
}

function drawerLabel() {
  const dr = S.ui.drawer;
  if (!dr) return '';
  if (dr.type === 'allowance') {
    const v = dr.values;
    const strict = effMode() === 'strict';
    const pv = dr.preview;
    if (pv && pv.valid && pv.has_changes && strict && pv.requires_cooling) { const cd = Math.round(Number(pv.cooldown_hours) || 0); return cd > 0 ? `Отложить на ${cd} ч` : 'Отложить на подтверждение'; }
    if (pv && pv.valid && pv.has_changes && strict && !pv.requires_cooling) return 'Подтвердить и сохранить';
    return dr.isNew ? 'Сохранить разрешение' : 'Сохранить изменения';
  }
  if (dr.type === 'deny') {
    const pv = dr.preview;
    const strict = effMode() === 'strict';
    if (pv && pv.valid && pv.has_changes && strict && !pv.requires_cooling) return 'Подтвердить и добавить';
    return 'Добавить запрет';
  }
  return 'Сохранить';
}

function drawerHtml() {
  const dr = S.ui.drawer;
  if (!dr) return '';
  const close = `<button type="button" class="dialog-close" data-action="drawer-close" title="Закрыть">${ms('close', 19)}</button>`;
  const pv = dr.preview;
  const valid = !pv || pv.valid;
  const disabled = !!S.ui.drawerBusy || !valid;
  let head = '', body = '';
  if (dr.type === 'allowance') {
    const v = dr.values;
    const c = catById(dr.category) || { id: dr.category, name: dr.category };
    const daily = clamp(Number(v.daily_minutes) || 0, 0, 1440);
    const sliderVal = clamp(daily, 30, 240);
    const sliderFrac = (sliderVal - 30) / 210;
    const ticks = [30, 60, 90, 120, 180, 240];
    head = `<h2>Дневной лимит</h2><div class="med fs12 muted" style="margin-top:6px">Правило «${esc(c.name)}» · ${dr.isNew ? 'новое разрешение' : `было ${dr.orig.daily_minutes} мин`}</div>${close}`;
    body = `
      <div class="row" style="align-items:baseline;gap:8px;margin-top:2px"><span class="eb" style="font-size:48px;line-height:1" id="dr-big">${daily}</span><span class="eb fs19 c-ink500">мин</span><span class="grow"></span>${!dr.isNew ? chip(`Было ${dr.orig.daily_minutes} мин`, { bg: 'paper2', fg: 'ink500', md: true }) : chip('Новое разрешение', { bg: 'lime-wash', fg: 'green-text', md: true })}</div>
      <div class="mt20">
        <div class="row between med fs105 c-ink400" style="margin-bottom:8px"><span>${ms('schedule', 14, '', 'vertical-align:-2px;margin-right:4px')}30 мин</span><span>240 мин</span></div>
        <div style="position:relative;height:28px">
          <div style="position:absolute;left:0;right:0;top:10px;height:8px;border-radius:4px;background:var(--line)"></div>
          <div id="dr-slider-fill" style="position:absolute;left:0;top:10px;height:8px;border-radius:4px;background:var(--lime);width:${sliderFrac * 100}%"></div>
          <div id="dr-slider-thumb" style="position:absolute;top:0;left:${sliderFrac * 100}%;transform:translateX(-50%);width:28px;height:28px;border-radius:50%;background:var(--ink);box-shadow:0 3px 8px rgba(11,14,12,.25);display:grid;place-items:center;pointer-events:none"><span style="width:8px;height:8px;border-radius:50%;background:var(--lime)"></span></div>
          <input type="range" min="30" max="240" step="10" value="${sliderVal}" data-dr-slider aria-label="Дневной лимит" style="position:absolute;inset:0;width:100%;height:28px;margin:0;opacity:0;cursor:pointer">
        </div>
        <div class="row between" style="margin-top:6px">${ticks.map(t => `<span class="b fs105" style="color:${t === daily ? 'var(--ink)' : 'var(--ink400)'};transform:translateX(${t === 30 ? '-20%' : t === 240 ? '-80%' : '-50%'})">${t}</span>`).join('')}</div>
      </div>
      <div class="divider"></div>
      <div class="caps" style="margin-bottom:8px">УСЛОВИЯ РАЗРЕШЕНИЯ</div>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px">
        <div><div class="sb fs105 c-ink500" style="margin-bottom:5px">Дневной лимит, мин</div><div class="field sm"><input data-dr-num="daily_minutes" type="number" min="1" max="1440" value="${attr(v.daily_minutes)}"></div></div>
        <div><div class="sb fs105 c-ink500" style="margin-bottom:5px">Недельный лимит, мин</div><div class="field sm"><input data-dr-num="weekly_minutes" type="number" min="1" max="10080" value="${v.weekly_minutes ?? ''}" placeholder="без лимита"></div></div>
        <div><div class="sb fs105 c-ink500" style="margin-bottom:5px">Лимит сессии, мин</div><div class="field sm"><input data-dr-num="session_minutes" type="number" min="1" max="1440" value="${v.session_minutes ?? ''}" placeholder="без лимита"></div></div>
        <div><div class="sb fs105 c-ink500" style="margin-bottom:5px">Дней в неделю (1–7)</div><div class="field sm"><input data-dr-num="max_days_per_week" type="number" min="1" max="7" value="${v.max_days_per_week ?? ''}" placeholder="без ограничения"></div></div>
        <div><div class="sb fs105 c-ink500" style="margin-bottom:5px">Дней отдыха (0–14)</div><div class="field sm"><input data-dr-num="rest_days_between" type="number" min="0" max="14" value="${v.rest_days_between ?? 0}"></div></div>
        <div><div class="sb fs105 c-ink500" style="margin-bottom:5px">Дни недели</div><div class="row gap4">${WEEKDAYS_SHORT.map((d, i) => { const days = v.allowed_days == null ? [0, 1, 2, 3, 4, 5, 6] : v.allowed_days; return `<button type="button" class="day-pill sm ${days.includes(i) ? 'on' : ''}" style="height:38px;min-width:0;padding:0 4px;font-size:11px" data-action="drawer-day" data-field="allowed" data-day="${i}">${d}</button>`; }).join('')}</div></div>
      </div>
      <div class="divider"></div>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px">
        <div><div class="sb fs105 c-ink500" style="margin-bottom:5px">Окно доступа: с</div><div class="field sm"><input data-dr-win="start" value="${attr(v.window && v.window.start || '')}" maxlength="5" placeholder="18:00"></div></div>
        <div><div class="sb fs105 c-ink500" style="margin-bottom:5px">по</div><div class="field sm"><input data-dr-win="end" value="${attr(v.window && v.window.end || '')}" maxlength="5" placeholder="23:00"></div></div>
      </div>
      <div class="mt10"><div class="sb fs105 c-ink500" style="margin-bottom:5px">Заметка</div><div class="field sm"><input data-dr-field="note" value="${attr(v.note || '')}" maxlength="200" placeholder="Например, вечерние сессии"></div></div>
      <div class="divider"></div>
      <div class="caps" style="margin-bottom:8px">ЧТО ИЗМЕНИТСЯ</div>
      <div id="drawer-preview" style="min-height:44px">${drawerPreviewHtml()}</div>`;
  } else if (dr.type === 'deny') {
    const v = dr.values;
    const cats = pol().categories || [];
    head = `<h2>Новый запрет</h2><div class="med fs12 muted" style="margin-top:6px">Правило-запрет для контролируемых категорий</div>${close}`;
    body = `
      <div class="sb fs105 c-ink500" style="margin-bottom:5px">Что запрещено</div>
      <div class="field"><select data-deny-field="category">${[['any_leisure', 'Любые контролируемые категории'], ...cats.filter(c => c.kind === 'leisure').map(c => [c.id, c.name])].map(([val, lab]) => `<option value="${val}" ${String(v.category || 'any_leisure') === val ? 'selected' : ''}>${esc(lab)}</option>`).join('')}</select></div>
      <div class="mt12"><div class="sb fs105 c-ink500" style="margin-bottom:5px">Текст правила</div><div class="field"><input data-deny-field="text" value="${attr(v.text || '')}" maxlength="300" placeholder="Например, шортсы по утрам"></div></div>
      <div class="mt12"><div class="sb fs105 c-ink500" style="margin-bottom:5px">Признак контента в окне (необязательно)</div><div class="field"><input data-deny-field="content_hint" value="${attr(v.content_hint || '')}" maxlength="300" placeholder="shorts, reels, клипы"></div></div>
      <div class="mt12"><div class="sb fs105 c-ink500" style="margin-bottom:5px">Дни недели</div><div class="row gap4">${WEEKDAYS_SHORT.map((d, i) => { const days = v.days == null ? [0, 1, 2, 3, 4, 5, 6] : v.days; return `<button type="button" class="day-pill sm ${days.includes(i) ? 'on' : ''}" style="height:38px;min-width:0;padding:0 4px;font-size:11px" data-action="drawer-day" data-field="deny-days" data-day="${i}">${d}</button>`; }).join('')}</div></div>
      <div class="row gap10 mt12"><div class="grow"><div class="sb fs105 c-ink500" style="margin-bottom:5px">Окно: с</div><div class="field sm"><input data-deny-win="start" value="${attr(v.window && v.window.start || '')}" maxlength="5" placeholder="09:00"></div></div><div class="grow"><div class="sb fs105 c-ink500" style="margin-bottom:5px">по</div><div class="field sm"><input data-deny-win="end" value="${attr(v.window && v.window.end || '')}" maxlength="5" placeholder="12:00"></div></div></div>
      <div class="divider"></div>
      <div class="caps" style="margin-bottom:8px">ЧТО ИЗМЕНИТСЯ</div>
      <div id="drawer-preview" style="min-height:44px">${drawerPreviewHtml()}</div>`;
  }
  const canDelete = dr.type === 'allowance' && !dr.isNew;
  return `<div class="drawer-wrap"><div class="scrim" data-action="drawer-scrim"></div><aside class="drawer" role="dialog" aria-modal="true">
    <div style="flex:none">${head}</div>
    <div class="drawer-body mt16">${body}</div>
    <div class="drawer-foot">
      <div class="dialog-actions" style="margin-top:0">
        ${btn(drawerLabel(), 'drawer-save', { variant: 'primary', full: true, lg: true, disabled })}
        ${btn('Отмена', 'drawer-close', { variant: 'secondary', full: true, center: true, icon: null, disabled: !!S.ui.drawerBusy })}
      </div>
    </div>
  </aside></div>`;
}

function renderOverlayRoot() {
  const root = document.getElementById('overlay-root');
  if (!root) return;
  let html = '';
  if (S.ui.challenge) html += quoteHtml();
  else if (S.ui.drawer) html += drawerHtml();
  else if (S.ui.modal) html += modalHtml();
  root.innerHTML = html;
  const tRoot = document.getElementById('toast-root');
  if (tRoot) tRoot.innerHTML = S.toast ? `<div class="toast ${S.toast.tone || ''}" role="status"><span class="grow">${esc(S.toast.text)}</span><span class="ms" data-action="toast-close" role="button" aria-label="Закрыть">close</span></div>` : '';
}

Object.assign(window, { modalHtml, quoteHtml, drawerHtml, drawerPreviewHtml, drawerLabel, renderOverlayRoot });
