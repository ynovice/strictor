/* Strictor Desktop UI — rules, pending, mode, stats, more screens and overlays. */
'use strict';

/* ===================================================================== RULES */
function rulesScreen() {
  const s = st();
  const schedule = pol().protected_hours || [];
  const hrs = scheduleHours(schedule);
  const cats = leisureCats();
  const allowances = pol().allowances || {};
  const activeCount = cats.filter(c => allowances[c.id]).length;
  const denies = pol().deny_rules || [];
  const p = s.pending;
  const stateChip = p
    ? chip('Есть отложенное', { bg: 'amber-soft', fg: 'amber-text' })
    : s.enabled ? chip('Действуют сейчас', { bg: 'white', fg: 'green-text', dot: 'green', outline: true, cls: 'md' }) : chip('Контроль выключен', { bg: 'white', fg: 'red-text', dot: 'red', outline: true, cls: 'md' });
  const permRows = cats.map(c => {
    const a = allowances[c.id] || null;
    const q = quotaOf(c.id) || {};
    const cs = catStyle(c.id);
    const used = Number(q.daily_used_sec || 0), limit = a ? Number(a.daily_minutes) * 60 : 0;
    const pct = limit > 0 ? clamp(used / limit, 0, 1) : 0;
    const full = a && limit > 0 && used >= limit;
    return `<div class="card soft hoverable" data-action="nav" data-route="rule" data-category="${esc(c.id)}" style="padding:12px 18px;margin-top:10px">
      <div class="row gap12">
        ${tile(cs.icon, cs.bg, cs.fg, 42, { radius: 14, iconSize: 23 })}
        <div class="grow">
          <div class="row between gap8"><div><div class="eb fs14">${esc(c.name)}</div><div class="med fs11 muted" style="margin-top:2px">${esc(a ? allowanceText(a) : 'Запрещено · разрешение не настроено')}</div></div>
          <div class="row gap4"><span class="b fs125" style="color:${!a ? 'var(--red-text)' : full ? 'var(--red-text)' : 'var(--ink)'}">${a ? `${Math.round(used / 60)} / ${Math.round(limit / 60)} мин` : 'Запрещено'}</span>${ms('chevron_right', 19, 'c-ink400')}</div></div>
          <div class="mt10">${progress(pct, !a ? 'ink300' : full ? 'red' : (c.id === 'music' ? 'amber' : 'ink'))}</div>
        </div>
      </div>
    </div>`;
  }).join('');
  const denyHtml = denies.length ? `<div class="card soft" style="margin-top:10px;padding:4px 18px">${denies.map(r => `<div class="list-row" style="padding:12px 0">
      ${tile('block', 'red-soft', 'red-text', 40, { radius: 13, iconSize: 21 })}
      <div class="grow"><div class="ttl">${esc(r.text || 'Запрет')}</div><div class="sub">${esc((r.category === 'any_leisure' ? 'Любые контролируемые категории' : catLabel(r.category)) + (r.days != null ? ' · ' + daysLabel(r.days) : ' · Пн–Вс') + (r.window ? ` · ${r.window.start}–${r.window.end}` : '') + (r.content_hint ? ' · ' + r.content_hint : ''))}</div></div>
      <button type="button" class="icon-btn nb" data-action="deny-remove" data-id="${esc(r.id)}" title="Удалить запрет">${ms('delete', 18, 'c-ink400')}</button>
    </div>`).join('')}</div>`
    : `<div class="card soft" style="margin-top:10px;padding:16px 18px"><div class="row gap12">${tile('block', 'paper2', 'ink500', 40, { radius: 13, iconSize: 21 })}<div class="grow"><div class="b fs125">Правил запрета нет</div><div class="med fs115 muted" style="margin-top:2px">Добавьте через ИИ-чат, например: «Запрети шортсы по утрам»</div></div><button type="button" class="btn link" data-action="nav" data-route="chat">В чат ${ms('arrow_forward', 16)}</button></div></div>`;
  return `<div class="screen">
    ${pageHead({ title: 'Правила', sub: 'Что разрешено, когда и с какими ограничениями.', right: stateChip })}
    <div class="two-col">
      <div>
        <div class="card hoverable" data-action="nav" data-route="hours" style="padding:18px 20px;border-radius:24px">
          <div class="row gap12">${tile('lock_clock', 'lime-soft', 'ink', 42, { radius: 14, iconSize: 23 })}
            <div class="grow"><div class="eb fs14">Защищённые часы</div><div class="med fs115 muted" style="margin-top:3px">${schedule.length ? `${esc(scheduleText(schedule))}${hrs > 0 ? ` · ${Math.round(hrs * 10) / 10} ч в неделю` : ''}` : 'Не заданы — свободный график'}</div></div>
            ${s.quotas.protected_now ? chip('Сейчас', { bg: 'lime-wash', fg: 'green-text' }) : ''}${ms('chevron_right', 20, 'c-ink500')}
          </div>
        </div>
        ${sectionLabel('Разрешения', `<span class="b c-ink500 fs115">${activeCount} ${plural(activeCount, 'активное', 'активных', 'активных')}</span>`)}
        ${cats.length ? permRows : emptyState('category', 'Контролируемых категорий нет', 'Добавьте категорию в разделе «Категории».', btn('Категории', 'nav', { variant: 'secondary', sm: true, icon: 'category', data: { route: 'categories' }, center: true }))}
        ${sectionLabel('Запреты', `<button type="button" class="btn link" data-action="deny-add">${ms('add', 16)}Добавить запрет</button>`)}
        ${denyHtml}
      </div>
      <div class="stack gap12">
        <button type="button" class="card soft hoverable" data-action="nav" data-route="categories" style="padding:16px 18px;display:flex;align-items:center;gap:12px;text-align:left;width:100%">
          ${tile('category', 'lilac-soft', 'lilac-text', 40, { radius: 13, iconSize: 22 })}
          <div class="grow"><div class="eb fs13">Категории классификатора</div><div class="med fs105 muted" style="margin-top:2px">${(pol().categories || []).length} · ИИ выбирает только из них</div></div>${ms('chevron_right', 19, 'c-ink500')}
        </button>
        <button type="button" class="card soft hoverable" data-action="nav" data-route="cooldown" style="padding:16px 18px;display:flex;align-items:center;gap:12px;text-align:left;width:100%">
          ${tile('hourglass_top', 'amber-soft', 'amber-text', 40, { radius: 13, iconSize: 22 })}
          <div class="grow"><div class="eb fs13">Охлаждение</div><div class="med fs105 muted" style="margin-top:2px">Пауза перед послаблением</div></div><span class="eb fs16">${((s.config || {}).cooldowns || {}).hours} ч</span>${ms('chevron_right', 19, 'c-ink500')}
        </button>
        <button type="button" class="card soft hoverable" data-action="nav" data-route="trusted" style="padding:16px 18px;display:flex;align-items:center;gap:12px;text-align:left;width:100%">
          ${tile('verified_user', 'green-soft', 'green-text', 40, { radius: 13, iconSize: 22 })}
          <div class="grow"><div class="eb fs13">Доверенные процессы</div><div class="med fs105 muted" style="margin-top:2px">${((((s.config || {}).monitor || {}).trusted_processes) || []).length} · не отправляются в ИИ</div></div>${ms('chevron_right', 19, 'c-ink500')}
        </button>
        <div class="card" style="padding:18px 20px;border-radius:24px">
          <div class="eb fs15">Сводка правил</div>
          <div class="col gap8 mt12">
            <div class="kv"><span class="k">Контролируемых категорий</span><span class="v">${cats.length}</span></div>
            <div class="kv"><span class="k">Запретов</span><span class="v">${denies.length}</span></div>
            <div class="kv"><span class="k">Защищённых часов</span><span class="v">${hrs > 0 ? `${Math.round(hrs * 10) / 10} ч/нед` : '0 ч'}</span></div>
            <div class="kv"><span class="k">Охлаждение</span><span class="v">${((s.config || {}).cooldowns || {}).hours} ч</span></div>
            <div class="kv"><span class="k">Доверенных процессов</span><span class="v">${((((s.config || {}).monitor || {}).trusted_processes) || []).length}</span></div>
          </div>
        </div>
      </div>
    </div>
  </div>`;
}

function ruleCond(label, value, action, active = false, edit = false) {
  return `<button type="button" class="cond-card ${active ? 'active' : ''}" data-action="${esc(action)}">${edit ? ms('edit', 17, 'edit') : ''}<div class="lab">${esc(label)}</div><div class="val">${esc(value)}</div></button>`;
}

function ruleScreen(category) {
  const c = catById(category) || { id: category, name: category, kind: 'leisure' };
  const a = (pol().allowances || {})[c.id] || null;
  const q = quotaOf(c.id) || {};
  const cs = catStyle(c.id);
  const used = Number(q.daily_used_sec || 0);
  const limit = a ? Number(a.daily_minutes) * 60 : 0;
  const usedMin = Math.round(used / 60), limitMin = a ? Number(a.daily_minutes) : 0;
  const pct = limit > 0 ? clamp(used / limit, 0, 1) : 0;
  const left = Math.max(0, limit - used);
  const wUsed = Number(q.weekly_used_sec || 0), wLimit = a && a.weekly_minutes != null ? Number(a.weekly_minutes) * 60 : null;
  const sessElapsed = Number(q.session_elapsed_sec || 0), sessLimit = a && a.session_minutes != null ? Number(a.session_minutes) * 60 : null;
  const hero = a ? `<div class="hero-dark" style="padding:22px 24px;min-height:194px">
      <div class="row between"><span class="b c-lime" style="font-size:10.5px;letter-spacing:.02em">СЕГОДНЯ</span>${chip('Окно ' + polWindow(a).replace('Без окна', 'любое'), { bg: 'ink700', fg: 'lime', style: 'background:#1D2614', md: true })}</div>
      <div class="row" style="align-items:baseline;gap:8px;margin-top:10px"><span class="eb" style="font-size:46px;line-height:1;color:#fff">${usedMin}</span><span class="b fs16" style="color:#C9D4C1">/ ${limitMin} мин</span></div>
      <div class="mt16">${progress(pct, 'lime', { cls: 'thick', hex: 'var(--lime)', style: 'background:#2B3420' })}</div>
      <div class="row between mt12"><span class="b fs12" style="color:var(--lime)">${used >= limit ? 'Лимит исчерпан' : `Осталось ${fmtMin(left)}`}</span><span class="sb fs12" style="color:#C9D4C1">${a.session_minutes != null ? `Сессия ${Math.round(sessElapsed / 60)} / ${a.session_minutes} мин` : 'Сессия без лимита'}</span></div>
    </div>`
    : `<div class="hero-dark" style="padding:22px 24px;min-height:194px">
      <div class="row between"><span class="b c-lime" style="font-size:10.5px;letter-spacing:.02em">СЕГОДНЯ</span>${chip('Запрещено', { bg: 'red-soft', fg: 'red-text', md: true })}</div>
      <div class="eb" style="font-size:32px;color:#fff;margin-top:14px">Нет разрешения</div>
      <div class="med fs125" style="color:#C9D4C1;margin-top:10px;line-height:1.45;max-width:560px">Категория «${esc(c.name)}» закрыта всегда — даже вне защищённых часов. Настройте разрешение, чтобы открыть доступ в пределах лимитов.</div>
    </div>`;
  const conds = [
    ['Дневной лимит', a ? `${a.daily_minutes} мин/день` : '—', 'rule-edit-daily', !!a, true],
    ['Недельный лимит', a ? (a.weekly_minutes != null ? `${a.weekly_minutes} мин` : 'Без лимита') : '—', 'rule-edit-param', false, false, 'weekly'],
    ['Лимит сессии', a ? (a.session_minutes != null ? `≤ ${a.session_minutes} мин` : 'Без лимита') : '—', 'rule-edit-param', false, false, 'session'],
    ['Дней в неделю', a ? (a.max_days_per_week != null ? `≤ ${a.max_days_per_week}` : 'Без ограничения') : '—', 'rule-edit-param', false, false, 'days'],
    ['Дни отдыха', a ? `${a.rest_days_between ?? 0}` : '—', 'rule-edit-param', false, false, 'rest'],
    ['Дни недели', a ? daysLabel(a.allowed_days) : '—', 'rule-edit-param', false, false, 'allowed'],
  ];
  const condHtml = conds.map(([lab, val, act, active, edit, param]) => ruleCond(lab, val, act, active, edit).replace('data-action="' + act + '"', `data-action="${act}"${param ? ` data-param="${param}"` : ''}`)).join('');
  const wk = `<div class="card" style="padding:20px 22px;border-radius:24px">
    <div class="eb fs15">Неделя</div>
    <div class="row mt10" style="align-items:baseline;gap:8px"><span class="eb" style="font-size:28px">${fmtMin(wUsed)}</span>${wLimit != null ? `<span class="sb fs12 muted">/ ${fmtMin(wLimit)}</span>` : `<span class="sb fs12 muted">· без недельного лимита</span>`}</div>
    ${wLimit != null ? `<div class="mt10">${progress(clamp(wUsed / wLimit, 0, 1), 'ink')}</div>` : ''}
    <div class="row between mt10"><span class="med fs11 muted">${a ? `Пн–Вс · ${q.days_used_7d || 0} ${plural(q.days_used_7d || 0, 'активный день', 'активных дня', 'активных дней')}` : 'Нет разрешения'}</span>${wLimit != null ? `<span class="b fs115 c-green-text">${wUsed >= wLimit ? 'Лимит исчерпан' : `Осталось ${fmtMin(Math.max(0, wLimit - wUsed))}`}</span>` : ''}</div>
  </div>`;
  const actions = `<div class="card" style="padding:18px 20px;border-radius:24px">
    <div class="eb fs15">Быстрые действия</div>
    <div class="mt8">
      <button type="button" class="row gap10" style="width:100%;border:0;background:transparent;padding:9px 2px;cursor:pointer" data-action="rule-edit-daily">${ms('edit', 18, 'c-ink500')}<span class="sb fs125 grow" style="text-align:left">${a ? 'Изменить лимит' : 'Настроить разрешение'}</span>${ms('chevron_right', 18, 'c-ink400')}</button>
      ${a ? `<button type="button" class="row gap10" style="width:100%;border:0;background:transparent;padding:9px 2px;cursor:pointer" data-action="rule-revoke"><span class="c-red-text">${ms('delete', 18)}</span><span class="sb fs125 c-red-text grow" style="text-align:left">Отозвать разрешение</span>${ms('chevron_right', 18, 'c-ink400')}</button>` : ''}
      <button type="button" class="row gap10" style="width:100%;border:0;background:transparent;padding:9px 2px;cursor:pointer" data-action="deny-add" data-category="${esc(c.id)}">${ms('block', 18, 'c-ink500')}<span class="sb fs125 grow" style="text-align:left">Добавить запрет</span>${ms('chevron_right', 18, 'c-ink400')}</button>
    </div>
  </div>`;
  return `<div class="screen">
    ${pageHead({ title: `Правило «${c.name}»`, sub: `${c.id} · контролируемая категория`, back: true, right: iconBtn('tune', 'rule-edit-daily', { title: 'Настроить правило' }) })}
    <div class="two-col">
      <div>
        ${hero}
        ${sectionLabel('Условия правила')}
        <div class="cond-grid">${condHtml}</div>
        <div class="row gap12 mt12">
          <button type="button" class="cond-card" data-action="rule-edit-param" data-param="window" style="flex:1">${ms('schedule', 18, 'c-ink500', 'margin-right:8px;vertical-align:-3px')}<span class="lab" style="display:inline">Окно доступа</span><div class="val">${a ? polWindow(a) : '—'}</div></button>
          <button type="button" class="cond-card" data-action="rule-edit-param" data-param="note" style="flex:1"><div class="lab">Заметка</div><div class="val">${a && a.note ? `«${esc(a.note)}»` : 'Нет заметки'}</div></button>
        </div>
        <div class="mt16">${btn(a ? 'Изменить дневной лимит' : 'Настроить разрешение', 'rule-edit-daily', { variant: 'primary', full: true, lg: true })}</div>
      </div>
      <div class="stack gap12">
        ${wk}
        ${actions}
        <div class="card" style="padding:18px 20px;border-radius:24px;display:flex;gap:12px;align-items:flex-start">
          ${tile('lock', 'amber-soft', 'amber-text', 36, { radius: 12, iconSize: 19 })}
          <div><div class="b fs125">В строгом режиме</div><div class="med fs11 muted" style="margin-top:3px;line-height:1.42">Послабления ждут ${((st().config || {}).cooldowns || {}).hours} ч и цитаты. Ужесточения — сразу.</div></div>
        </div>
        ${quoteMini({ style: 'padding:16px 20px;border-radius:22px', qsize: 15 })}
      </div>
    </div>
  </div>`;
}

