import React, { useEffect, useMemo, useState, useCallback, useRef } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

const API = 'http://localhost:8000';

type Tab = 'Books' | 'Generated Notes' | 'Study Library' | 'Ask AI' | 'YouTube';

interface DocSummary {
  id: string;
  title: string;
  status: 'queued' | 'processing' | 'complete' | 'failed';
  progress: number;
  page_count: number;
  source_type: string;
  warning?: string | null;
  created_at: string;
}

interface SourceCitation {
  chunk_id: string;
  document_id: string;
  section: string;
  pages: string;
  page_start: number;
  page_end: number;
  score: number;
}

interface AskResponse {
  answer: string;
  sources: SourceCitation[];
  citations: string[];
  grounded: boolean;
}

interface HealthInfo {
  status: string;
  local: boolean;
  model: string;
  ollama_online: boolean;
  embeddings_ready: boolean;
}

function App() {
  const [tab, setTab] = useState<Tab>('Books');
  const [docs, setDocs] = useState<DocSummary[]>([]);
  const [selectedDocId, setSelectedDocId] = useState<string>('');
  const [previewDocId, setPreviewDocId] = useState<string>('');
  const [previewPage, setPreviewPage] = useState<number>(1);
  const [question, setQuestion] = useState<string>('');
  const [askTargetDocId, setAskTargetDocId] = useState<string>('all');
  const [answer, setAnswer] = useState<AskResponse | null>(null);
  const [busy, setBusy] = useState<boolean>(false);
  const [uploadError, setUploadError] = useState<string>('');
  const [isDragging, setIsDragging] = useState<boolean>(false);
  const [health, setHealth] = useState<HealthInfo | null>(null);

  // Load documents
  const loadDocs = useCallback(async () => {
    try {
      const res = await fetch(`${API}/api/documents`);
      if (res.ok) {
        const data: DocSummary[] = await res.json();
        setDocs(data);
      }
    } catch {
      // Offline or server starting
    }
  }, []);

  // Health check
  const checkHealth = useCallback(async () => {
    try {
      const res = await fetch(`${API}/api/health`);
      if (res.ok) {
        const data: HealthInfo = await res.json();
        setHealth(data);
      }
    } catch {
      setHealth(null);
    }
  }, []);

  useEffect(() => {
    loadDocs();
    checkHealth();
  }, [loadDocs, checkHealth]);

  // Adaptive polling: 1.5s interval while any job is in queued or processing; stops when terminal
  const hasActiveJobs = useMemo(() => {
    return docs.some((d) => d.status === 'queued' || d.status === 'processing');
  }, [docs]);

  useEffect(() => {
    if (!hasActiveJobs) return;
    const interval = setInterval(() => {
      loadDocs();
    }, 1500);
    return () => clearInterval(interval);
  }, [hasActiveJobs, loadDocs]);

  const completedDocs = useMemo(() => docs.filter((d) => d.status === 'complete'), [docs]);

  // Set default preview doc
  useEffect(() => {
    if (completedDocs.length > 0 && !previewDocId) {
      setPreviewDocId(completedDocs[0].id);
    }
  }, [completedDocs, previewDocId]);

  // File upload handler
  const handleFileUpload = async (file: File) => {
    if (!file.name.toLowerCase().endsWith('.pdf')) {
      setUploadError('Only PDF files are supported.');
      return;
    }
    setBusy(true);
    setUploadError('');
    const fd = new FormData();
    fd.append('file', file);

    try {
      const res = await fetch(`${API}/api/documents/upload`, {
        method: 'POST',
        body: fd,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: 'Upload failed' }));
        setUploadError(err.detail || 'Upload failed.');
      } else {
        await loadDocs();
      }
    } catch {
      setUploadError('Network error during upload. Ensure backend is running.');
    } finally {
      setBusy(false);
    }
  };

  const onFileInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      handleFileUpload(file);
      e.target.value = '';
    }
  };

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(true);
  };

  const handleDragLeave = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    const file = e.dataTransfer.files?.[0];
    if (file) {
      handleFileUpload(file);
    }
  };

  // Ask AI handler
  const handleAsk = async () => {
    if (!question.trim()) return;
    setBusy(true);
    setAnswer(null);

    const payload = {
      question: question.trim(),
      document_id: askTargetDocId === 'all' ? null : askTargetDocId,
    };

    try {
      const res = await fetch(`${API}/api/ask`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (res.ok) {
        const data: AskResponse = await res.json();
        setAnswer(data);
      } else {
        const err = await res.json().catch(() => ({ detail: 'Query failed' }));
        setAnswer({
          answer: `Error: ${err.detail || 'Failed to generate answer'}`,
          sources: [],
          citations: [],
          grounded: false,
        });
      }
    } catch {
      setAnswer({
        answer: 'Failed to contact local RAG backend. Verify API service is running.',
        sources: [],
        citations: [],
        grounded: false,
      });
    } finally {
      setBusy(false);
    }
  };

  const openPdfAtPage = (docId: string, pageNum: number) => {
    setPreviewDocId(docId);
    setPreviewPage(pageNum);
    setTab('Generated Notes');
  };

  const navButton = (name: Tab, icon: string) => (
    <button
      className={tab === name ? 'nav active' : 'nav'}
      onClick={() => setTab(name)}
      key={name}
    >
      <span className="nav-icon">{icon}</span>
      <span>{name}</span>
    </button>
  );

  return (
    <div className="app">
      <aside>
        <div className="brand">
          <span>✦</span> Lumen Study
        </div>
        <p className="privacy">LOCAL-FIRST · 100% PRIVATE</p>
        {navButton('Books', '▣')}
        {navButton('Generated Notes', '▤')}
        {navButton('Study Library', '▥')}
        {navButton('Ask AI', '⌕')}
        {navButton('YouTube', '▶')}
        <div className="side-foot">
          Sources, embeddings, and inference remain entirely on this device.
        </div>
      </aside>

      <main>
        <header>
          <div>
            <div className="eyebrow">PERSONAL KNOWLEDGE WORKSPACE</div>
            <h1>{tab}</h1>
          </div>
          <div className="status-badges">
            <div className={`status ${health?.ollama_online ? 'online' : 'offline'}`}>
              <i />
              {health?.ollama_online ? `Ollama (${health.model})` : 'Ollama offline (degraded)'}
            </div>
            <div className={`status ${health?.embeddings_ready ? 'online' : 'offline'}`}>
              <i />
              {health?.embeddings_ready ? 'Embeddings ready' : 'Embeddings unavailable'}
            </div>
          </div>
        </header>

        {/* Tab 1: Books */}
        {tab === 'Books' && (
          <section>
            <div
              className={`dropzone ${isDragging ? 'dragging' : ''}`}
              onDragOver={handleDragOver}
              onDragLeave={handleDragLeave}
              onDrop={handleDrop}
            >
              <div className="hero-content">
                <h2>Turn textbooks and lectures into compact study notes.</h2>
                <p>
                  Drag and drop a PDF here, or browse files. Lumen will extract page boundaries,
                  generate structured summaries, create search embeddings, and compile a 2-column A4 study booklet.
                </p>
                <label className="upload">
                  {busy ? 'Uploading…' : '＋ Browse PDF'}
                  <input type="file" accept="application/pdf" onChange={onFileInputChange} disabled={busy} />
                </label>
              </div>
            </div>

            {uploadError && <div className="alert error">{uploadError}</div>}

            <h3>Active & Recent Books</h3>
            <div className="cards">
              {docs.length > 0 ? (
                docs.map((d) => (
                  <div className="card" key={d.id}>
                    <div className="book-icon">▤</div>
                    <div className="card-main">
                      <div className="card-header-row">
                        <strong>{d.title}</strong>
                        <span className={`chip chip-${d.status}`}>{d.status}</span>
                      </div>
                      <small>
                        {d.page_count > 0 ? `${d.page_count} pages · ` : ''}
                        {new Date(d.created_at).toLocaleDateString()}
                      </small>
                      {(d.status === 'processing' || d.status === 'queued') && (
                        <div className="progress-container">
                          <div className="bar">
                            <span style={{ width: `${Math.max(5, d.progress)}%` }} />
                          </div>
                          <small className="progress-label">
                            {d.status === 'processing' ? `Processing ${d.progress}%` : 'Queued…'}
                          </small>
                        </div>
                      )}
                      {d.warning && <small className="warning-text">⚠️ {d.warning}</small>}
                    </div>
                    {d.status === 'complete' && (
                      <div className="card-actions">
                        <button
                          className="secondary small-button"
                          onClick={() => {
                            setPreviewDocId(d.id);
                            setTab('Generated Notes');
                          }}
                        >
                          Preview
                        </button>
                        <a
                          className="primary small-button"
                          href={`${API}/api/documents/${d.id}/notes.pdf`}
                          target="_blank"
                          rel="noreferrer"
                        >
                          Download PDF ↗
                        </a>
                      </div>
                    )}
                  </div>
                ))
              ) : (
                <div className="empty">No study books uploaded yet. Drag and drop a PDF to begin.</div>
              )}
            </div>
          </section>
        )}

        {/* Tab 2: Generated Notes */}
        {tab === 'Generated Notes' && (
          <section className="notes-section">
            <div className="notes-header">
              <div>
                <p className="eyebrow">READY TO STUDY</p>
                <h2>Study Booklet Preview</h2>
              </div>
              {completedDocs.length > 0 && (
                <div className="notes-controls">
                  <select
                    value={previewDocId}
                    onChange={(e) => {
                      setPreviewDocId(e.target.value);
                      setPreviewPage(1);
                    }}
                    className="doc-selector"
                  >
                    {completedDocs.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.title}
                      </option>
                    ))}
                  </select>
                  <a
                    className="primary"
                    href={`${API}/api/documents/${previewDocId}/notes.pdf`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Download Booklet PDF ↗
                  </a>
                </div>
              )}
            </div>

            {completedDocs.length > 0 && previewDocId ? (
              <div className="preview-container">
                <iframe
                  title="Study Booklet PDF"
                  src={`${API}/api/documents/${previewDocId}/notes.pdf#page=${previewPage}`}
                  className="pdf-iframe"
                />
              </div>
            ) : (
              <div className="empty">
                <strong>No completed notes available</strong>
                <p>Upload a PDF under the Books tab. When generation is complete, preview it here.</p>
                <button className="primary" onClick={() => setTab('Books')}>
                  Go to Books
                </button>
              </div>
            )}
          </section>
        )}

        {/* Tab 3: Study Library */}
        {tab === 'Study Library' && (
          <section>
            <p className="eyebrow">ALL LOCAL SOURCES</p>
            <h2>Study Library</h2>
            <p className="intro">
              {docs.length} source{docs.length === 1 ? '' : 's'} managed locally on this machine.
            </p>

            {docs.length > 0 ? (
              <div className="library-table-wrapper">
                <table className="library-table">
                  <thead>
                    <tr>
                      <th>Title</th>
                      <th>Status</th>
                      <th>Pages</th>
                      <th>Created</th>
                      <th>Study Notes</th>
                    </tr>
                  </thead>
                  <tbody>
                    {docs.map((d) => (
                      <tr key={d.id}>
                        <td className="title-cell">
                          <strong>{d.title}</strong>
                          {d.warning && <div className="warning-text">⚠️ {d.warning}</div>}
                        </td>
                        <td>
                          <span className={`chip chip-${d.status}`}>{d.status}</span>
                        </td>
                        <td>{d.page_count || '—'}</td>
                        <td>{new Date(d.created_at).toLocaleDateString()}</td>
                        <td>
                          {d.status === 'complete' ? (
                            <div className="table-actions">
                              <button
                                className="link-button"
                                onClick={() => {
                                  setPreviewDocId(d.id);
                                  setTab('Generated Notes');
                                }}
                              >
                                View Notes
                              </button>
                              <span>·</span>
                              <a
                                href={`${API}/api/documents/${d.id}/notes.pdf`}
                                target="_blank"
                                rel="noreferrer"
                              >
                                Download PDF
                              </a>
                            </div>
                          ) : (
                            <span className="muted">{d.status}</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="empty">Your library is empty. Upload your first textbook in Books.</div>
            )}
          </section>
        )}

        {/* Tab 4: Ask AI */}
        {tab === 'Ask AI' && (
          <section className="ask-section">
            <p className="eyebrow">STRICTLY GROUNDED RAG SEARCH</p>
            <h2>Ask Your Sources</h2>
            <p>
              Queries are matched by vector similarity. Answers are synthesized exclusively from source chunks
              and cite exact page ranges.
            </p>

            <div className="ask-filter-row">
              <label htmlFor="ask-scope-select">Search Scope:</label>
              <select
                id="ask-scope-select"
                value={askTargetDocId}
                onChange={(e) => setAskTargetDocId(e.target.value)}
                className="scope-select"
              >
                <option value="all">Entire Study Library ({docs.length} sources)</option>
                {docs.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.title} ({d.status})
                  </option>
                ))}
              </select>
            </div>

            <textarea
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="e.g. What is the fundamental difference between mitosis and meiosis?"
              rows={4}
            />

            <div className="ask-actions">
              <button className="primary" onClick={handleAsk} disabled={busy || !question.trim()}>
                {busy ? 'Synthesizing local answer…' : 'Ask Locally'}
              </button>
            </div>

            {answer && (
              <div className="answer-card">
                <div className="answer-header">
                  <h3>Answer</h3>
                  {answer.grounded ? (
                    <span className="chip chip-grounded">✓ Grounded Context</span>
                  ) : (
                    <span className="chip chip-ungrounded">Not Covered</span>
                  )}
                </div>

                <div className="answer-text">{answer.answer}</div>

                {answer.sources && answer.sources.length > 0 && (
                  <div className="sources-block">
                    <strong>Source Evidence & Citations:</strong>
                    <div className="citation-chips">
                      {answer.sources.map((s, idx) => (
                        <button
                          key={idx}
                          className="citation-chip"
                          onClick={() => openPdfAtPage(s.document_id, s.page_start)}
                          title={`Click to open document at page ${s.page_start} in booklet preview`}
                        >
                          📖 {s.section} (Pages {s.pages})
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </section>
        )}

        {/* Tab 5: YouTube (Placeholder with future architecture comment) */}
        {tab === 'YouTube' && (
          <section className="coming">
            {/*
              TODO: YouTube Timestamped Ingestion Module
              Architecture Plan:
              1. Ingest YouTube URL via yt-dlp or public transcript APIs.
              2. Parse timestamped subtitle chunks ({ timestamp_start, timestamp_end, text }).
              3. Summarize with Ollama preserving timestamp citations [04:15 - 06:20].
              4. Generate multi-modal video study notes with ReportLab booklet format.
            */}
            <div className="spark">▶</div>
            <h2>YouTube Video Ingestion</h2>
            <p>
              This planned module will fetch video transcripts, create timestamped lecture notes, and support
              visual frame capture.
            </p>
            <div className="coming-box">
              <input type="text" placeholder="https://www.youtube.com/watch?v=..." disabled className="disabled-input" />
              <button disabled className="disabled-control">
                Ingest Lecture (Coming Soon)
              </button>
            </div>
            <p className="muted">Currently, please upload textbook/lecture PDFs via the Books tab.</p>
          </section>
        )}
      </main>
    </div>
  );
}

createRoot(document.getElementById('root')!).render(<App />);
