import React, {useEffect, useMemo, useState} from 'react';
import {createRoot} from 'react-dom/client';
import './style.css';

const API = 'http://localhost:8000';
type Doc = {id:number; title:string; status:string; progress:number; source_type:string};
type Tab = 'Books' | 'YouTube' | 'Generated Notes' | 'Study Library' | 'Ask AI';

function App(){
  const [tab,setTab] = useState<Tab>('Books');
  const [docs,setDocs] = useState<Doc[]>([]);
  const [question,setQuestion] = useState('');
  const [answer,setAnswer] = useState<any>(null);
  const [busy,setBusy] = useState(false);
  const [uploadError,setUploadError] = useState('');

  const load = () => fetch(`${API}/api/documents`).then(r=>r.json()).then(setDocs).catch(()=>{});
  useEffect(()=>{ load(); const timer=setInterval(load,3000); return()=>clearInterval(timer); },[]);
  const completed = useMemo(()=>docs.filter(d=>d.status === 'complete'), [docs]);

  async function upload(e:React.ChangeEvent<HTMLInputElement>){
    const file=e.target.files?.[0]; if(!file) return;
    setBusy(true); setUploadError('');
    const fd=new FormData(); fd.append('file',file);
    const response=await fetch(`${API}/api/documents/upload`,{method:'POST',body:fd});
    if(!response.ok) setUploadError('Upload failed. Please choose a PDF and try again.');
    setBusy(false); load(); e.target.value='';
  }

  async function ask(){
    if(!question.trim()) return;
    setBusy(true); setAnswer(null);
    const response=await fetch(`${API}/api/ask`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question})});
    setAnswer(await response.json()); setBusy(false);
  }

  const nav = (name:Tab, icon:string) => <button className={tab===name?'nav active':'nav'} onClick={()=>setTab(name)} key={name}><span className="nav-icon">{icon}</span><span>{name}</span></button>;
  return <div className="app">
    <aside><div className="brand"><span>✦</span> Lumen Study</div><p className="privacy">LOCAL-FIRST · PRIVATE</p>
      {nav('Books','▣')}{nav('YouTube','▶')}{nav('Generated Notes','▤')}{nav('Study Library','▥')}{nav('Ask AI','⌕')}
      <div className="side-foot">Your sources, embeddings and chats stay on this device.</div>
    </aside>
    <main><header><div><div className="eyebrow">PERSONAL KNOWLEDGE WORKSPACE</div><h1>{tab}</h1></div><div className="status"><i/> Ollama connected locally</div></header>
      {tab==='Books' && <section><div className="hero"><div><h2>Turn a book into a better way to learn.</h2><p>Upload a PDF and Lumen will extract, compress and design grounded study notes on your machine.</p></div><label className="upload">{busy?'Processing…':'＋ Upload PDF'}<input type="file" accept="application/pdf" onChange={upload}/></label></div>{uploadError&&<p className="error">{uploadError}</p>}<h3>Recent sources</h3><div className="cards">{docs.length?docs.map(d=><div className="card" key={d.id}><div className="book-icon">▤</div><div className="card-main"><strong>{d.title}</strong><small>{d.source_type.toUpperCase()} · {d.status}</small><div className="bar"><span style={{width:`${d.progress}%`}}/></div>{d.status==='processing'&&<small>Generating notes… {d.progress}%</small>}{d.status==='failed'&&<small className="error">Processing failed</small>}</div>{d.status==='complete'&&<a href={`${API}/api/documents/${d.id}/notes.pdf`} target="_blank" rel="noreferrer">Download PDF ↗</a>}</div>):<div className="empty">No sources yet. Upload your first textbook to begin.</div>}</div></section>}
      {tab==='Generated Notes' && <section><p className="eyebrow">READY TO REVIEW</p><h2>Your generated notes</h2><p className="intro">Open or download the study books created from your completed PDFs.</p><div className="cards">{completed.length?completed.map(d=><div className="card note-card" key={d.id}><div className="book-icon">▤</div><div className="card-main"><strong>{d.title}</strong><small>Generated study notes · 100% complete</small></div><a className="primary small-button" href={`${API}/api/documents/${d.id}/notes.pdf`} target="_blank" rel="noreferrer">Open notes</a></div>):<div className="empty"><strong>No notes yet</strong><p>Upload a PDF in Books. When processing finishes, your notes will appear here.</p><button className="primary" onClick={()=>setTab('Books')}>Go to Books</button></div>}</div></section>}
      {tab==='YouTube' && <section className="coming"><div className="spark">▶</div><h2>YouTube ingestion is coming soon</h2><p>This MVP supports local PDF books. Transcript fetching and timestamped YouTube notes have not been connected yet.</p><button className="disabled-control" disabled>Paste a YouTube link (not available yet)</button><p className="muted">For now, download the transcript or PDF and add it from Books.</p></section>}
      {tab==='Study Library' && <section><p className="eyebrow">ALL YOUR SOURCES</p><h2>Study library</h2><p className="intro">{docs.length} source{docs.length===1?'':'s'} in your local library.</p><div className="cards">{docs.length?docs.map(d=><div className="card" key={d.id}><div className="book-icon">▤</div><div className="card-main"><strong>{d.title}</strong><small>{d.status} · {d.progress}% complete</small></div>{d.status==='complete'&&<a href={`${API}/api/documents/${d.id}/notes.pdf`} target="_blank" rel="noreferrer">Open notes</a>}</div>):<div className="empty">Your library is empty.</div>}</div></section>}
      {tab==='Ask AI' && <section className="ask"><p className="eyebrow">GROUNDED IN YOUR LOCAL LIBRARY</p><h2>Ask your sources</h2><p>Answers are generated by your local model and include the pages used as evidence.</p><textarea value={question} onChange={e=>setQuestion(e.target.value)} placeholder="What is the relationship between…?"/><button className="primary" onClick={ask}>{busy?'Thinking…':'Ask locally'}</button>{answer&&<div className="answer"><h3>Answer</h3><p>{answer.answer}</p><small>Sources: {answer.sources?.map((s:any)=>`pages ${s.pages}`).join(' · ')}</small></div>}</section>}
    </main>
  </div>;
}
createRoot(document.getElementById('root')!).render(<App/>);
