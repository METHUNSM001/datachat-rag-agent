import { useCallback, useEffect, useState } from 'react';
import { api } from './api';
import FileUpload from './components/FileUpload';
import ChatWindow from './components/ChatWindow';

const SESSION_KEY = 'datachat_session_id';

export default function App() {
  const [sessionId, setSessionId] = useState('');
  const [files, setFiles] = useState([]);
  const [messages, setMessages] = useState([]);
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [toast, setToast] = useState('');
  const [serverOnline, setServerOnline] = useState(false);

  const notify = useCallback(message => {
    setToast(message);
    window.clearTimeout(notify.timer);
    notify.timer = window.setTimeout(() => setToast(''), 4200);
  }, []);

  const refreshFiles = useCallback(async id => {
    const data = await api.files(id);
    setFiles(data.files || []);
  }, []);

  useEffect(() => {
    let active = true;
    async function initialize() {
      try {
        const health = await api.health();
        if (active) setServerOnline(health.status === 'ok');
        let id = localStorage.getItem(SESSION_KEY);
        if (id) {
          try { await refreshFiles(id); }
          catch { id = ''; }
        }
        if (!id) {
          const created = await api.createSession();
          id = created.session_id;
          localStorage.setItem(SESSION_KEY, id);
          if (active) setFiles([]);
        }
        if (active) setSessionId(id);
      } catch (error) {
        if (active) notify(`Cannot connect to the backend: ${error.message}`);
      }
    }
    initialize();
    return () => { active = false; };
  }, [notify, refreshFiles]);

  async function upload(selectedFiles) {
    if (!sessionId) throw new Error('Session is still starting. Please try again.');
    setUploading(true);
    try {
      const result = await api.upload(selectedFiles, sessionId);
      await refreshFiles(sessionId);
      const failed = result.results.filter(item => item.status !== 'success');
      if (failed.length) notify(failed.map(item => `${item.file_name}: ${item.error}`).join(' · '));
      else notify(`${result.results.length} file(s) indexed successfully.`);
      return result;
    } finally { setUploading(false); }
  }

  async function deleteFile(name) {
    try {
      await api.deleteFile(name, sessionId);
      await refreshFiles(sessionId);
      notify(`${name} removed from your knowledge base.`);
    } catch (error) { notify(error.message); }
  }

  async function sendMessage(text) {
    if (!sessionId || loading) return;
    const userMessage = { id: crypto.randomUUID(), role: 'user', content: text };
    const prior = messages.slice(-12).map(item => ({ role: item.role, content: item.content }));
    setMessages(current => [...current, userMessage]);
    setLoading(true);
    try {
      const response = await api.chat(text, prior, sessionId);
      setMessages(current => [...current, { id: crypto.randomUUID(), role: 'assistant', content: response.reply,
        type: response.type, sources: response.sources || [] }]);
    } catch (error) {
      setMessages(current => [...current, { id: crypto.randomUUID(), role: 'assistant', type: 'clarification',
        content: `I couldn't complete that request. ${error.message}` }]);
      notify(error.message);
    } finally { setLoading(false); }
  }

  return <main className="app-shell">
    <header className="topbar"><a className="brand" href="#top"><span className="brand-mark">✳</span><span>data<span>chat</span></span><small>RAG AGENT</small></a>
      <div className="topbar-right"><span className={`connection-pill ${serverOnline ? 'connected' : ''}`}><i/>{serverOnline ? 'Backend connected' : 'Connecting…'}</span><div className="session-label">SESSION <b>{sessionId ? sessionId.slice(0, 8).toUpperCase() : '—'}</b></div></div>
    </header>
    <div className="intro"><div><span className="eyebrow">RETRIEVAL-AUGMENTED GENERATION</span><h1>Make your data <em>conversational.</em></h1><p>Upload your files. Ask better questions. Get answers backed by your own sources.</p></div><div className="intro-tag"><span>✦</span> Grounded in your files</div></div>
    <div className="workspace"><FileUpload onUpload={upload} files={files} onDelete={deleteFile} busy={uploading || !sessionId}/><ChatWindow messages={messages} onSend={sendMessage} loading={loading} hasFiles={files.length > 0}/></div>
    <footer className="footer"><span>DATACHAT RAG AGENT</span><span>Private session · Source-grounded responses</span></footer>
    {toast && <div className="toast" role="status"><span>!</span>{toast}<button onClick={() => setToast('')}>×</button></div>}
  </main>;
}
