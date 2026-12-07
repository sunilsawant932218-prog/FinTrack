/* FinTrack front-end: theme, navigation, transaction dialogs, count-up, charts. */
(() => {
  const FT = window.FT || {};
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // ---------- Money formatting (matches the server: lakh grouping for rupees) ----------
  const fmtMoney = (value, symbol = FT.symbol) => {
    const nf = new Intl.NumberFormat(symbol === '₹' ? 'en-IN' : 'en-US',
      { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    const rounded = Math.round(value * 100) / 100;
    return (rounded < 0 ? '-' : '') + symbol + nf.format(Math.abs(rounded));
  };
  const fmtShort = (v) => {
    const a = Math.abs(v);
    if (a >= 1e7 && FT.symbol === '₹') return (v / 1e7).toFixed(1).replace(/\.0$/, '') + 'Cr';
    if (a >= 1e5 && FT.symbol === '₹') return (v / 1e5).toFixed(1).replace(/\.0$/, '') + 'L';
    if (a >= 1e6) return (v / 1e6).toFixed(1).replace(/\.0$/, '') + 'M';
    if (a >= 1e3) return (v / 1e3).toFixed(1).replace(/\.0$/, '') + 'k';
    return String(v);
  };

  // ---------- Theme ----------
  const currentTheme = () => document.documentElement.dataset.theme || 'dark';
  function setTheme(theme) {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem('ft-theme', theme); } catch (e) { /* private mode */ }
    $$('[data-theme-set]').forEach((r) => { r.checked = r.value === theme; });
    window.dispatchEvent(new Event('themechange'));
    if (FT.loggedIn) {
      fetch('/api/theme', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': FT.csrf },
        body: JSON.stringify({ theme }),
      }).catch(() => {});
    }
  }
  $$('[data-theme-toggle]').forEach((b) =>
    b.addEventListener('click', () => setTheme(currentTheme() === 'dark' ? 'light' : 'dark')));
  $$('[data-theme-set]').forEach((r) => r.addEventListener('change', () => setTheme(r.value)));
  try { localStorage.setItem('ft-theme', currentTheme()); } catch (e) { /* ignore */ }

  // ---------- Sidebar (mobile) ----------
  $$('[data-nav-toggle]').forEach((b) =>
    b.addEventListener('click', () => document.body.classList.toggle('nav-open')));
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') document.body.classList.remove('nav-open'); });

  // ---------- Toasts ----------
  $$('.toast').forEach((t) => {
    const close = () => { t.classList.add('leaving'); setTimeout(() => t.remove(), 260); };
    $('.toast-x', t).addEventListener('click', close);
    setTimeout(close, t.classList.contains('toast-error') || t.classList.contains('toast-warning') ? 9000 : 5000);
  });

  // ---------- Filter forms ----------
  $$('form[data-autosubmit]').forEach((f) => f.addEventListener('change', () => f.submit()));
  $$('form[data-autosubmit-select]').forEach((f) =>
    $$('select', f).forEach((s) => s.addEventListener('change', () => f.submit())));

  // ---------- Transaction forms (category list follows income/expense) ----------
  function fillCategories(form, type, selected) {
    const select = $('select[name=category]', form);
    select.innerHTML = '';
    delete select.dataset.touched;
    (FT.categories[type] || []).forEach((c) => {
      const o = document.createElement('option');
      o.value = o.textContent = c;
      if (c === selected) o.selected = true;
      select.append(o);
    });
  }
  $$('.tx-form').forEach((form) =>
    $$('input[name=type]', form).forEach((r) =>
      r.addEventListener('change', () => fillCategories(form, r.value))));

  const txDialog = $('#tx-dialog');
  const delDialog = $('#del-dialog');
  const here = () => location.pathname + location.search;

  function openTx({ mode, type, data = {} }) {
    const form = $('#tx-form');
    const isEdit = mode === 'edit';
    form.reset();
    form.classList.toggle('is-edit', isEdit);
    form.action = isEdit ? `/transactions/${data.id}/edit` : '/transactions/add';
    $('input[name=next]', form).value = here();
    $$('input[name=type]', form).forEach((r) => { r.checked = r.value === type; });
    fillCategories(form, type, data.category);
    $('input[name=amount]', form).value = data.amount || '';
    if (data.date) $('input[name=date]', form).value = data.date;
    $('input[name=note]', form).value = data.note || '';
    $('#tx-title').textContent = isEdit ? `Edit ${type}` : (type === 'income' ? 'Add income' : 'Add expense');
    $('#tx-submit').textContent = isEdit ? 'Save changes' : 'Add transaction';
    txDialog.showModal();
    $('input[name=amount]', form).focus();
  }

  $$('[data-open-tx]').forEach((b) => b.addEventListener('click', () => openTx({ mode: 'add', type: b.dataset.openTx })));
  $$('[data-edit-tx]').forEach((b) => b.addEventListener('click', () =>
    openTx({ mode: 'edit', type: b.dataset.type, data: { ...b.dataset } })));
  $$('[data-delete-tx]').forEach((b) => b.addEventListener('click', () => {
    const form = $('#del-form');
    form.action = `/transactions/${b.dataset.id}/delete`;
    $('input[name=next]', form).value = here();
    $('#del-text').textContent = `${b.dataset.label}. This can't be undone.`;
    delDialog.showModal();
  }));
  $$('dialog.dialog').forEach((d) => {
    d.addEventListener('click', (e) => { if (e.target === d || e.target.closest('[data-close]')) d.close(); });
  });
  $$('[data-delete-url]').forEach((b) => b.addEventListener('click', () => {
    const form = $('#del-form');
    form.action = b.dataset.deleteUrl;
    $('input[name=next]', form).value = '';
    $('#del-title').textContent = b.dataset.deleteTitle || 'Delete this item?';
    const label = b.dataset.label || '';
    $('#del-text').textContent = (label ? label + (/[.!?]$/.test(label) ? ' ' : '. ') : '') + "This can't be undone.";
    delDialog.showModal();
  }));

  // ---------- Helpers for the assistant ----------
  const postJSON = (url, body) => fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': FT.csrf },
    body: JSON.stringify(body || {}),
  });
  const esc = (s) => s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  // Minimal, safe formatting: text is escaped first, then **bold** and "- " lists are added.
  function md(text) {
    const inline = (s) => s.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    let html = '', list = false;
    esc(text).split('\n').forEach((line) => {
      const m = line.match(/^\s*[-*]\s+(.*)/);
      if (m) { if (!list) { html += '<ul>'; list = true; } html += '<li>' + inline(m[1]) + '</li>'; return; }
      if (list) { html += '</ul>'; list = false; }
      if (line.trim()) html += '<p>' + inline(line) + '</p>';
    });
    return html + (list ? '</ul>' : '');
  }

  // ---------- Type-it-in entry ----------
  $$('[data-smart-form]').forEach((form) => form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const input = $('input', form), msg = $('.smart-msg', form), text = input.value.trim();
    if (!text) return;
    msg.textContent = 'Reading that...';
    try {
      const d = await (await postJSON('/api/ai/parse', { text })).json();
      if (!d.ok) { msg.textContent = d.error; return; }
      input.value = '';
      msg.textContent = d.guessed_category ? "I wasn't sure about the category, so please check it." : '';
      openTx({ mode: 'add', type: d.type, data: { category: d.category, amount: d.amount, date: d.date, note: d.note } });
    } catch (err) { msg.textContent = 'Something went wrong. Try again.'; }
  }));

  // ---------- Category suggestion while typing a note ----------
  $$('.tx-form').forEach((form) => {
    const note = $('input[name=note]', form), sel = $('select[name=category]', form);
    if (!note || !sel || form.id === 'bill-form') return;
    sel.addEventListener('change', () => { sel.dataset.touched = '1'; });
    let timer;
    note.addEventListener('input', () => {
      clearTimeout(timer);
      if (form.classList.contains('is-edit') || sel.dataset.touched) return;
      timer = setTimeout(async () => {
        const type = ($('input[name=type]:checked', form) || {}).value || 'expense';
        try {
          const r = await fetch(`/api/ai/category?type=${type}&note=${encodeURIComponent(note.value)}`);
          const { category } = await r.json();
          if (category && !sel.dataset.touched) sel.value = category;
        } catch (err) { /* suggestion is optional */ }
      }, 350);
    });
  });

  // ---------- Chat ----------
  const log = $('#chat-log');
  if (log) {
    $$('[data-md]').forEach((el) => { el.innerHTML = md(el.textContent); });
    const scroll = () => { log.scrollTop = log.scrollHeight; };
    const add = (role, text) => {
      const m = document.createElement('div'); m.className = 'msg msg-' + role;
      const b = document.createElement('div'); b.className = 'msg-body'; b.innerHTML = md(text);
      m.append(b); log.append(m); scroll(); return m;
    };
    const form = $('#chat-form'), input = $('#chat-input');
    async function ask(text) {
      text = text.trim(); if (!text) return;
      add('user', text); input.value = ''; input.disabled = true;
      const typing = document.createElement('div'); typing.className = 'msg msg-assistant';
      typing.innerHTML = '<div class="msg-body"><span class="dots" aria-label="Thinking"><i></i><i></i><i></i></span></div>';
      log.append(typing); scroll();
      try {
        const r = await postJSON('/api/ai/chat', { message: text });
        const d = await r.json();
        typing.remove();
        add('assistant', r.ok ? d.reply : (d.error || 'Something went wrong. Try again.'));
      } catch (err) { typing.remove(); add('assistant', "I couldn't reach the server. Check your connection and try again."); }
      input.disabled = false; input.focus();
    }
    form.addEventListener('submit', (e) => { e.preventDefault(); ask(input.value); });
    $$('[data-ask]').forEach((b) => b.addEventListener('click', () => ask(b.dataset.ask)));
    const clear = $('[data-chat-clear]');
    if (clear) clear.addEventListener('click', async () => { await postJSON('/api/ai/clear'); location.reload(); });
    scroll();
  }

  // ---------- Bills dialog ----------
  const billDialog = $('#bill-dialog');
  if (billDialog) {
    const bf = $('#bill-form');
    const openBill = (mode, d = {}) => {
      const edit = mode === 'edit';
      bf.reset();
      bf.action = edit ? `/bills/${d.id}/edit` : '/bills/add';
      $$('input[name=type]', bf).forEach((r) => { r.checked = r.value === (d.type || 'expense'); });
      fillCategories(bf, d.type || 'expense', d.category);
      $('[name=title]', bf).value = d.title || '';
      $('[name=amount]', bf).value = d.amount || '';
      if (d.nextDue) $('[name=next_due]', bf).value = d.nextDue;
      $('[name=frequency]', bf).value = d.frequency || 'monthly';
      $('[name=remind_days]', bf).value = d.remind ?? 3;
      $('[name=auto_post]', bf).checked = d.auto === '1';
      $('#bill-title').textContent = edit ? 'Edit bill' : 'Add bill';
      $('#bill-submit').textContent = edit ? 'Save changes' : 'Add bill';
      $('#bill-templates').hidden = edit;
      billDialog.showModal();
      $('[name=title]', bf).focus();
    };
    $$('[data-bill-add]').forEach((b) => b.addEventListener('click', () => openBill('add')));
    $$('[data-bill-edit]').forEach((b) => b.addEventListener('click', () => openBill('edit', { ...b.dataset })));
    $$('[data-bill-template]').forEach((b) => b.addEventListener('click', () => {
      const [title, category, frequency] = b.dataset.billTemplate.split('|');
      const type = category === 'Salary' ? 'income' : 'expense';
      if (!billDialog.open) openBill('add');
      $$('input[name=type]', bf).forEach((r) => { r.checked = r.value === type; });
      fillCategories(bf, type, category);
      $('[name=title]', bf).value = title;
      $('[name=frequency]', bf).value = frequency;
      $('[name=amount]', bf).focus();
    }));
  }

  // ---------- Goals dialog ----------
  const goalDialog = $('#goal-dialog');
  if (goalDialog) {
    const gf = $('#goal-form');
    const openGoal = (d = null) => {
      gf.reset();
      gf.action = d ? `/goals/${d.id}/edit` : '/goals/add';
      if (d) {
        $('[name=name]', gf).value = d.name; $('[name=target_amount]', gf).value = d.target;
        $('[name=saved_amount]', gf).value = d.saved; $('[name=target_date]', gf).value = d.date;
      }
      $('#goal-title').textContent = d ? 'Edit goal' : 'Add goal';
      $('#goal-submit').textContent = d ? 'Save changes' : 'Add goal';
      goalDialog.showModal();
      $('[name=name]', gf).focus();
    };
    $$('[data-goal-add]').forEach((b) => b.addEventListener('click', () => openGoal()));
    $$('[data-goal-edit]').forEach((b) => b.addEventListener('click', () => openGoal({ ...b.dataset })));
  }
  $$('[data-autosubmit-self]').forEach((s) => s.addEventListener('change', () => s.form.submit()));

  // ---------- Count-up (dashboard cards, once on load) ----------
  if (!reduceMotion) {
    $$('[data-count]').forEach((el) => {
      const target = parseFloat(el.dataset.count);
      if (!isFinite(target) || target === 0) return;
      const start = performance.now(), dur = 900;
      const tick = (now) => {
        const p = Math.min(1, (now - start) / dur);
        el.textContent = fmtMoney(target * (1 - Math.pow(1 - p, 3)));
        if (p < 1) requestAnimationFrame(tick); else el.textContent = fmtMoney(target);
      };
      requestAnimationFrame(tick);
    });
  }

  // ---------- Charts ----------
  if (!window.Chart) return;
  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const charts = {};
  const readJSON = (id) => { const el = document.getElementById(id); return el ? JSON.parse(el.textContent) : null; };

  function baseOptions() {
    const muted = css('--muted'), grid = css('--line');
    Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
    Chart.defaults.color = muted;
    return {
      responsive: true, maintainAspectRatio: false,
      animation: reduceMotion ? false : { duration: 800, easing: 'easeOutQuart' },
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: { labels: { usePointStyle: true, pointStyle: 'circle', boxWidth: 8, color: css('--text-2') } },
        tooltip: {
          backgroundColor: css('--card-2'), titleColor: css('--text'), bodyColor: css('--text-2'),
          borderColor: grid, borderWidth: 1, padding: 12, cornerRadius: 10, boxPadding: 4,
          callbacks: { label: (c) => ` ${c.dataset.label ? c.dataset.label + ': ' : ''}${fmtMoney(c.parsed.y ?? c.parsed)}` },
        },
      },
      scales: {
        x: { grid: { display: false }, border: { display: false } },
        y: { grid: { color: grid }, border: { display: false }, ticks: { callback: fmtShort }, beginAtZero: true },
      },
    };
  }
  const place = (id, config) => {
    const canvas = document.getElementById(id);
    if (!canvas) return;
    if (charts[id]) charts[id].destroy();
    charts[id] = new Chart(canvas, config);
  };
  const gradient = (ctx, color, h) => {
    const g = ctx.createLinearGradient(0, 0, 0, h);
    g.addColorStop(0, color + '55'); g.addColorStop(1, color + '00');
    return g;
  };

  function drawDashboard(d) {
    const emerald = css('--primary'), blue = css('--blue'), o = baseOptions();
    place('chart-overview', {
      type: 'bar',
      data: { labels: d.labels, datasets: [
        { label: 'Income', data: d.income, backgroundColor: emerald, borderRadius: 6, maxBarThickness: 26 },
        { label: 'Expenses', data: d.expense, backgroundColor: blue, borderRadius: 6, maxBarThickness: 26 },
      ] },
      options: o,
    });
    const so = baseOptions();
    so.plugins.legend.display = false;
    so.plugins.tooltip.callbacks.label = (c) => ` Balance: ${fmtMoney(c.parsed.y)}`;
    so.scales = { x: { display: false }, y: { display: false } };
    so.layout = { padding: { top: 6 } };
    const canvas = document.getElementById('chart-spark');
    if (!canvas) return;
    place('chart-spark', {
      type: 'line',
      data: { labels: d.labels, datasets: [{
        data: d.balance, borderColor: emerald, borderWidth: 2.5, tension: .35, pointRadius: 0, pointHoverRadius: 4,
        fill: true, backgroundColor: (ctx) => gradient(ctx.chart.ctx, emerald, 64),
      }] },
      options: so,
    });
  }

  function drawAnalytics(d) {
    const emerald = css('--primary'), blue = css('--blue'), red = css('--red');
    const o = () => baseOptions();

    if (d.categories.length) {
      const po = o();
      delete po.scales;
      po.interaction = { mode: 'nearest', intersect: true };
      po.plugins.legend.position = 'right';
      po.plugins.tooltip.callbacks.label = (c) => {
        const row = d.categories[c.dataIndex];
        return ` ${c.label}: ${fmtMoney(c.parsed)} (${row.share.toFixed(1)}%)`;
      };
      place('chart-pie', {
        type: 'pie',
        data: { labels: d.categories.map((c) => c.category), datasets: [{
          data: d.categories.map((c) => c.total),
          backgroundColor: d.categories.map((c) => FT.catColors[c.category] || '#64748b'),
          borderColor: css('--card'), borderWidth: 3,
        }] },
        options: po,
      });
    }

    const spend = o();
    spend.plugins.legend.display = false;
    place('chart-spend', {
      type: 'bar',
      data: { labels: d.labels, datasets: [{ label: 'Spending', data: d.expense, backgroundColor: blue, borderRadius: 6, maxBarThickness: 36 }] },
      options: spend,
    });

    place('chart-line', {
      type: 'line',
      data: { labels: d.labels, datasets: [
        { label: 'Income', data: d.income, borderColor: emerald, backgroundColor: (c) => gradient(c.chart.ctx, emerald, 290), fill: true, tension: .35, borderWidth: 2.5, pointRadius: 3, pointHoverRadius: 6 },
        { label: 'Expenses', data: d.expense, borderColor: blue, tension: .35, borderWidth: 2.5, pointRadius: 3, pointHoverRadius: 6 },
      ] },
      options: o(),
    });

    const sav = o();
    sav.plugins.legend.display = false;
    sav.scales.y.beginAtZero = false;
    place('chart-savings', {
      type: 'bar',
      data: { labels: d.labels, datasets: [{
        label: 'Saved', data: d.savings, borderRadius: 6, maxBarThickness: 36,
        backgroundColor: d.savings.map((v) => (v >= 0 ? emerald : red)),
      }] },
      options: sav,
    });
  }

  function drawAll() {
    const dash = readJSON('dash-data');
    if (dash) drawDashboard(dash);
    const an = readJSON('an-data');
    if (an) drawAnalytics(an);
  }
  drawAll();
  window.addEventListener('themechange', drawAll);
})();
