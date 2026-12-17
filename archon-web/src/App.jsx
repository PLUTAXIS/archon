import { useRef, useState } from 'react'
import './App.css'
import { printAuditReport } from './utils/printAuditReport';

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/+$/, '')

const MAX_FILE_BYTES = 20 * 1024 * 1024

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function Icon({ name, size = 20 }) {
  const common = {
    width: size,
    height: size,
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 1.8,
    strokeLinecap: 'round',
    strokeLinejoin: 'round',
    'aria-hidden': true,
  }

  if (name === 'upload') return <svg {...common}><path d="M12 16V4m0 0L7 9m5-5 5 5" /><path d="M20 16.5v2A1.5 1.5 0 0 1 18.5 20h-13A1.5 1.5 0 0 1 4 18.5v-2" /></svg>
  if (name === 'file') return <svg {...common}><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" /><path d="M14 2v6h6M8 13h8M8 17h8" /></svg>
  if (name === 'check') return <svg {...common}><path d="m5 12 4 4L19 6" /></svg>
  if (name === 'arrow') return <svg {...common}><path d="M5 12h14m-6-6 6 6-6 6" /></svg>
  if (name === 'sheet') return <svg {...common}><rect x="3" y="3" width="18" height="18" rx="2" /><path d="M3 9h18M9 3v18M15 9v12" /></svg>
  if (name === 'activity') return <svg {...common}><path d="M3 12h4l3-8 4 16 3-8h4" /></svg>
  if (name === 'alert') return <svg {...common}><path d="M12 9v4m0 4h.01" /><path d="M10.3 3.9 2.5 18a2 2 0 0 0 1.7 3h15.6a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z" /></svg>
  return <svg {...common}><circle cx="12" cy="12" r="9" /></svg>
}

function bandClassName(band) {
  const key = String(band || 'low').toLowerCase()
  if (key === 'extreme') return 'risk-band risk-band-extreme'
  if (key === 'high') return 'risk-band risk-band-high'
  if (key === 'moderate') return 'risk-band risk-band-moderate'
  return 'risk-band risk-band-low'
}

