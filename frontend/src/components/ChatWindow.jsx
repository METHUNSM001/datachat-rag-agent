import { useEffect, useRef, useState } from 'react';
import MessageBubble from './MessageBubble';

export default function ChatWindow({ messages, onSend, loading, hasFiles }) {
  const [draft, setDraft] = useState('');
  const bottomRef = useRef(null);
  const inputRef = useRef(null);
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, loading]);

  function send(value = draft) {
    const text = value.trim();
    if (!text || loading) return;
    setDraft('');
    onSend(text);
  }

  return <section className="panel chat-panel">
    <div className="chat-header"><div><span className="eyebrow">YOUR PRIVATE DATA ASSISTANT</span><h2>Ask your data</h2></div><div className="online-indicator"><span/> AI ready</div></div>
    <div className="chat-scroll">
      {messages.length === 0 && <div className="welcome-state"><div className="welcome-orb">✳</div><span className="eyebrow">WELCOME TO DATACHAT</span><h3>Your files, ready for a conversation.</h3><p>Upload your documents, then ask questions. Answers are grounded in your files, with sources you can verify.</p>
        <div className="prompt-examples">{(hasFiles ? ['Summarize the uploaded files', 'What are the key topics?', 'What data can I explore?'] : ['Upload a CSV to explore its data', 'Add a PDF to ask questions', 'Your files stay in this session']).map(item => <button key={item} disabled={!hasFiles} onClick={() => send(item)}>{item}<span>↗</span></button>)}</div></div>}
      {messages.map((message, index) => <MessageBubble key={message.id || index} message={message} onSuggestedQuestion={send} />)}
      {loading && <div className="message-row assistant-row"><div className="avatar assistant-avatar">✳</div><div className="typing-bubble"><span/><span/><span/><small>Searching your files…</small></div></div>}
      <div ref={bottomRef}/>
    </div>
    <div className="composer-wrap"><form className="composer" onSubmit={event => { event.preventDefault(); send(); }}>
      <textarea ref={inputRef} rows="1" value={draft} disabled={loading} placeholder={hasFiles ? 'Ask a question about your uploaded data…' : 'Upload a file to start chatting…'}
        onChange={event => setDraft(event.target.value)} onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); send(); } }} />
      <button type="submit" className="send-button" disabled={!draft.trim() || loading || !hasFiles} aria-label="Send message">↑</button>
    </form><div className="composer-note"><span>↵ Enter to send · Shift + Enter for a new line</span><span>Answers use uploaded files only</span></div></div>
  </section>;
}
