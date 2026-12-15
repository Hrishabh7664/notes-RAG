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

interface ChatMessage {
  role: 'user' | 'assistant';
  content: string;
  sources?: SourceCitation[];
  grounded?: boolean;
}

interface YouTubeJob {
  job_id: string;
  status: 'queued' | 'processing' | 'complete' | 'failed';
  progress: number;
  message: string;
  title?: string | null;
  video_id?: string | null;
  duration?: number | null;
  caption_language?: string | null;
  transcript_chars?: number | null;
  transcript_words?: number | null;
  summary_words?: number | null;
  compression_factor?: number | null;
  summary?: string | null;
}

interface HealthInfo {
  status: string;
  local: boolean;
  model: string;
  ollama_online: boolean;
  embeddings_ready: boolean;
}

interface LocalModel {
  name: string;
  size: number | null;
  vision?: boolean;
}

interface LocalModelsInfo {
  current_model: string;
  models: LocalModel[];
}

function App() {
  const [tab, setTab] = useState<Tab>('Books');
  const [docs, setDocs] = useState<DocSummary[]>([]);
  const [selectedDocId, setSelectedDocId] = useState<string>('');
  const [previewDocId, setPreviewDocId] = useState<string>('');
  const [previewPage, setPreviewPage] = useState<number>(1);
  const [question, setQuestion] = useState<string>('');
  const [askTargetDocId, setAskTargetDocId] = useState<string>('all');
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([]);
  const [askBusy, setAskBusy] = useState<boolean>(false);
  const [busy, setBusy] = useState<boolean>(false);
  const [uploadError, setUploadError] = useState<string>('');
  const [uploadStatus, setUploadStatus] = useState<string>('');
  const [isDragging, setIsDragging] = useState<boolean>(false);
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [availableModels, setAvailableModels] = useState<LocalModel[]>([]);
  const [modelBusy, setModelBusy] = useState<boolean>(false);
  const [modelError, setModelError] = useState<string>('');
  const [youtubeUrl, setYoutubeUrl] = useState<string>('');
  const [youtubeJob, setYoutubeJob] = useState<YouTubeJob | null>(null);
  const [youtubeBusy, setYoutubeBusy] = useState<boolean>(false);
  const [youtubeError, setYoutubeError] = useState<string>('');
  const chatEndRef = useRef<HTMLDivElement>(null);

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

  const loadModels = useCallback(async () => {
    try {
      const res = await fetch(`${API}/api/models`);
      if (res.ok) {
        const data: LocalModelsInfo = await res.json();
        setAvailableModels(data.models);
      }
    } catch {
      setAvailableModels([]);
    }
  }, []);

  useEffect(() => {
    loadDocs();
    checkHealth();
    loadModels();
    const healthInterval = window.setInterval(checkHealth, 15000);
    const modelsInterval = window.setInterval(loadModels, 30000);
    return () => {
      window.clearInterval(healthInterval);
      window.clearInterval(modelsInterval);
    };
  }, [loadDocs, checkHealth, loadModels]);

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

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [chatMessages, askBusy]);

  useEffect(() => {
    if (!youtubeJob || youtubeJob.status === 'complete' || youtubeJob.status === 'failed') return;
    let cancelled = false;
    let timer = 0;
    const poll = async () => {
      try {
        const res = await fetch(`${API}/api/youtube/${youtubeJob.job_id}`);
        if (res.ok && !cancelled) {
          const data: YouTubeJob = await res.json();
          setYoutubeJob(data);
          if (data.status === 'queued' || data.status === 'processing') {
            timer = window.setTimeout(poll, 1400);
          }
        }
      } catch {
        if (!cancelled) timer = window.setTimeout(poll, 2500);
      }
    };
    timer = window.setTimeout(poll, 900);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [youtubeJob?.job_id, youtubeJob?.status]);

  // Set default preview doc
  useEffect(() => {
    if (completedDocs.length > 0 && !previewDocId) {
      setPreviewDocId(completedDocs[0].id);
    }
  }, [completedDocs, previewDocId]);

  // File upload handler
  const handleFileUpload = async (selection: File[] | FileList) => {
    const files = Array.from(selection);
    if (!files.length || busy) return;
    const pdfFiles = files.filter((file) => file.name.toLowerCase().endsWith('.pdf'));
    const failures = files
      .filter((file) => !file.name.toLowerCase().endsWith('.pdf'))
      .map((file) => `${file.name}: only PDF files are supported.`);
    if (!pdfFiles.length) {
      setUploadError(failures.join('\n'));
      setUploadStatus('');
      return;
    }

    setBusy(true);
    setUploadError('');
    setUploadStatus('');
    let uploaded = 0;
    try {
      for (const [index, file] of pdfFiles.entries()) {
        setUploadStatus(`Uploading ${index + 1} of ${pdfFiles.length}: ${file.name}`);
        const fd = new FormData();
        fd.append('file', file);
        try {
          const res = await fetch(`${API}/api/documents/upload`, {
            method: 'POST',
            body: fd,
          });
          if (!res.ok) {
            const err = await res.json().catch(() => ({ detail: 'Upload failed.' }));
            failures.push(`${file.name}: ${err.detail || 'upload failed.'}`);
          } else {
            uploaded += 1;
          }
        } catch {
          failures.push(`${file.name}: could not reach the backend.`);
        }
      }
      await loadDocs();
      setUploadStatus(
        uploaded
          ? `${uploaded} PDF${uploaded === 1 ? '' : 's'} added. Processing has started in the background.`
          : '',
      );
      setUploadError(failures.join('\n'));
    } finally {
      setBusy(false);
    }
  };

  const onFileInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? []);
    if (files.length) void handleFileUpload(files);
    e.target.value = '';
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
    const files = Array.from(e.dataTransfer.files);
    if (files.length) void handleFileUpload(files);
  };

  // Ask AI handler
  const handleAsk = async () => {
    const currentQuestion = question.trim();
    if (!currentQuestion || askBusy) return;
    setAskBusy(true);
    setQuestion('');
    setChatMessages((current) => [...current, { role: 'user', content: currentQuestion }]);

    const payload = {
      question: currentQuestion,
      document_id: askTargetDocId === 'all' ? null : askTargetDocId,
      history: chatMessages.slice(-8).map(({ role, content }) => ({ role, content })),
    };

    try {
      const res = await fetch(`${API}/api/ask`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (res.ok) {
        const data: AskResponse = await res.json();
        setChatMessages((current) => [
          ...current,
          { role: 'assistant', content: data.answer, sources: data.sources, grounded: data.grounded },
        ]);
      } else {
        const err = await res.json().catch(() => ({ detail: 'Query failed' }));
        setChatMessages((current) => [
          ...current,
          { role: 'assistant', content: err.detail || 'Failed to generate an answer.', grounded: false },
        ]);
      }
    } catch {
      setChatMessages((current) => [
        ...current,
        { role: 'assistant', content: 'Could not reach the local study assistant. Check that the backend is running.', grounded: false },
      ]);
    } finally {
      setAskBusy(false);
    }
  };

  const handleYoutubeSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!youtubeUrl.trim() || youtubeBusy) return;
    setYoutubeBusy(true);
    setYoutubeError('');
    setYoutubeJob(null);
    try {
      const res = await fetch(`${API}/api/youtube`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url: youtubeUrl.trim() }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || 'Could not start caption download.');
      setYoutubeJob(data as YouTubeJob);
    } catch (error) {
      setYoutubeError(error instanceof Error ? error.message : 'Could not start lecture processing.');
    } finally {
      setYoutubeBusy(false);
    }
  };

  const handleModelChange = async (model: string) => {
    if (!model || model === health?.model || modelBusy) return;
    setModelBusy(true);
    setModelError('');
    try {
      const res = await fetch(`${API}/api/models/active`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || 'Could not switch the local model.');
      const selected: LocalModelsInfo = data;
      setAvailableModels(selected.models);
      setHealth((current) => current ? { ...current, model: selected.current_model } : current);
    } catch (error) {
      setModelError(error instanceof Error ? error.message : 'Could not switch the local model.');
    } finally {
      setModelBusy(false);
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
            <div className="model-picker">
              <label htmlFor="local-model-select">Local model</label>
              <select
                id="local-model-select"
                aria-label="Choose a local text model"
                value={health?.model ?? ''}
                onChange={(event) => void handleModelChange(event.target.value)}
                disabled={!health?.ollama_online || modelBusy || !availableModels.length}
                title={modelError || 'Vision models can interpret diagrams and images in uploaded PDFs'}
              >
                {health?.model && !availableModels.some((model) => model.name === health.model) && (
                  <option value={health.model}>{health.model} (unavailable)</option>
                )}
                {!availableModels.length && <option value={health?.model ?? ''}>No local models found</option>}
                {availableModels.map((model) => (
                  <option key={model.name} value={model.name}>
                    {model.name}{model.vision ? ' (Vision)' : ''}{model.size ? ` · ${(model.size / 1024 ** 3).toFixed(1)} GB` : ''}
                  </option>
                ))}
              </select>
              <small className="model-picker-message">Vision models can describe PDF figures in your notes.</small>
              {modelBusy && <small className="model-picker-message">Switching model…</small>}
              {modelError && <small className="model-picker-error" role="alert">{modelError}</small>}
            </div>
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
                  Drag and drop one or more PDFs here, or browse multiple files. Lumen will extract page boundaries,
                  generate structured summaries, create search embeddings, and compile a 2-column A4 study booklet.
                </p>
                <label className="upload">
                  {busy ? 'Uploading…' : '＋ Browse PDFs'}
                  <input type="file" accept="application/pdf,.pdf" multiple onChange={onFileInputChange} disabled={busy} />
                </label>
                {uploadStatus && <p className="upload-status" role="status">{uploadStatus}</p>}
              </div>
            </div>

            {uploadError && <div className="alert error upload-errors">{uploadError}</div>}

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

        {/* Tab 4: Ask AI chat */}
        {tab === 'Ask AI' && (
          <section className="ask-section">
            <div className="chat-heading">
              <div>
                <p className="eyebrow">GROUNDED IN YOUR STUDY LIBRARY</p>
                <h2>Ask AI</h2>
                <p>Ask questions and follow up. Answers use completed documents and include page sources.</p>
              </div>
              <button className="secondary" onClick={() => { setChatMessages([]); setQuestion(''); }} disabled={askBusy}>New chat</button>
            </div>
            <div className="ask-filter-row">
              <label htmlFor="ask-scope-select">Chat with</label>
              <select
                id="ask-scope-select"
                value={askTargetDocId}
                onChange={(event) => { setAskTargetDocId(event.target.value); setChatMessages([]); }}
                className="scope-select"
                disabled={askBusy}
              >
                <option value="all">All completed documents ({completedDocs.length})</option>
                {completedDocs.map((doc) => <option key={doc.id} value={doc.id}>{doc.title}</option>)}
              </select>
            </div>
            <div className="chat-thread" aria-live="polite">
              {chatMessages.length === 0 && !askBusy && (
                <div className="chat-welcome">
                  <span className="chat-mark">✦</span>
                  <h3>Your study assistant is ready</h3>
                  <p>Ask for an explanation, a comparison, or a quick review of your uploaded notes.</p>
                  {completedDocs.length ? (
                    <div className="prompt-suggestions">
                      <button onClick={() => setQuestion('Summarize the main ideas in my documents.')}>Summarize the main ideas</button>
                      <button onClick={() => setQuestion('Explain a key concept step by step.')}>Explain a key concept</button>
                    </div>
                  ) : <button className="secondary" onClick={() => setTab('Books')}>Upload a document</button>}
                </div>
              )}
              {chatMessages.map((message, index) => (
                <div className={`chat-message-row ${message.role}`} key={`${index}-${message.role}`}>
                  <div className="chat-avatar">{message.role === 'assistant' ? '✦' : 'Y'}</div>
                  <article className={`chat-message ${message.role}`}>
                    {message.role === 'assistant' && <div className="message-meta"><strong>Lumen AI</strong>{message.grounded && <span className="grounded-label">Based on your sources</span>}</div>}
                    <div className="answer-text">{message.content}</div>
                    {!!message.sources?.length && (
                      <div className="sources-block">
                        <strong>Sources</strong>
                        <div className="citation-chips">
                          {message.sources.map((source, sourceIndex) => (
                            <button key={`${source.chunk_id}-${sourceIndex}`} className="citation-chip" onClick={() => openPdfAtPage(source.document_id, source.page_start)} title={`Open study booklet at page ${source.page_start}`}>
                              {source.section} · Pages {source.pages}
                            </button>
                          ))}
                        </div>
                      </div>
                    )}
                  </article>
                </div>
              ))}
              {askBusy && <div className="chat-message-row assistant"><div className="chat-avatar">✦</div><div className="chat-message assistant typing-indicator">Searching your sources and writing a grounded answer…</div></div>}
              <div ref={chatEndRef} />
            </div>
            <form className="chat-composer" onSubmit={(event) => { event.preventDefault(); void handleAsk(); }}>
              <textarea
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
                onKeyDown={(event) => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); void handleAsk(); } }}
                placeholder={completedDocs.length ? 'Ask a question about your documents…' : 'Upload and process a document to start asking questions'}
                rows={2}
                disabled={!completedDocs.length || askBusy}
              />
              <button className="primary" type="submit" disabled={askBusy || !question.trim() || !completedDocs.length}>{askBusy ? 'Thinking…' : 'Send'}</button>
              <small>Answers are generated locally from the selected documents. Press Enter to send · Shift+Enter for a new line.</small>
            </form>
          </section>
        )}

        {/* Tab 5: YouTube caption ingestion */}
        {tab === 'YouTube' && (
          <section className="youtube-section">
            <div className="youtube-hero">
              <p className="eyebrow">LECTURE TRANSCRIPTS · STUDY NOTES</p>
              <h2>Turn a YouTube lecture into study notes.</h2>
              <p>Download available English captions, then let your local model organize them into a timestamped study guide. Video audio is not downloaded.</p>
              <form className="youtube-form" onSubmit={handleYoutubeSubmit}>
                <label className="sr-only" htmlFor="youtube-url">YouTube video URL</label>
                <input id="youtube-url" type="url" value={youtubeUrl} onChange={(event) => setYoutubeUrl(event.target.value)} placeholder="Paste a YouTube video link" required />
                <button className="primary" type="submit" disabled={youtubeBusy || !!youtubeJob && ['queued', 'processing'].includes(youtubeJob.status)}>
                  {youtubeBusy ? 'Starting…' : 'Get lecture notes'}
                </button>
              </form>
              {youtubeError && <div className="alert error">{youtubeError}</div>}
            </div>
            {youtubeJob && ['queued', 'processing'].includes(youtubeJob.status) && (
              <div className="youtube-progress card">
                <div className="card-header-row"><strong>{youtubeJob.message}</strong><span>{youtubeJob.progress}%</span></div>
                <div className="bar"><span style={{ width: `${youtubeJob.progress}%` }} /></div>
                <small>Captions are being processed locally. This can take a few minutes for a long lecture.</small>
              </div>
            )}
            {youtubeJob?.status === 'failed' && <div className="alert error youtube-result-error">{youtubeJob.message}<p>Try a public video with English captions enabled.</p></div>}
            {youtubeJob?.status === 'complete' && (
              <article className="youtube-summary">
                <div className="youtube-summary-header">
                  <div>
                    <p className="eyebrow">LECTURE STUDY GUIDE</p>
                    <h2>{youtubeJob.title}</h2>
                    <p className="youtube-meta">
                      {youtubeJob.caption_language?.toUpperCase()} captions · {youtubeJob.transcript_words?.toLocaleString()} source words · {youtubeJob.summary_words?.toLocaleString()} study-note words · {youtubeJob.compression_factor?.toFixed(1)}× reduction
                      {youtubeJob.duration ? ` · ${Math.floor(youtubeJob.duration / 60)} min` : ''}
                    </p>
                  </div>
                  {youtubeJob.video_id && <a className="secondary" href={`https://www.youtube.com/watch?v=${youtubeJob.video_id}`} target="_blank" rel="noreferrer">Open video ↗</a>}
                </div>
                <div className="youtube-summary-text">{youtubeJob.summary}</div>
              </article>
            )}
          </section>
        )}

      </main>
    </div>
  );
}

createRoot(document.getElementById('root')!).render(<App />);