/* ===================================================================== HOURS */
function hoursScreen() {
  const s = st();
  const draft = S.ui.hoursDraft || [];
  const hours = scheduleHours(draft);
  const days = new Set(); draft.forEach(iv => (iv.days || []).forEach(d => days.add(d)));
  const activeCount = days.size;
  const hm = (m) => `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;
  const timeline = WEEKDAYS_SHORT.map((d, i) => {
    const segs = mergedDaySegments(draft, i);
    if (!segs.length) return `<div class="timeline-row off"><span class="day">${d}</span><div class="track">выходной · защита выключена</div></div>`;
    const segHtml = segs.map(([s, e]) => {
      const st_ = s / 1440 * 100; let len = (e - s) / 1440 * 100;
      return `<div class="seg" style="left:${st_}%;width:${clamp(len, 4, 100 - st_)}%">${hm(s)}–${hm(e)}</div>`;
    }).join('');
    return `<div class="timeline-row"><span class="day">${d}</span><div class="track">${segHtml}</div></div>`;
  }).join('');
  const rows = draft.map((iv, idx) => `<div class="card soft" style="padding:14px 16px;border-radius:20px;margin-top:10px">
    <div class="row between"><div class="row gap8">${tile('schedule', 'lime-soft', 'ink', 36, { radius: 12, iconSize: 20 })}<span class="sb fs12 c-ink500">Интервал ${idx + 1}</span></div>
      <button type="button" class="icon-btn nb" data-action="hours-del" data-idx="${idx}" title="Удалить интервал">${ms('delete', 18, 'c-ink400')}</button></div>
    <div class="row gap8 mt10">${WEEKDAYS_SHORT.map((d, di) => `<button type="button" class="day-pill sm ${(iv.days || []).includes(di) ? 'on' : ''}" data-action="hours-day" data-idx="${idx}" data-day="${di}">${d}</button>`).join('')}</div>
    <div class="row gap8 mt10"><div class="field sm filled grow"><input data-hours-field="start" data-idx="${idx}" value="${attr(iv.start || '')}" maxlength="5" placeholder="09:00" style="text-align:center;font-weight:700"></div><span class="dim">—</span><div class="field sm filled grow"><input data-hours-field="end" data-idx="${idx}" value="${attr(iv.end || '')}" maxlength="5" placeholder="18:00" style="text-align:center;font-weight:700"></div></div>
  </div>`).join('');
  const right = `<div class="stack gap12">
    <div class="card" style="padding:20px 22px;border-radius:24px">
      <div class="eb fs15">Неделя защиты</div>
      <div class="med fs11 muted" style="margin-top:3px">Защищённые часы на неделе · 24-часовой циферблат</div>
      <div class="row between mt14" style="padding:0 26px 0 36px"><span class="b c-ink400" style="font-size:9px">00</span><span class="b c-ink400" style="font-size:9px">06</span><span class="b c-ink400" style="font-size:9px">12</span><span class="b c-ink400" style="font-size:9px">18</span><span class="b c-ink400" style="font-size:9px">24</span></div>
      ${timeline}
      <div class="divider" style="margin-bottom:8px"></div>
      <div class="row between"><span class="row gap6 sb fs115"><span class="dot bg-lime" style="width:8px;height:8px"></span>Защищено</span><span class="b fs115">${hours > 0 ? `${Math.round(hours * 10) / 10} ч в неделю` : 'без защиты'}</span></div>
    </div>
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs145">Что считается защищённым</div>
      <div class="mt8">${[['block', 'red-soft', 'red-text', 'Игры, Развлечения, Музыка', 'Закрыты даже с разрешением и в пределах лимита'], ['verified_user', 'green-soft', 'green-text', 'Образование, Работа, Общение', 'Разрешены всегда, в том числе в защищённые часы'], ['auto_awesome', 'lime-soft', 'ink', 'Нейтральное', 'Не контролируется и не блокируется']].map(([ic, bg, fg, t1, t2]) => `<div class="row top gap10" style="padding:7px 0">${tile(ic, bg, fg, 36, { radius: 12, iconSize: 19 })}<div><div class="b fs115">${t1}</div><div class="med fs105 muted" style="margin-top:2px;line-height:1.35">${t2}</div></div></div>`).join('')}</div>
    </div>
  </div>`;
  return `<div class="screen">
    ${pageHead({ title: 'Защищённые часы', sub: 'Когда работать особенно важно', back: true })}
    <div class="two-col">
      <div>
        <div class="hero-lime" style="padding:20px 24px;min-height:132px">
          <div class="row between"><div><div class="b" style="font-size:10px;color:#35411F">ПОД ЗАЩИТОЙ</div><div class="eb" style="font-size:30px;margin-top:6px">${hours > 0 ? `${Math.round(hours * 10) / 10} ${plural(Math.round(hours * 10) / 10, 'час', 'часа', 'часов')} в неделю` : 'Защита не настроена'}</div><div class="sb fs12" style="color:#27301B;margin-top:6px">${draft.length ? esc(scheduleText(draft)) : 'Свободный график'} · ${activeCount} ${plural(activeCount, 'активный день', 'активных дня', 'активных дней')}</div></div>
            <span class="tile bg-white c-ink" style="width:58px;height:58px;border-radius:50%;box-shadow:0 3px 10px rgba(11,14,12,.05)">${ms('schedule', 27)}</span></div>
        </div>
        <div class="card mt14" style="padding:18px 20px;border-radius:24px">
          <div class="row between"><span class="caps">ИНТЕРВАЛЫ</span><button type="button" class="btn link" data-action="hours-add">${ms('add', 16)}Добавить интервал</button></div>
          ${rows || emptyState('schedule', 'Интервалов нет', 'Добавьте интервал, чтобы включить защищённые часы.')}
        </div>
        <div class="mt14">${note('Сокращение или сдвиг интервала — послабление: пауза ' + (((st().config || {}).cooldowns || {}).hours ?? 24) + ' ч и подтверждение цитатой. Ужесточения действуют сразу.', 'amber', 'hourglass_top')}</div>
        <div class="mt14">${btn('Сохранить расписание', 'hours-save', { variant: 'primary', full: true, lg: true })}</div>
      </div>
      ${right}
    </div>
  </div>`;
}

/* ===================================================================== COOLDOWN */
function cooldownScreen() {
  const s = st();
  const cur = Number((((s.config || {}).cooldowns) || {}).hours ?? 24);
  const val = S.ui.cooldownDraft != null ? Number(S.ui.cooldownDraft) : cur;
  const strict = s.enabled && s.mode === 'strict';
  const changed = val !== cur;
  const relaxing = val < cur;
  const label = !changed ? 'Сохранить' : (strict && relaxing ? `Отложить на ${cur} ч` : (strict ? 'Подтвердить цитатой' : 'Сохранить'));
  const presets = [6, 12, 24, 48, 72];
  const right = `<div class="stack gap12">
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">Что ждёт охлаждения</div>
      <div class="mt8">${[['tune', 'Правила и лимиты'], ['schedule', 'Защищённые часы'], ['settings', 'Параметры'], ['logout', 'Выход из строгого режима']].map(([ic, t]) => `<div class="row gap10" style="padding:7px 0">${tile(ic, 'amber-soft', 'amber-text', 34, { radius: 11, iconSize: 18 })}<span class="sb fs12 grow">${t}</span>${ms('hourglass_bottom', 17, 'c-ink400')}</div>`).join('')}</div>
      <div class="divider" style="margin-bottom:8px"></div>
      <div class="b c-amber-text fs11">Одновременно — только одно изменение</div>
    </div>
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">После паузы</div>
      <div class="mt8">${[['hourglass_top', 'amber-soft', 'amber-text', `Пауза ${val} ч`], ['edit_note', 'lilac-soft', 'lilac-text', 'Перепечатать цитату стоиков'], ['check_circle', 'green-soft', 'green-text', 'Изменение вступает в силу']].map(([ic, bg, fg, t]) => `<div class="row gap10" style="padding:6px 0">${tile(ic, bg, fg, 32, { radius: 10, iconSize: 18 })}<span class="sb fs12">${t}</span></div>`).join('')}</div>
    </div>
    ${quoteMini({ style: 'padding:16px 20px;border-radius:22px', qsize: 15 })}
  </div>`;
  return `<div class="screen">
    ${pageHead({ title: 'Охлаждение', sub: 'Пауза перед послаблением', back: true })}
    <div class="two-col">
      <div>
        <div class="hero-lime" style="padding:22px 24px;min-height:140px">
          <div class="row between"><div><div class="eb" style="font-size:26px">Охлаждение</div><div class="sb fs125" style="color:#27301B;margin-top:8px">Ужесточения — сразу. Любое послабление ждёт охлаждения и цитаты.</div></div>
            <span class="tile bg-ink c-lime" style="width:54px;height:54px;border-radius:17px">${ms('hourglass_top', 28)}</span></div>
        </div>
        <div class="card mt14" style="padding:20px 24px;border-radius:24px">
          <div class="caps">ПАУЗА</div>
          <div class="eb fs18" style="margin-top:4px">Длительность паузы</div>
          <div class="row gap12 mt14" style="background:var(--paper);border-radius:22px;padding:18px 20px">
            <button type="button" class="step-btn" data-action="cd-dec" title="Меньше">${ms('remove', 22)}</button>
            <div class="row" style="align-items:baseline;gap:6px;min-width:130px;justify-content:center"><span class="eb" style="font-size:40px;line-height:1">${val}</span><span class="eb fs20">ч</span></div>
            <button type="button" class="step-btn plus" data-action="cd-inc" title="Больше">${ms('add', 22)}</button>
            <div class="grow" style="margin-left:10px"><div class="b fs125">${changed ? 'Было ' + cur + ' ч → станет ' + val + ' ч' : 'Длительность паузы'}</div></div>
          </div>
          <div class="row wrap gap8 mt14">${presets.map(p => `<button type="button" class="chip lg ${p === val ? 'bg-ink c-lime' : 'bg-white c-ink500 outline'}" style="height:38px;border-radius:19px;padding:0 22px;font-size:12px;cursor:pointer" data-action="cd-set" data-value="${p}">${p} ч</button>`).join('')}<span class="grow"></span><span class="med fs105 c-ink400" style="align-self:center">Диапазон 0–720 ч</span></div>
        </div>
        <div class="mt12">${note('Увеличение охлаждения — ужесточение: применяется сразу, без паузы.', 'green', 'bolt')}</div>
        <div class="mt10">${note(`Уменьшение — послабление: пауза по старому значению (${cur} ч), затем подтверждение цитатой.`, 'amber', 'hourglass_top')}</div>
        <div class="mt14">${btn(label, 'cd-save', { variant: 'primary', full: true, lg: true, disabled: !changed })}</div>
      </div>
      ${right}
    </div>
  </div>`;
}

/* ===================================================================== CATEGORIES */
function categoriesScreen() {
  const cats = pol().categories || [];
  const leisure = cats.filter(c => c.kind === 'leisure'), allowed = cats.filter(c => c.kind !== 'leisure');
  const draft = S.ui.catDraft || { name: '', kind: 'leisure' };
  const row = (c, locked) => { const cs = catStyle(c.id); return `<div class="cat-row">
    ${tile(cs.icon, cs.bg, cs.fg, 34, { radius: 11, iconSize: 19 })}
    <div class="grow"><div class="nm">${esc(c.name)}</div><div class="sub">${esc(c.id)} · ${c.kind === 'leisure' ? 'контролируемая' : 'всегда разрешена'}</div></div>
    ${locked ? ms('lock', 16, 'c-ink400') : `<button type="button" class="icon-btn nb" style="width:30px;height:30px" data-action="cat-del" data-id="${esc(c.id)}" title="Удалить категорию">${ms('delete', 17, 'c-ink400')}</button>`}
  </div>`; };
  const right = `<div class="stack gap12">
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">Как это влияет</div>
      <div class="mt8">${[['bolt', 'green-soft', 'green-text', 'Новая контролируемая', 'Ужесточение · применяется сразу'], ['hourglass_top', 'amber-soft', 'amber-text', 'Новая всегда разрешённая', 'Послабление · пауза и цитата'], ['hourglass_top', 'amber-soft', 'amber-text', 'Удаление контролируемой', 'Послабление · пауза и цитата'], ['bolt', 'green-soft', 'green-text', 'Удаление всегда разрешённой', 'Ужесточение · применяется сразу']].map(([ic, bg, fg, t1, t2]) => `<div class="row gap10" style="padding:7px 0">${tile(ic, bg, fg, 36, { radius: 12, iconSize: 19 })}<div><div class="b fs12">${t1}</div><div class="med fs105 muted" style="margin-top:2px">${t2}</div></div></div>`).join('')}</div>
    </div>
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">Классификатор</div>
      <div class="med fs115 muted mt10" style="line-height:1.45">DeepSeek Vision получает только этот список и обязан выбрать одну из категорий.</div>
    </div>
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">Сейчас в списке</div>
      <div class="row" style="align-items:baseline;gap:8px;margin-top:8px"><span class="eb" style="font-size:38px;line-height:1">${cats.length}</span><span class="sb fs13 muted">${plural(cats.length, 'категория', 'категории', 'категорий')}</span></div>
      <div class="sb fs11 muted mt8">${leisure.length} контролируемых · ${allowed.length} всегда разрешённых</div>
      <div class="mt10">${progress(cats.length ? leisure.length / cats.length : 0, 'lime', { hex: 'var(--lime-deep)' })}</div>
    </div>
  </div>`;
  return `<div class="screen">
    ${pageHead({ title: 'Категории', sub: 'Категории классификатора', back: true })}
    <div class="two-col">
      <div>
        <div class="hero-lime" style="padding:18px 22px;min-height:104px">
          <div class="row between gap12"><div><div class="eb" style="font-size:22px">Категории классификатора</div><div class="sb fs12" style="color:#27301B;margin-top:6px">Нейросеть выбирает только из этого списка. «Нейтральное» удалить нельзя.</div><div class="med fs105" style="color:#35411F;margin-top:6px">${cats.length} категорий · ${leisure.length} контролируемых · ${allowed.length} всегда разрешённых</div></div>
            <span class="tile bg-ink c-lime" style="width:46px;height:46px;border-radius:14px">${ms('category', 24)}</span></div>
        </div>
        <div class="row gap12 mt16" style="align-items:flex-start">
          <div style="flex:1;min-width:0"><div class="caps" style="margin:0 2px 8px">КОНТРОЛИРУЕМЫЕ · ${leisure.length}</div>
            <div class="card soft" style="padding:6px 14px">${leisure.length ? leisure.map(c => row(c, false)).join('') : '<div class="empty">Нет категорий</div>'}</div></div>
          <div style="flex:1;min-width:0"><div class="caps" style="margin:0 2px 8px">ВСЕГДА РАЗРЕШЁННЫЕ · ${allowed.length}</div>
            <div class="card soft" style="padding:6px 14px">${allowed.map(c => row(c, c.id === 'neutral')).join('')}</div></div>
        </div>
        <div class="card mt16" style="padding:20px 22px;border-radius:24px">
          <div class="caps">НОВАЯ КАТЕГОРИЯ</div>
          <div class="eb fs17" style="margin-top:4px">Добавить категорию</div>
          <div class="row gap12 mt12">
            <div class="field grow"><input data-cat-input="name" value="${attr(draft.name || '')}" placeholder="Например, Спорт" maxlength="40"></div>
            <div class="segmented" style="height:46px;background:var(--paper2)">${[['leisure', 'Контролируемая'], ['allowed', 'Всегда разрешена']].map(([v, l]) => `<button type="button" class="${(draft.kind || 'leisure') === v ? 'active' : ''}" data-action="cat-kind" data-value="${v}" style="${(draft.kind || 'leisure') === v ? 'background:var(--ink);color:var(--lime);box-shadow:none' : ''}">${l}</button>`).join('')}</div>
          </div>
          <div class="med fs115 muted mt10">Контролируемая блокируется без разрешения и в защищённые часы. Всегда разрешённая — не контролируется, но участвует в классификации.</div>
          <div class="mt14">${btn('Добавить категорию', 'cat-add', { variant: 'primary', full: true, icon: 'add', center: true, disabled: !(draft.name || '').trim() })}</div>
        </div>
      </div>
      ${right}
    </div>
  </div>`;
}

/* ===================================================================== TRUSTED */
function trustedScreen() {
  const list = (((st().config || {}).monitor || {}).trusted_processes) || [];
  const draft = (S.ui.trustedDraft != null) ? S.ui.trustedDraft : '';
  const rows = list.map((name, idx) => ({ name, idx })).sort((a, b) => a.name.localeCompare(b.name)).map(({ name, idx }) => `<div class="list-row" style="padding:8px 0;min-height:50px">
    ${tile('terminal', 'paper2', 'ink500', 34, { radius: 11, iconSize: 18 })}
    <div class="grow"><div class="ttl" style="font-size:12.5px">${esc(name)}</div><div class="sub">доверенный процесс · не отправляется в ИИ</div></div>
    ${chip('доверен', { bg: 'green-soft', fg: 'green-text', cls: 'nowrap' })}
    <button type="button" class="icon-btn nb" style="width:30px;height:30px" data-action="trusted-remove" data-idx="${idx}" title="Удалить из доверенных">${ms('close', 16, 'c-ink400')}</button>
  </div>`).join('');
  const right = `<div class="stack gap12">
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">Добавить процесс</div>
      <div class="med fs11 muted" style="margin-top:3px">Имя процесса или путь к .exe</div>
      <div class="field filled mt10">${ms('terminal', 18)}<input data-trusted-input value="${attr(draft)}" placeholder="Например, figma.exe" maxlength="120"></div>
      <div class="mt10">${btn('Добавить', 'trusted-add', { variant: 'primary', full: true, center: true, icon: 'add', disabled: !draft.trim() })}</div>
      <div class="sb c-amber-text fs105 mt10" style="line-height:1.38">Добавление — послабление: в строгом режиме ждёт охлаждения и цитаты.</div>
    </div>
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">Что можно доверять</div>
      <div class="med fs115" style="color:var(--ink700);margin-top:8px;line-height:1.42">IDE, офисные пакеты, терминалы, проводник и системные оболочки Windows.</div>
      <div class="mt10">${note('Браузеры, магазины приложений и медиаплееры намеренно не доверяются.', 'red', 'block')}</div>
      <div class="mt10">${note('Удаление процесса — ужесточение: применяется сразу, без паузы.', 'green', 'bolt')}</div>
    </div>
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">Сейчас доверено</div>
      <div class="row" style="align-items:baseline;gap:8px;margin-top:8px"><span class="eb" style="font-size:36px;line-height:1">${list.length}</span><span class="sb fs125 muted">${plural(list.length, 'процесс', 'процесса', 'процессов')}</span></div>
      <div class="med fs11 muted" style="margin-top:8px">Список сохраняется автоматически.</div>
    </div>
  </div>`;
  return `<div class="screen">
    ${pageHead({ title: 'Доверенные процессы', sub: 'Не отправляются в ИИ и не расходуют токены', back: true })}
    <div class="two-col">
      <div>
        <div class="hero-lime" style="padding:18px 22px;min-height:104px">
          <div class="row between gap12"><div><div class="eb" style="font-size:22px">${list.length} ${plural(list.length, 'процесс', 'процесса', 'процессов')} под доверием</div><div class="sb fs115" style="color:#27301B;margin-top:6px">Окна этих приложений Страж не проверяет: они не попадают в скриншоты и не тратят токены.</div></div>
            <span class="tile bg-ink c-lime" style="width:46px;height:46px;border-radius:14px">${ms('verified_user', 24)}</span></div>
        </div>
        <div class="card mt14" style="padding:14px 18px;border-radius:24px">
          <div class="row between" style="padding:2px 2px 8px"><span class="caps">ДОВЕРЕННЫЕ ПРОЦЕССЫ</span><span class="b c-ink400 fs11">${list.length} в списке</span></div>
          <div style="max-height:470px;overflow-y:auto;padding-right:4px">${list.length ? rows : emptyState('terminal', 'Список пуст', 'Все активные окна будут отправляться на проверку ИИ.')}</div>
        </div>
        <div class="mt14">${note('Имена процессов сравниваются без учёта регистра.', 'gray', 'lock')}</div>
      </div>
      ${right}
    </div>
  </div>`;
}

/* ===================================================================== PENDING */
function pendingDiffRows(p) {
  const lines = p.effect_lines || [];
  const ops = p.ops || [];
  if (lines.length) return lines.map(l => `<div class="diff-row"><span class="lab">${esc(l)}</span></div>`).join('');
  if (ops.length) return ops.map(o => `<div class="diff-row"><span class="lab">${esc(o.op || 'изменение')}</span><span class="new">${esc(o.category || o.key || o.mode || '')}</span></div>`).join('');
  return `<div class="muted fs12 med">${esc(p.summary || 'Изменение правил')}</div>`;
}
function pendingScreen() {
  const s = st();
  const p = s.pending;
  if (!p) return `<div class="screen">${pageHead({ title: 'Отложенное изменение', sub: 'Послабление ждёт охлаждения и подтверждения цитатой.', back: true })}
    <div class="card" style="padding:12px;border-radius:24px">${emptyState('hourglass_empty', 'Отложенных изменений нет', 'Когда в строгом режиме появится послабление, оно появится здесь с таймером и цитатой.', btn('К правилам', 'nav', { variant: 'secondary', sm: true, icon: 'shield', center: true, data: { route: 'rules' } }))}</div></div>`;
  const cooldown = Number(p.cooldown_hours || ((s.config || {}).cooldowns || {}).hours || 0);
  const frac = p.can_confirm ? 1 : clamp(1 - (p.remaining_seconds / Math.max(1, cooldown * 3600)), 0, 1);
  const left = `<div>
    <div class="hero-amber" style="padding:22px 24px;min-height:194px">
      <div class="row between">${p.can_confirm ? chip('ПАУЗА ЗАВЕРШЕНА', { bg: 'lime', fg: 'ink', dot: 'ink', dotSize: 7, md: true }) : chip(`Послабление · ${cooldown} ч`, { bg: 'amber-soft', fg: 'amber-text', md: true })}${chip(p.source === 'chat' ? 'Из чата' : 'Правило', { bg: 'ink700', fg: 'white', style: 'background:#2E2415;color:#EADCC4', md: true })}</div>
      <div class="sb fs115" style="color:${p.can_confirm ? 'var(--lime)' : '#C7B79C'};margin-top:12px">${p.can_confirm ? 'Можно подтвердить' : 'До подтверждения'}</div>
      <div class="eb js-timer" data-timer-target="${Number(p.not_before_ts)}" data-done="00:00:00" style="font-size:43px;color:#fff;line-height:1.1">${fmtClock(p.remaining_seconds)}</div>
      <div class="mt14">${progress(frac, p.can_confirm ? 'lime' : 'amber', { cls: 'thick', style: 'background:#3A2D1A' })}</div>
      <div class="row between mt10"><span class="med fs115" style="color:#C7B79C">Создано ${fmtDateShort(p.created_ts || (s.now_ts || Date.now() / 1000))}</span><span class="b fs115" style="color:${p.can_confirm ? 'var(--lime)' : '#EADCC4'}">${p.can_confirm ? 'Доступно сейчас' : 'Доступно ' + fmtDateShort(p.not_before_ts)}</span></div>
    </div>
    <div class="card mt14" style="padding:18px 22px;border-radius:24px">
      <div class="row gap10">${tile('tune', 'lime-soft', 'ink', 38, { radius: 13, iconSize: 21 })}<div class="grow"><div class="eb fs145">Что изменится</div><div class="med fs11 muted" style="margin-top:2px">${esc(p.summary || 'Отложенное изменение')}</div></div>${chip('Послабление', { bg: 'amber-soft', fg: 'amber-text' })}</div>
      <div class="divider"></div>
      ${pendingDiffRows(p)}
    </div>
    <div class="mt12">${p.can_confirm ? note('Охлаждение завершено — можно подтвердить цитатой. Изменение не применится само.', 'green', 'check_circle') : note(`Правила пока не изменены. После паузы нужно перепечатать случайную стоическую цитату — изменение не применится само.`, 'amber', 'lock')}</div>
    <div class="mt16">${p.can_confirm ? btn('Подтвердить цитатой', 'pending-confirm', { variant: 'primary', full: true, lg: true }) : btn('Подтвердить после паузы', '', { variant: 'primary', full: true, lg: true, disabled: true, icon: 'lock' })}</div>
    <button type="button" class="btn link red" style="display:flex;margin:12px auto 0" data-action="pending-cancel">Отменить изменение</button>
  </div>`;
  const gnote = p.guardian_note || '';
  const right = `<div class="stack gap12">
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="row between"><div class="eb fs15">Охлаждение ${cooldown} ч</div>${chip(p.can_confirm ? 'завершено' : 'идёт', { bg: p.can_confirm ? 'green-soft' : 'amber-soft', fg: p.can_confirm ? 'green-text' : 'amber-text' })}</div>
      <div class="eb js-timer" data-timer-target="${Number(p.not_before_ts)}" data-done="00:00:00" style="font-size:30px;margin-top:8px;color:${p.can_confirm ? 'var(--green-text)' : 'var(--ink)'}">${fmtClock(p.remaining_seconds)}</div>
      <div class="mt10">${progress(frac, p.can_confirm ? 'lime' : 'amber', { cls: 'thick', hex: p.can_confirm ? 'var(--lime)' : 'var(--amber)' })}</div>
      <div class="b fs115 mt10" style="color:${p.can_confirm ? 'var(--green-text)' : 'var(--amber-text)'}">${p.can_confirm ? 'Пауза завершена' : 'Пауза идёт · до ' + fmtDateShort(p.not_before_ts)}</div>
      <div class="med fs11 muted" style="margin-top:4px">Изменение не применится само</div>
    </div>
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">Порядок действий</div>
      <div class="mt8">
        ${[[p.can_confirm ? 'Завершена' : `Идёт сейчас · осталось ${fmtClock(p.remaining_seconds)}`, `Пауза ${cooldown} ч`, p.can_confirm ? ['lime', 'ink', 'check'] : ['amber-soft', 'amber-text', 'hourglass_bottom']], [p.can_confirm ? 'Доступно сейчас' : 'После завершения паузы', 'Перепечатать цитату', p.can_confirm ? ['green-soft', 'green-text', 'radio_button_unchecked'] : ['paper2', 'ink400', 'radio_button_unchecked']], ['Сразу после верной цитаты', 'Изменение вступит в силу', p.can_confirm ? ['green-soft', 'green-text', 'radio_button_unchecked'] : ['paper2', 'ink400', 'radio_button_unchecked']]].map(([t2, t1, [bg, fg, ic]]) => `<div class="row gap10" style="padding:7px 0">${tile(ic, bg, fg, 32, { radius: 11, iconSize: 18 })}<div><div class="b fs12" style="${fg === 'ink400' ? 'color:var(--ink500)' : ''}">${t1}</div><div class="med fs105 muted" style="margin-top:2px">${t2}</div></div></div>`).join('')}
      </div>
    </div>
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="row gap10">${tile(gnote ? 'verified_user' : 'chat_bubble', gnote ? 'green-soft' : 'lime-soft', gnote ? 'green-text' : 'ink', 38, { radius: 13, iconSize: 21 })}<div><div class="b fs13">${gnote ? 'Страж одобрил' : 'Источник изменения'}</div><div class="med fs105 muted" style="margin-top:2px">${gnote ? 'Страж' : esc(p.source_label || 'Интерфейс Strictor')}</div></div></div>
      <div class="med fs115 c-ink700" style="margin-top:10px;line-height:1.45">${gnote ? `«${esc(gnote)}»` : esc(p.request_text || p.summary || 'Изменение создано в интерфейсе.')}</div>
    </div>
    ${quoteMini({ style: 'padding:16px 20px;border-radius:22px', qsize: 15 })}
  </div>`;
  return `<div class="screen">${pageHead({ title: 'Отложенное изменение', sub: 'Послабление ждёт охлаждения и подтверждения цитатой.', back: true })}
    <div class="two-col">${left}${right}</div></div>`;
}

/* ===================================================================== MODE */
function modeScreen() {
  const s = st();
  const eff = effMode();
  const strict = eff === 'strict';
  const pending = s.pending;
  const cool = (((s.config || {}).cooldowns) || {}).hours;
  const right = `<div class="stack gap12">
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">В строгом режиме</div>
      <div class="mt8">${[['bolt', 'green-soft', 'green-text', 'Ужесточения — сразу', 'Лимиты, запреты, охлаждение вверх'], ['hourglass_top', 'amber-soft', 'amber-text', `Послабления — пауза ${cool} ч`, 'Правила, часы, конфиг, выход'], ['lock', 'paper2', 'ink500', 'После паузы — цитата', 'Случайная цитата стоиков']].map(([ic, bg, fg, t1, t2]) => `<div class="row gap10" style="padding:7px 0">${tile(ic, bg, fg, 36, { radius: 12, iconSize: 19 })}<div><div class="b fs12">${t1}</div><div class="med fs105 muted" style="margin-top:2px">${t2}</div></div></div>`).join('')}</div>
    </div>
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">Текущее состояние</div>
      <div class="col gap10 mt12">
        <div class="kv"><span class="k">Режим</span><span class="v">${chip(strict ? 'СТРОГИЙ' : 'МЯГКИЙ', strict ? { bg: 'lime', fg: 'ink' } : { bg: 'ink', fg: 'lime' })}</span></div>
        <div class="kv"><span class="k">Контроль</span><span class="v" style="color:${s.enabled ? 'var(--green-text)' : 'var(--red-text)'}">${s.enabled ? 'Включён' : 'Выключен'}</span></div>
        <div class="kv"><span class="k">Охлаждение</span><span class="v">${cool} ч</span></div>
        <div class="kv"><span class="k">Отложенных изменений</span><span class="v">${pending ? 1 : 0}</span></div>
      </div>
    </div>
    ${quoteMini({ style: 'padding:16px 20px;border-radius:22px', qsize: 15 })}
  </div>`;
  let left;
  if (eff === 'off') {
    left = `<div class="hero-white hero-status" style="min-height:188px">
        <div class="row between">${tile('power_settings_new', 'red-soft', 'red-text', 46, { radius: 15, iconSize: 25 })}${chip('ВЫКЛЮЧЕН', { bg: 'red-soft', fg: 'red-text', md: true })}</div>
        <div class="hero-title" style="font-size:30px">Контроль выключен</div><div class="hero-sub">Мониторинг остановлен. Правила и лимиты сохранены.</div></div>
      <div class="card mt12" style="padding:16px 20px;border-radius:22px"><div class="row gap12">${tile('power_settings_new', 'paper2', 'ink500', 42, { radius: 14, iconSize: 22 })}<div class="grow"><div class="eb fs145">Контроль выключен</div><div class="med fs115 muted" style="margin-top:2px">Включение всегда возвращает мягкий режим</div></div>${btn('Включить контроль', 'control-on', { variant: 'lime', sm: true, icon: 'power_settings_new', center: true })}</div></div>`;
  } else {
    left = `<div class="${strict ? 'hero-dark' : 'hero-lime'}" style="padding:22px 24px;min-height:188px">
        <div class="row between">${tile('shield', strict ? 'lime' : 'ink', strict ? 'ink' : 'lime', 46, { radius: 15, iconSize: 25 })}${chip('АКТИВЕН', strict ? { bg: 'lime', fg: 'ink', md: true } : { bg: 'ink', fg: 'lime', md: true })}</div>
        <div class="eb" style="font-size:30px;margin-top:12px;${strict ? 'color:#fff' : ''}">${strict ? 'Строгий режим' : 'Мягкий режим'}</div>
        <div class="sb fs13" style="margin-top:8px;color:${strict ? '#C9D4C1' : '#27301B'}">${strict ? 'Послабления — через паузу, Стража и цитату. Ужесточения — сразу.' : 'Изменения правил применяются сразу, без паузы и цитаты.'}</div>
      </div>
      <div class="card mt12" style="padding:16px 20px;border-radius:22px"><div class="row gap12">${tile('power_settings_new', strict ? 'lime' : 'lime-soft', 'ink', 42, { radius: 14, iconSize: 22 })}<div class="grow"><div class="eb fs145">Контроль включён</div><div class="med fs115 muted" style="margin-top:2px">Следит за экраном</div></div>${toggle(true, 'mode-toggle')}</div></div>
      ${sectionLabel('Режим работы')}
      <div class="row gap12">
        <div class="card soft" style="flex:1;padding:16px;border-radius:24px;${!strict ? 'background:var(--lime-wash);border:1.5px solid var(--lime-deep)' : ''}">
          <div class="row between">${tile('bolt', !strict ? 'lime' : 'paper2', !strict ? 'ink' : 'ink500', 38, { radius: 12, iconSize: 21 })}${!strict ? chip('Активен', { bg: 'ink', fg: 'lime' }) : ''}</div>
          <div class="eb fs155" style="margin-top:12px">Мягкий режим</div><div class="med fs115 muted" style="margin-top:6px;line-height:1.4">Изменения сразу. Без паузы и цитаты.</div>
          ${strict ? `<div class="mt10">${btn('Вернуть мягкий режим', 'ask-demo', { variant: 'secondary', sm: true, full: true, icon: 'arrow_forward', center: true })}</div>` : ''}
        </div>
        <div class="card soft" style="flex:1;padding:16px;border-radius:24px;${strict ? 'background:var(--lime-wash);border:1.5px solid var(--lime-deep)' : ''}">
          <div class="row between">${tile('shield', strict ? 'ink' : 'paper2', strict ? 'lime' : 'ink500', 38, { radius: 12, iconSize: 21 })}${strict ? chip('Активен', { bg: 'ink', fg: 'lime' }) : ''}</div>
          <div class="eb fs155" style="margin-top:12px">Строгий</div><div class="med fs115 muted" style="margin-top:6px;line-height:1.4">Ужесточения — сразу. Послабления — пауза, Страж, цитата.</div>
          ${!strict ? `<div class="mt10">${btn('Включить строгий режим', 'ask-strict', { variant: 'secondary', sm: true, full: true, icon: 'arrow_forward', center: true })}</div>` : ''}
        </div>
      </div>
      <div class="mt14">${strict ? note(`Любое послабление — возврат в мягкий режим, выключение, изменение правил, часов или конфига — ждёт ${cool} ч и подтверждения цитатой.`, 'amber', 'hourglass_top') : note('Ужесточения применяются сразу, без паузы. Строгий режим можно включить в любой момент.', 'gray', 'bolt')}</div>
      ${pending ? `<div class="mt12">${note('Есть отложенное изменение: «' + pending.summary + '». Сначала завершите или отмените его.', 'amber', 'hourglass_top')}</div>` : ''}
      <div class="mt16">${strict ? btn('Выключить контроль', 'ask-off', { variant: 'primary', full: true, lg: true, data: {} }) : btn('Включить строгий режим', 'ask-strict', { variant: 'primary', full: true, lg: true })}</div>
      <button type="button" class="btn link" style="display:flex;margin:12px auto 0" data-action="${strict ? 'ask-demo' : 'ask-off'}">${strict ? 'Вернуться в мягкий режим' : 'Выключить контроль'}</button>`;
  }
  return `<div class="screen">${pageHead({ title: 'Режим и контроль', sub: 'Мягкий и строгий режим, включение и выключение — с честными последствиями.', back: true })}
    <div class="two-col"><div>${left}</div>${right}</div></div>`;
}

/* ===================================================================== STATS */
function apiCachePct(api) { const t = Number(api.total_tokens || 0); return t > 0 ? clamp(Number(api.cache_hit_tokens || 0) / t, 0, 1) : 0; }
function catColor(id) { return catStyle(id).color; }

function statsHero(period, v, cats) {
  const total = Object.values(v.categories || {}).reduce((s, x) => s + Number(x || 0), 0);
  const kicker = period === 'today' ? 'ИГРЫ, РАЗВЛЕЧЕНИЯ И МУЗЫКА СЕГОДНЯ' : period === '7d' ? 'ЗА 7 ДНЕЙ' : 'ЗА ВСЁ ВРЕМЯ';
  const dark = period === 'all';
  const br = cats.filter(c => Number(v.categories?.[c.id] || 0) > 0).map(c => `${c.name} ${fmtMinShort(v.categories[c.id])}`).join(' · ') || 'Пока нет накопленного времени';
  return `<div class="${dark ? 'hero-dark' : 'hero-lime'}" style="padding:20px 24px;min-height:166px">
    <div class="b" style="font-size:10.5px;color:${dark ? 'var(--lime)' : '#35411F'}">${kicker}</div>
    <div class="eb" style="font-size:38px;line-height:1.15;margin-top:4px;${dark ? 'color:#fff' : ''}">${total > 0 ? fmtHours(total) : '0 мин'}</div>
    <div class="sb fs12" style="margin-top:6px;color:${dark ? '#C9D4C1' : '#27301B'}">${esc(br)}</div>
    <div class="mt10">${chip(`${v.blocks || 0} ${plural(v.blocks || 0, 'блокировка', 'блокировки', 'блокировок')}`, dark ? { bg: 'ink700', fg: 'white', dot: 'red', style: 'background:#1D2614' } : { bg: 'white', fg: 'red-text', dot: 'red' })}</div>
  </div>`;
}

function legendBlock(cats, values, total) {
  return cats.map(c => {
    const sec = Number(values[c.id] || 0);
    const pct = total > 0 ? sec / total : 0;
    return `<div class="legend-row"><div class="top"><span class="lab">${esc(c.name)}</span><span class="val">${fmtMinShort(sec)} · ${Math.round(pct * 100)}%</span></div>${progress(pct, 'ink', { hex: catColor(c.id) })}</div>`;
  }).join('');
}

function weekBars(week, cats) {
  const totals = week.map(d => Number(d.total_sec || 0));
  const max = Math.max(...totals, 1);
  const activeIdx = week.findIndex(d => d.is_today);
  const cols = week.map((d, i) => {
    const active = i === activeIdx;
    const scale = 140 / max;
    const segs = cats.map(c => { const sec = Number((d.categories || {})[c.id] || 0); const hgt = Math.max(sec > 0 ? 5 : 0, sec * scale); return sec > 0 ? `<div class="bar-seg" style="height:${hgt}px;background:${catColor(c.id)}"></div>` : ''; }).join('');
    return `<div class="bar-col ${active ? 'active' : ''}">${active && d.total_sec > 0 ? `<div class="bar-tip">${d.label} · ${fmtMinShort(d.total_sec)}</div>` : ''}<div class="bar-stack">${segs || '<div class="bar-seg" style="height:4px;background:#E1E4DC"></div>'}</div><div class="bar-day">${d.label}</div></div>`;
  }).join('');
  return `<div class="bars"><div class="grid-lines"><div></div><div></div><div></div><div></div></div>${cols}</div>`;
}

function statsScreen() {
  const s = st();
  const period = S.ui.period || 'today';
  const v = pstats(period) || { categories: {}, blocks: 0, offline_blocks: 0, api: {}, events: [], start_ts: 0, now_ts: s.now_ts };
  const cats = leisureCats();
  const total = Object.values(v.categories || {}).reduce((a, b) => a + Number(b || 0), 0);
  const api = v.api || {};
  const events = (S.snap.insights && S.snap.insights.events) || [];
  const segs = cats.map(c => ({ value: Number(v.categories?.[c.id] || 0), color: catColor(c.id) })).filter(x => x.value > 0);
  const cachePct = apiCachePct(api);
  const blocksOnline = Math.max(0, Number(v.blocks || 0) - Number(v.offline_blocks || 0));
  const pillText = period === 'today' ? fmtTodayPill(s.now_ts) : period === '7d' ? '7 дней · ' + fmtDateShort(v.start_ts).split(',')[0] + ' — ' + fmtDateShort(s.now_ts).split(',')[0] : 'За всё время';
  let left = statsHero(period, v, cats);
  if (period === 'today') {
    left += `<div class="card mt14" style="padding:18px 22px;border-radius:24px">
      <div class="row between"><div class="eb fs15">Распределение</div><span class="med fs11 c-ink400">сегодня · ${fmtMin(total)}</span></div>
      ${total > 0 ? `<div class="row gap20 mt14" style="align-items:center">${donutBlock(156, segs, String(Math.round(total / 60)), 'мин')}<div class="grow">${legendBlock(cats, v.categories, total)}</div></div>` : emptyState('donut_large', 'Пока нет данных', 'Время по контролируемым категориям появится, когда Страж начнёт наблюдение.')}
    </div>
    <div class="center row mt14"><button type="button" class="btn link" data-action="nav" data-route="events">Смотреть события ${ms('arrow_forward', 16)}</button></div>`;
  } else if (period === '7d') {
    const week = (S.snap.insights && S.snap.insights.week) || [];
    left += `<div class="card mt14" style="padding:18px 22px 14px;border-radius:24px">
      <div class="row between"><div class="eb fs15">По дням</div><div class="row gap12">${cats.map(c => `<span class="row gap6 sb fs105 c-ink500"><span class="dot" style="background:${catColor(c.id)};width:7px;height:7px"></span>${esc(c.name)}</span>`).join('')}</div></div>
      ${week.some(d => d.total_sec > 0) ? weekBars(week, cats) : emptyState('bar_chart', 'Пока нет данных за неделю', 'Столбцы появятся, когда появится учтённое время.')}
    </div>
    <div class="row gap14 mt14">
      <div class="mini-stat grow">${tile('block', 'red-soft', 'red-text', 30, { radius: 10, iconSize: 17 })}<div class="v">${v.blocks || 0}</div><div class="l">блокировки</div><div class="s">${v.offline_blocks || 0} ${plural(v.offline_blocks || 0, 'офлайн-блокировка', 'офлайн-блокировки', 'офлайн-блокировок')}</div></div>
      <div class="mini-stat grow">${tile('auto_awesome', 'lilac-soft', 'lilac-text', 30, { radius: 10, iconSize: 17 })}<div class="v">${money(api.cost_usd)}</div><div class="l">расход API</div><div class="s">${num(api.total_tokens || 0)} токенов</div></div>
      <div class="mini-stat grow">${tile('chat_bubble', 'lime-soft', 'ink', 30, { radius: 10, iconSize: 17 })}<div class="v">${api.calls || 0}</div><div class="l">вызовов ИИ</div><div class="s">кэш-хиты ${Math.round(cachePct * 100)}%</div></div>
    </div>
    <div class="center row mt14"><button type="button" class="btn link" data-action="nav" data-route="events">Смотреть события ${ms('arrow_forward', 16)}</button></div>`;
  } else {
    const hoursRound = Math.round(total / 3600);
    left += `<div class="card mt14" style="padding:18px 22px;border-radius:24px">
      <div class="row between"><div class="eb fs15">Контролируемые категории</div><span class="med fs11 c-ink400">за всё время</span></div>
      ${total > 0 ? `<div class="row gap20 mt14" style="align-items:center">${donutBlock(168, segs, `${hoursRound} ч`, 'всего')}<div class="grow">${legendBlock(cats, v.categories, total)}</div></div>` : emptyState('donut_large', 'Пока нет данных', 'Накопленное время появится после первых проверок.')}
    </div>
    <div class="card mt14" style="padding:18px 22px;border-radius:24px">
      <div class="row between"><div class="eb fs15">API за всё время</div><span class="eb fs17">${money(api.cost_usd)}</span></div>
      <div class="b fs125 mt10">${num(api.calls || 0)} вызовов · ${num(api.total_tokens || 0)} токенов</div>
      <div class="mt10">${progress(cachePct, 'lilac', { cls: 'thick', hex: 'var(--lilac)' })}</div>
      <div class="row between mt8"><span class="b fs115 c-lilac-text">Кэш-хиты ${Math.round(cachePct * 100)}%</span><span class="med fs11 muted">${num(api.cache_hit_tokens || 0)} токенов из кэша</span></div>
      <div class="med fs105 c-ink400" style="margin-top:12px">Оценка по тарифам DeepSeek. Токены подтверждений и отмен не расходуются.</div>
    </div>`;
  }
  // right column
  let right = '';
  if (period === 'today') {
    const lastEv = events[0];
    right = `<div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">Блокировки</div>
      <div class="row between mt8"><div class="row" style="align-items:baseline;gap:8px"><span class="eb" style="font-size:36px;line-height:1">${v.blocks || 0}</span><span class="sb fs12 muted">за сегодня</span></div><div class="row gap6">${chip(`${blocksOnline} онлайн`, { bg: 'green-soft', fg: 'green-text' })}${chip(`${v.offline_blocks || 0} офлайн`, { bg: 'amber-soft', fg: 'amber-text' })}</div></div>
      <div class="med fs11 muted" style="margin-top:12px">${lastEv ? `Последнее событие: ${esc(eventMeta(lastEv).title)} · ${fmtTime(lastEv.ts)}` : 'Событий блокировки пока нет'}</div>
    </div>
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="row between"><div class="eb fs15">API и расходы</div><span class="eb fs14">${money(api.cost_usd)}</span></div>
      <div class="b fs12 mt8">${num(api.calls || 0)} вызовов · ${num(api.total_tokens || 0)} токенов</div>
      <div class="mt10">${progress(cachePct, 'lilac', { cls: 'thick', hex: 'var(--lilac)' })}</div>
      <div class="row between mt8"><span class="b fs11 c-lilac-text">Кэш-хиты ${Math.round(cachePct * 100)}%</span><span class="med fs105 muted">вход ${num(api.prompt_tokens || 0)} · выход ${num(api.completion_tokens || 0)}</span></div>
      <div class="med fs105 c-ink400" style="margin-top:12px">DeepSeek Vision · дешевле одной минуты импульса</div>
    </div>
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="row between"><div class="eb fs15">Последние события</div><button type="button" class="btn link" data-action="nav" data-route="events">Все события ${ms('chevron_right', 16)}</button></div>
      ${events.length ? events.slice(0, 3).map(e => { const m = eventMeta(e); return `<div class="event-row" style="min-height:52px;padding:8px 0">${tile(m.icon, m.bg, m.fg, 32, { radius: 10, iconSize: 18 })}<div class="grow"><div class="ttl" style="font-size:11.5px">${esc(m.title)}</div><div class="sub ellipsis">${esc(m.sub)}</div></div><span class="time">${fmtTime(e.ts)}</span></div>`; }).join('') : '<div class="empty">Пока тихо</div>'}
    </div>`;
  } else if (period === '7d') {
    const week = (S.snap.insights && S.snap.insights.week) || [];
    const best = week.reduce((a, b) => (b.total_sec > (a ? a.total_sec : -1) ? b : a), null);
    const worst = week.reduce((a, b) => (b.total_sec < (a ? a.total_sec : 1e12) ? b : a), null);
    right = `<div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">Структура недели</div>
      <div class="mt10">${total > 0 ? legendBlock(cats, v.categories, total) : '<div class="empty">Нет данных за неделю</div>'}</div>
    </div>
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">Лучший день</div>
      ${best && best.total_sec > 0 ? `<div class="row between mt8"><span class="eb fs22">${best.label}, ${best.day_num} ${MONTHS_SHORT[new Date(best.date + 'T12:00:00').getMonth()]}</span><span class="b fs12 c-green-text">${fmtMinShort(best.total_sec)}</span></div><div class="med fs11 muted" style="margin-top:10px">Меньше всего — ${worst ? worst.label + ', ' + worst.day_num + ' ' + MONTHS_SHORT[new Date(worst.date + 'T12:00:00').getMonth()] + ' · ' + fmtMinShort(worst.total_sec) : '—'}</div>` : '<div class="empty">Пока нет данных</div>'}
    </div>
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">Кэш и стоимость</div>
      <div class="col gap8 mt12">
        <div class="kv"><span class="k">Вызовы ИИ</span><span class="v">${api.calls || 0}</span></div>
        <div class="kv"><span class="k">Токены</span><span class="v">${num(api.total_tokens || 0)}</span></div>
        <div class="kv"><span class="k">Кэш-хиты</span><span class="v">${Math.round(cachePct * 100)}%</span></div>
        <div class="kv"><span class="k">Оценка стоимости</span><span class="v">${money(api.cost_usd)}</span></div>
      </div>
    </div>`;
  } else {
    const week = (S.snap.insights && S.snap.insights.week) || [];
    right = `<div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">Токены DeepSeek</div>
      <div class="col gap10 mt12">
        <div><div class="kv"><span class="k">Подсказка</span><span class="v">${num(api.prompt_tokens || 0)}</span></div><div class="mt4">${progress(0.72, 'ink')}</div></div>
        <div><div class="kv"><span class="k">Ответ</span><span class="v">${num(api.completion_tokens || 0)}</span></div><div class="mt4">${progress(0.28, 'ink')}</div></div>
        <div><div class="kv"><span class="k">Попадание в кэш</span><span class="v">${num(api.cache_hit_tokens || 0)}</span></div><div class="mt4">${progress(cachePct, 'lilac', { hex: 'var(--lilac)' })}</div></div>
        <div class="kv"><span class="k">Оценка стоимости</span><span class="v">${money(api.cost_usd)}</span></div>
      </div>
    </div>
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">Последние 7 дней</div>
      <div class="mt10">${week.map(d => `<div class="row gap10" style="padding:5px 0"><span class="sb fs11 c-ink500" style="width:24px">${d.label}</span><div class="grow">${progress(Math.max(0, d.total_sec) / Math.max(1, ...week.map(x => x.total_sec)), 'ink', { hex: 'var(--lime-deep)' })}</div><span class="b fs105" style="width:64px;text-align:right">${d.total_sec > 0 ? fmtMinShort(d.total_sec) : '—'}</span></div>`).join('')}</div>
    </div>
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="row between"><div class="eb fs15">События</div></div>
      ${events.length ? events.slice(0, 3).map(e => { const m = eventMeta(e); return `<div class="event-row" style="min-height:52px;padding:8px 0">${tile(m.icon, m.bg, m.fg, 32, { radius: 10, iconSize: 18 })}<div class="grow"><div class="ttl" style="font-size:11.5px">${esc(m.title)}</div><div class="sub ellipsis">${esc(m.sub)}</div></div><span class="time">${relDay(e.ts, s.now_ts)}</span></div>`; }).join('') : '<div class="empty">Пока тихо</div>'}
      <button type="button" class="btn link" data-action="nav" data-route="events" style="margin-top:8px">Все события ${ms('arrow_forward', 16)}</button>
    </div>`;
  }
  return `<div class="screen">
    ${pageHead({ title: 'Статистика', sub: 'Сколько времени, сколько блокировок и во что обходится ИИ-проверка.', right: `<span class="date-pill">${ms('calendar_month', 18)}${esc(pillText)}</span>` })}
    <div class="row gap12" style="margin-bottom:14px">${segmented([{ label: 'Сегодня', value: 'today' }, { label: '7 дней', value: '7d' }, { label: 'Всё время', value: 'all' }], period, 'stats-period')}<span class="med fs115 c-ink400">${period === 'today' ? 'Данные на ' + fmtTime(s.now_ts) : period === '7d' ? 'Неделя ' + fmtDateShort(v.start_ts).split(',')[0] + ' — ' + fmtDateShort(s.now_ts).split(',')[0] : 'Всего за всё время'}</span></div>
    <div class="two-col"><div>${left}</div><div class="stack gap12">${right}</div></div>
  </div>`;
}

/* ===================================================================== EVENTS */
function eventsScreen() {
  const s = st();
  const events = (S.snap.insights && S.snap.insights.events) || [];
  const filter = S.ui.eventFilter || 'all';
  const groups = {
    all: () => true,
    blocked: e => e.kind === 'blocked',
    offline: e => e.kind === 'offline_block' || e.kind === 'api_error',
    policy: e => ['policy_applied', 'policy_applied_demo', 'policy_pending', 'pending_confirmed', 'pending_cancelled', 'change_rejected', 'mode_changed', 'control_on', 'control_off'].includes(e.kind),
    other: e => !['blocked', 'offline_block', 'api_error', 'policy_applied', 'policy_applied_demo', 'policy_pending', 'pending_confirmed', 'pending_cancelled', 'change_rejected', 'mode_changed', 'control_on', 'control_off'].includes(e.kind),
  };
  const filtered = events.filter(groups[filter] || groups.all);
  const filters = [['all', 'Все'], ['blocked', 'Блокировки'], ['offline', 'Офлайн'], ['policy', 'Правила'], ['other', 'Прочее']];
  const counts = { blocked: events.filter(e => e.kind === 'blocked').length, offline_block: events.filter(e => e.kind === 'offline_block').length, policy: events.filter(e => groups.policy(e)).length };
  const left = `<div>
    <div class="row wrap gap8">${filters.map(([v, l]) => `<button type="button" class="filter-chip ${filter === v ? 'active' : ''}" data-action="events-filter" data-value="${v}">${l}</button>`).join('')}<span class="grow"></span><span class="b c-ink500 fs115">${filtered.length} ${plural(filtered.length, 'событие', 'события', 'событий')} в выборке</span></div>
    <div class="card mt12" style="padding:10px 20px;border-radius:24px">
      ${filtered.length ? filtered.slice(0, 60).map(e => { const m = eventMeta(e); return `<div class="event-row">${tile(m.icon, m.bg, m.fg, 40, { radius: 13, iconSize: 22 })}<div class="grow"><div class="ttl">${esc(m.title)}</div><div class="sub">${esc(m.sub)}</div></div>${m.chip ? chip(m.chip, { bg: m.bg, fg: m.fg }) : ''}<span class="time" style="width:92px;text-align:right">${esc(relDay(e.ts, s.now_ts))}</span></div>`; }).join('') : emptyState('event_note', 'Пока тихо', 'Блокировки, изменения правил и проверки появятся здесь.')}
    </div>
    <div class="mt12">${note('События хранятся локально 30 дней.', 'gray', 'lock')}</div>
  </div>`;
  const total = events.length;
  const right = `<div class="stack gap12">
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">Итоги ленты</div>
      <div class="col gap8 mt12">
        <div class="kv"><span class="k">Всего событий</span><span class="v">${total}</span></div>
        <div class="kv"><span class="k">Блокировки</span><span class="v c-red-text">${counts.blocked}</span></div>
        <div class="kv"><span class="k">Офлайн-блокировки</span><span class="v c-amber-text">${counts.offline_block}</span></div>
        <div class="kv"><span class="k">Изменения правил</span><span class="v">${counts.policy}</span></div>
        <div class="kv"><span class="k">Прочие события</span><span class="v">${Math.max(0, total - counts.blocked - counts.offline_block - counts.policy)}</span></div>
      </div>
    </div>
    <div class="quote-dark" style="padding:18px 20px;border-radius:24px">
      <div class="c-gold b" style="font-size:10px">СПРОСИТЕ СТРАЖА</div>
      <div class="eb" style="font-size:16px;margin-top:10px;color:#fff;line-height:1.36">«Почему сегодня столько блокировок развлечений?»</div>
      <div class="med fs11" style="color:#C9D4C1;margin-top:10px;line-height:1.42">Страж разберёт события и предложит, какой лимит или запрет стоит поправить.</div>
      <div class="mt12">${btn('Открыть чат', 'events-ask-ai', { variant: 'lime', full: true, center: true, sm: true, icon: null })}</div>
    </div>
  </div>`;
  return `<div class="screen">${pageHead({ title: 'События', sub: 'Что происходило: блокировки, сессии, изменения правил, офлайн-инциденты и расписание.', back: true })}
    <div class="two-col">${left}${right}</div></div>`;
}

/* ===================================================================== MORE */
function moreScreen() {
  const s = st();
  const eff = effMode();
  const mc = modeChip();
  const p = s.pending;
  const pt = S.snap.platform || {};
  const rows1 = [
    ['power_settings_new', 'lime-soft', 'ink', 'Режим и контроль', `${mc.title} · контроль ${s.enabled ? 'включён' : 'выключен'}`, 'mode'],
    ['key', 'lilac-soft', 'lilac-text', 'API-ключ и баланс', `${apiInfo().ok === false ? 'нет связи' : 'DeepSeek'}`, 'apikey'],
    ['tune', 'sky-soft', 'sky-text', 'Конфигурация', 'Параметры проверки и оверлея', 'config'],
    ['category', 'amber-soft', 'amber-text', 'Категории', `${(pol().categories || []).length} · ИИ выбирает только из них`, 'categories'],
    ['verified_user', 'green-soft', 'green-text', 'Доверенные процессы', `${((((s.config || {}).monitor || {}).trusted_processes) || []).length} · не отправляются в ИИ`, 'trusted'],
  ];
  const rows2 = [
    ['health_and_safety', 'green-soft', 'green-text', 'Диагностика', 'Доступы, автозапуск и API', 'diagnostics'],
    ['update', 'paper2', 'ink500', 'Обновление и о приложении', `Версия ${S.boot.version}`, 'about'],
  ];
  const menuRow = ([ic, bg, fg, t1, t2, route]) => `<button type="button" class="menu-row" data-action="nav" data-route="${route}">${tile(ic, bg, fg, 38, { radius: 13, iconSize: 21 })}<div class="grow"><div class="ttl">${t1}</div><div class="sub">${esc(t2)}</div></div>${ms('chevron_right', 19, 'chev chev')}</button>`;
  return `<div class="screen">
    ${pageHead({ title: 'Ещё', sub: `Версия ${S.boot.version} · ${mc.title}` })}
    <div class="two-col">
      <div>
        <div class="hero-dark" style="padding:22px 24px;min-height:140px">
          <div class="row between"><div class="row gap14">${tile('S', 'lime', 'ink', 48, { radius: 15, iconSize: 23, cls: 'unb' })}<div><div class="eb" style="font-size:23px;color:#fff">Strictor Desktop</div><div class="med fs12" style="color:#C9D4C1;margin-top:4px">Страж дисциплины</div></div></div>
            <div style="text-align:right"><span class="chip bg-ink700 c-lime" style="height:28px;background:#1D2614">${mc.label}</span><div class="sb fs11" style="color:#C9D4C1;margin-top:10px">v${esc(S.boot.version)}</div></div></div>
        </div>
        ${sectionLabel('Управление')}
        <div class="card menu-card" style="border-radius:24px">${rows1.map(menuRow).join('')}</div>
        ${sectionLabel('Система')}
        <div class="card menu-card" style="border-radius:24px">${rows2.map(menuRow).join('')}</div>
      </div>
      <div class="stack gap12">
        <div class="card" style="padding:18px 20px;border-radius:24px">
          <div class="row between"><div class="eb fs15">Запуск</div>${chip(pt.autostart ? 'Включён' : 'Выключен', { bg: pt.autostart ? 'green-soft' : 'paper2', fg: pt.autostart ? 'green-text' : 'ink500' })}</div>
          <div class="mt10">
            <div class="row gap8" style="padding:6px 0">${ms(pt.autostart ? 'check_circle' : 'info', 18, pt.autostart ? 'c-green' : 'c-ink400')}<span class="sb fs115 c-ink700 grow">Автозапуск при входе</span><span class="b fs105 c-ink500">${pt.autostart ? 'включён' : 'выключен'}</span></div>
          </div>
          <div class="divider" style="margin-bottom:8px"></div>
          <button type="button" class="btn link" data-action="nav" data-route="diagnostics">Открыть диагностику ${ms('arrow_forward', 16)}</button>
        </div>
        <div class="card" style="padding:18px 20px;border-radius:24px">
          <div class="eb fs15">Свернуть в трей</div>
          <div class="med fs115 muted" style="margin-top:8px;line-height:1.42">Закрытие окна не останавливает Стража: он продолжит следить за экраном. Открыть окно снова можно из трея.</div>
          <div class="mt14">${btn('Свернуть в трей', 'tray-min', { variant: 'secondary', full: true, center: true, sm: true, icon: 'keyboard_arrow_down' })}</div>
          <button type="button" class="btn link red" style="display:flex;margin:12px auto 4px" data-action="ask-exit">Выйти из интерфейса</button>
        </div>
      </div>
    </div>
  </div>`;
}

/* ===================================================================== API KEY */
function apikeyScreen() {
  const s = st();
  const b = S.snap.balance || {};
  const api = (pstats('today') || {}).api || {};
  const cachePct = apiCachePct(api);
  const masked = S.ui.maskedKey || '—';
  const form = S.ui.keyForm || { open: false, value: '', busy: false, error: null };
  const ok = !!b.text && b.available !== false && !b.zero;
  const left = `<div>
    <div class="hero-lime" style="padding:22px 24px;min-height:196px">
      <div class="row between"><div><div class="b" style="font-size:10.5px;color:#35411F">БАЛАНС DEEPSEEK</div><div class="eb" style="font-size:46px;line-height:1.1;margin-top:6px">${esc(b.text || (b.loading ? 'Проверка…' : '—'))}</div>
        <div class="row gap8 mt12">${b.text ? chip(ok ? 'Ключ действителен' : 'Проверьте баланс', { bg: 'white', fg: ok ? 'green-text' : 'amber-text', dot: ok ? 'green' : 'amber', pad: 12 }) : chip(b.error ? 'Нет связи с API' : 'Ключ не проверен', { bg: 'white', fg: b.error ? 'red-text' : 'ink500', dot: b.error ? 'red' : 'ink400', pad: 12 })}<span class="sb fs115" style="color:#27301B">${b.checked_ts ? 'Проверено ' + fmtTime(b.checked_ts) : (b.loading ? 'Проверяем ключ…' : 'Нажмите «Проверить ключ»')}</span></div>
        <div class="med fs105" style="color:#35411F;margin-top:14px">${b.error ? esc(b.error) : 'Оплата токенов по тарифам DeepSeek · баланс обновляется при проверке'}</div></div>
        <span class="tile bg-white c-ink" style="width:56px;height:56px;border-radius:18px;box-shadow:0 3px 10px rgba(11,14,12,.05)">${ms('account_balance_wallet', 28)}</span></div>
    </div>
    <div class="card mt14" style="padding:20px 24px;border-radius:24px">
      <div class="eb fs15">Ваш ключ</div><div class="med fs11 muted" style="margin-top:3px">DeepSeek API · используется для классификации и чата</div>
      <div class="row gap10 mt14" style="background:var(--paper);border-radius:16px;padding:14px 16px">${ms('key', 19, 'c-ink500')}<span class="sb" style="font-size:14.5px;flex:1;letter-spacing:.04em">${esc(masked)}</span>${ms('visibility', 20, 'c-ink500')}</div>
      <div class="row gap8 mt10">${ms('lock', 16, 'c-ink400')}<span class="med fs11 muted">Ключ хранится только на этом устройстве</span></div>
      <div class="row gap12 mt16">${btn(S.ui.keyCheckBusy ? 'Проверяем…' : 'Проверить ключ', 'key-check', { variant: 'secondary', sm: true, full: true, center: true, icon: 'refresh', disabled: !!S.ui.keyCheckBusy })}${btn('Заменить ключ', 'key-form-toggle', { variant: 'primary', sm: true, full: true, center: true, icon: 'key' })}</div>
      ${form.open ? `<div class="mt16" style="background:var(--paper);border-radius:18px;padding:14px 16px">
        <div class="b fs125">Новый API-ключ DeepSeek</div>
        <div class="field mt8 ${form.error ? 'error' : ''}">${ms('key', 18)}<input type="password" data-key-input value="${attr(form.value || '')}" placeholder="sk-..." autocomplete="off" spellcheck="false"></div>
        ${form.error ? `<div class="row gap6 c-red-text sb fs115 mt8">${ms('error', 16)}<span>${esc(form.error)}</span></div>` : ''}
        <div class="row gap10 mt10">${btn(form.busy ? 'Проверяем…' : 'Сохранить и проверить', 'key-save', { variant: 'primary', sm: true, center: true, icon: 'check', disabled: form.busy || !(form.value || '').trim() })}${btn('Отмена', 'key-form-toggle', { variant: 'secondary', sm: true, center: true, icon: null })}</div>
        <div class="med fs105 muted" style="margin-top:8px">Новый баланс проверяется до сохранения. Если проверка не пройдёт, старый ключ останется активным.</div>
      </div>` : ''}
    </div>
    <div class="mt14">${note('При замене ключа новый баланс проверяется до сохранения. Если проверка не прошла, старый ключ остаётся активным.', 'gray', 'info')}</div>
  </div>`;
  const right = `<div class="stack gap12">
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">Расход за сегодня</div>
      <div class="eb" style="font-size:30px;margin-top:8px">${money(api.cost_usd)}</div>
      <div class="mt10">${progress(cachePct, 'lilac', { cls: 'thick', hex: 'var(--lilac)' })}</div>
      <div class="row between mt8"><span class="b fs11 c-lilac-text">Кэш-хиты ${Math.round(cachePct * 100)}%</span><span class="med fs105 muted">${num(api.calls || 0)} вызовов · ${num(api.total_tokens || 0)} токенов</span></div>
    </div>
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">Зачем ключ</div>
      <div class="mt8">${[['visibility', 'Классификация экрана', 'DeepSeek Vision · опрос активного окна'], ['forum', 'Чат со Стражем', 'Правила словами и diff'], ['verified_user', 'Проверка последствий', 'Страж отклоняет абсурдные послабления']].map(([ic, t1, t2]) => `<div class="row gap10" style="padding:7px 0">${tile(ic, 'lime-wash', 'ink', 34, { radius: 11, iconSize: 18 })}<div><div class="b fs12">${t1}</div><div class="med fs105 muted" style="margin-top:2px">${t2}</div></div></div>`).join('')}</div>
    </div>
    <div style="background:var(--amber-soft);border-radius:24px;padding:18px 20px">
      ${tile('help', 'white', 'amber-text', 36, { radius: 12, iconSize: 19 })}
      <div class="b fs125" style="margin-top:10px">Если ключ не проходит</div>
      <div class="med fs11" style="color:var(--ink700);margin-top:6px;line-height:1.42">Проверьте баланс и лимиты на platform.deepseek.com. Новый ключ создаётся в разделе API keys.</div>
      <button type="button" class="btn link amber" style="margin-top:10px" data-action="open-url" data-url="https://platform.deepseek.com/api_keys">Открыть platform.deepseek.com ${ms('open_in_new', 15)}</button>
    </div>
  </div>`;
  return `<div class="screen">${pageHead({ title: 'API-ключ и баланс', sub: 'DeepSeek Vision и чат со Стражем.', back: true })}
    <div class="two-col"><div>${left}</div>${right}</div></div>`;
}

/* ===================================================================== CONFIG */
function configFieldInput(f, val) {
  const key = esc(f.key);
  const changed = S.ui.configDraft && Object.prototype.hasOwnProperty.call(S.ui.configDraft, f.key) && String(S.ui.configDraft[f.key]) !== String(f.value);
  if (f.type === 'bool') {
    return toggle(!!(S.ui.configDraft && key in (S.ui.configDraft || {}) ? S.ui.configDraft[f.key] : f.value), 'cfg-bool', { data: { key: f.key } });
  }
  if (f.type === 'int' || f.type === 'float') {
    const v = S.ui.configDraft && Object.prototype.hasOwnProperty.call(S.ui.configDraft, f.key) ? S.ui.configDraft[f.key] : f.value;
    return `<input class="cfg-inp" data-cfg-key="${key}" type="number" step="${f.type === 'float' ? '0.1' : '1'}" ${f.min != null ? `min="${f.min}"` : ''} ${f.max != null ? `max="${f.max}"` : ''} value="${attr(v)}">`;
  }
  const v = S.ui.configDraft && Object.prototype.hasOwnProperty.call(S.ui.configDraft, f.key) ? S.ui.configDraft[f.key] : f.value;
  return `<input class="cfg-inp" data-cfg-key="${key}" type="text" value="${attr(v)}">`;
}
function configScreen() {
  const data = S.ui.configData;
  if (!data) return `<div class="screen">${pageHead({ title: 'Конфигурация', sub: 'Параметры проверки и оверлея.', back: true })}<div class="card" style="padding:40px;border-radius:24px">${emptyState('tune', 'Загружаем параметры…', 'Это займёт пару секунд.')}</div></div>`;
  const all = !!S.ui.configAll;
  const fields = data.fields || [];
  const preferred = ['monitor.poll_interval_seconds', 'overlay.lock_seconds', 'overlay.recheck_delay_seconds', 'fail_closed.grace_seconds', 'monitor.idle_threshold_seconds', 'cooldowns.hours', 'confirmation.max_attempts'];
  const editable = fields.filter(f => f.editable);
  const shown = all ? editable : editable.filter(f => preferred.includes(f.key));
  const draft = S.ui.configDraft || {};
  const changedKeys = Object.keys(draft).filter(k => { const f = fields.find(x => x.key === k); return f && String(draft[k]) !== String(f.value); });
  const diffRows = changedKeys.map(k => { const f = fields.find(x => x.key === k); const fmtV = v => (typeof v === 'boolean' ? (v ? 'true' : 'false') : String(v)); return `<div class="diff-row"><span class="lab">${esc(f.label)}</span><span class="vals"><span class="old">${esc(fmtV(f.value))}</span>${ms('arrow_forward', 13, 'arr')}<span class="new">${esc(fmtV(draft[k]))}</span></span></div>`; }).join('');
  const dirLabel = d => ({ up_tight: 'ужесточение', down_tight: 'ужесточение', bool_true_tight: 'смешанное', neutral: 'нейтрально', trusted: 'доверие', cooldown: 'охлаждение' }[d] || d || '—');
  const left = `<div>
    ${sectionLabel('Параметры', `<button type="button" class="btn link" data-action="cfg-all">${all ? 'Свернуть список' : `Все параметры · ${editable.length}`}</button>`)}
    <div class="card soft" style="padding:4px 0;border-radius:22px;overflow:hidden">
      ${shown.map((f, i) => { const changed = draft[f.key] !== undefined && String(draft[f.key]) !== String(f.value); return `<div class="row gap12" data-cfg-row="${esc(f.key)}" style="padding:11px 18px;${changed ? 'background:var(--lime-wash);' : ''}${i ? 'border-top:1px solid var(--line-soft);' : ''}min-height:54px">
        <div class="grow"><div class="b fs125">${esc(f.label)}</div><div class="med fs10 c-ink400" style="margin-top:2px">${dirLabel(f.direction)}${f.min != null ? ` · ${f.min}–${f.max}` : ''}</div></div>
        ${f.type === 'bool' ? configFieldInput(f, f.value) : `<div class="cfg-box">${configFieldInput(f, f.value)}</div>`}
      </div>`; }).join('')}
    </div>
    <div class="mt14">${note(changedKeys.length ? `Черновик: изменено ${changedKeys.length} ${plural(changedKeys.length, 'параметр', 'параметра', 'параметров')}. Ужесточения в строгом режиме применяются после цитаты, послабления — через охлаждение.` : 'Измените нужные параметры — предпросмотр и применение появятся справа.', changedKeys.length ? 'amber' : 'gray', changedKeys.length ? 'bolt' : 'info')}</div>
    <div class="row gap12 mt16">${btn('Проверить и применить', 'cfg-apply', { variant: 'primary', full: true, lg: true, disabled: !changedKeys.length || !!S.ui.cfgBusy })}${btn('Сбросить', 'cfg-reset', { variant: 'secondary', center: true, sm: true, icon: null, disabled: !changedKeys.length })}</div>
    <div class="page-foot-note">Мягкий режим применяет изменения сразу, строгий — по правилам ужесточений и послаблений.</div>
  </div>`;
  const preview = changedKeys.length ? diffRows : `<div class="med fs115" style="color:#9AA88F;padding:8px 0">Изменений пока нет</div>`;
  const right = `<div class="stack gap12">
    <div class="mini-code">
      <div class="row between"><span class="eb" style="font-size:13.5px">Предпросмотр</span>${chip(changedKeys.length ? `${changedKeys.length} ${plural(changedKeys.length, 'изменение', 'изменения', 'изменений')}` : 'без изменений', { bg: 'ink700', fg: 'lime', style: 'background:#232B1B' })}</div>
      <div class="mt8">${preview}</div>
      <div class="med fs105" style="color:#9AA88F;margin-top:12px">${changedKeys.length ? 'Изменения будут применены' : 'Выберите параметр в списке слева'}</div>
    </div>
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">Что произойдёт</div>
      <div class="mt8">${[['bolt', 'green-text', 'Ужесточения — сразу, после цитаты в строгом режиме'], ['hourglass_bottom', 'ink400', `Послабления — пауза ${(((cfg().cooldowns || {}).hours) ?? 24)} ч и цитата`], ['lock', 'ink400', 'В мягком режиме — применяется сразу']].map(([ic, cl, t]) => `<div class="row gap10" style="padding:6px 0">${ms(ic, 18, 'c-' + cl)}<span class="sb fs115 c-ink700">${t}</span></div>`).join('')}</div>
      <div class="divider" style="margin-bottom:8px"></div>
      <div class="sb c-amber-text fs105">Более частая проверка расходует больше токенов API</div>
    </div>
  </div>`;
  return `<div class="screen">${pageHead({ title: 'Конфигурация', sub: 'Параметры проверки и оверлея.', back: true })}
    <div class="two-col"><div>${left}</div>${right}</div></div>`;
}

/* ===================================================================== DIAGNOSTICS */
function diagScreen() {
  const d = S.ui.diag;
  if (!d) return `<div class="screen">${pageHead({ title: 'Диагностика', sub: 'Доступы, автозапуск и API.', back: true })}<div class="card" style="padding:40px;border-radius:24px">${emptyState('health_and_safety', 'Проверяем системы…', 'Это займёт пару секунд.')}</div></div>`;
  const tone = d.summary.tone;
  const heroCls = tone === 'lime' ? 'hero-lime' : tone === 'amber' ? 'hero-amber' : 'hero-red';
  const warnChecks = (d.checks || []).filter(c => c.status !== 'ok');
  const left = `<div>
    <div class="${heroCls}" style="padding:20px 24px;min-height:108px">
      <div class="row between gap12"><div><div class="eb" style="font-size:24px;${tone === 'lime' ? '' : 'color:#fff'}">${esc(d.summary.label)}</div><div class="sb fs12" style="margin-top:6px;color:${tone === 'lime' ? '#27301B' : '#EDE2D2'}">${d.summary.ok} из ${d.summary.total} проверок пройдено · проверено ${fmtTime(d.checked_ts)}</div></div>
        <span class="tile ${tone === 'lime' ? 'bg-ink c-lime' : 'bg-white c-ink'}" style="width:48px;height:48px;border-radius:15px">${ms(tone === 'lime' ? 'health_and_safety' : 'warning', 25)}</span></div>
    </div>
    <div class="card mt14" style="padding:6px 18px;border-radius:24px">
      ${(d.checks || []).map((c, i) => { const col = c.status === 'ok' ? ['lime-soft', 'ink'] : c.status === 'warn' ? ['amber-soft', 'amber-text'] : c.status === 'error' ? ['red-soft', 'red-text'] : ['paper2', 'ink500']; return `<div class="row gap12" style="padding:11px 0;min-height:60px;${i ? 'border-top:1px solid var(--line-soft)' : ''}">
        ${tile(c.icon, col[0], col[1], 36, { radius: 12, iconSize: 20 })}
        <div class="grow"><div class="b fs125">${esc(c.title)}</div><div class="med fs105 muted" style="margin-top:3px;line-height:1.35">${esc(c.sub)}</div></div>
        ${c.status === 'ok' ? ms('check_circle', 21, 'c-green') : c.status === 'warn' ? ms('warning', 20, 'c-amber-text') : c.status === 'error' ? ms('error', 20, 'c-red-text') : ms('pending', 20, 'c-ink400')}
      </div>`; }).join('')}
    </div>
    <div class="row gap12 mt14">${btn(S.ui.diagBusy ? 'Проверяем…' : 'Запустить проверку снова', 'diag-refresh', { variant: 'primary', sm: true, full: true, center: true, icon: 'refresh', disabled: !!S.ui.diagBusy })}</div>
  </div>`;
  const right = `<div class="stack gap12">
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">Приложение</div>
      <div class="col gap8 mt12">${(d.env || []).map(([k, v]) => `<div class="kv"><span class="k">${esc(k)}</span><span class="v pre" style="font-size:10.5px;max-width:230px">${esc(v)}</span></div>`).join('')}</div>
    </div>
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">Замечания</div>
      ${warnChecks.length ? warnChecks.map(c => `<div class="row gap10" style="padding:7px 0">${tile(c.icon, c.status === 'warn' ? 'amber-soft' : 'red-soft', c.status === 'warn' ? 'amber-text' : 'red-text', 34, { radius: 11, iconSize: 18 })}<div><div class="b fs115">${esc(c.title)}</div><div class="med fs105 muted" style="margin-top:2px">${esc(c.sub)}</div></div></div>`).join('') : `<div class="row gap12" style="padding-top:12px">${tile('check_circle', 'green-soft', 'green-text', 44, { radius: 14, iconSize: 24 })}<div><div class="eb fs135">Ошибок нет</div><div class="med fs11 muted" style="margin-top:3px">Все проверки пройдены. Страж и API в порядке.</div></div></div>`}
    </div>
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="eb fs15">Отчёт</div>
      <div class="med fs115 muted" style="margin-top:8px;line-height:1.42">Скопируйте текстовый отчёт для поддержки или приложите к описанию проблемы.</div>
      <div class="mt12">${btn('Скопировать отчёт', 'diag-copy', { variant: 'secondary', full: true, center: true, sm: true, icon: 'content_copy' })}</div>
    </div>
  </div>`;
  return `<div class="screen">${pageHead({ title: 'Диагностика', sub: 'Доступы, автозапуск и API.', back: true, right: `<span class="b c-ink500 fs115">${fmtTime(d.checked_ts)}</span>${iconBtn('refresh', 'diag-refresh', { title: 'Обновить' })}` })}
    <div class="two-col"><div>${left}</div>${right}</div></div>`;
}

/* ===================================================================== ABOUT */
function aboutScreen() {
  const a = S.ui.aboutData || { version: S.boot.version, whats_new: [], platform: '', python: '', channel: 'GitHub Releases', license: 'MIT' };
  const upd = S.ui.updateResult;
  const installing = !!S.ui.updateInstalling;
  const canInstall = !!(upd && upd.ok && upd.newer && upd.can_install !== false);
  const stateChip = installing ? chip('УСТАНОВКА…', { bg: 'ink', fg: 'lime' }) : upd && !upd.ok ? chip('НЕ ПРОВЕРЕНО', { bg: 'ink', fg: 'lime' }) : upd && upd.ok && upd.newer ? chip('ДОСТУПНО ОБНОВЛЕНИЕ', { bg: 'ink', fg: 'lime' }) : chip('АКТУАЛЬНО', { bg: 'ink', fg: 'lime' });
  const updNote = installing
    ? note(`Скачиваем и устанавливаем обновление ${upd.latest || ''}. Приложение перезапустится автоматически.`, 'lime', 'system_update')
    : upd && upd.ok && upd.newer
      ? note(`Доступна новая версия ${upd.latest}. ${canInstall ? 'Нажмите «Скачать и установить» — обновление скачается с GitHub, проверится и установится автоматически.' : 'Автоматическая установка доступна в установленной версии Strictor.'}`, 'lime', 'system_update')
      : upd && upd.ok ? note(`Установлена актуальная версия. Последний релиз: ${upd.latest || a.version}.`, 'green', 'check_circle')
      : upd ? note(upd.error ? upd.error.user : 'Не удалось проверить обновления.', 'amber', 'info') : '';
  const left = `<div>
    <div class="hero-lime" style="padding:22px 24px;min-height:150px">
      <div class="row between gap12"><div><div class="b" style="font-size:10.5px;color:#35411F">УСТАНОВЛЕНО</div><div class="eb" style="font-size:28px;margin-top:6px">Strictor Desktop ${esc(a.version)}</div><div class="sb fs12" style="color:#27301B;margin-top:8px">Windows 10/11</div><div class="mt10">${stateChip}</div></div>
        <span class="tile bg-ink c-lime" style="width:52px;height:52px;border-radius:17px">${ms('update', 27)}</span></div>
    </div>
    ${updNote ? `<div class="mt12">${updNote}</div>` : ''}
    <div class="card mt14" style="padding:20px 22px;border-radius:24px">
      <div class="eb fs15">Что нового в ${esc(String(a.version).split('.')[0])}.${esc(String(a.version).split('.')[1] || '0')}</div>
      <div class="med fs11 muted" style="margin-top:3px">Первый релиз единого интерфейса Strictor Desktop</div>
      <div class="mt10">${(a.whats_new || []).map(t => `<div class="check-line">${ms('check_circle', 17, 'c-green')}<div class="grow">${esc(t)}</div></div>`).join('')}</div>
    </div>
    ${canInstall || installing ? `<div class="mt16">${btn(installing ? 'Скачиваем и устанавливаем…' : `Скачать и установить ${upd.latest}`, 'update-install', { variant: 'primary', full: true, lg: true, disabled: installing || !!S.ui.updateBusy, icon: 'system_update_alt' })}</div>` : ''}
    <div class="row gap12 ${canInstall || installing ? 'mt10' : 'mt16'}">${btn(S.ui.updateBusy ? 'Проверяем…' : 'Проверить обновления', 'update-check', { variant: canInstall || installing ? 'secondary' : 'primary', full: true, ...(canInstall || installing ? { center: true, sm: true } : { lg: true }), disabled: !!S.ui.updateBusy || installing })}${btn('Открыть релизы на GitHub', 'open-releases', { variant: 'secondary', full: true, center: true, sm: true, icon: 'open_in_new' })}</div>
  </div>`;
  const right = `<div class="stack gap12">
    <div class="card" style="padding:18px 20px;border-radius:24px">
      <div class="row gap10">${tile('S', 'lime', 'ink', 38, { radius: 12, iconSize: 18, cls: 'unb' })}<div><div class="eb fs14">Strictor Desktop</div><div class="med fs11 muted" style="margin-top:2px">Страж дисциплины</div></div></div>
      <div class="col gap8 mt14">
        <div class="kv"><span class="k">Версия</span><span class="v">${esc(a.version)}</span></div>
        <div class="kv"><span class="k">Лицензия</span><span class="v">${esc(a.license || 'MIT')}</span></div>
      </div>
    </div>
    <div style="background:var(--red-soft);border-radius:24px;padding:18px 20px">
      ${tile('delete', 'white', 'red-text', 36, { radius: 12, iconSize: 19 })}
      <div class="b c-red-text fs125" style="margin-top:10px">Удаление</div>
      <div class="med fs11" style="color:var(--ink700);margin-top:6px;line-height:1.42">${a.installed ? 'Удаление из этого окна или меню «Пуск». Правила, статистика и ключ сохранятся; данные можно удалить вместе с приложением.' : 'Удаление доступно в установленной версии Strictor. Правила, статистика и ключ сохранятся.'}</div>
      <button type="button" class="btn link red" style="margin-top:10px" data-action="uninstall-app">Удалить Strictor… ${ms('arrow_forward', 15)}</button>
    </div>
  </div>`;
  return `<div class="screen">${pageHead({ title: 'Обновление и о приложении', sub: 'Версия, что нового и проверка GitHub Releases.', back: true })}
    <div class="two-col"><div>${left}</div>${right}</div></div>`;
}

Object.assign(window, {
  rulesScreen, ruleScreen, hoursScreen, cooldownScreen, categoriesScreen, trustedScreen, pendingScreen, modeScreen,
  statsScreen, eventsScreen, moreScreen, apikeyScreen, configScreen, diagScreen, aboutScreen, pendingDiffRows,
});
