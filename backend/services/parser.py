"""Parsers for supported user-uploaded file types."""
from __future__ import annotations
from pathlib import Path
from typing import Any
import pandas as pd
from pypdf import PdfReader

SUPPORTED_EXTENSIONS = {".csv", ".pdf", ".txt", ".md", ".xlsx", ".docx"}


def parse_file(path: str | Path) -> dict[str, Any]:
    """Parse a file into text chunks, page-aware records, and optional tabular data."""
    file_path = Path(path)
    suffix = file_path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported file extension: {suffix}")

    if suffix == ".pdf":
        reader = PdfReader(str(file_path))
        pages = [{"text": (page.extract_text() or "").strip(), "page": index + 1}
                 for index, page in enumerate(reader.pages)]
        return {"records": [p for p in pages if p["text"]], "dataframe": None, "columns": []}

    if suffix in {".txt", ".md"}:
        raw = file_path.read_bytes()
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1252", errors="replace")
        return {"records": [{"text": text, "page": None}], "dataframe": None, "columns": []}

    if suffix == ".csv":
        frame = pd.read_csv(file_path)
        return _parse_dataframe(frame)

    if suffix == ".xlsx":
        frame = pd.read_excel(file_path, engine="openpyxl")
        return _parse_dataframe(frame)

    if suffix == ".docx":
        from docx import Document
        document = Document(str(file_path))
        text = "\n".join(p.text for p in document.paragraphs if p.text.strip())
        for table in document.tables:
            text += "\n" + "\n".join(" | ".join(cell.text for cell in row.cells) for row in table.rows)
        return {"records": [{"text": text, "page": None}], "dataframe": None, "columns": []}

    raise ValueError(f"No parser configured for {suffix}")


def _parse_dataframe(frame: pd.DataFrame) -> dict[str, Any]:
    """Create schema and row-batch text while preserving the DataFrame."""
    columns = [str(column) for column in frame.columns]
    dtypes = {str(column): str(dtype) for column, dtype in frame.dtypes.items()}
    try:
        stats = frame.describe(include="all").fillna("").to_string()
    except (TypeError, ValueError):
        stats = "Statistics unavailable for this table."
    schema = (f"CSV/table schema\nColumns: {columns}\nData types: {dtypes}\n"
              f"Row count: {len(frame)}\nDescribe statistics:\n{stats}")
    records = [{"text": schema, "page": None, "kind": "schema"}]
    for start in range(0, len(frame), 20):
        subset = frame.iloc[start:start + 20]
        records.append({"text": f"Rows {start + 1}-{start + len(subset)}:\n{subset.to_string(index=False)}",
                        "page": None, "kind": "rows"})
    return {"records": records, "dataframe": frame, "columns": columns}
