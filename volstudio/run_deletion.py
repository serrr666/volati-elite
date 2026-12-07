"""Remove a run and clean up only its application-owned output directory."""
import re
import shutil
from pathlib import Path

from fastapi import HTTPException

from . import db, runner, timeline


def output_path(case_id, run_id, connection):
    if not all(re.fullmatch(r'[A-Za-z0-9_-]{1,64}', key) for key in (case_id, run_id)):
        raise ValueError("Invalid storage identifier")
    root = db.DATA.resolve() / 'cases' / case_id / 'runs' / run_id
    if root.resolve() != root:
        raise ValueError("Run output uses a redirected path")
    for case in connection.execute("SELECT path FROM cases WHERE kind!='demo'"):
        try:
            source = Path(case['path']).resolve()
        except (OSError, RuntimeError, ValueError):
            source = Path(case['path']).absolute()
        if source.is_relative_to(root):
            raise ValueError("Run output contains a registered evidence file")
    return root


def cleanup(case_id, run_id):
    try:
        with db.connection() as connection:
            root = output_path(case_id, run_id, connection)
            try:
                shutil.rmtree(root)
            except FileNotFoundError:
                if root.exists():
                    return False
            connection.execute('DELETE FROM deleted_run_outputs WHERE run_id=?', (run_id,))
    except (OSError, RuntimeError, ValueError):
        return False
    return True


def cleanup_pending():
    for record in db.all_rows('SELECT case_id,run_id FROM deleted_run_outputs'):
        cleanup(record['case_id'], record['run_id'])


def delete(run_id):
    with timeline.MIGRATION_LOCK, runner.PROCESS_LOCK, db.connection() as connection:
        connection.execute('BEGIN IMMEDIATE')
        run = connection.execute('SELECT case_id,status FROM runs WHERE id=?', (run_id,)).fetchone()
        if run is None:
            raise HTTPException(404, "Run not found")
        if run_id in runner.EXECUTING or run['status'] not in ('completed', 'failed', 'cancelled', 'interrupted'):
            raise HTTPException(409, "This run is still active")
        case_id = run['case_id']
        dependent = connection.execute("""SELECT 1 FROM runs WHERE case_id=? AND purpose='pipeline'
            AND status IN ('queued','running','indexing')
            AND json_extract(params, '$.source')='results' AND json_extract(params, '$.source_run')=? LIMIT 1""",
            (case_id, run_id)).fetchone()
        if dependent:
            raise HTTPException(409, "An active pipeline is using this result")
        try:
            output_path(case_id, run_id, connection)
        except (OSError, RuntimeError, ValueError):
            raise HTTPException(409, "The run output cannot be removed safely") from None
        for table in ('bookmarks', 'timeline_events', 'timeline_index', 'result_rows'):
            connection.execute(f'DELETE FROM {table} WHERE run_id=?', (run_id,))
        connection.execute('DELETE FROM runs WHERE id=?', (run_id,))
        connection.execute('INSERT INTO deleted_run_outputs VALUES (?,?)', (run_id, case_id))
    return {"ok": True, "cleanup_pending": not cleanup(case_id, run_id)}
