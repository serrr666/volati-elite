import json
import sqlite3

import pytest

from volstudio import pipeline
from volstudio.pipeline import execute


def run_saved_pipeline(tmp_path, rows, **config):
    database = tmp_path / "source.sqlite3"
    with sqlite3.connect(database) as source:
        source.execute("CREATE TABLE result_rows(run_id TEXT, idx INTEGER, data TEXT)")
        source.executemany("INSERT INTO result_rows VALUES ('source', ?, ?)",
                           ((i, json.dumps(row)) for i, row in enumerate(rows)))
    output = tmp_path / "output.jsonl"
    summary = execute({"database": str(database), "stdout": str(output),
                       "summary": str(tmp_path / "summary.json"),
                       "config": {"source": "results", "source_run": "source", **config}})
    return summary, [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]


def test_unique_whole_row_distinguishes_field_names_and_preserves_first_source(tmp_path):
    rows = [{"PID": 4, "Name": "System"}, {"PPID": 4, "Name": "System"},
            {"Name": "System", "PID": 4}]
    summary, result = run_saved_pipeline(tmp_path, rows, steps=[{"op": "unique"}])
    assert [row["_source_row"] for row in result] == [0, 1]
    assert summary["output_rows"] == 2


def test_capped_result_pipeline_reports_exact_examined_rows_and_source_size(tmp_path):
    rows = [{"PID": i} for i in range(10)]
    summary, result = run_saved_pipeline(tmp_path, rows, max_rows=2, steps=[
        {"op": "compare", "field": "PID", "comparison": "ge", "value": "3"}])
    assert [row["PID"] for row in result] == [3, 4]
    assert summary["limit_reached"]
    # The next matching row is examined to distinguish a cap from an exact fit.
    assert summary["scanned_records"] == summary["processed_units"] == 6
    assert summary["total_units"] == len(rows)


@pytest.mark.parametrize(("unicode_mode", "tail"), [(False, "x"), (True, "😀")])
def test_utf16_continuation_preserves_short_tail_and_byte_offset(monkeypatch, unicode_mode, tail):
    monkeypatch.setattr(pipeline, "STRING_FRAGMENT", 8)
    stream = pipeline.UnicodeStringStream(4, 0) if unicode_mode else pipeline.StringStream("utf16le", 4)
    raw = ("abcdefgh" + tail).encode("utf-16le")
    rows = []
    for pos in range(len(raw)):
        rows.extend(stream.feed(raw[pos:pos + 1], pos))
    rows.extend(stream.feed(b"", len(raw), eof=True))
    assert [(r["Text"], r["Offset"], r["Fragment"]) for r in rows] == [
        ("abcdefgh", "0x0", True), (tail, "0x10", True)]
