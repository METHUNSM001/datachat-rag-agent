import { useState } from 'react';

function renderMessageText(content) {
  return content.split(/(\*\*[^*\n]+\*\*)/g).map((part, index) => {
    if (part.startsWith('**') && part.endsWith('**')) {
      return <strong key={index}>{part.slice(2, -2)}</strong>;
    }
    return part;
  });
}

export default function MessageBubble({ message, onSuggestedQuestion }) {
  const [sourcesOpen, setSourcesOpen] = useState(false);
  const isUser = message.role === 'user';
  const suggestions = message.type === 'clarification'
    ? (message.content.match(/^[•*-]\s+(.+)$/gm) || []).map(line => line.replace(/^[•*-]\s+/, '')) : [];
  return <div className={`message-row ${isUser ? 'user-row' : 'assistant-row'}`}>
    {!isUser && <div className="avatar assistant-avatar">✳</div>}
    <div className={`message-content ${isUser ? 'user-content' : ''}`}>
      <div className={`bubble ${isUser ? 'user-bubble' : message.type === 'clarification' ? 'clarification-bubble' : 'assistant-bubble'}`}>
        {!isUser && <div className="bubble-label">{message.type === 'clarification' ? 'DATA SCOPE' : 'DATACHAT'}</div>}
        <div className="message-text">{renderMessageText(message.content.split('\n').filter(line => !/^[•*-]\s+/.test(line)).join('\n'))}</div>
        {suggestions.length > 0 && <div className="suggestion-list">{suggestions.map(question => <button key={question} onClick={() => onSuggestedQuestion(question)}>{question}<span>↗</span></button>)}</div>}
      </div>
      {message.sources?.length > 0 && <div className="sources-wrap">
        <button className="sources-toggle" onClick={() => setSourcesOpen(open => !open)}>{sourcesOpen ? 'Hide' : 'Show'} sources <span>{message.sources.length}</span><b>{sourcesOpen ? '−' : '+'}</b></button>
        {sourcesOpen && <div className="sources-list">{message.sources.map((source, index) => <div key={`${source.file_name}-${source.location}-${index}`}><span className="source-dot"/><span><strong>{source.file_name}</strong><small>{source.location} · match {Math.round(source.similarity * 100)}%</small></span></div>)}</div>}
      </div>}
    </div>
    {isUser && <div className="avatar user-avatar">Y</div>}
  </div>;
}
