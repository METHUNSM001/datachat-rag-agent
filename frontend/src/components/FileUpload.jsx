import { useRef, useState } from 'react';

const ACCEPTED = '.csv,.pdf,.txt,.md,.xlsx';

export default function FileUpload({ onUpload, files, onDelete, busy }) {
  const inputRef = useRef(null);
  const [dragging, setDragging] = useState(false);
  const [statuses, setStatuses] = useState([]);
  const [deleting, setDeleting] = useState('');

  async function handleFiles(fileList) {
    const selected = Array.from(fileList || []);
    if (!selected.length) return;
    const valid = selected.filter(file => ACCEPTED.split(',').some(ext => file.name.toLowerCase().endsWith(ext)));
    const invalid = selected.filter(file => !valid.includes(file));
    setStatuses([...invalid.map(file => ({ name: file.name, status: 'Unsupported type', error: true })),
      ...valid.map(file => ({ name: file.name, status: 'Queued…' }))]);
    if (valid.length) {
      try {
        const result = await onUpload(valid);
        setStatuses(result.results.map(item => ({ name: item.file_name, status: item.status === 'success' ? `Indexed · ${item.chunks} chunks` : item.error, error: item.status !== 'success' })));
      } catch (error) {
        setStatuses(valid.map(file => ({ name: file.name, status: error.message, error: true })));
      }
    }
    if (inputRef.current) inputRef.current.value = '';
  }

  async function remove(name) {
    setDeleting(name);
    try { await onDelete(name); } finally { setDeleting(''); }
  }

  return <section className="panel files-panel">
    <div className="panel-heading"><div><span className="eyebrow">YOUR KNOWLEDGE BASE</span><h2>Documents</h2></div><span className="count-pill">{files.length} files</span></div>
    <div className={`dropzone ${dragging ? 'dragging' : ''} ${busy ? 'is-busy' : ''}`}
      onDragOver={event => { event.preventDefault(); setDragging(true); }}
      onDragLeave={() => setDragging(false)}
      onDrop={event => { event.preventDefault(); setDragging(false); handleFiles(event.dataTransfer.files); }}>
      <div className="upload-icon">↑</div>
      <strong>Drop files to upload</strong><span>or choose from your device</span>
      <button className="button button-secondary" type="button" disabled={busy} onClick={() => inputRef.current?.click()}>Browse files</button>
      <input ref={inputRef} type="file" accept={ACCEPTED} multiple hidden onChange={event => handleFiles(event.target.files)} />
      <small>CSV, PDF, TXT, MD, XLSX · up to 20 MB each</small>
    </div>
    {statuses.length > 0 && <div className="upload-status-list" aria-live="polite">{statuses.map((item, index) => <div className="status-row" key={`${item.name}-${index}`}><span className="file-mini">{item.name.split('.').pop().toUpperCase()}</span><span className="status-name">{item.name}</span><span className={item.error ? 'status-error' : 'status-ok'}>{item.status}</span></div>)}</div>}
    <div className="file-list-heading"><h3>Uploaded files</h3><span>{files.length}</span></div>
    {files.length === 0 ? <div className="empty-files"><div className="empty-file-icon">▤</div><p>Your files will appear here.</p><small>Upload documents to start asking questions.</small></div> :
      <div className="file-list">{files.map(file => <article className="file-card" key={file.file_name}>
        <div className="file-card-top"><span className={`file-type type-${file.file_type}`}>{file.file_type.toUpperCase()}</span><div className="file-meta"><strong title={file.file_name}>{file.file_name}</strong><small>{file.chunks} searchable chunks</small></div>
          <button className="icon-button delete-button" title={`Delete ${file.file_name}`} disabled={deleting === file.file_name} onClick={() => remove(file.file_name)}>×</button></div>
        {file.columns?.length > 0 && <div className="column-chips">{file.columns.map(column => <span key={column}>{column}</span>)}</div>}
      </article>)}</div>}
  </section>;
}
