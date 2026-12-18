# DataChat RAG Agent

A complete document-grounded chat application. Upload CSV, PDF, TXT, Markdown, XLSX, or DOCX files, index their contents in persistent ChromaDB, and ask questions answered from the uploaded material using Gemini. The backend refuses low-relevance questions and suggests questions grounded in the uploaded files.

## Features

- Flask REST API with per-session upload collections.
- Gemini embeddings and Gemini function-calling agent through `google-genai`.
- Persistent ChromaDB storage in `backend/chroma_db`.
- PDF page-aware parsing; UTF-8 text with fallback; CSV/XLSX schema and 20-row batches; optional DOCX parsing.
- Safe filtered table lookups and pandas statistics (`sum`, `mean`, `min`, `max`, `count`, `median`, `unique`, `groupby`). No model-generated Python is executed.
- Source references, relevance threshold, follow-up suggestions, and six-turn chat history.
- React + Vite UI with drag-and-drop uploads, file deletion, CSV column chips, source accordion, clarification suggestions, and responsive layout.

## Requirements

- Python 3.11 or newer
- Node.js 20 or newer and npm
- A Google AI Studio API key: https://aistudio.google.com/app/apikey

## Project structure

```text
DataChat-RAG-Agent/
├── backend/
│   ├── app.py
│   ├── config.py
│   ├── .env.example
│   ├── requirements.txt
│   ├── services/
│   │   ├── agent.py
│   │   ├── chunker.py
│   │   ├── embedder.py
│   │   ├── parser.py
│   │   ├── tools.py
│   │   └── vector_store.py
│   ├── uploads/
│   └── chroma_db/
├── frontend/
│   ├── index.html
│   ├── package.json
│   ├── vite.config.js
│   └── src/
│       ├── App.jsx
│       ├── api.js
│       ├── main.jsx
│       ├── styles.css
│       └── components/
│           ├── ChatWindow.jsx
│           ├── FileUpload.jsx
│           └── MessageBubble.jsx
└── tests/
    ├── sample.csv
    ├── sample.txt
    ├── example_questions.md
    └── test_core.py
```

## Configuration

1. Open a terminal in the `backend` directory.
2. Copy `.env.example` to `.env`.
3. Set `GEMINI_API_KEY` to your Google AI Studio key.
4. Adjust `LLM_MODEL`, `EMB_MODEL`, `SIM_THRESHOLD`, and `MAX_FILE_MB` if required. Model names are read from `.env`; they are not hardcoded in application logic.

Example `backend/.env`:

```dotenv
GEMINI_API_KEY=your_real_api_key
LLM_MODEL=gemini-3.5-flash-lite
EMB_MODEL=gemini-embedding-001
SIM_THRESHOLD=0.35
MAX_FILE_MB=20
```

Do not commit `.env`. The frontend never receives the Gemini key.

## Run on Windows

### Backend

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env and add your Gemini API key
python app.py
```

If PowerShell blocks activation, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` in that terminal and activate again.

### Frontend (new terminal)

```powershell
cd frontend
Copy-Item .env.example .env
npm install
npm run dev
```

Open http://localhost:5173.

## Run on macOS / Linux

### Backend

```bash
cd backend
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env and add your Gemini API key
python app.py
```

### Frontend (new terminal)

```bash
cd frontend
cp .env.example .env
npm install
npm run dev
```

Open http://localhost:5173.

## Deploy a free demo

The frontend can be deployed to Vercel, with the Flask API on Render's free web-service plan:

1. In Render, create a Blueprint from this repository and use the root `render.yaml`. Set `GEMINI_API_KEY` in the Render service's environment settings using the replacement key. Do not put this key in Vercel or commit it to GitHub.
2. After the Render service is live, copy its HTTPS URL and verify that `<URL>/api/health` responds.
3. In Vercel, import this repository as a separate project and set its root directory to `frontend`.
4. Add `VITE_API_URL` in the Vercel project's environment variables, using the Render service URL (without a trailing slash), then redeploy.

The Render free service can sleep when idle and uses an ephemeral filesystem. Uploaded files and Chroma vectors may be lost after a restart or redeploy, and in-memory sessions are not durable. This setup is for demos; use persistent hosting and storage for production. Gemini API quotas or charges are separate from hosting.

## API

All session-scoped endpoints except health require the `X-Session-Id` header. Create a session first.

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/health` | Backend health and Gemini configuration status |
| `POST` | `/api/session` | Create a session and return `session_id` |
| `POST` | `/api/upload` | Upload multipart files using field `files` |
| `GET` | `/api/files` | List files and tabular columns |
| `DELETE` | `/api/files/<name>` | Delete a file and its vectors |
| `POST` | `/api/chat` | Chat with `{ "message": "...", "history": [] }` |

Chat response shape:

```json
{
  "reply": "Grounded response with [sample.txt, chunk 1] citation.",
  "sources": [
    { "file_name": "sample.txt", "location": "chunk 1", "similarity": 0.71 }
  ],
  "type": "answer"
}
```

A relevance rejection returns `type: "clarification"` and 2–3 file-specific suggested questions.

## Test with the sample files

1. Start the backend and frontend.
2. Upload `tests/sample.csv` and `tests/sample.txt`.
3. Try the five questions in `tests/example_questions.md`.
4. The numeric question should use the safe CSV statistics tool. The irrelevant question should be rejected and produce data-grounded follow-ups.

Run backend unit tests from the repository root:

```bash
python -m pip install -r backend/requirements.txt
python -m pytest tests -q
```

Build-check the frontend:

```bash
cd frontend
npm install
npm run build
```

## Notes and operational behavior

- The default maximum is 20 MB per file. The request handler permits up to five files per upload request; the per-file limit is enforced individually.
- Session metadata and parsed DataFrames live in backend process memory. Chroma vectors and uploaded file bytes are persistent on disk. Restarting the backend clears in-memory session state; create a new session and upload the files again after a restart.
- The default similarity threshold is configurable. Tune it against your own content and embedding model; higher thresholds reject more borderline questions.
- Chroma collections are isolated by session ID. Use a production authentication layer and ownership checks before exposing this service publicly.
- The app supports DOCX on the backend parser, while the requested UI picker intentionally advertises CSV, PDF, TXT, MD, and XLSX.
