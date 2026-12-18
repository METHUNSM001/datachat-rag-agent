"""Safe, narrowly scoped tools exposed to the Gemini RAG agent."""
from __future__ import annotations
import json
import logging
from typing import Any
import pandas as pd

logger = logging.getLogger(__name__)


class AgentTools:
    """Bind document and table tools to one chat session."""
    def __init__(self, session_id: str, store: Any, embedder: Any, sessions: dict[str, Any]):
        self.session_id = session_id
        self.store = store
        self.embedder = embedder
        self.sessions = sessions

    def search_documents(self, query: str, top_k: int = 5) -> dict[str, Any]:
        """Search uploaded documents for passages relevant to the user's question."""
        vector = self.embedder.embed([query], task_type="RETRIEVAL_QUERY")[0]
        return {"results": self.store.search(self.session_id, vector, max(1, min(int(top_k), 10)))}

    def list_files(self) -> dict[str, Any]:
        """List uploaded file names, file types, and CSV or spreadsheet columns."""
        files = self.sessions.get(self.session_id, {}).get("files", {})
        return {"files": [{"file_name": name, "file_type": item["file_type"],
                            "columns": item.get("columns", []), "topics": item.get("topics", [])} for name, item in files.items()]}

    @staticmethod
    def _apply_filters(frame: pd.DataFrame, filters: list[dict[str, Any]]) -> tuple[pd.DataFrame, str | None]:
        for condition in filters:
            filter_column = condition.get("column")
            operator = condition.get("operator", "equals")
            value = condition.get("value")
            if filter_column not in frame.columns:
                return frame, f"Unknown filter column: {filter_column}"
            series = frame[filter_column]
            try:
                if operator in {"equals", "=="}:
                    if pd.api.types.is_numeric_dtype(series):
                        mask = pd.to_numeric(series, errors="coerce") == float(value)
                    else:
                        mask = series.astype("string").str.strip().str.casefold() == str(value).strip().casefold()
                elif operator in {"not_equals", "!="}:
                    if pd.api.types.is_numeric_dtype(series):
                        mask = pd.to_numeric(series, errors="coerce") != float(value)
                    else:
                        mask = series.astype("string").str.strip().str.casefold() != str(value).strip().casefold()
                elif operator == "contains":
                    mask = series.astype("string").str.contains(str(value), case=False, na=False, regex=False)
                elif operator in {"greater_than", ">"}:
                    mask = pd.to_numeric(series, errors="coerce") > float(value)
                elif operator in {"less_than", "<"}:
                    mask = pd.to_numeric(series, errors="coerce") < float(value)
                elif operator in {"greater_equal", ">="}:
                    mask = pd.to_numeric(series, errors="coerce") >= float(value)
                elif operator in {"less_equal", "<="}:
                    mask = pd.to_numeric(series, errors="coerce") <= float(value)
                else:
                    return frame, "Unsupported filter operator."
                frame = frame.loc[mask]
            except (TypeError, ValueError) as exc:
                return frame, f"Invalid filter value: {exc}"
        return frame, None

    def query_table(self, file_name: str, columns: list[str] | None = None,
                    filters: list[dict[str, Any]] | None = None, limit: int = 100) -> dict[str, Any]:
        """Return rows from an uploaded CSV/XLSX table, optionally selecting columns and applying filters."""
        item = self.sessions.get(self.session_id, {}).get("files", {}).get(file_name)
        if not item or item.get("dataframe") is None:
            return {"error": f"No CSV or spreadsheet named '{file_name}' is available."}
        frame: pd.DataFrame = item["dataframe"].copy()
        frame, error = self._apply_filters(frame, filters or [])
        if error:
            return {"error": error}
        if not columns:
            return {"error": "Select at least one column to return."}
        selected_columns = columns
        unknown_columns = [column for column in selected_columns if column not in frame.columns]
        if unknown_columns:
            return {"error": f"Unknown columns: {unknown_columns}. Available columns: {list(frame.columns)}"}
        try:
            row_limit = max(1, min(int(limit), 100))
        except (TypeError, ValueError):
            return {"error": "limit must be an integer."}
        rows = frame[selected_columns].head(row_limit)
        return {"file_name": file_name, "columns": selected_columns,
                "rows": json.loads(rows.to_json(orient="records", date_format="iso")),
                "filtered_row_count": len(frame), "truncated": len(frame) > row_limit}

    def csv_stats(self, file_name: str, column: str, operation: str,
                  group_by: str | None = None, filter: dict[str, Any] | None = None,
                  filters: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """Calculate safe statistics on an uploaded CSV/XLSX column; allowed operations are sum, mean, min, max, count, median, unique, and groupby."""
        item = self.sessions.get(self.session_id, {}).get("files", {}).get(file_name)
        if not item or item.get("dataframe") is None:
            return {"error": f"No CSV or spreadsheet named '{file_name}' is available."}
        frame: pd.DataFrame = item["dataframe"].copy()
        conditions = filters or ([filter] if filter else [])
        if conditions:
            frame, error = self._apply_filters(frame, conditions)
            if error:
                return {"error": error}

        operation = operation.lower().strip()
        if operation == "groupby":
            if not group_by or group_by not in frame.columns:
                return {"error": "group_by must name a valid column for groupby."}
            if column not in frame.columns:
                return {"error": f"Unknown column: {column}"}
            numeric = pd.to_numeric(frame[column], errors="coerce")
            if numeric.notna().any():
                result = frame.assign(_value=numeric).groupby(group_by, dropna=False)["_value"].agg(["count", "sum", "mean", "min", "max"]).reset_index()
            else:
                result = frame.groupby(group_by, dropna=False)[column].count().reset_index(name="count")
            return {"file_name": file_name, "operation": "groupby", "column": column,
                    "group_by": group_by, "rows": result.head(100).to_dict(orient="records"),
                    "filtered_row_count": len(frame)}
        if column not in frame.columns:
            return {"error": f"Unknown column: {column}. Available columns: {list(frame.columns)}"}
        series = frame[column]
        if operation in {"sum", "mean", "min", "max", "median"}:
            numeric = pd.to_numeric(series, errors="coerce").dropna()
            if numeric.empty:
                return {"error": f"Column '{column}' has no numeric values."}
            value_out = getattr(numeric, operation)()
            value_out = float(value_out) if pd.notna(value_out) else None
        elif operation == "count":
            value_out = int(series.count())
        elif operation == "unique":
            values = series.dropna().astype(str).unique().tolist()
            value_out = values[:100]
        else:
            return {"error": "Unsupported operation. Use sum, mean, min, max, count, median, unique, or groupby."}
        return {"file_name": file_name, "column": column, "operation": operation,
                "result": value_out, "filtered_row_count": len(frame)}

    def dispatch(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        """Execute one allow-listed tool call from Gemini."""
        functions = {"search_documents": self.search_documents, "csv_stats": self.csv_stats,
                     "list_files": self.list_files, "query_table": self.query_table}
        if name not in functions:
            return {"error": f"Unknown tool: {name}"}
        try:
            return functions[name](**args)
        except Exception as exc:
            logger.exception("Tool %s failed", name)
            return {"error": str(exc)}
