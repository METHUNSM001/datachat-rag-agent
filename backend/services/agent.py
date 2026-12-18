"""Gemini function-calling agent that answers strictly from uploaded files."""
from __future__ import annotations
import logging
import re
import time
from typing import Any
from google import genai
from google.genai import types

logger = logging.getLogger(__name__)

TOOL_DECLARATIONS = [
    {"name": "search_documents", "description": "Search uploaded documents for passages relevant to the user's question.",
     "parameters": {"type": "OBJECT", "properties": {"query": {"type": "STRING"}, "top_k": {"type": "INTEGER"}}, "required": ["query"]}},
    {"name": "csv_stats", "description": "Calculate safe statistics on an uploaded CSV/XLSX column. Use this for numeric questions. Allowed operations: sum, mean, min, max, count, median, unique, groupby.",
     "parameters": {"type": "OBJECT", "properties": {"file_name": {"type": "STRING"}, "column": {"type": "STRING"},
        "operation": {"type": "STRING", "enum": ["sum", "mean", "min", "max", "count", "median", "unique", "groupby"]},
        "group_by": {"type": "STRING"}, "filter": {"type": "OBJECT", "properties": {"column": {"type": "STRING"}, "operator": {"type": "STRING", "enum": ["equals", "not_equals", "contains", "greater_than", "less_than", "greater_equal", "less_equal"]}, "value": {"type": "STRING"}}, "required": ["column", "value"]},
        "filters": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {"column": {"type": "STRING"},
            "operator": {"type": "STRING", "enum": ["equals", "not_equals", "contains", "greater_than", "less_than", "greater_equal", "less_equal"]},
            "value": {"type": "STRING"}}, "required": ["column", "value"]}}}, "required": ["file_name", "column", "operation"]}},
    {"name": "query_table", "description": "Retrieve matching rows from an uploaded CSV/XLSX table. Use this for requests asking for names, records, or values matching one or more conditions. Apply all requested conditions as filters and select only the columns needed for the answer.",
     "parameters": {"type": "OBJECT", "properties": {"file_name": {"type": "STRING"},
        "columns": {"type": "ARRAY", "items": {"type": "STRING"}},
        "filters": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
            "column": {"type": "STRING"}, "operator": {"type": "STRING", "enum": ["equals", "not_equals", "contains", "greater_than", "less_than", "greater_equal", "less_equal"]},
            "value": {"type": "STRING"}}, "required": ["column", "value"]}},
        "limit": {"type": "INTEGER"}}, "required": ["file_name", "columns"]}},
    {"name": "list_files", "description": "List uploaded file names, types, and CSV/spreadsheet columns.", "parameters": {"type": "OBJECT", "properties": {}}},
]

SYSTEM_PROMPT = """You are DataChat, a retrieval-augmented assistant. You MUST answer only with facts explicitly supported by tool results from this user's uploaded files. Never use outside knowledge, assumptions, or invented values. The initial search_documents result has already been supplied; always use it as the grounding context. For requests for matching records, names, or cell values, use query_table and return the matching values; for numeric/statistical questions, use csv_stats. Use the filters array to apply every requested condition together. When retrieving rows, select only the columns the user asked for; never return unrelated personal details. If the message contains multiple questions (including numbered, bulleted, or newline-separated questions), answer EVERY question in the same order, label each answer with its number when available, and do not stop after the first. Make independent tool calls together when possible so every question is answered. If more evidence is needed, call search_documents. Call list_files when needed to identify available files. Cite document facts using [file_name, page N] or [file_name, chunk N], based on the metadata supplied. For a query_table or csv_stats result, cite the spreadsheet and relevant column as [file_name, column: column_name]. Never cite or mention internal tool/function names. Answer each question concisely, state any filter used, and format key results in Markdown when helpful. If a question is ambiguous because multiple columns/files could match, ask one concise clarifying question instead of guessing. Greetings should receive a brief greeting and a reminder to ask about uploaded files. If the evidence does not support an answer, do not answer it; ask the user to choose one of the data-grounded suggested questions provided in the context. Be concise and transparent."""


