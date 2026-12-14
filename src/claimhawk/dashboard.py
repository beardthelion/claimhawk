"""The local web dashboard served by `claimhawk ui`.

Kept out of cli.py so the command wiring stays readable. The page is one
self-contained document: no build step, no external assets beyond the two
web fonts, and it degrades to system serif and mono when those fail to load.
"""

DASHBOARD_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>ClaimHawk · household claims review</title>
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@0;1&family=IBM+Plex+Mono:wght@400;500;600&display=swap" rel="stylesheet" />
<style>
  :root {
    --paper: #f4f0e6;
    --paper-2: #ece5d6;
    --ink: #1b1916;
    --ink-2: #565047;
    --ink-3: #938a7b;
    --rule: #d6cdb9;
    --ox: #8a2b21;
    --ox-soft: #b4554a;
    --sage: #33584b;
    --serif: "Instrument Serif", "Iowan Old Style", Georgia, serif;
    --mono: "IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
  }
  * { box-sizing: border-box; }
  html, body { margin: 0; }
  body {
    background: var(--paper);
    background-image: radial-gradient(rgba(27, 25, 22, 0.05) 1px, transparent 1px);
    background-size: 3px 3px;
    color: var(--ink);
    font-family: var(--mono);
    font-size: 14px;
    line-height: 1.5;
    padding: 30px clamp(16px, 4vw, 64px) 48px;
  }
  .wrap { max-width: 1240px; margin: 0 auto; }

  header {
    display: flex; align-items: flex-end; justify-content: space-between;
    gap: 24px; border-bottom: 1px solid var(--ink); padding-bottom: 14px;
  }
  .mast { display: flex; align-items: baseline; gap: 16px; flex-wrap: wrap; }
  h1 { font-family: var(--serif); font-weight: 400; font-size: clamp(34px, 5vw, 54px);
       line-height: 0.95; margin: 0; letter-spacing: -0.01em; }
  .mast .tag { font-size: 11px; letter-spacing: 0.14em; text-transform: uppercase; color: var(--ox); }
  .meta { text-align: right; font-size: 11px; letter-spacing: 0.08em; text-transform: uppercase; color: var(--ink-2); }
  .meta b { color: var(--ink); font-weight: 500; }

  .deck { margin: 14px 0 22px; font-family: var(--serif); font-size: 19px; color: var(--ink-2); max-width: 76ch; }

  .ledger { display: grid; grid-template-columns: repeat(4, 1fr); border-top: 1px solid var(--rule);
            border-bottom: 1px solid var(--rule); margin-bottom: 8px; }
  .cell { padding: 14px 16px 12px; border-left: 1px solid var(--rule); }
  .cell:first-child { border-left: 0; padding-left: 0; }
  .cell .k { font-size: 10px; letter-spacing: 0.12em; text-transform: uppercase; color: var(--ink-3); }
  .cell .v { font-family: var(--serif); font-size: 30px; line-height: 1.15; margin-top: 2px; }
  .cell .v small { font-family: var(--mono); font-size: 11px; color: var(--ink-3); letter-spacing: 0.04em; }
  .total { display: flex; justify-content: space-between; font-size: 11px; letter-spacing: 0.1em;
           text-transform: uppercase; color: var(--ink-2); padding: 6px 0 18px; }

  .intake { display: grid; grid-template-columns: 1fr auto; gap: 10px; align-items: stretch; margin-bottom: 6px; }
  .intake-head { grid-column: 1 / -1; display: flex; justify-content: space-between; gap: 12px;
                 font-size: 10px; letter-spacing: 0.14em; text-transform: uppercase; color: var(--ink-3); }
  .drop { grid-column: 1 / 2; border: 1px dashed var(--rule); padding: 12px 14px; cursor: pointer;
          display: flex; flex-direction: column; gap: 3px; min-width: 0;
          transition: border-color 120ms ease, background 120ms ease; }
  .drop:hover, .drop.over { border-color: var(--ox); background: rgba(138, 43, 33, 0.04); }
  .drop input { display: none; }
  .drop .line { font-family: var(--serif); font-size: 16px; color: var(--ink-2); }
  .drop .files { font-family: var(--mono); font-size: 10.5px; color: var(--ink-3); word-break: break-word;
                 max-height: 60px; overflow-y: auto; }
  .intake #packBtn { align-self: stretch; }
  .note { grid-column: 1 / -1; font-size: 10.5px; letter-spacing: 0.04em; color: var(--ink-3); margin-bottom: 14px; }
  .note .ok { color: var(--sage); }
  .docs { grid-column: 1 / -1; display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 14px; }
  .docs:empty { display: none; }
  .chip { display: inline-flex; align-items: center; gap: 6px; border: 1px solid var(--rule);
          padding: 3px 4px 3px 8px; font-size: 10.5px; color: var(--ink-2); }
  .chip button { all: unset; cursor: pointer; color: var(--ink-3); padding: 0 4px; font-size: 12px; line-height: 1; }
  .chip button:hover { color: var(--ox); }
  .docs .reset { all: unset; cursor: pointer; font-size: 10.5px; letter-spacing: 0.08em; text-transform: uppercase;
                 color: var(--ink-3); padding: 4px 6px; }
  .docs .reset:hover { color: var(--ox); }

  .ask { display: grid; grid-template-columns: 1fr auto; gap: 10px; align-items: stretch; margin-bottom: 22px; }
  .ask label { grid-column: 1 / -1; font-size: 10px; letter-spacing: 0.14em; text-transform: uppercase; color: var(--ink-3); }
  input[type="text"] {
    width: 100%; background: transparent; border: 1px solid var(--ink); color: var(--ink);
    padding: 13px 14px; font-family: var(--serif); font-size: 17px; border-radius: 0;
  }
  input[type="text"]:focus { outline: 2px solid var(--ox); outline-offset: -2px; }
  button {
    border: 1px solid var(--ox); background: var(--ox); color: #f7f2e8; padding: 0 22px;
    font-family: var(--mono); font-size: 11px; letter-spacing: 0.14em; text-transform: uppercase;
    cursor: pointer; border-radius: 0; transition: background 120ms ease, color 120ms ease;
  }
  button:hover:not(:disabled) { background: transparent; color: var(--ox); }
  button:disabled { opacity: 0.45; cursor: progress; }

  .split { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.25fr); gap: 0;
           border: 1px solid var(--ink); }
  .pane { min-width: 0; display: flex; flex-direction: column; }
  .pane + .pane { border-left: 1px solid var(--ink); }
  .pane header { display: flex; align-items: center; justify-content: space-between; gap: 10px;
                 padding: 10px 14px; border-bottom: 1px solid var(--rule); }
  .pane .name { font-size: 10px; letter-spacing: 0.14em; text-transform: uppercase; }
  .pane .what { font-size: 10px; color: var(--ink-3); letter-spacing: 0.06em; text-transform: uppercase; }
  .pane.rag .name { color: var(--ink-2); }
  .pane.sav { background: var(--paper-2); }
  .pane.sav .name { color: var(--ox); }
  pre {
    margin: 0; padding: 14px; white-space: pre-wrap; word-break: break-word;
    font-family: var(--mono); font-size: 12px; line-height: 1.55;
    height: 46vh; min-height: 260px; overflow-y: auto;
  }
  .telem { display: flex; flex-wrap: wrap; gap: 4px 18px; padding: 8px 14px; border-top: 1px solid var(--rule);
           font-size: 10.5px; letter-spacing: 0.06em; text-transform: uppercase; color: var(--ink-2); }
  .telem b { font-weight: 500; color: var(--ink); }
  .telem .cost { color: var(--ox); }
  .telem:empty { display: none; }

  .dot { width: 6px; height: 6px; background: var(--ox); display: inline-block; margin-right: 6px; }
  .running .dot { animation: blink 1s steps(2, start) infinite; }
  @keyframes blink { to { visibility: hidden; } }

  footer { margin-top: 18px; display: flex; justify-content: space-between; gap: 16px;
           font-size: 10.5px; letter-spacing: 0.08em; text-transform: uppercase; color: var(--ink-3); }
  .err { color: var(--ox); }
  @media (max-width: 880px) {
    .ledger { grid-template-columns: repeat(2, 1fr); }
    .cell:nth-child(3) { border-left: 0; }
    .split { grid-template-columns: 1fr; }
    .pane + .pane { border-left: 0; border-top: 1px solid var(--ink); }
    .ask { grid-template-columns: 1fr; }
    button { padding: 12px 18px; }
  }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="mast">
      <h1>ClaimHawk</h1>
      <span class="tag">Household claims review</span>
    </div>
    <div class="meta">Model <b>SubQ Savant 1.4</b><br />Zero-RAG · whole archive</div>
  </header>

  <p class="deck">Plan documents, EOBs, itemized bills and visit notes in one prompt. Every denial is read against the rider that governs it.</p>

  <section class="ledger" id="stats" aria-label="Bundle contents"></section>
  <div class="total"><span id="total">Loading bundle…</span><span id="bundleName">bundle.hawk</span></div>

  <section class="intake">
    <div class="intake-head"><span>Add documents</span><span>PDF, TXT or MD · packed on this machine</span></div>
    <label class="drop" id="drop" for="files">
      <input id="files" type="file" multiple accept=".pdf,.txt,.md" onchange="pickFiles()" />
      <span class="line">Drop plan documents, EOBs, bills or visit notes here, or click to choose.</span>
      <span class="files" id="fileList"></span>
    </label>
    <button id="packBtn" onclick="uploadArchive()" disabled>Pack archive</button>
    <div class="note" id="uploadNote">Packed on this machine, nothing sent. Adding files later keeps the ones already uploaded.</div>
    <div class="docs" id="docList"></div>
  </section>

  <section class="ask">
    <label for="q">Question to the whole archive</label>
    <input id="q" type="text" value="Find every wrongful denial, duplicate facility charge, balance bill, and OOP max error across our entire 2026 archive, cite exact PDF pages, and total the recoverable dollars." />
    <button id="go" onclick="runCompare()">Audit archive</button>
  </section>

  <section class="split">
    <div class="pane rag">
      <header><span class="name">Baseline</span><span class="what">512-token chunks · top-k</span></header>
      <pre id="ragOut">Run the archive to see what retrieval alone finds.</pre>
    </div>
    <div class="pane sav">
      <header><span class="name"><span class="dot"></span>Savant</span><span class="what">whole archive · prefix cache</span></header>
      <pre id="savOut">Ready.</pre>
      <div class="telem" id="telem"></div>
    </div>
  </section>

  <footer>
    <span id="status">Synthetic demo data. No PHI.</span>
    <span>ClaimHawk · SubQ ContextMax</span>
  </footer>
