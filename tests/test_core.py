"""Fast unit tests that do not require a Gemini API key."""
from pathlib import Path
import sys

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from services.chunker import chunk_text
from services.parser import parse_file


def test_chunker_preserves_content_and_overlap():
    text = "A" * 900 + "B" * 300
    chunks = chunk_text(text, chunk_size=800, overlap=100)
    assert len(chunks) >= 2
    assert "A" * 100 in chunks[0]
    assert "B" * 100 in "".join(chunks)


def test_csv_parser_returns_dataframe_and_schema():
    sample = Path(__file__).parent / "sample.csv"
    parsed = parse_file(sample)
    assert parsed["columns"] == ["month", "region", "product", "units_sold", "revenue"]
    assert len(parsed["dataframe"]) == 6
    assert "Row count: 6" in parsed["records"][0]["text"]
    assert len(parsed["records"]) > 1


def test_text_parser_reads_utf8():
    parsed = parse_file(Path(__file__).parent / "sample.txt")
    assert "DataChat Demo Company" in parsed["records"][0]["text"]
    assert parsed["dataframe"] is None


def test_upload_without_gemini_key_returns_actionable_service_error(tmp_path):
    from io import BytesIO

    from app import create_app

    app = create_app({
        "TESTING": True,
        "GEMINI_API_KEY": "",
        "MAX_FILE_BYTES": 1024,
        "MAX_FILE_MB": 1,
        "UPLOAD_DIR": tmp_path / "uploads",
        "CHROMA_DIR": tmp_path / "chroma",
    })
    client = app.test_client()
    session_id = client.post("/api/session").get_json()["session_id"]

    response = client.post(
        "/api/upload",
        data={"files": (BytesIO(b"sample document"), "sample.txt")},
        headers={"X-Session-Id": session_id},
        content_type="multipart/form-data",
    )

    assert response.status_code == 503
    assert response.get_json()["error"] == (
        "AI service is not configured. Set GEMINI_API_KEY in the backend host's environment and redeploy."
    )


def test_csv_stats_uses_safe_pandas_operations():
    import pandas as pd
    from services.tools import AgentTools

    class DummyStore:
        pass

    class DummyEmbedder:
        pass

    session_id = "unit-test-session"
    sessions = {session_id: {"files": {"sample.csv": {
        "file_type": "csv", "columns": ["revenue"],
        "dataframe": pd.DataFrame({"revenue": [10, 20, 30]}),
    }}}}
    tools = AgentTools(session_id, DummyStore(), DummyEmbedder(), sessions)
    result = tools.csv_stats("sample.csv", "revenue", "sum")
    assert result["result"] == 60
    assert result["filtered_row_count"] == 3


def test_table_query_returns_records_matching_multiple_filters():
    import pandas as pd
    from services.tools import AgentTools

    session_id = "table-query-session"
    sessions = {session_id: {"files": {"students.xlsx": {
        "file_type": "xlsx",
        "dataframe": pd.DataFrame({
            "Student Name": ["Asha", "Ben", "Cara"],
            "Year": [3, 3, 2],
            "Department": ["CSE", "ECE", "CSE"],
        }),
    }}}}
    tools = AgentTools(session_id, None, None, sessions)

    result = tools.query_table(
        "students.xlsx",
        ["Student Name"],
        [
            {"column": "Year", "operator": "equals", "value": "3"},
            {"column": "Department", "operator": "equals", "value": "cse"},
        ],
    )

    assert result["rows"] == [{"Student Name": "Asha"}]
    assert result["filtered_row_count"] == 1
    assert result["truncated"] is False
    assert tools.query_table("students.xlsx") == {
        "error": "Select at least one column to return."
    }
    stats = tools.csv_stats(
        "students.xlsx",
        "Year",
        "count",
        filters=[
            {"column": "Year", "operator": "equals", "value": "3"},
            {"column": "Department", "operator": "equals", "value": "CSE"},
        ],
    )
    assert stats["result"] == 1
    assert stats["filtered_row_count"] == 1


