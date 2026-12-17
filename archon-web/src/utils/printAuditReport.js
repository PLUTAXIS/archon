function esc(val) {
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function buildReportHtml(result) {
  const filename = result?.filename || 'Workbook.xlsx';
  const scorecard = result?.risk_scorecard || {};
  const score = scorecard.score ?? 'N/A';
  const band = (scorecard.band || 'UNSCORED').toUpperCase();
  const axes = Array.isArray(scorecard.axes) ? scorecard.axes : [];
  const summary = result?.analysis?.summary || {};
  const sections = Array.isArray(result?.analysis?.report?.sections)
    ? result.analysis.report.sections
    : [];
  const samples = Array.isArray(result?.formula_samples) ? result.formula_samples : [];
  const limitations = Array.isArray(result?.limitations) ? result.limitations : [];
  const timestamp = new Date().toLocaleString();

  const axesHtml = axes
    .map((ax) => {
      const contribs = Array.isArray(ax.contributions) && ax.contributions.length
        ? ax.contributions
            .map(
              (c) =>
                `<li>${esc(c.label || c.signal)} — <strong>${esc(c.points)} pts</strong> (count: ${esc(c.count)})</li>`
            )
            .join('')
        : '<li>No elevated risk signals detected on this axis.</li>';

      return `
        <div class="card">
          <div class="card-head">
            <span class="axis-title">${esc(ax.title || ax.id)}</span>
            <span class="axis-score">${esc(ax.score)} / 100 · Weight ${esc(ax.weight)}%</span>
          </div>
          <div class="bar-track">
            <div class="bar-fill" style="width:${Math.min(100, Math.max(0, Number(ax.score) || 0))}%"></div>
          </div>
          <ul class="lime-list">${contribs}</ul>
        </div>`;
    })
    .join('');

  const sectionsHtml = sections
    .map((sec) => {
      const entries = Array.isArray(sec.entries) ? sec.entries : [];
      if (!entries.length) return '';
      const rows = entries
        .slice(0, 40)
        .map((e) => {
          const flags = Array.isArray(e.risk_flags) && e.risk_flags.length
            ? e.risk_flags.map((f) => `<span class="flag">${esc(f)}</span>`).join(' ')
            : '<span class="flag clean">CLEAN</span>';
          const text = e.plain_english || 'Formula detected (unverified pattern — manual review recommended).';
          return `
            <div class="entry">
              <div class="entry-top">
                <span class="mono">${esc(e.node_id)}</span>
                <span>${flags}</span>
              </div>
              <p class="lime-sentence">${esc(text)}</p>
            </div>`;
        })
        .join('');
      return `
        <section class="block">
          <h2>${esc(sec.title || sec.section_id)}</h2>
          ${rows}
        </section>`;
    })
    .join('');

  const samplesHtml = samples.length
    ? `
      <section class="block">
        <h2>Formula Samples</h2>
        <div class="card">
          ${samples
            .slice(0, 25)
            .map(
              (s) =>
                `<div class="sample-row"><span class="mono">${esc(s.sheet)}!${esc(s.cell)}</span><code class="formula">${esc(s.formula)}</code></div>`
            )
            .join('')}
        </div>
      </section>`
    : '';

  const limitationsHtml = limitations.length
    ? `
      <section class="block">
        <h2>Audit Scope &amp; Notes</h2>
        <ul class="lime-list">${limitations.map((l) => `<li>${esc(l)}</li>`).join('')}</ul>
      </section>`
    : '';

  return `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>ARCHON Audit Report — ${esc(filename)}</title>
  <style>
    @page {
      size: A4;
      margin: 0;
      background: #060708;
    }
    * {
      box-sizing: border-box;
      -webkit-print-color-adjust: exact !important;
      print-color-adjust: exact !important;
    }
    html, body {
      margin: 0;
      padding: 0;
      background: #060708 !important;
      color: #D8FF2A !important;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, Roboto, sans-serif;
      line-height: 1.55;
    }
    .page {
      min-height: 100vh;
      padding: 36px 40px;
      background: #060708;
    }
    .header {
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      border-bottom: 2px solid #D8FF2A;
      padding-bottom: 18px;
      margin-bottom: 24px;
    }
    .brand {
      font-size: 11px;
      letter-spacing: 0.18em;
      text-transform: uppercase;
      color: #D8FF2A;
      font-weight: 700;
    }
    h1 {
      margin: 6px 0 4px;
      font-size: 24px;
      color: #D8FF2A;
      word-break: break-word;
    }
    .meta {
      font-size: 12px;
      color: #B8E619;
    }
    .score-pill {
      border: 2px solid #D8FF2A;
      background: #0D110A;
      padding: 12px 18px;
      border-radius: 10px;
      text-align: right;
      flex-shrink: 0;
    }
    .score-num {
      font-size: 28px;
      font-weight: 800;
      color: #D8FF2A;
      line-height: 1.1;
    }
    .score-band {
      font-size: 11px;
      letter-spacing: 0.14em;
      color: #D8FF2A;
      margin-top: 4px;
    }
    .stats {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 12px;
      margin-bottom: 24px;
    }
    .stat {
      background: #0C0F0E;
      border: 1px solid rgba(216, 255, 42, 0.35);
      border-radius: 8px;
      padding: 12px;
    }
    .stat-label {
      font-size: 10px;
      text-transform: uppercase;
      letter-spacing: 0.12em;
      color: #A3D916;
    }
    .stat-val {
      font-size: 20px;
      font-weight: 700;
      color: #D8FF2A;
      margin-top: 4px;
    }
    h2 {
      font-size: 13px;
      text-transform: uppercase;
      letter-spacing: 0.14em;
      color: #D8FF2A;
      border-left: 3px solid #D8FF2A;
      padding-left: 10px;
      margin: 22px 0 12px;
    }
    .card {
      background: #0B0E0D;
      border: 1px solid rgba(216, 255, 42, 0.28);
      border-radius: 8px;
      padding: 14px 16px;
      margin-bottom: 12px;
      break-inside: avoid;
    }
    .card-head {
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 8px;
      font-weight: 700;
      font-size: 13px;
      color: #D8FF2A;
    }
    .bar-track {
      height: 6px;
      background: #1B2118;
      border-radius: 999px;
      overflow: hidden;
      margin-bottom: 10px;
    }
    .bar-fill {
      height: 100%;
      background: #D8FF2A;
    }
    .lime-list {
      margin: 0;
      padding-left: 18px;
      font-size: 12.5px;
      color: #D8FF2A;
    }
    .lime-list li {
      margin-bottom: 4px;
    }
    .entry {
      background: #0B0E0D;
      border: 1px solid rgba(216, 255, 42, 0.24);
      border-radius: 8px;
      padding: 10px 14px;
      margin-bottom: 8px;
      break-inside: avoid;
    }
    .entry-top {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      margin-bottom: 4px;
    }
    .lime-sentence {
      margin: 0;
      font-size: 13px;
      color: #D8FF2A;
    }
    .mono {
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 12px;
      font-weight: 700;
      color: #D8FF2A;
    }
    .flag {
      display: inline-block;
      font-size: 10px;
      font-weight: 700;
      padding: 2px 7px;
      border-radius: 4px;
      border: 1px solid #D8FF2A;
      color: #D8FF2A;
      background: rgba(216, 255, 42, 0.12);
    }
    .sample-row {
      display: flex;
      justify-content: space-between;
      gap: 12px;
      padding: 6px 0;
      border-bottom: 1px solid rgba(216, 255, 42, 0.14);
      font-size: 12px;
    }
    .sample-row:last-child { border-bottom: none; }
    .formula {
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      color: #D8FF2A;
      word-break: break-all;
      text-align: right;
    }
    .footer {
      margin-top: 28px;
      padding-top: 12px;
      border-top: 1px solid rgba(216, 255, 42, 0.3);
      font-size: 11px;
      color: #B8E619;
      display: flex;
      justify-content: space-between;
    }
  </style>
</head>
<body>
  <div class="page">
    <div class="header">
      <div>
        <div class="brand">ARCHON · NEURO-SYMBOLIC AUDIT ENGINE</div>
        <h1>${esc(filename)}</h1>
        <div class="meta">Generated ${esc(timestamp)} · Audit Level: ${esc(result?.audit_level || 'full_pipeline')}</div>
      </div>
      <div class="score-pill">
        <div class="score-num">${esc(score)} / 100</div>
        <div class="score-band">${esc(band)} RISK</div>
      </div>
    </div>

    <div class="stats">
      <div class="stat">
        <div class="stat-label">Sheets</div>
        <div class="stat-val">${esc(result?.sheet_count ?? 0)}</div>
      </div>
      <div class="stat">
        <div class="stat-label">Cells Scanned</div>
        <div class="stat-val">${esc((result?.cells_scanned ?? 0).toLocaleString())}</div>
      </div>
      <div class="stat">
        <div class="stat-label">Formulas</div>
        <div class="stat-val">${esc((result?.formula_count ?? 0).toLocaleString())}</div>
      </div>
      <div class="stat">
        <div class="stat-label">VBA / Cycles</div>
        <div class="stat-val">${esc(result?.vba_module_count ?? 0)} / ${esc(summary.cycles ?? 0)}</div>
      </div>
    </div>

    <section class="block">
      <h2>Institutional Risk Axes</h2>
      ${axesHtml || '<div class="card"><p class="lime-sentence">No axis breakdown returned for this workbook.</p></div>'}
    </section>

    ${sectionsHtml}
    ${samplesHtml}
    ${limitationsHtml}

    <div class="footer">
      <span>ARCHON by God_Axis · Deterministic Spreadsheet &amp; VBA Audit</span>
      <span>SOX 404 · SR 26-2 · EU DORA · IFRS 17</span>
    </div>
  </div>
</body>
</html>`;
}

export function printAuditReport(result) {
  if (!result) return;
  const html = buildReportHtml(result);
  const iframe = document.createElement('iframe');
  iframe.style.position = 'fixed';
  iframe.style.right = '0';
  iframe.style.bottom = '0';
  iframe.style.width = '0';
  iframe.style.height = '0';
  iframe.style.border = '0';
  iframe.setAttribute('aria-hidden', 'true');
  document.body.appendChild(iframe);

  const doc = iframe.contentWindow.document;
  doc.open();
  doc.write(html);
  doc.close();

  const cleanup = () => {
    setTimeout(() => {
      if (iframe.parentNode) iframe.parentNode.removeChild(iframe);
    }, 1000);
  };

  iframe.contentWindow.onafterprint = cleanup;
  setTimeout(() => {
    iframe.contentWindow.focus();
    iframe.contentWindow.print();
    setTimeout(cleanup, 60000);
  }, 150);
}