</div>

<script>
  const $ = (id) => document.getElementById(id);
  const fmt = (n) => (n ?? 0).toLocaleString();
  const docs = (n) => `${fmt(n)} document${n === 1 ? '' : 's'}`;

  function cell(label, tokens) {
    return `<div class="cell"><div class="k">${label}</div><div class="v">${fmt(tokens)} <small>tok</small></div></div>`;
  }

  async function loadStats() {
    try {
      const s = await (await fetch('/api/stats')).json();
      $('stats').innerHTML =
        cell('Plan rules &amp; riders', s.plan_rules_tokens) +
        cell('EOB ledger', s.eob_tokens) +
        cell('Itemized bills', s.itemized_bills_tokens) +
        cell('Clinical notes', s.clinical_notes_tokens);
      const total = (s.plan_rules_tokens || 0) + (s.eob_tokens || 0) + (s.itemized_bills_tokens || 0) + (s.clinical_notes_tokens || 0);
      $('total').textContent = `Packed ${fmt(total)} tokens · ${docs(s.documents || 0)}`;
    } catch (e) {
      $('total').innerHTML = `<span class="err">Could not read the bundle stats: ${e}</span>`;
    }
  }

  async function runCompare() {
    const btn = $('go');
    btn.disabled = true;
    $('status').textContent = 'Working. The whole archive goes in one request.';
    $('telem').textContent = '';
    $('ragOut').textContent = 'Retrieving top-k chunks…';
    $('savOut').textContent = 'Streaming the audit from SubQ Savant 1.4…';
    const started = Date.now();
    const tick = setInterval(() => {
      $('status').textContent = `Working · ${Math.round((Date.now() - started) / 1000)}s · one request, no chunking`;
    }, 1000);
    try {
      const resp = await fetch('/api/compare', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: $('q').value }),
      });
      const res = await resp.json();
      if (!resp.ok) throw new Error(res.detail || res.error || `HTTP ${resp.status}`);
      $('ragOut').textContent = (res.rag_chunks || []).join('\n\n---\n\n') || 'No chunk shares a term with the question.';
      $('savOut').textContent = res.savant_answer || '(empty answer)';
      const t = res.telemetry || {};
      const hit = t.prompt_tokens ? (100 * t.cached_tokens / t.prompt_tokens).toFixed(1) : '0.0';
      $('telem').innerHTML =
        `<span>Prompt <b>${fmt(t.prompt_tokens)}</b></span>` +
        `<span>Cached <b>${fmt(t.cached_tokens)}</b> (${hit}%)</span>` +
        `<span>TTFT <b>${((t.ttft_ms || 0) / 1000).toFixed(1)}s</b></span>` +
        `<span>Total <b>${((t.total_duration_ms || 0) / 1000).toFixed(1)}s</b></span>` +
        `<span class="cost">Est. cost <b>$${(t.estimated_cost_usd || 0).toFixed(4)}</b></span>`;
      $('status').textContent = `Done in ${Math.round((Date.now() - started) / 1000)}s.`;
    } catch (e) {
      $('savOut').textContent = `The audit failed: ${e.message}`;
      $('status').innerHTML = `<span class="err">Audit failed.</span>`;
    } finally {
      clearInterval(tick);
      btn.disabled = false;
    }
  }

  let chosen = [];

  function renderFiles() {
    $('fileList').textContent = chosen
      .map((f) => `${f.name} · ${f.size >= 1048576 ? (f.size / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(f.size / 1024)) + ' KB'}`)
      .join('   ');
    $('packBtn').disabled = chosen.length === 0;
  }

  function pickFiles() {
    chosen = [...$('files').files];
    renderFiles();
  }

  const drop = $('drop');
  drop.addEventListener('dragover', (e) => { e.preventDefault(); drop.classList.add('over'); });
  drop.addEventListener('dragleave', () => drop.classList.remove('over'));
  drop.addEventListener('drop', (e) => {
    e.preventDefault();
    drop.classList.remove('over');
    chosen = [...e.dataTransfer.files];
    renderFiles();
  });

  async function uploadArchive() {
    if (!chosen.length) return;
    const btn = $('packBtn');
    btn.disabled = true;
    const body = new FormData();
    chosen.forEach((f) => body.append('files', f));
    $('uploadNote').textContent = `Packing ${chosen.length} file(s) into the archive…`;
    try {
      const resp = await fetch('/api/upload', { method: 'POST', body });
      const res = await resp.json();
      if (!resp.ok) throw new Error(res.error || res.detail || `HTTP ${resp.status}`);
      const skipped = (res.skipped || []).length;
      $('uploadNote').innerHTML = `<span class="ok">Packed ${docs(res.documents)} · ${fmt(res.total_tokens)} tokens${skipped ? ` · ${skipped} skipped` : ''}.</span>`;
      $('files').value = '';
      chosen = [];
      renderFiles();
      await loadStats();
      await loadDocuments();
    } catch (e) {
      $('uploadNote').innerHTML = `<span class="err">Upload failed: ${e.message}</span>`;
      btn.disabled = false;
    }
  }

  async function loadDocuments() {
    try {
      const d = await (await fetch('/api/documents')).json();
      const list = $('docList');
      list.textContent = '';
      (d.documents || []).forEach((n) => {
        const chip = document.createElement('span');
        chip.className = 'chip';
        chip.append(n);
        const x = document.createElement('button');
        x.textContent = '×';
        x.title = `Remove ${n}`;
        x.onclick = () => removeDocument(n);
        chip.append(x);
        list.append(chip);
      });
      if ((d.documents || []).length) {
        const reset = document.createElement('button');
        reset.className = 'reset';
        reset.textContent = 'Start over';
        reset.onclick = resetArchive;
        list.append(reset);
      }
    } catch (e) {
      // The list is a convenience; a failure here must not break the audit.
    }
  }

  async function removeDocument(name) {
    const resp = await fetch('/api/remove', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name }),
    });
    const res = await resp.json();
    if (!resp.ok) {
      $('uploadNote').innerHTML = `<span class="err">${res.error || res.detail || resp.status}</span>`;
      return;
    }
    $('uploadNote').innerHTML = `<span class="ok">Packed ${docs(res.documents)} · ${fmt(res.total_tokens)} tokens.</span>`;
    await loadStats();
    await loadDocuments();
  }

  async function resetArchive() {
    const resp = await fetch('/api/reset', { method: 'POST' });
    if (!resp.ok) {
      $('uploadNote').innerHTML = `<span class="err">Could not clear the archive.</span>`;
      return;
    }
    $('uploadNote').textContent = 'Archive cleared. The next upload starts fresh; the current bundle is unchanged.';
    await loadDocuments();
  }

  loadStats();
  loadDocuments();
</script>
</body>
</html>
"""