def test_agent_returns_table_results_when_tool_iteration_limit_is_reached():
    from types import SimpleNamespace
    from unittest.mock import Mock

    from google.genai import types
    from services.agent import RAGAgent

    tool_call = types.FunctionCall(
        name="query_table",
        args={"file_name": "students.xlsx", "columns": ["Student Name"], "filters": []},
    )
    tool_response = SimpleNamespace(
        candidates=[SimpleNamespace(content=types.Content(
            role="model", parts=[types.Part(function_call=tool_call)],
        ))],
        text=None,
    )
    final_response = SimpleNamespace(text=None)
    agent = RAGAgent.__new__(RAGAgent)
    agent.max_iterations = 1
    agent._generate = Mock(side_effect=[tool_response, final_response])

    class DummyTools:
        def search_documents(self, _query, top_k):
            return {"results": [{"similarity": 0.9, "metadata": {
                "file_name": "students.xlsx", "chunk_index": 1,
            }, "text": "Student records"}]}

        def list_files(self):
            return {"files": [{"file_name": "students.xlsx", "columns": ["Student Name"]}]}

        def dispatch(self, name, _args):
            assert name == "query_table"
            return {
                "file_name": "students.xlsx",
                "columns": ["Student Name"],
                "rows": [{"Student Name": "Asha"}],
                "filtered_row_count": 1,
                "truncated": False,
            }

    result = agent.chat("List matching students", [], DummyTools(), threshold=0.35)

    assert result["reply"] == (
        "Found 1 matching record(s): Asha. [students.xlsx, column: Student Name]"
    )
    assert agent._generate.call_args_list[-1].args[1] is None


def test_agent_processes_multiple_function_calls_for_one_message():
    from types import SimpleNamespace
    from unittest.mock import Mock

    from google.genai import types
    from services.agent import RAGAgent

    function_calls = [
        types.Part(function_call=types.FunctionCall(
            name="csv_stats",
            args={"file_name": "sample.csv", "column": "revenue", "operation": "sum"},
        )),
        types.Part(function_call=types.FunctionCall(
            name="csv_stats",
            args={"file_name": "sample.csv", "column": "revenue", "operation": "mean"},
        )),
    ]
    tool_response = SimpleNamespace(
        candidates=[SimpleNamespace(content=types.Content(role="model", parts=function_calls))],
        text=None,
    )
    final_response = SimpleNamespace(text="1. Total revenue is 60. 2. Average revenue is 20.")
    agent = RAGAgent.__new__(RAGAgent)
    agent.max_iterations = 1
    agent._generate = Mock(side_effect=[tool_response, final_response])

    class DummyTools:
        def __init__(self):
            self.calls = []

        def search_documents(self, _query, top_k):
            return {"results": [{"similarity": 0.9, "metadata": {
                "file_name": "sample.csv", "chunk_index": 1,
            }, "text": "Revenue data"}]}

        def list_files(self):
            return {"files": [{"file_name": "sample.csv", "columns": ["revenue"]}]}

        def dispatch(self, name, args):
            self.calls.append((name, args))
            return {"result": 60 if args["operation"] == "sum" else 20}

    tools = DummyTools()
    result = agent.chat(
        "1. What is total revenue?\n2. What is average revenue?",
        [],
        tools,
        threshold=0.35,
    )

    assert [args["operation"] for _name, args in tools.calls] == ["sum", "mean"]
    assert result["reply"] == "1. Total revenue is 60. 2. Average revenue is 20."


def test_agent_does_not_retry_other_models_after_rate_limit():
    from unittest.mock import Mock

    import pytest
    from services.agent import RAGAgent

    error = RuntimeError("429 Too Many Requests")
    error.code = 429
    agent = RAGAgent.__new__(RAGAgent)
    agent.model = "primary-model"
    agent.retries = 3
    agent.client = Mock()
    agent.client.models.generate_content.side_effect = error

    with pytest.raises(RuntimeError, match="429 Too Many Requests"):
        agent._generate([], None)

    assert agent.client.models.generate_content.call_count == 1
