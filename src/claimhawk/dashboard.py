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
           text-transform: uppercase; color: var(--ink-2); padding: 6px 0 22px; }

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
      $('total').textContent = `Packed ${fmt(total)} tokens · four layers`;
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

  loadStats();
</script>
</body>
</html>
"""
