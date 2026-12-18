"""Flask API for DataChat RAG Agent."""
from __future__ import annotations
import logging
import os
import re
import uuid
from pathlib import Path
from typing import Any
from flask import Flask, jsonify, request
from flask_cors import CORS
from werkzeug.exceptions import HTTPException, ServiceUnavailable
from werkzeug.utils import secure_filename

from config import Config
from services.agent import RAGAgent
from services.embedder import GeminiEmbedder
from services.parser import SUPPORTED_EXTENSIONS, parse_file
from services.chunker import chunk_text
from services.vector_store import VectorStore
from services.tools import AgentTools

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)
SESSIONS: dict[str, dict[str, Any]] = {}


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    """Create and configure the Flask application."""
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)
    app.config["MAX_CONTENT_LENGTH"] = max(app.config["MAX_FILE_BYTES"] * 5, 25 * 1024 * 1024)
    app.config["UPLOAD_DIR"].mkdir(parents=True, exist_ok=True)
    app.config["CHROMA_DIR"].mkdir(parents=True, exist_ok=True)
    CORS(app, resources={r"/api/*": {"origins": "*"}})

    store = VectorStore(app.config["CHROMA_DIR"])
    app.extensions["vector_store"] = store
    app.extensions["sessions"] = SESSIONS

    def get_session_id() -> str | None:
        return request.headers.get("X-Session-Id") or (request.get_json(silent=True) or {}).get("session_id")

    def get_services() -> tuple[GeminiEmbedder, RAGAgent]:
        """Initialize external Gemini clients only when an API route needs them."""
        if not app.config.get("GEMINI_API_KEY"):
            raise ServiceUnavailable(
                "AI service is not configured. Set GEMINI_API_KEY in the backend host's environment and redeploy."
            )
        if "embedder" not in app.extensions:
            app.extensions["embedder"] = GeminiEmbedder(
                app.config["GEMINI_API_KEY"], app.config["EMB_MODEL"], app.config["EMBED_BATCH_SIZE"])
        if "agent" not in app.extensions:
            app.extensions["agent"] = RAGAgent(
                app.config["GEMINI_API_KEY"], app.config["LLM_MODEL"], app.config["MAX_AGENT_ITERATIONS"])
        return app.extensions["embedder"], app.extensions["agent"]

    @app.errorhandler(413)
    def too_large(_error):
        return jsonify({"error": "Request is too large. Upload up to 20 MB per file."}), 413

    @app.errorhandler(Exception)
    def handle_exception(error):
        logger.exception("Unhandled API error: %s", error)
        status = getattr(error, "code", 500)
        if isinstance(error, HTTPException):
            return jsonify({"error": error.description}), status
        if not isinstance(status, int) or status < 400:
            status = 500
        return jsonify({"error": str(error) if status < 500 else "An unexpected server error occurred."}), status

    @app.post("/api/session")
    def create_session():
        session_id = str(uuid.uuid4())
        SESSIONS[session_id] = {"files": {}}
        (app.config["UPLOAD_DIR"] / session_id).mkdir(parents=True, exist_ok=True)
        return jsonify({"session_id": session_id}), 201

    @app.post("/api/upload")
    def upload_files():
        session_id = get_session_id()
        if not session_id or session_id not in SESSIONS:
            return jsonify({"error": "A valid X-Session-Id is required. Create a session first."}), 400
        incoming = request.files.getlist("files")
        if not incoming:
            return jsonify({"error": "Choose at least one file to upload."}), 400
        embedder, _agent = get_services()
        results = []
        session_dir = app.config["UPLOAD_DIR"] / session_id
        for uploaded in incoming:
            original_name = uploaded.filename or ""
            safe_name = secure_filename(original_name)
            suffix = Path(safe_name).suffix.lower()
            if not safe_name or suffix not in SUPPORTED_EXTENSIONS:
                results.append({"file_name": original_name, "status": "error", "error": "Unsupported file type."})
                continue
            payload = uploaded.read()
            if len(payload) > app.config["MAX_FILE_BYTES"]:
                results.append({"file_name": safe_name, "status": "error",
                                "error": f"File exceeds {app.config['MAX_FILE_MB']} MB."})
                continue
            if not payload:
                results.append({"file_name": safe_name, "status": "error", "error": "File is empty."})
                continue
            destination = session_dir / safe_name
            try:
                # Replace any prior upload with the same sanitized name.
                if safe_name in SESSIONS[session_id]["files"]:
                    store.delete_file(session_id, safe_name)
                    SESSIONS[session_id]["files"].pop(safe_name, None)
                destination.write_bytes(payload)
                parsed = parse_file(destination)
                texts: list[str] = []
                metadata: list[dict[str, Any]] = []
                for record in parsed["records"]:
                    for piece in chunk_text(record["text"], app.config["CHUNK_SIZE"], app.config["CHUNK_OVERLAP"]):
                        texts.append(piece)
                        metadata.append({"file_name": safe_name, "file_type": suffix.lstrip("."),
                                         "chunk_index": len(texts), "page": record.get("page") or 0})
                if not texts:
                    raise ValueError("No readable text was found in this file.")
                vectors = embedder.embed(texts, task_type="RETRIEVAL_DOCUMENT")
                ids = [f"{session_id}:{safe_name}:{index}" for index in range(1, len(texts) + 1)]
                store.add(session_id, ids, texts, vectors, metadata)
                topic_text = " ".join(record["text"] for record in parsed["records"][:2])
                topic_hints = [part.strip()[:120] for part in re.split(r"(?<=[.!?])\s+|\n+", topic_text)
                               if len(part.strip()) >= 18][:3]
                SESSIONS[session_id]["files"][safe_name] = {
                    "file_type": suffix.lstrip("."), "columns": parsed["columns"], "topics": topic_hints,
                    "dataframe": parsed["dataframe"], "path": str(destination), "chunk_count": len(texts)}
                results.append({"file_name": safe_name, "status": "success", "chunks": len(texts),
                                "columns": parsed["columns"]})
                logger.info("Indexed %s (%s chunks) for session %s", safe_name, len(texts), session_id)
            except Exception as exc:
                logger.exception("Upload failed for %s", safe_name)
                destination.unlink(missing_ok=True)
                results.append({"file_name": safe_name, "status": "error", "error": str(exc)})
        return jsonify({"results": results}), 200

    @app.get("/api/files")
    def list_uploaded_files():
        session_id = get_session_id()
        if not session_id or session_id not in SESSIONS:
            return jsonify({"error": "A valid X-Session-Id is required."}), 400
        files = [{"file_name": name, "file_type": item["file_type"], "columns": item["columns"],
                  "chunks": item["chunk_count"]} for name, item in SESSIONS[session_id]["files"].items()]
        return jsonify({"files": files})

    @app.delete("/api/files/<path:name>")
    def delete_file(name: str):
        session_id = get_session_id()
        if not session_id or session_id not in SESSIONS:
            return jsonify({"error": "A valid X-Session-Id is required."}), 400
        safe_name = secure_filename(name)
        item = SESSIONS[session_id]["files"].pop(safe_name, None)
        if not item:
            return jsonify({"error": "File not found in this session."}), 404
        store.delete_file(session_id, safe_name)
        Path(item["path"]).unlink(missing_ok=True)
        return jsonify({"deleted": safe_name})

    @app.post("/api/chat")
    def chat():
        session_id = get_session_id()
        if not session_id or session_id not in SESSIONS:
            return jsonify({"error": "A valid X-Session-Id is required."}), 400
        body = request.get_json(silent=True) or {}
        message = str(body.get("message", "")).strip()
        if not message:
            return jsonify({"error": "Message cannot be empty."}), 400
        history = body.get("history", [])
        if not isinstance(history, list):
            return jsonify({"error": "history must be an array."}), 400
        try:
            embedder, agent = get_services()
            tools = AgentTools(session_id, store, embedder, SESSIONS)
            result = agent.chat(message, history, tools, app.config["SIM_THRESHOLD"])
            return jsonify(result)
        except Exception as exc:
            logger.exception("Chat request failed")
            return jsonify({"error": "The AI request failed. Check your Gemini API key, quota, and server logs.",
                            "detail": str(exc)}), 502

    @app.get("/api/health")
    def health():
        return jsonify({"status": "ok", "service": "DataChat RAG Agent",
                        "gemini_configured": bool(app.config.get("GEMINI_API_KEY"))})

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=os.getenv("FLASK_DEBUG", "false").lower() == "true")
