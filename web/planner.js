// Live planner panel. The agent streams planner events on topic "mia.planner" (agent.py
// stream_planner): hello, run_start, run_end, move, talker_start, talker_reply,
// talker_block, talker_append. index.html passes each one to PlannerPanel.event().
//
// The question it answers first: when Mia started a reply, was the move planned on the
// user's latest words already in her context ("in time"), or did she run an older one?
(() => {
  const TYPES = {
    introducing: { label: 'Introducing', h: 265 }, follow_up: { label: 'Follow-up', h: 205 },
    probing: { label: 'Probing', h: 182 }, specifying: { label: 'Specifying', h: 140 },
    direct: { label: 'Direct', h: 22 }, indirect: { label: 'Indirect', h: 320 },
    structuring: { label: 'Structuring', h: 235 }, silence: { label: 'Reflect only', h: 30, s: '8%' },
    interpreting: { label: 'Interpreting', h: 45 },
  };
  const PHASES = ['briefing', 'warmup', 'themes', 'debrief'];
  const PHASE_LABEL = { briefing: 'Briefing', warmup: 'Warm-up', themes: 'Themes', debrief: 'Debrief' };
  const THEMES = { A: 'Getting to know you', B: 'Basics', C: 'Life & personality', D: "What they're looking for", E: 'Quick round' };
  const TRIGGER = {
    speculative: 'while you spoke', user_final: 'on your final words', user_message: 'after your turn',
    post_reply: "after Mia's reply", fresh: 'while Mia waited',
  };
  const FACT = {
    first_name: 'Name', age: 'Age', gender: 'Gender', wants_to_meet: 'Wants to meet', city: 'City',
    relationship_goal: 'Looking for', occupation: 'Work', partner_age_range: 'Partner age', distance: 'Distance',
    height: 'Height', education: 'Education', kids: 'Kids', drinking: 'Drinking', smoking: 'Smoking',
    religion: 'Religion', politics: 'Politics',
  };
  const REQUIRED = ['first_name', 'age', 'gender', 'wants_to_meet', 'city', 'relationship_goal'];
  const RULES = {
    multiple_questions: 'two questions', too_long: 'too long', form_language: 'form language',
    claims_human: 'claims to be human', advice: 'advice', judging: 'judging', no_acknowledgement: 'no acknowledgement',
  };
  const LANE_SECONDS = 20;
  const SPEAKING = new Set(['speculative', 'user_final']); // runs on words still being spoken

  function h(tag, props, ...kids) {
    const el = document.createElement(tag);
    if (props) for (const [k, v] of Object.entries(props)) {
      if (v == null || v === false) continue;
      if (k === 'class') el.className = v;
      else if (k === 'style') el.style.cssText = v;
      else if (k.startsWith('on')) el[k] = v;
      else el.setAttribute(k, v === true ? '' : v);
    }
    for (const c of kids.flat(3)) if (c != null && c !== false && c !== '') el.append(c instanceof Node ? c : String(c));
    return el;
  }
  function typeChip(m, size = '') {
    if (m?.mode === 'close') return h('span', { class: `tchip ${size} close` }, 'Close the call');
    const t = TYPES[m?.question_type] || { label: m?.question_type || '—', h: 0, s: '0%' };
    return h('span', { class: `tchip ${size}`, style: `--h:${t.h};${t.s ? `--s:${t.s}` : ''}` }, t.label);
  }
  const secs = (ms) => ms == null ? '–' : `${(ms / 1000).toFixed(1)} s`;
  const ruleLabel = (r) => r.startsWith('leak:') ? `said “${r.slice(5)}”` : (RULES[r] || r.replace(/_/g, ' '));

  // ---------------------------------------------------------------------------------------
  let root, els = {}, S, timer = null;
  // runs, moves and marks are kept for the whole call so the timeline can be scrolled back
  const fresh = (plannerMode = 'on', pipeline = 'pipeline') => ({
    plannerMode, pipeline, move: null, gen: 0, meta: null, state: null, appliedAt: 0,
    runs: new Map(), moves: new Map(), marks: [], markId: 0, starts: new Map(), late: null, curTheme: null,
    hist: [], usedGens: new Set(), t0: performance.now(),
    view: { live: true, span: LANE_SECONDS * 1000, end: 0 }, sel: null,
  });
  const ZOOMS = [[10, '10s'], [20, '20s'], [60, '1m'], [300, '5m']];
  const callTime = (t) => { const s = Math.max(0, Math.round((t - S.t0) / 1000)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; };

  function mount(container) {
    root = container;
    els.pill = h('span', { class: 'pl-pill on' });
    els.model = h('span', { class: 'pl-model' });
    els.status = h('div', { class: 'pl-status' });
    // the run timeline: two tracks (runs while you speak / after a turn), Mia's reply starts
    // as markers, a time axis; redrawn 4x a second
    els.trackSpeak = h('div', { class: 'tl-track' }); els.trackTurn = h('div', { class: 'tl-track' });
    els.marks = h('div', { class: 'tl-marks' });
    els.axis = h('div', { class: 'tl-axis' });
    els.grid = h('div', { class: 'tl-grid' },
      h('span', { class: 'tl-lab' }, 'While you speak'), els.trackSpeak,
      h('span', { class: 'tl-lab' }, 'After a turn'), els.trackTurn,
      h('span'), els.axis, els.marks);
    els.zoom = h('div', { class: 'tl-zoom' }, ZOOMS.map(([sec, label]) =>
      h('button', { 'data-span': sec * 1000, onclick: () => setSpan(sec * 1000) }, label)));
    els.live = h('button', { class: 'tl-live', onclick: () => S.view.live ? pause() : goLive() });
    els.scrub = h('input', { type: 'range', class: 'tl-scrub', min: 0, max: 1000, step: 100, value: 0,
      'aria-label': 'Scroll the timeline', oninput: (e) => panTo(S.t0 + Number(e.target.value)) });
    els.lane = h('section', { class: 'pl-sec pl-tl' },
      h('div', { class: 'pl-h' }, 'Planner runs', h('div', { class: 'tl-ctl' }, els.zoom, els.live)),
      els.grid, els.scrub,
      h('div', { class: 'pl-cap' }, h('i', { class: 'k run' }), 'run', h('i', { class: 'k going' }), 'planning now',
        h('i', { class: 'k used' }), 'the run Mia used', h('i', { class: 'k x' }), 'dropped', h('b', { class: 'k mk' }), 'Mia starts speaking', h('b', { class: 'k dr' }), 'reply draft'),
      h('div', { class: 'tl-hint' }, 'Click a run or a line to see its plan · drag or scroll to go back · ← → step through runs'));
    els.bars = new Map(); els.mks = new Map();
    wireTimeline();
    els.timing = h('section', { class: 'pl-sec pl-timing' });
    els.move = h('section', { class: 'pl-sec pl-move' });
    els.progress = h('section', { class: 'pl-sec' });
    els.hist = h('section', { class: 'pl-sec' });
    root.replaceChildren(
      h('div', { class: 'pl-head' }, h('div', { class: 'pl-top' }, h('span', { class: 'pl-title' }, 'Planner'), els.pill, els.model),
        els.status),
      els.lane, els.timing, els.move, els.progress, els.hist);
  }

  function reset(plannerMode, pipeline) {
    S = fresh(plannerMode, pipeline);
    if (!root) return;
    els.pill.className = `pl-pill ${plannerMode}`;
    els.pill.textContent = plannerMode === 'on' ? 'ON' : 'SHADOW · Mia ignores it';
    els.model.textContent = '';
    renderAll();
  }

  // ---------------------------------------------------------------------------------------
  function event(msg) {
    if (!S) S = fresh();
    const now = performance.now();
    switch (msg.kind) {
      case 'hello':
        if (msg.planner && msg.planner !== S.plannerMode) reset(msg.planner, msg.mode);
        els.model.textContent = msg.model || '';
        if (!S.move) {
          S.move = msg.move; S.gen = msg.gen || 0; S.state = msg.state; S.appliedAt = now;
          S.meta = { trigger: 'start' };
          S.moves.set(S.gen, { move: S.move, state: S.state, trigger: 'start', at: now });
          S.hist.unshift({ gen: S.gen, move: S.move, trigger: 'start' });
          renderAll();
        }
        break;
      case 'run_start':
        S.runs.set(msg.gen, { gen: msg.gen, trigger: msg.trigger, start: now, end: null, status: 'running',
          partial: msg.partial || '', last: msg.last || null });
        tick(now);
        break;
      case 'run_end': {
        const r = S.runs.get(msg.gen);
        if (r) { r.end = now; r.status = msg.status; r.ms = msg.ms; if (msg.move) r.move = msg.move; }
        tick(now);
        if (S.sel === msg.gen) renderMove();
        break;
      }
      case 'move':
        S.move = msg.move; S.gen = msg.gen; S.state = msg.state; S.appliedAt = now;
        S.meta = { trigger: msg.trigger, ms: msg.ms };
        if (msg.move.theme && msg.move.theme !== 'stay') S.curTheme = msg.move.theme;
        S.moves.set(msg.gen, { move: msg.move, state: msg.state, trigger: msg.trigger, ms: msg.ms, at: now });
        S.hist.unshift({ gen: msg.gen, move: msg.move, trigger: msg.trigger, ms: msg.ms });
        S.hist.length = Math.min(S.hist.length, 8);
        // A plan for the user's words that landed after Mia had already started replying.
        if (S.late && msg.trigger !== 'post_reply') {
          const row = S.late; S.late = null;
          const later = row.querySelector('.later');
          if (later) later.textContent = `. The plan for all your words (#${msg.gen}) landed ${secs(now - row._t)} after she started.`;
        } else if (msg.trigger === 'post_reply') S.late = null;
        renderAll();
        if (S.sel == null) { els.move.classList.remove('pulse'); void els.move.offsetWidth; els.move.classList.add('pulse'); }
        break;
      case 'talker_start': {
        // one verdict per user turn; a later attempt in the same turn replaces it
        const prev = S.starts.get(msg.turn);
        const rec = { ...msg, t: now };
        rec.row = startRow(rec);
        S.starts.set(msg.turn, rec);
        if (prev?.row?.isConnected) prev.row.replaceWith(rec.row); else (api.onStart || api.onSystem)?.(rec.row);
        S.late = verdict(msg) === 'ok' ? null : rec.row;
        S.runs.forEach(r => { r.used = r.gen === msg.gen ? true : r.used; });
        S.marks.push({ id: ++S.markId, t: now, v: verdict(msg), gen: msg.gen, turn: msg.turn, coverage: msg.coverage,
          tip: `Mia started speaking with plan #${msg.gen ?? '?'} · click to see it` });
        if (msg.gen != null) { S.usedGens.add(msg.gen); renderHist(); }
        renderTiming();
        break;
      }
      case 'talker_draft':
        // Mia started drafting a reply early; most drafts are thrown away when you keep talking
        S.marks.push({ id: ++S.markId, t: now, v: 'draft', gen: msg.gen,
          tip: `Mia drafted a reply with plan #${msg.gen ?? '?'} (thrown away if you kept talking)` });
        break;
      case 'talker_reply':
        if (msg.gen != null) S.usedGens.add(msg.gen);
        renderHist();
        if ((msg.violations || []).length || msg.note) api.onReply?.(msg, replyStrip(msg));
        break;
      case 'talker_block':
        api.onSystem?.(h('div', { class: 'sysrow' }, `⏸ Mia held her reply ${msg.waited_ms} ms for a fresh plan`,
          msg.bridge ? ` and said “${msg.bridge}”` : '', msg.fresh ? '' : ' (it didn’t come in time)'));
        break;
      case 'talker_append':
        if (msg.kind !== 'thinking') api.onSystem?.(h('div', { class: 'sysrow', title: msg.text },
          `Planner → GPT-Live ${msg.kind === 'instructions' ? 'standing rule' : 'line to say'}${msg.sent ? '' : ' (shadow)'}: `,
          h('b', null, msg.text.length > 100 ? msg.text.slice(0, 100) + '…' : msg.text)));
        break;
    }
  }

  // ---------------------------------------------------------------------------------------
  function renderAll() {
    if (!root || !S) return;
    renderTiming(); renderMove(); renderProgress(); renderHist(); tick(performance.now());
  }

  function renderTiming() {
    const list = [...S.starts.values()];
    const ok = list.filter(x => verdict(x) === 'ok').length, n = list.length;
    const part = list.filter(x => verdict(x) === 'part').length;
    const cls = !n ? '' : ok === n ? 'ok' : ok / n >= 0.5 ? 'warn' : 'bad';
    const shadow = S.plannerMode !== 'on';
    els.timing.replaceChildren(
      h('div', { class: 'pl-h' }, 'Plan in context in time'),
      shadow ? h('div', { class: 'tm-text' }, 'Shadow mode: nothing is put in Mia’s context, so there is nothing to time.') :
      h('div', { class: 'tm-row' },
        h('div', { class: `tm-big ${cls}` }, n ? `${ok}/${n}` : '–'),
        h('div', { class: 'tm-text' }, n
          ? ['replies started with a plan that heard all your words',
             part ? `; ${part} more with one that heard part of them while you talked` : '', '.']
          : 'Each reply will show whether the plan for your latest words reached Mia before she started.')),
      n && !shadow ? h('div', { class: 'tm-dots' }, list.slice(-20).map(x =>
        h('i', { class: verdict(x), title: `turn ${x.turn}: ${{ ok: 'in time', part: `partly (${Math.round((x.coverage || 0) * 100)}% of your words)`, late: 'too late' }[verdict(x)]} · ran #${x.gen ?? '?'}` }))) : '');
  }

  function runStory(gen) {
    const r = S.runs.get(gen), applied = S.moves.get(gen);
    const starts = S.marks.filter(k => k.gen === gen && k.v !== 'draft');
    const drafts = S.marks.filter(k => k.gen === gen && k.v === 'draft').length;
    const lines = [];
    if (r) lines.push(`Planned ${TRIGGER[r.trigger] || r.trigger} · started at ${callTime(r.start)}${r.ms != null ? ` · took ${secs(r.ms)}` : r.status === 'running' ? ' · still running' : ''}`);
    else if (applied?.trigger === 'start') lines.push('Opening move, set before the call started');
    for (const k of starts) {
      const pct = Math.round((k.coverage || 0) * 100);
      lines.push(h('b', { class: `st ${k.v}` }, `Mia started speaking with it at ${callTime(k.t)}`,
        k.v === 'ok' ? ' · it heard all your words' : k.v === 'part' ? ` · it heard ${pct}% of your words` : ' · it was made before you spoke'));
    }
    if (drafts) lines.push(`Used for ${drafts} reply draft${drafts > 1 ? 's' : ''}${starts.length ? '' : ', none spoken'}`);
    const why = {
      stale: 'Dropped: a newer plan had already landed, so this one was never used.',
      cancelled: 'Cancelled: you finished speaking, so the planner restarted on your final words.',
      failed: 'Failed: the previous plan stayed in place.',
    }[r?.status];
    if (why) lines.push(h('span', { class: 'st late' }, why));
    else if (applied && !starts.length && r?.status !== 'running') lines.push('Became the current plan');
    const said = r?.last;
    return { r, move: applied?.move || r?.move, state: applied?.state, lines,
      heard: r?.partial ? ['you, still talking', '…' + r.partial] : said ? [said[0] === 'user' ? 'you' : 'Mia', said[1]] : null };
  }

  function renderMove() {
    if (S.sel != null) return renderSelected();
    const m = S.move;
    if (!m) { els.move.replaceChildren(h('div', { class: 'pl-h' }, 'Current move'), h('div', { class: 'pl-muted' }, 'No move yet.')); return; }
    const ack = m.acknowledge || {};
    const theme = m.theme === 'stay' ? (S.curTheme ? `stay on ${S.curTheme}` : 'stay') : `${m.theme} · ${THEMES[m.theme] || ''}`;
    const flags = [m.ask_permission && 'asks permission first', m.transition && m.transition !== 'none' && `${m.transition} transition`].filter(Boolean);
    els.moveFoot = h('div', { class: 'mv-foot' });
    els.move.replaceChildren(
      h('div', { class: 'pl-h' }, 'Current move', h('em', null, `#${S.gen}`)),
      h('div', { class: 'mv-row1' }, typeChip(m, 'big'), h('span', { class: 'mv-theme' }, theme), h('span', { class: 'mv-depth' }, m.depth)),
      h('div', { class: 'mv-goal' }, m.goal || '—'),
      ack.focus || (m.anchor_candidates || []).length ? h('div', { class: 'mv-line' },
        ack.focus ? [h('span', { class: 'pl-muted' }, 'Acknowledge: '), ack.focus, ' '] : '',
        (m.anchor_candidates || []).map(a => h('span', { class: 'mv-anchor' }, a))) : '',
      flags.length ? h('div', { class: 'mv-line' }, flags.map(f => h('span', { class: 'mv-flag' }, f))) : '',
      m.rationale ? h('div', { class: 'mv-why' }, m.rationale) : '',
      els.moveFoot);
    tick(performance.now());
  }

  function moveBody(m) {
    const ack = m.acknowledge || {};
    const theme = m.theme === 'stay' ? 'stay on the current theme' : `${m.theme} · ${THEMES[m.theme] || ''}`;
    const flags = [m.ask_permission && 'asks permission first', m.transition && m.transition !== 'none' && `${m.transition} transition`].filter(Boolean);
    return [
      h('div', { class: 'mv-row1' }, typeChip(m, 'big'), h('span', { class: 'mv-theme' }, `${PHASE_LABEL[m.phase] || m.phase || ''} · ${theme}`), h('span', { class: 'mv-depth' }, m.depth)),
      h('div', { class: 'mv-goal' }, m.goal || '—'),
      ack.focus || (m.anchor_candidates || []).length ? h('div', { class: 'mv-line' },
        ack.focus ? [h('span', { class: 'pl-muted' }, `Acknowledge (${ack.type || 'simple'}): `), ack.focus, ' '] : '',
        (m.anchor_candidates || []).map(a => h('span', { class: 'mv-anchor' }, a))) : '',
      flags.length ? h('div', { class: 'mv-line' }, flags.map(f => h('span', { class: 'mv-flag' }, f))) : '',
      m.rationale ? h('div', { class: 'mv-why' }, m.rationale) : '',
    ];
  }

  function renderSelected() {
    const gen = S.sel, x = runStory(gen);
    els.moveFoot = null;
    els.move.replaceChildren(
      h('div', { class: 'pl-h' }, h('span', null, `Run #${gen}`, gen === S.gen ? h('span', { class: 'sel-cur' }, 'current') : ''),
        h('span', { class: 'sel-nav' },
          h('button', { title: 'Previous run (←)', onclick: () => step(-1) }, '‹'),
          h('button', { title: 'Next run (→)', onclick: () => step(1) }, '›'),
          h('button', { title: 'Back to the current move (Esc)', onclick: () => select(null) }, '✕'))),
      h('div', { class: 'sel-story' }, x.lines.map(l => h('div', null, l))),
      x.heard ? h('div', { class: 'sel-heard' }, h('span', { class: 'pl-muted' }, `Last words it planned on (${x.heard[0]}): `), h('q', null, x.heard[1])) : '',
      x.move ? h('div', { class: 'sel-move' }, moveBody(x.move))
        : h('div', { class: 'pl-muted' }, x.r?.status === 'running' ? 'Still planning…' : 'This run produced no plan.'));
  }

  function renderProgress() {
    const sel = S.sel != null ? S.moves.get(S.sel) : null;
    const st = (sel?.state) || S.state || {}, m = (sel?.move) || S.move || {}, cov = st.coverage || {}, f = cov.facts || {};
    const phase = m.phase || st.phase || 'briefing', idx = PHASES.indexOf(phase);
    const have = REQUIRED.filter(k => f[k] != null && f[k] !== '');
    const extra = Object.entries(f).filter(([k, v]) => !REQUIRED.includes(k) && v != null && v !== '');
    els.progress.replaceChildren(
      h('div', { class: 'pl-h' }, sel ? `Progress after #${S.sel}` : 'Progress', h('em', null, `turn ${st.turn ?? 0} · rapport ${st.rapport || 'low'} · ${have.length}/${REQUIRED.length} facts`)),
      h('div', { class: 'pl-steps' }, PHASES.map((p, i) => h('div', { class: `pl-step ${i < idx ? 'done' : ''} ${i === idx ? 'cur' : ''}` },
        i === idx && m.mode === 'close' ? 'Closing' : PHASE_LABEL[p]))),
      h('div', { class: 'pl-themes' }, Object.keys(THEMES).map(id => {
        const done = (cov.covered || []).includes(id), note = (cov.in_progress || {})[id];
        const cls = done ? 'done' : note != null ? 'prog' : '';
        return h('span', { class: `th ${cls} ${S.curTheme === id && !done ? 'cur' : ''}`, title: `${THEMES[id]}${note ? ': ' + note : done ? ': covered' : ''}` },
          h('b', null, id), THEMES[id]);
      })),
      h('div', { class: 'pl-facts' },
        REQUIRED.map(k => { const v = f[k]; const has = v != null && v !== '';
          return h('span', { class: `fact ${has ? 'has' : ''}` }, h('i', null, FACT[k]), has ? String(v) : '?'); }),
        extra.map(([k, v]) => h('span', { class: 'fact has' }, h('i', null, FACT[k] || k), String(v)))),
      (cov.declined || []).length ? h('div', { class: 'pl-small' }, 'Declined: ', cov.declined.join(', ')) : '');
  }

  function renderHist() {
    if (!S.hist.length) { els.hist.replaceChildren(); return; }
    els.hist.replaceChildren(h('div', { class: 'pl-h' }, 'Recent moves'),
      h('div', { class: 'pl-hist' }, S.hist.map(x => h('div', { class: `hi ${S.sel === x.gen ? 'sel' : ''}`, title: x.move.goal, onclick: () => select(x.gen) },
        h('span', { class: 'g' }, `#${x.gen}`), typeChip(x.move, 'sm'),
        h('span', { class: 'hi-t' }, x.trigger === 'start' ? 'opening' : `${TRIGGER[x.trigger] || x.trigger}${x.ms != null ? ` · ${secs(x.ms)}` : ''}`),
        S.usedGens.has(x.gen) ? h('span', { class: 'used', title: 'Mia replied with this move' }, 'used') : ''))));
  }

  function tick(now) {
    if (!S || !els.status) return;
    if (S.runs.size > 1500) for (const g of [...S.runs.keys()].slice(0, S.runs.size - 1500)) S.runs.delete(g);
    if (S.marks.length > 1500) S.marks.splice(0, S.marks.length - 1500);
    const running = [...S.runs.values()].filter(r => r.status === 'running');
    els.status.classList.toggle('busy', running.length > 0);
    if (running.length) {
      const r = running[running.length - 1];
      els.status.replaceChildren(h('i'), `Planning #${r.gen} ${TRIGGER[r.trigger] || r.trigger} · ${secs(now - r.start)}`,
        r.partial ? h('q', null, '…' + r.partial.slice(-60)) : '');
    } else els.status.replaceChildren(h('i'), S.move ? `Idle · move #${S.gen} ready` : 'Waiting for the first plan…');
    drawTimeline(now);
    if (els.moveFoot && S.meta) {
      const age = Math.round((now - S.appliedAt) / 1000);
      els.moveFoot.textContent = S.meta.trigger === 'start' ? 'Opening move'
        : `Planned ${TRIGGER[S.meta.trigger] || S.meta.trigger} in ${secs(S.meta.ms)} · ${age}s ago`;
    }
  }

  // ---------------------------------------------------------------------------------------
  // Timeline: live (the right edge is now) or paused at a point in the call. Elements are
  // kept per run and per marker and updated in place, so hovering and clicking stay steady.
  const viewEnd = (now) => S.view.live ? now : S.view.end;
  function drawTimeline(now) {
    const span = S.view.span, end = viewEnd(now), from = end - span, pos = (t) => ((t - from) / span) * 100;
    const seen = new Set();
    for (const r of S.runs.values()) {
      const rEnd = r.end ?? now;
      if (rEnd < from || r.start > end) continue;
      seen.add(r.gen);
      let el = els.bars.get(r.gen);
      if (!el) { el = h('div', { 'data-gen': r.gen }); els.bars.set(r.gen, el); }
      const track = SPEAKING.has(r.trigger) ? els.trackSpeak : els.trackTurn;
      if (el.parentNode !== track) track.append(el);
      const left = pos(r.start), right = pos(rEnd);
      el.style.left = `${left}%`; el.style.width = `max(4px, ${right - left}%)`;
      const cls = `bar ${r.status} ${r.used ? 'used' : ''} ${S.sel === r.gen ? 'sel' : ''}`;
      if (el.className !== cls) el.className = cls;
      const txt = r.used ? `✓ #${r.gen}` : `#${r.gen}`;
      if (el.textContent !== txt) el.textContent = txt;
      const m = r.move || S.moves.get(r.gen)?.move;
      const tip = `#${r.gen} ${TRIGGER[r.trigger] || r.trigger} · ${r.status}${r.ms != null ? ` · ${secs(r.ms)}` : ''}${r.used ? ' · Mia used this one' : ''}`
        + (m ? `\n${TYPES[m.question_type]?.label || m.question_type}: ${m.goal || ''}` : '') + '\nClick to see the plan';
      if (el.title !== tip) el.title = tip;
    }
    for (const [g, el] of els.bars) if (!seen.has(g)) { el.remove(); els.bars.delete(g); }
    const seenMk = new Set();
    for (const k of S.marks) {
      if (k.t < from || k.t > end) continue;
      seenMk.add(k.id);
      let el = els.mks.get(k.id);
      if (!el) { el = h('div', { 'data-gen': k.gen ?? '', title: k.tip }); els.mks.set(k.id, el); els.marks.append(el); }
      el.style.left = `${pos(k.t)}%`;
      const cls = `tl-mk ${k.v} ${k.gen != null && S.sel === k.gen ? 'sel' : ''}`;
      if (el.className !== cls) el.className = cls;
    }
    for (const [id, el] of els.mks) if (!seenMk.has(id)) { el.remove(); els.mks.delete(id); }
    // axis: call time (m:ss) at round steps; "now" at the right edge while live
    const stepS = [1, 2, 5, 10, 15, 30, 60, 120, 300].find(x => span / 1000 / x <= 5) || 600;
    const ticks = [];
    for (let s = Math.ceil((from - S.t0) / 1000 / stepS) * stepS; S.t0 + s * 1000 <= end; s += stepS) {
      const p = pos(S.t0 + s * 1000);
      if (s >= 0 && p < (S.view.live ? 88 : 100)) ticks.push(h('span', { style: `left:${p}%` }, callTime(S.t0 + s * 1000)));
    }
    if (S.view.live) ticks.push(h('span', { class: 'now', style: 'left:100%' }, 'now'));
    els.axis.replaceChildren(...ticks);
    // controls
    const total = Math.max(0, now - S.t0);
    els.scrub.max = Math.max(1000, Math.round(total)); els.scrub.value = Math.round(end - S.t0);
    els.scrub.hidden = total < span;
    const live = S.view.live;
    els.live.className = `tl-live ${live ? 'on' : ''}`;
    const lab = live ? '⏸ Pause' : `● Live · paused at ${callTime(end)}`;
    if (els.live.textContent !== lab) els.live.textContent = lab;
    els.lane.classList.toggle('paused', !live);
    for (const b of els.zoom.children) b.classList.toggle('on', Number(b.dataset.span) === span);
  }

  function pause() { if (!S) return; S.view.end = performance.now(); S.view.live = false; drawTimeline(performance.now()); }
  function goLive() { if (!S) return; S.view.live = true; drawTimeline(performance.now()); }
  function panTo(end) {
    if (!S) return;
    const now = performance.now();
    if (end >= now - 30) return goLive();
    S.view.live = false; S.view.end = Math.max(S.t0 + Math.min(S.view.span, now - S.t0) * 0.5, end);
    drawTimeline(now);
  }
  function setSpan(ms) {
    if (!S) return;
    const now = performance.now(), mid = viewEnd(now) - S.view.span / 2;
    S.view.span = ms;
    if (!S.view.live) panTo(mid + ms / 2); else drawTimeline(now);
  }
  function select(gen) {
    if (!S) return;
    S.sel = gen == null || gen === '' ? null : Number(gen);
    if (S.sel != null) {  // keep the selected run on screen
      const r = S.runs.get(S.sel), now = performance.now(), end = viewEnd(now);
      if (r && (r.start < end - S.view.span || r.start > end)) panTo(r.start + S.view.span * 0.6);
    }
    renderMove(); renderProgress(); renderHist(); drawTimeline(performance.now());
  }
  function step(d) {
    const gens = [...S.runs.keys()].sort((a, b) => a - b);
    if (!gens.length) return;
    if (S.sel == null) return select(gens[gens.length - 1]);
    const next = d > 0 ? gens.find(g => g > S.sel) : gens.findLast(g => g < S.sel);
    if (next != null) select(next);
  }
  function wireTimeline() {
    let drag = null;
    const width = () => els.trackSpeak.getBoundingClientRect().width || 1;
    els.grid.addEventListener('pointerdown', (e) => {
      if (!S || e.button !== 0) return;
      const t = e.target.closest('[data-gen]');
      drag = { x: e.clientX, end: viewEnd(performance.now()), gen: t?.dataset.gen, moved: false };
      els.grid.setPointerCapture(e.pointerId);
    });
    els.grid.addEventListener('pointermove', (e) => {
      if (!drag) return;
      const dx = e.clientX - drag.x;
      if (!drag.moved && Math.abs(dx) < 4) return;
      drag.moved = true; els.grid.classList.add('dragging');
      panTo(drag.end - (dx / width()) * S.view.span);
    });
    const up = () => {
      if (drag && !drag.moved && drag.gen != null && drag.gen !== '') select(drag.gen);
      drag = null; els.grid.classList.remove('dragging');
    };
    els.grid.addEventListener('pointerup', up);
    els.grid.addEventListener('pointercancel', () => { drag = null; els.grid.classList.remove('dragging'); });
    els.grid.addEventListener('wheel', (e) => {
      if (!S) return;
      e.preventDefault();
      const now = performance.now();
      if (e.ctrlKey || e.metaKey) {  // pinch or ctrl+scroll zooms
        setSpan(Math.round(Math.min(600000, Math.max(5000, S.view.span * Math.exp(e.deltaY * 0.01)))));
        return;
      }
      const d = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
      panTo(viewEnd(now) + (d / width()) * S.view.span);
    }, { passive: false });
    document.addEventListener('keydown', (e) => {
      if (!S || !root || root.hidden || e.target.closest?.('input, textarea, [contenteditable]')) return;
      if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); step(e.key === 'ArrowLeft' ? -1 : 1); }
      else if (e.key === 'Escape' && S.sel != null) select(null);
    });
  }

  // ---------------------------------------------------------------------------------------
  // Transcript rows
  // ok: the plan Mia started with heard (nearly) all your words; part: it was made while you
  // were still talking, on the first part of them; late: it was made before you spoke.
  const verdict = (x) => x.in_time || (x.coverage || 0) >= 0.9 ? 'ok' : (x.coverage || 0) > 0 ? 'part' : 'late';
  function heardLine(x) {
    const words = (x.said || '').trim().split(/\s+/).filter(Boolean);
    if (!words.length) return '';
    const n = verdict(x) === 'ok' ? words.length : Math.round((x.coverage || 0) * words.length);
    return h('div', { class: 'heard', title: x.heard ? `The plan heard: “${x.heard}”` : 'The plan heard none of these words' },
      n ? h('span', { class: 'in' }, words.slice(0, n).join(' ')) : '',
      n < words.length ? [' ', h('span', { class: 'out' }, words.slice(n).join(' '))] : '');
  }
  // A small badge inside your message: which plan Mia started her reply with and how much
  // of your words it heard. Hover for a summary, click for the details.
  function startRow(x) {
    const v = verdict(x), pct = Math.round((x.coverage || 0) * 100), m = x.move || {};
    const label = v === 'ok' ? `plan #${x.gen} · heard all` : v === 'part' ? `plan #${x.gen} · heard ${pct}%` : `plan #${x.gen ?? '?'} · too late`;
    const tip = v === 'ok' ? `Mia started with plan #${x.gen}, which heard all your words`
      : v === 'part' ? `Mia started with plan #${x.gen}, made while you were talking; it heard ${pct}% of your words`
      : `Mia started with plan #${x.gen ?? '?'}, made before you spoke`;
    const det = h('div', { class: 'pb-det', hidden: true },
      h('div', { class: 'pb-l' }, tip, h('span', { class: 'later' })),
      h('div', { class: 'pb-l' }, typeChip(m, 'sm'), ' ', m.goal || ''),
      v === 'part' ? heardLine(x) : '');
    const pill = h('button', { class: `pb-pill ${v}`, title: `${tip} · click for details`,
      onclick: () => { det.hidden = !det.hidden; pill.classList.toggle('open', !det.hidden); } },
      h('i'), label);
    const row = h('div', { class: 'pb' }, pill, det);
    row._t = x.t;
    return row;
  }
  function replyStrip(r) {
    const viol = (r.violations || []).map(v => h('span', { class: 'bd bad' }, ruleLabel(v)));
    const note = r.note ? h('pre', { hidden: true }, r.note) : null;
    return h('div', { class: 'rs' }, viol,
      note ? h('button', { onclick: (e) => { note.hidden = !note.hidden; e.target.textContent = note.hidden ? 'private note ▸' : 'private note ▾'; } }, 'private note ▸') : '',
      note);
  }

  function start() { stop(); timer = setInterval(() => S && tick(performance.now()), 250); }
  function stop() { if (timer) clearInterval(timer); timer = null; }

  const api = { mount, reset, event, start, stop, onReply: null, onSystem: null, onStart: null };
  window.PlannerPanel = api;
})();
