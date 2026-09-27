import React, { useEffect, useMemo, useState, useCallback, DragEvent } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

const API = 'http://localhost:8000';

type Tab = 'Books' | 'YouTube' | 'Generated Notes' | 'Study Library' | 'Ask AI';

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

interface HealthStatus {
  status: string;
  local: boolean;
  model: string;
  ollama_online: boolean;
  embeddings_ready: boolean;
}

function App() {
  const [tab, setTab] = useState<Tab>('Books');
  const [docs, setDocs] = useState<DocSummary[]>([]);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [selectedNoteDocId, setSelectedNoteDocId] = useState<string | null>(null);

  // Ask AI state
  const [question, setQuestion] = useState('');
  const [askDocId, setAskDocId] = useState<string>('all');
  const [answer, setAnswer] = useState<AskResponse | null>(null);
  const [asking, setAsking] = useState(false);
  const [askError, setAskError] = useState('');

  // Upload state
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState('');
  const [isDragOver, setIsDragOver] = useState(false);

  // Load documents
  const loadDocs = useCallback(async () => {
    try {
      const res = await fetch(`${API}/api/documents`);
      if (res.ok) {
        const data: DocSummary[] = await res.json();
        setDocs(data);
      }
    } catch {
      // API may be temporarily unavailable
    }
  }, []);

  // Load system health
  const loadHealth = useCallback(async () => {
    try {
      const res = await fetch(`${API}/api/health`);
      if (res.ok) {
        const data: HealthStatus = await res.json();
        setHealth(data);
      }
    } catch {
      // Service offline
    }
  }, []);

  useEffect(() => {
    loadDocs();
    loadHealth();
  }, [loadDocs, loadHealth]);

  // Polling loop: 1.5s interval while any job is in 'queued' or 'processing', stops when all terminal
  useEffect(() => {
    const hasActiveJobs = docs.some(d => d.status === 'queued' || d.status === 'processing');
    if (!hasActiveJobs) {
      return;
    }

    const intervalId = window.setInterval(() => {
      loadDocs();
    }, 1500);

    return () => window.clearInterval(intervalId);
  }, [docs, loadDocs]);

  const completedDocs = useMemo(() => docs.filter(d => d.status === 'complete'), [docs]);

  // Set default selected document for Generated Notes tab
  useEffect(() => {
    if (!selectedNoteDocId && completedDocs.length > 0) {
      setSelectedNoteDocId(completedDocs[0].id);
    }
  }, [completedDocs, selectedNoteDocId]);

  // Upload handler for File object
  const processUpload = async (file: File) => {
    if (!file.name.toLowerCase().endsWith('.pdf')) {
      setUploadError('Only PDF files are supported.');
      return;
    }
    setUploading(true);
    setUploadError('');

    try {
      const formData = new FormData();
      formData.append('file', file);
      const res = await fetch(`${API}/api/documents/upload`, {
        method: 'POST',
        body: formData,
      });

      if (!res.ok) {
        const errData = await res.json().catch(() => ({ detail: 'Upload failed' }));
        setUploadError(errData.detail || 'Upload failed. Please check the PDF file.');
      } else {
        await loadDocs();
      }
    } catch {
      setUploadError('Could not reach backend API at ' + API);
    } finally {
      setUploading(false);
    }
  };

  const handleFileInput = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      await processUpload(file);
    }
    e.target.value = '';
  };

  const handleDragOver = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragOver(true);
  };

  const handleDragLeave = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragOver(false);
  };

  const handleDrop = async (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragOver(false);
    const file = e.dataTransfer.files?.[0];
    if (file) {
      await processUpload(file);
    }
  };

  // Ask AI handler
  const handleAsk = async () => {
    if (!question.trim()) return;
    setAsking(true);
    setAskError('');
    setAnswer(null);

    try {
      const payload: { question: string; document_id?: string } = {
        question: question.trim(),
      };
      if (askDocId !== 'all') {
        payload.document_id = askDocId;
      }

      const res = await fetch(`${API}/api/ask`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        throw new Error('Failed to retrieve response');
      }

      const data: AskResponse = await res.json();
      setAnswer(data);
    } catch {
      setAskError('Error querying local RAG assistant. Please ensure the backend is running.');
    } finally {
      setAsking(false);
    }
  };

  const navButton = (name: Tab, icon: string) => (
    <button
      className={tab === name ? 'nav active' : 'nav'}
      onClick={() => setTab(name)}
      key={name}
      type="button"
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
        <nav className="nav-group">
          {navButton('Books', '▣')}
          {navButton('YouTube', '▶')}
          {navButton('Generated Notes', '▤')}
          {navButton('Study Library', '▥')}
          {navButton('Ask AI', '⌕')}
        </nav>
        <div className="side-foot">
          Documents, models, and embeddings run locally on your device.
        </div>
      </aside>

      <main>
        <header>
          <div>
            <div className="eyebrow">PERSONAL KNOWLEDGE WORKSPACE</div>
            <h1>{tab}</h1>
          </div>
          <div className="status-group">
            <div className="status">
              <i className={health?.ollama_online ? 'indicator-online' : 'indicator-offline'} />
              {health?.ollama_online
                ? `Ollama online (${health.model})`
                : 'Ollama offline (excerpt mode)'}
            </div>
            <div className="status">
              <i className={health?.embeddings_ready ? 'indicator-online' : 'indicator-offline'} />
              {health?.embeddings_ready ? 'Embeddings ready' : 'Embeddings unavailable'}
            </div>
          </div>
        </header>

        {/* Tab 1: Books (Upload & Active Pipeline) */}
        {tab === 'Books' && (
          <section className="tab-books">
            <div
              className={`dropzone ${isDragOver ? 'drag-over' : ''}`}
              onDragOver={handleDragOver}
              onDragLeave={handleDragLeave}
              onDrop={handleDrop}
            >
              <div className="dropzone-text">
                <h2>Turn any book or PDF into structured study notes.</h2>
                <p>
                  Drag and drop a PDF textbook or lecture notes here, or browse from your device.
                  Lumen will extract, summarize, and format a compact 2-column study booklet.
                </p>
              </div>
              <label className="upload">
                {uploading ? 'Processing upload…' : '＋ Browse PDF'}
                <input
                  type="file"
                  accept="application/pdf"
                  onChange={handleFileInput}
                  disabled={uploading}
                />
              </label>
            </div>

            {uploadError && <div className="error-banner">{uploadError}</div>}

            <h3>Uploaded Books & Processing Jobs</h3>
            <div className="cards">
              {docs.length > 0 ? (
                docs.map((d) => (
                  <div className="card" key={d.id}>
                    <div className="book-icon">▤</div>
                    <div className="card-main">
                      <div className="card-header">
                        <strong>{d.title}</strong>
                        <span className={`chip chip-${d.status}`}>{d.status}</span>
                      </div>
                      <small>
                        {d.source_type.toUpperCase()} • {d.page_count} pages •{' '}
                        {new Date(d.created_at).toLocaleDateString()}
                      </small>
                      {d.status === 'processing' && (
                        <div className="progress-section">
                          <div className="bar">
                            <span style={{ width: `${d.progress}%` }} />
                          </div>
                          <small className="progress-text">Progress: {d.progress}%</small>
                        </div>
                      )}
                      {d.warning && <small className="warning-text">⚠ {d.warning}</small>}
                      {d.status === 'failed' && (
                        <small className="error-text">Processing failed</small>
                      )}
                    </div>
                    {d.status === 'complete' && (
                      <div className="card-actions">
                        <button
                          type="button"
                          className="secondary small-button"
                          onClick={() => {
                            setSelectedNoteDocId(d.id);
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
                <div className="empty">
                  No sources added yet. Drop your first textbook PDF above to begin.
                </div>
              )}
            </div>
          </section>
        )}

        {/* Tab 2: Generated Notes (Interactive PDF Preview & Download) */}
        {tab === 'Generated Notes' && (
          <section className="tab-notes">
            {completedDocs.length > 0 ? (
              <div className="notes-view">
                <div className="notes-sidebar">
                  <h3>Completed Study Notes</h3>
                  <div className="doc-selector-list">
                    {completedDocs.map((doc) => (
                      <button
                        type="button"
                        key={doc.id}
                        className={`doc-selector-item ${selectedNoteDocId === doc.id ? 'active' : ''}`}
                        onClick={() => setSelectedNoteDocId(doc.id)}
                      >
                        <strong>{doc.title}</strong>
                        <small>{doc.page_count} source pages</small>
                      </button>
                    ))}
                  </div>
                </div>

                <div className="notes-viewer">
                  {selectedNoteDocId && (
                    <>
                      <div className="viewer-toolbar">
                        <span>
                          Viewing Study Booklet:{' '}
                          <strong>
                            {completedDocs.find((d) => d.id === selectedNoteDocId)?.title}
                          </strong>
                        </span>
                        <a
                          className="primary small-button"
                          href={`${API}/api/documents/${selectedNoteDocId}/notes.pdf`}
                          download
                          target="_blank"
                          rel="noreferrer"
                        >
                          Download PDF ↗
                        </a>
                      </div>
                      <iframe
                        className="pdf-preview-frame"
                        src={`${API}/api/documents/${selectedNoteDocId}/notes.pdf`}
                        title="Study Notes Preview"
                      />
                    </>
                  )}
                </div>
              </div>
            ) : (
              <div className="empty">
                <strong>No study notes generated yet</strong>
                <p>Upload a PDF in Books. Once processing finishes, your booklet will appear here.</p>
                <button type="button" className="primary" onClick={() => setTab('Books')}>
                  Go to Books
                </button>
              </div>
            )}
          </section>
        )}

        {/* Tab 3: Study Library (Complete Table View) */}
        {tab === 'Study Library' && (
          <section className="tab-library">
            <p className="eyebrow">ALL YOUR LOCAL SOURCES</p>
            <h2>Study Library</h2>
            <p className="intro">
              {docs.length} source{docs.length === 1 ? '' : 's'} indexed in your local library.
            </p>

            {docs.length > 0 ? (
              <table className="library-table">
                <thead>
                  <tr>
                    <th>Title</th>
                    <th>Status</th>
                    <th>Pages</th>
                    <th>Created</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {docs.map((doc) => (
                    <tr key={doc.id}>
                      <td className="doc-title-cell">
                        <strong>{doc.title}</strong>
                        {doc.warning && <small className="warning-text">⚠ {doc.warning}</small>}
                      </td>
                      <td>
                        <span className={`chip chip-${doc.status}`}>{doc.status}</span>
                      </td>
                      <td>{doc.page_count > 0 ? `${doc.page_count} pages` : '—'}</td>
                      <td>{new Date(doc.created_at).toLocaleDateString()}</td>
                      <td>
                        {doc.status === 'complete' ? (
                          <div className="table-actions">
                            <button
                              type="button"
                              className="link-button"
                              onClick={() => {
                                setSelectedNoteDocId(doc.id);
                                setTab('Generated Notes');
                              }}
                            >
                              Open Preview
                            </button>
                            <span>•</span>
                            <a
                              href={`${API}/api/documents/${doc.id}/notes.pdf`}
                              target="_blank"
                              rel="noreferrer"
                              className="link-button"
                            >
                              Download
                            </a>
                          </div>
                        ) : (
                          <span className="muted">{doc.status}</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <div className="empty">Your library is currently empty.</div>
            )}
          </section>
        )}

        {/* Tab 4: Ask AI (Semantic Search & Grounded Citations) */}
        {tab === 'Ask AI' && (
          <section className="tab-ask">
            <p className="eyebrow">GROUNDED IN YOUR LOCAL SOURCES</p>
            <h2>Ask Your Sources</h2>
            <p className="intro">
              Queries are answered strictly using retrieved material from your local documents.
              Every claim includes traceable page citations.
            </p>

            <div className="ask-controls">
              <label className="scope-select-label">
                Scope:
                <select
                  value={askDocId}
                  onChange={(e) => setAskDocId(e.target.value)}
                  className="scope-dropdown"
                >
                  <option value="all">Entire Library (All Documents)</option>
                  {completedDocs.map((doc) => (
                    <option key={doc.id} value={doc.id}>
                      {doc.title}
                    </option>
                  ))}
                </select>
              </label>

              <textarea
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="Ask anything covered in your notes (e.g., 'What are the core definitions and formulas explained in chapter 2?')..."
                rows={4}
              />

              <div className="ask-button-bar">
                <button
                  type="button"
                  className="primary"
                  onClick={handleAsk}
                  disabled={asking || !question.trim()}
                >
                  {asking ? 'Thinking locally…' : 'Ask Locally'}
                </button>
              </div>
            </div>

            {askError && <div className="error-banner">{askError}</div>}

            {answer && (
              <div className="answer-card">
                <div className="answer-header">
                  <h3>Answer</h3>
                  <span
                    className={`grounded-badge ${answer.grounded ? 'badge-grounded' : 'badge-unsupported'}`}
                  >
                    {answer.grounded ? '✓ Grounded in sources' : 'ℹ Unsupported'}
                  </span>
                </div>

                <div className="answer-body">{answer.answer}</div>

                {answer.citations.length > 0 && (
                  <div className="citations-list">
                    <strong>Page Citations:</strong>
                    <div className="citation-chips">
                      {answer.citations.map((cite, i) => (
                        <span key={i} className="citation-chip">
                          {cite}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {answer.sources.length > 0 && (
                  <div className="sources-breakdown">
                    <h4>Retrieved Evidence Sources</h4>
                    <div className="evidence-grid">
                      {answer.sources.map((src) => (
                        <div key={src.chunk_id} className="evidence-card">
                          <div className="evidence-head">
                            <span className="evidence-section">{src.section}</span>
                            <span className="evidence-page">Pages {src.pages}</span>
                          </div>
                          <small className="evidence-score">
                            Relevance: {(src.score * 100).toFixed(1)}%
                          </small>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </section>
        )}

        {/* Tab 5: YouTube Ingestion Placeholder */}
        {tab === 'YouTube' && (
          <section className="coming">
            {/* 
              TODO: Future module - fetch timestamped YouTube transcripts, extract key frames,
              and generate synchronized lecture study notes without cloud APIs.
            */}
            <div className="spark">▶</div>
            <h2>YouTube Video Ingestion (Coming Soon)</h2>
            <p>
              This local MVP focuses on textbook & lecture PDFs. The source abstraction layer is
              designed to support automated timestamped transcript fetching and video frame extraction.
            </p>
            <button type="button" className="disabled-control" disabled>
              Paste YouTube URL (Coming Soon)
            </button>
            <p className="muted">
              For now, download any lecture notes or transcripts as a PDF and upload them in the
              Books tab.
            </p>
          </section>
        )}
      </main>
    </div>
  );
}

const rootElement = document.getElementById('root');
if (rootElement) {
  createRoot(rootElement).render(<App />);
}