class RAGAgent:
    """Run a bounded Gemini function-calling loop for a session."""
    def __init__(self, api_key: str, model: str, max_iterations: int = 5, retries: int = 3):
        if not api_key:
            raise ValueError("GEMINI_API_KEY is not configured")
        self.client = genai.Client(api_key=api_key)
        self.model = model
        self.max_iterations = max_iterations
        self.retries = retries

    def _generate(self, contents: list[Any], tool: Any | None):
        """Call Gemini with retry/backoff for transient failures."""
        models = [self.model]
        for fallback in ("gemini-flash-lite-latest", "gemini-3.5-flash-lite"):
            if fallback not in models:
                models.append(fallback)

        last_error: Exception | None = None
        for model in models:
            for attempt in range(self.retries):
                try:
                    config = types.GenerateContentConfig(
                        system_instruction=SYSTEM_PROMPT,
                        temperature=0.1,
                        **({"tools": [tool]} if tool is not None else {}),
                    )
                    return self.client.models.generate_content(model=model, contents=contents, config=config)
                except Exception as exc:
                    last_error = exc
                    logger.warning("Gemini generation with %s failed (attempt %s/%s): %s",
                                   model, attempt + 1, self.retries, exc)
                    if getattr(exc, "code", None) == 429:
                        raise
                    if attempt + 1 < self.retries:
                        time.sleep(min(2 ** attempt, 8))
        if last_error is not None:
            raise last_error

    @staticmethod
    def _suggestions(files: list[dict[str, Any]]) -> list[str]:
        """Build grounded follow-up questions from uploaded filenames and columns."""
        suggestions: list[str] = []
        for item in files:
            name = item["file_name"]
            columns = item.get("columns", [])
            if columns:
                suggestions.append(f"What information is available in {name}?")
                suggestions.append(f"Summarize the {columns[0]} data in {name}.")
                if len(columns) > 1:
                    suggestions.append(f"How does {columns[0]} relate to {columns[1]} in {name}?")
            else:
                topics = item.get("topics", [])
                if topics:
                    for topic in topics[:2]:
                        short_topic = str(topic).strip().rstrip(".")[:100]
                        suggestions.append(f"Summarize the topic '{short_topic}' in {name}.")
                else:
                    topic = re.sub(r"[_-]+", " ", name.rsplit(".", 1)[0])
                    suggestions.append(f"Summarize the main points in {name}.")
                    suggestions.append(f"What key details does {name} contain about {topic}?")
        return suggestions[:3]

    def chat(self, message: str, history: list[dict[str, str]], tools: Any,
             threshold: float) -> dict[str, Any]:
        """Retrieve first, reject weak matches, then run up to five tool iterations."""
        # Retrieval is deliberately the first tool operation for every user question.
        retrieval = tools.search_documents(message, top_k=5)
        hits = retrieval.get("results", [])
        files = tools.list_files()["files"]
        if not files:
            return {"reply": "Please upload one or more files first. I can answer questions only from your uploaded data.",
                    "sources": [], "type": "clarification"}
        best = max((hit["similarity"] for hit in hits), default=-1.0)
        if not hits or best < threshold:
            suggestions = self._suggestions(files)
            lines = "\n".join(f"• {question}" for question in suggestions)
            return {"reply": f"I couldn't find a sufficiently relevant match in your uploaded files. Try one of these questions:\n{lines}",
                    "sources": [], "type": "clarification"}

        source_lines = []
        for hit in hits:
            meta = hit["metadata"]
            locator = f"page {meta['page']}" if meta.get("page") else f"chunk {meta.get('chunk_index', '?')}"
            source_lines.append(f"[{meta.get('file_name', 'unknown')}, {locator}] {hit['text']}")
        history = history[-12:]
        contents: list[Any] = []
        for turn in history:
            role = "model" if turn.get("role") in {"assistant", "model"} else "user"
            text = str(turn.get("content", turn.get("text", "")))[:4000]
            if text:
                contents.append(types.Content(role=role, parts=[types.Part(text=text)]))
        contents.append(types.Content(role="user", parts=[types.Part(text=(
            f"Question(s): {message}\n\nAnswer every distinct question above in order. Use the tool results to answer each one.\n\nInitial search_documents results (similarity scores included):\n" +
            "\n\n".join(f"similarity={hit['similarity']:.3f} {line}" for hit, line in zip(hits, source_lines)) +
            "\n\nUse csv_stats for numeric/statistical questions. Use only this evidence and any additional tool results."
        ))]))
        tool = types.Tool(function_declarations=[types.FunctionDeclaration(**declaration) for declaration in TOOL_DECLARATIONS])
        final_text = "I couldn't produce a grounded answer from the uploaded data. Please try a more specific question."
        table_results: list[dict[str, Any]] = []
        for _ in range(self.max_iterations):
            response = self._generate(contents, tool)
            candidate = response.candidates[0] if response.candidates else None
            if candidate is None or candidate.content is None:
                break
            contents.append(candidate.content)
            calls = [part.function_call for part in candidate.content.parts if getattr(part, "function_call", None)]
            if not calls:
                final_text = response.text or final_text
                break
            function_parts = []
            for call in calls:
                args = dict(call.args or {})
                result = tools.dispatch(call.name, args)
                if call.name == "query_table" and not result.get("error"):
                    table_results.append(result)
                function_parts.append(types.Part.from_function_response(name=call.name, response=result))
            contents.append(types.Content(role="user", parts=function_parts))
        else:
            logger.warning("Agent reached its %s tool-iteration limit", self.max_iterations)
            contents.append(types.Content(role="user", parts=[types.Part(text=(
                "Give the final answer now using the tool results already provided. Do not call any tools."
            ))]))
            response = self._generate(contents, None)
            if response.text:
                final_text = response.text
            elif table_results:
                final_text = self._format_table_result(table_results[-1])
        sources = []
        seen = set()
        for hit in hits:
            meta = hit["metadata"]
            locator = f"page {meta['page']}" if meta.get("page") else f"chunk {meta.get('chunk_index', '?')}"
            key = (meta.get("file_name"), locator)
            if key not in seen:
                seen.add(key)
                sources.append({"file_name": key[0], "location": locator, "similarity": round(hit["similarity"], 3)})
        return {"reply": final_text, "sources": sources, "type": "answer"}

    @staticmethod
    def _format_table_result(result: dict[str, Any]) -> str:
        """Provide a grounded table answer if the model fails to finish after retrieving rows."""
        rows = result["rows"]
        columns = result["columns"]
        file_name = result["file_name"]
        count = result["filtered_row_count"]
        if not rows:
            return f"No matching rows were found in **{file_name}**. [{file_name}]"
        if len(columns) == 1:
            values = ", ".join(str(row[columns[0]]) for row in rows)
            answer = f"Found {count} matching record(s): {values}. [{file_name}, column: {columns[0]}]"
        else:
            values = "; ".join(", ".join(f"{column}: {row[column]}" for column in columns) for row in rows)
            answer = f"Found {count} matching record(s): {values}. [{file_name}]"
        if result.get("truncated"):
            answer += f" Showing the first {len(rows)}."
        return answer