function RiskScorecard({ scorecard }) {
  if (!scorecard || typeof scorecard.score !== 'number') return null
  const axes = Array.isArray(scorecard.axes) ? scorecard.axes : []

  return (
    <div className="result-block risk-scorecard">
      <div className="block-heading">
        <h4>Risk Scorecard</h4>
        <span className={bandClassName(scorecard.band)}>
          {scorecard.band ?? 'Low'} · {scorecard.score}/100
        </span>
      </div>

      <div className="scorecard-hero">
        <div className="scorecard-score">
          <strong>{scorecard.score}</strong>
          <span>/ 100 overall risk</span>
        </div>
        <span className={bandClassName(scorecard.band)}>{scorecard.band ?? 'Low'} risk</span>
      </div>

      {axes.length > 0 && (
        <div className="scorecard-axes">
          {axes.map((axis) => {
            const contributions = Array.isArray(axis.contributions) ? axis.contributions : []
            return (
              <div className="scorecard-axis" key={axis.id}>
                <div className="scorecard-axis-head">
                  <div>
                    <strong>{axis.title || axis.id}</strong>
                    <span className="axis-meta">Weight {axis.weight}%</span>
                  </div>
                  <span className="axis-score">
                    {axis.score}/100{axis.capped ? ' (capped)' : ''}
                  </span>
                </div>
                {contributions.length > 0 ? (
                  <ul className="contribution-list">
                    {contributions.map((c) => (
                      <li key={c.signal}>
                        <span>{c.label}</span>
                        <code>
                          {c.count} × (+{c.points} pts)
                        </code>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="empty-state">No risk signals detected on this axis.</p>
                )}
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}

function VbaModulesSection({ count, modules }) {
  if (!count || count <= 0) return null
  const list = Array.isArray(modules) ? modules : []

  return (
    <div className="result-block">
      <div className="block-heading">
        <h4>VBA macros detected</h4>
        <span>{count} {count === 1 ? 'module' : 'modules'}</span>
      </div>
      {list.length > 0 ? (
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Module</th><th>Type</th></tr>
            </thead>
            <tbody>
              {list.map((mod, idx) => (
                <tr key={`${mod.name || 'module'}-${idx}`}>
                  <td><code>{mod.name}</code></td>
                  <td>{mod.type}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="empty-state">{count} VBA module(s) detected.</p>
      )}
    </div>
  )
}

function AuditReport({ analysis }) {
  const { summary, bugs, cycles, report } = analysis
  const section = (kind) => report.sections.find((s) => s.kind === kind)?.entries ?? []
  const risky = section('risk')
  const explained = section('explanations')
  const unverified = section('unverified_appendix')

  return (
    <>
      <div className="metric-grid">
        <div className="metric-card">
          <span className="metric-icon"><Icon name="activity" size={18} /></span>
          <strong>{summary.clusters.toLocaleString()}</strong>
          <span>Logic blocks ({summary.compression_ratio.toFixed(1)}× compression)</span>
        </div>
        <div className="metric-card">
          <span className="metric-icon"><Icon name="alert" size={18} /></span>
          <strong>{summary.override_bugs}</strong>
          <span>Hardcoded overrides</span>
        </div>
        <div className="metric-card">
          <span className="metric-icon"><Icon name="alert" size={18} /></span>
          <strong>{summary.cycles}</strong>
          <span>Circular references</span>
        </div>
      </div>

      <div className="result-block">
        <div className="block-heading"><h4>Critical findings: bug ledger</h4><span>{bugs.length} found</span></div>
        {bugs.length ? (
          <div className="table-wrap">
            <table>
              <thead><tr><th>ID</th><th>Cell</th><th>Typed value</th><th>Expected formula (R1C1)</th><th>Cells affected</th><th>Severity</th></tr></thead>
              <tbody>
                {bugs.map((b) => (
                  <tr key={b.bug_id}>
                    <td>{b.bug_id}</td>
                    <td><code>{b.sheet}!{b.address}</code></td>
                    <td><code>{String(b.observed)}</code></td>
                    <td><code>{b.expected_r1c1}</code></td>
                    <td title={b.downstream_sample.join(', ')}>{b.downstream_node_count}</td>
                    <td>{b.severity}/5</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="empty-state">No hardcoded values found inside copied formula ranges.</p>}
      </div>

      {cycles.length > 0 && (
        <div className="result-block">
          <div className="block-heading"><h4>Circular references</h4><span>needs human review</span></div>
          <div className="formula-list">
            {cycles.map((c) => (
              <div className="formula-row" key={c.members.join('|')}>
                <div className="formula-location">
                  <strong>Suggested: {c.suggested_classification === 'logic' ? 'intentional' : 'error'}</strong>
                  <span>{c.reason}</span>
                </div>
                <code>{c.members.join(' → ')}</code>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="result-block">
        <div className="block-heading"><h4>Risk ranking</h4><span>{risky.length} flagged</span></div>
        {risky.length ? (
          <div className="formula-list">
            {risky.map((e) => (
              <div className="formula-row" key={e.node_id}>
                <div className="formula-location"><strong>{e.risk_score}/100</strong><span>{e.risk_flags.join(', ')}</span></div>
                <code>{e.node_id}</code>
              </div>
            ))}
          </div>
        ) : <p className="empty-state">No risk flags raised.</p>}
      </div>

      <div className="result-block">
        <div className="block-heading"><h4>What the formulas do</h4><span>{explained.length} explained · {unverified.length} unverified</span></div>
        {explained.length ? (
          <div className="formula-list">
            {explained.map((e) => (
              <div className="formula-row" key={e.node_id}>
                <div className="formula-location"><strong>{e.node_id}</strong></div>
                <span>{e.plain_english}</span>
              </div>
            ))}
          </div>
        ) : <p className="empty-state">No formulas matched a known pattern yet.</p>}
        {unverified.length > 0 && (
          <p className="result-footnote">
            Not explained (no known pattern, shown rather than guessed): {unverified.map((e) => e.node_id).join(', ')}
          </p>
        )}
      </div>
    </>
  )
}

function App() {
  const inputRef = useRef(null)
  const [file, setFile] = useState(null)
  const [dragging, setDragging] = useState(false)
  const [status, setStatus] = useState('idle')
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')

  function chooseFile(nextFile) {
    if (!nextFile) return

    setResult(null)
    setError('')

    if (!/\.(xlsx|xlsm)$/i.test(nextFile.name)) {
      setFile(null)
      setStatus('error')
      setError('Please select an Excel workbook with a .xlsx or .xlsm extension.')
      return
    }

    if (nextFile.size > MAX_FILE_BYTES) {
      setFile(null)
      setStatus('error')
      setError('This file exceeds the 20 MB upload limit.')
      return
    }

    if (nextFile.size === 0) {
      setFile(null)
      setStatus('error')
      setError('This file is empty. Choose another workbook.')
      return
    }

    setFile(nextFile)
    setStatus('idle')
  }

  async function uploadWorkbook() {
    if (!file || status === 'uploading') return

    setStatus('uploading')
    setError('')
    setResult(null)

    try {
      const formData = new FormData()
      formData.append('file', file)

      const response = await fetch(`${API_BASE}/audit`, {
        method: 'POST',
        body: formData,
      })

      const data = await response.json().catch(() => ({}))

      if (!response.ok) {
        throw new Error(data.detail || `Upload failed (${response.status}).`)
      }

      setResult(data)
      setStatus('success')
    } catch (err) {
      setError(
        err instanceof TypeError
          ? 'Could not connect to ARCHON. Please check your connection and try again.'
          : err.message || 'Something went wrong. Please try again.'
      )
      setStatus('error')
    }
  }

  function reset() {
    setFile(null)
    setResult(null)
    setError('')
    setStatus('idle')
    if (inputRef.current) inputRef.current.value = ''
  }

  function handleDrop(event) {
    event.preventDefault()
    setDragging(false)
    chooseFile(event.dataTransfer.files?.[0])
  }

  return (
    <div className="site-shell">
      <header className="topbar">
        <a className="brand" href="#" aria-label="ARCHON home">
          <span className="brand-mark">A</span>
          <span>ARCHON</span>
        </a>

        <nav className="top-nav" aria-label="Main navigation">
          <a href="#how-it-works">How it works</a>
          <a href="https://archon-api-rd8c.onrender.com/docs" target="_blank" rel="noreferrer">API docs</a>
          <a className="nav-cta" href="#workspace">Open workspace <Icon name="arrow" size={15} /></a>
        </nav>
      </header>

      <main>
        <section className="hero">
          <div className="hero-copy">
            <div className="eyebrow"><span className="status-dot" /> WORKBOOK EXTRACTION, SIMPLIFIED</div>
            <h1>See what’s<br />inside your <span>workbook.</span></h1>
            <p className="hero-description">
              Bring your Excel workbooks into focus. ARCHON extracts worksheet
              structure and formulas into one clear, readable view.
            </p>
            <a className="primary-link" href="#workspace">
              Explore your workbook <Icon name="arrow" size={18} />
            </a>
            <div className="hero-note">
              <Icon name="check" size={15} />
              XLSX files up to 20 MB
              <span className="note-divider" />
              No spreadsheet edits
            </div>
          </div>

          <div className="hero-art" aria-label="Illustration of a workbook and extracted data">
            <div className="orbit orbit-one" />
            <div className="orbit orbit-two" />
            <div className="float-card float-card-top">
              <span className="mini-icon"><Icon name="sheet" size={17} /></span>
              <span><strong>Workbook</strong><small>Structure detected</small></span>
              <span className="tiny-check"><Icon name="check" size={13} /></span>
            </div>
            <div className="visual-sheet">
              <div className="sheet-top"><span /><span /><span /></div>
              <div className="sheet-title">Revenue overview</div>
              <div className="sheet-grid">
                {Array.from({ length: 20 }, (_, index) => (
                  <span key={index} className={index === 13 ? 'cell-highlight' : ''}>
                    {['', 'A', 'B', 'C', 'D'][index % 5]}
                  </span>
                ))}
              </div>
              <div className="sheet-formula"><span>fx</span> =SUM(B2:B8)</div>
            </div>
            <div className="float-card float-card-bottom">
              <span className="formula-symbol">ƒx</span>
              <span><strong>Formula found</strong><small>Extraction complete</small></span>
              <span className="tiny-check"><Icon name="check" size={13} /></span>
            </div>
            <div className="hero-glow" />
          </div>
        </section>

        <section className="workspace-section" id="workspace">
          <div className="section-heading">
            <div>
              <div className="eyebrow">YOUR WORKSPACE</div>
              <h2>Start with a workbook.</h2>
              <p>Upload an Excel file to extract its structure and formulas.</p>
            </div>
            <div className="workspace-badge"><span className="status-dot" /> API operational</div>
          </div>

          <div className="workspace-card">
            <div
              className={`dropzone ${dragging ? 'is-dragging' : ''} ${file ? 'has-file' : ''}`}
              onDragOver={(event) => { event.preventDefault(); setDragging(true) }}
              onDragLeave={(event) => {
                if (!event.currentTarget.contains(event.relatedTarget)) setDragging(false)
              }}
              onDrop={handleDrop}
            >
              <input
                ref={inputRef}
                className="file-input"
                type="file"
                accept=".xlsx,.xlsm,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/vnd.ms-excel.sheet.macroEnabled.12"
                onChange={(event) => chooseFile(event.target.files?.[0])}
                aria-label="Choose an Excel workbook"
              />

              <div className="upload-icon"><Icon name="upload" size={25} /></div>
              <h3>{file ? file.name : 'Drop your Excel workbook here'}</h3>
              <p>{file ? `${formatBytes(file.size)} · Ready to extract` : 'or choose a file from your device'}</p>
              <button className="browse-button" type="button" onClick={() => inputRef.current?.click()}>
                {file ? 'Choose another file' : 'Browse files'}
              </button>
              <div className="file-hint">SUPPORTED FORMATS: .XLSX, .XLSM <span>•</span> MAXIMUM SIZE: 20 MB</div>
            </div>

            {file && status !== 'success' && (
              <div className="selected-file">
                <div className="selected-file-icon"><Icon name="file" size={19} /></div>
                <div className="selected-file-info">
                  <strong>{file.name}</strong>
                  <span>{formatBytes(file.size)} · Excel workbook</span>
                </div>
                <button className="text-button" type="button" onClick={reset} disabled={status === 'uploading'}>Remove</button>
              </div>
            )}

            {file && status !== 'success' && (
              <button className="analyze-button" type="button" onClick={uploadWorkbook} disabled={status === 'uploading'}>
                {status === 'uploading' ? (
                  <><span className="spinner" /> Auditing workbook...</>
                ) : (
                  <>Audit workbook <Icon name="arrow" size={18} /></>
                )}
              </button>
            )}

            {status === 'error' && (
              <div className="message error-message" role="alert">
                <Icon name="alert" size={18} />
                <span>{error}</span>
              </div>
            )}

            {status === 'success' && result && (
              <div className="results" aria-live="polite">
                <div className="result-heading">
                  <div>
                    <div className="success-label"><Icon name="check" size={15} /> AUDIT COMPLETE</div>
                    <h3>{result.filename}</h3>
                    <p>{result.scan_complete ? 'Workbook scan completed.' : 'Partial scan completed due to the scan limit.'}</p>
                  </div>
                  <button className="text-button" type="button" onClick={reset}>New workbook</button>
                </div>

                <div className="metric-grid">
                  <div className="metric-card">
                    <span className="metric-icon"><Icon name="sheet" size={18} /></span>
                    <strong>{result.sheet_count}</strong>
                    <span>Worksheets</span>
                  </div>
                  <div className="metric-card">
                    <span className="metric-icon"><Icon name="activity" size={18} /></span>
                    <strong>{result.cells_scanned.toLocaleString()}</strong>
                    <span>Cells scanned</span>
                  </div>
                  <div className="metric-card">
                    <span className="metric-icon"><span className="fx-small">ƒx</span></span>
                    <strong>{result.formula_count.toLocaleString()}</strong>
                    <span>Formulas found</span>
                  </div>
                </div>

                <div style={{ display: 'flex', justifyContent: 'flex-end', margin: '12px 0 16px' }}>
                  <button
                    type="button"
                    onClick={() => printAuditReport(result)}
                    title="Opens print dialog — choose 'Save as PDF' to download the black-and-lime report"
                    style={{
                      background: '#D8FF2A',
                      color: '#060708',
                      border: '1px solid #D8FF2A',
                      borderRadius: '999px',
                      padding: '10px 18px',
                      fontWeight: 700,
                      fontSize: '13px',
                      letterSpacing: '0.04em',
                      cursor: 'pointer',
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: '8px',
                      boxShadow: '0 0 18px rgba(216, 255, 42, 0.28)',
                    }}
                  >
                    <span>&#x2399;</span>
                    <span>Download PDF Report</span>
                  </button>
                </div>
                {result.risk_scorecard && <RiskScorecard scorecard={result.risk_scorecard} />}
                {result.vba_module_count > 0 && (
                  <VbaModulesSection count={result.vba_module_count} modules={result.vba_modules} />
                )}
                {result.analysis && <AuditReport analysis={result.analysis} />}

                <div className="result-block">
                  <h4>Worksheet overview</h4>
                  <div className="table-wrap">
                    <table>
                      <thead><tr><th>Worksheet</th><th>Dimensions</th><th>Rows</th><th>Columns</th></tr></thead>
                      <tbody>
                        {result.sheets.map((sheet) => (
                          <tr key={sheet.name}>
                            <td>{sheet.name}</td>
                            <td><code>{sheet.dimensions}</code></td>
                            <td>{sheet.max_row != null ? sheet.max_row.toLocaleString() : '—'}</td>
                            <td>{sheet.max_column != null ? sheet.max_column.toLocaleString() : '—'}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>

                <div className="result-block">
                  <div className="block-heading">
                    <h4>Formula samples</h4>
                    <span>{result.formula_samples.length} shown</span>
                  </div>
                  {result.formula_samples.length ? (
                    <div className="formula-list">
                      {result.formula_samples.map((sample, index) => (
                        <div className="formula-row" key={`${sample.sheet}-${sample.cell}-${index}`}>
                          <div className="formula-location">
                            <strong>{sample.cell}</strong>
                            <span>{sample.sheet}</span>
                          </div>
                          <code>{sample.formula}</code>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="empty-state">No formulas were found in the scanned cells.</p>
                  )}
                  {result.formula_samples_truncated && (
                    <p className="result-footnote">Only the first 500 formula samples are displayed.</p>
                  )}
                </div>

                {result.limitations?.length > 0 && (
                  <div className="limitations">
                    <strong>Current scope</strong>
                    <p>{result.limitations.join(' ')}</p>
                  </div>
                )}
              </div>
            )}
          </div>
        </section>

        <section className="how-section" id="how-it-works">
          <div className="eyebrow">SIMPLE BY DESIGN</div>
          <h2>From file to clarity in three steps.</h2>
          <div className="steps-grid">
            <article className="step-card">
              <span className="step-number">01</span>
              <div className="step-icon"><Icon name="upload" size={22} /></div>
              <h3>Upload</h3>
              <p>Select an `.xlsx` workbook from your device. Your original file stays unchanged.</p>
            </article>
            <article className="step-card">
              <span className="step-number">02</span>
              <div className="step-icon"><Icon name="activity" size={22} /></div>
              <h3>Extract</h3>
              <p>ARCHON reads worksheet structure, scans cells, and collects formula samples.</p>
            </article>
            <article className="step-card">
              <span className="step-number">03</span>
              <div className="step-icon"><Icon name="file" size={22} /></div>
              <h3>Review</h3>
              <p>See worksheet dimensions, scan totals, and extracted formulas in one place.</p>
            </article>
          </div>
        </section>
      </main>

      <footer className="footer">
        <a className="brand footer-brand" href="#"><span className="brand-mark">A</span><span>ARCHON</span></a>
        <p>Workbook clarity starts here.</p>
        <span className="footer-status"><span className="status-dot" /> Extraction API online</span>
      </footer>
    </div>
  )
}

export default App
