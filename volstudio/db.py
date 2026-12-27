from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from .diagnostics import unsupported_console_build
from .localization import default_language,default_theme

DATA = Path(os.environ.get("VOLSTUDIO_DATA", Path(__file__).resolve().parent.parent / "data")).resolve()
LOCK = threading.RLock()


def text_sort_key(value):
    """Compute one binary key per row instead of calling Python on every comparison."""
    if value.startswith(('0x', '0X')) and re.fullmatch(r'0[xX][0-9a-fA-F]+', value):
        digits = value[2:].lstrip('0').lower().encode('ascii')
        return b'\x00' + len(digits).to_bytes(4, 'big') + digits
    # UTF-8 preserves Unicode order. Escape embedded NUL to keep prefix and
    # casefold ties identical to comparing (value.casefold(), value).
    folded = value.casefold().encode('utf-8').replace(b'\0', b'\0\xff')
    return b'\x01' + folded + b'\0\0' + value.encode('utf-8')


def now():
    return datetime.now(timezone.utc).isoformat()


def compact_filter_token(token):
    # A single UTF-8 character can occupy twelve bytes in an encoded URL.
    # Keep ordinary typed tokens readable and long values selectable via GET.
    if len(token) <= 512:
        return token
    return 'sha256:' + hashlib.sha256(token.encode('utf-8')).hexdigest()


def row_data(encoded, display=False):
    """Keep every digit of a stored integer when rendering it in a browser."""
    if not display:
        return json.loads(encoded)
    def browser_integer(token):
        number = int(token)
        return number if abs(number) <= 2**53 - 1 else token
    return json.loads(encoded, parse_int=browser_integer)


def wide_integer(text):
    """SQLite numeric sort key for the renderer’s stringified large integers."""
    if not re.fullmatch(r'-?(?:[1-9][0-9]{15,4095})', text):
        return None
    integer = int(text)
    if abs(integer) <= 2**53 - 1:
        return None
    return float(text)


def wide_order_key(encoded, column):
    """Exact tie breaker for numbers that round to the same SQLite REAL."""
    value = json.loads(encoded)[column]
    if isinstance(value, float) and math.isinf(value):
        return b'\x00\x00' if value < 0 else b'\xff\xff'
    # At this magnitude every finite binary64 value is already integral.
    integer = int(value)
    width = integer.bit_length() // 8 + 1
    length_order = 32768 - width if integer < 0 else 32768 + width
    return length_order.to_bytes(2, 'big') + integer.to_bytes(width, 'big', signed=True)


_FLOAT_LITERAL = re.compile(r'(?:^|[:,\[])\s*-?[0-9]+[.eE]')


def unlikely_match(encoded, needle):
    """Skip decoding only when the JSON cannot conceal a literal match.

    Non-ASCII text can casefold to ASCII, escapes change spelling, and
    numbers can have alternative decimal encodings. Fall back on any doubt.
    """
    if not needle.isascii() or '\\u' in encoded:
        return False
    # Integer spellings are preserved. Floats can stringify differently, so
    # always let the full matcher handle those rows (including exponents).
    if needle.isdigit():
        return needle not in encoded and not _FLOAT_LITERAL.search(encoded)
    if not encoded.isascii() or ('/' in needle and '\\/' in encoded):
        return False
    if not any('a' <= ch <= 'z' and ch not in 'enifa' for ch in needle):
        return False
    if '\\' in encoded and ('\\' in needle or '"' in needle or not needle.isprintable()):
        return False
    return needle not in encoded.lower()


def contains_value(encoded, query):
    """Literal search of values, excluding JSON keys, escapes and punctuation."""
    needle=query.casefold()
    if unlikely_match(encoded, needle):return 0
    def matches(value):
        if isinstance(value,dict):
            return any(matches(v) for v in value.values())
        if isinstance(value,list):
            return any(matches(v) for v in value)
        return value is not None and needle in str(value).casefold()
    return int(matches(json.loads(encoded)))


@contextmanager
def connection(*, check_same_thread=True):
    DATA.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DATA / "studio.sqlite3", timeout=30, check_same_thread=check_same_thread)
    conn.row_factory = sqlite3.Row
    conn.create_function("studio_casefold", 1, lambda value: value.casefold() if isinstance(value, str) else value, deterministic=True)
    conn.create_function("studio_text_sort_key", 1, text_sort_key, deterministic=True)
    conn.create_function("studio_exact_number",2,lambda data,key:str(json.loads(data)[key]),deterministic=True)
    conn.create_function("studio_wide_integer",1,wide_integer,deterministic=True)
    conn.create_function("studio_wide_order_key",2,wide_order_key,deterministic=True)
    conn.create_function("studio_contains", 2, contains_value, deterministic=True)
    conn.create_function("studio_filter_token", 1, compact_filter_token, deterministic=True)
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init():
    with connection() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS cases (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, path TEXT NOT NULL, os TEXT NOT NULL,
          kind TEXT NOT NULL DEFAULT 'evidence', size INTEGER NOT NULL, mtime_ns INTEGER,
          sha256 TEXT, hash_status TEXT DEFAULT 'pending', created TEXT NOT NULL,
          notes TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS runs (
          id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id), plugin TEXT NOT NULL,
          params TEXT NOT NULL, status TEXT NOT NULL, progress REAL DEFAULT 0,
          message TEXT DEFAULT '', created TEXT NOT NULL, started TEXT, finished TEXT,
          row_count INTEGER DEFAULT 0, columns_json TEXT DEFAULT '[]', command TEXT DEFAULT '',
          error TEXT, output_dir TEXT, engine_version TEXT, offline INTEGER DEFAULT 1,
          input_sha256 TEXT, settings_json TEXT DEFAULT '{}'
        );
        CREATE TABLE IF NOT EXISTS result_rows (
          run_id TEXT NOT NULL REFERENCES runs(id), idx INTEGER NOT NULL,
          depth INTEGER DEFAULT 0, data TEXT NOT NULL, PRIMARY KEY(run_id,idx)
        );
        CREATE TABLE IF NOT EXISTS bookmarks (
          id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id),
          run_id TEXT NOT NULL REFERENCES runs(id), row_idx INTEGER NOT NULL,
          note TEXT NOT NULL DEFAULT '', created TEXT NOT NULL,
          UNIQUE(run_id,row_idx)
        );
        CREATE TABLE IF NOT EXISTS bookmark_labels (
          bookmark_id TEXT PRIMARY KEY REFERENCES bookmarks(id) ON DELETE CASCADE,
          tags TEXT NOT NULL DEFAULT '[]', color TEXT NOT NULL DEFAULT '',
          pinned INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS observation_drafts (
          case_id TEXT NOT NULL REFERENCES cases(id), run_id TEXT NOT NULL,
          row_idx INTEGER NOT NULL, draft TEXT NOT NULL,
          PRIMARY KEY(case_id,run_id,row_idx),
          FOREIGN KEY(run_id,row_idx) REFERENCES result_rows(run_id,idx) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS workspace_notebook (
          id INTEGER PRIMARY KEY CHECK(id=1),text TEXT NOT NULL DEFAULT '',draft TEXT,updated TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS timeline_events (
          run_id TEXT NOT NULL, row_idx INTEGER NOT NULL, field TEXT NOT NULL,
          time TEXT NOT NULL, original TEXT NOT NULL,
          PRIMARY KEY(run_id,row_idx,field),
          FOREIGN KEY(run_id,row_idx) REFERENCES result_rows(run_id,idx)
        );
        CREATE INDEX IF NOT EXISTS timeline_order ON timeline_events(time,run_id,row_idx,field);
        CREATE TABLE IF NOT EXISTS timeline_index (
          run_id TEXT PRIMARY KEY REFERENCES runs(id),row_count INTEGER NOT NULL,
          version INTEGER NOT NULL DEFAULT 1
        );
        CREATE INDEX IF NOT EXISTS runs_case_status ON runs(case_id,status);
        CREATE INDEX IF NOT EXISTS runs_latest_plugin ON runs(case_id,plugin,status,created,id);
        CREATE TABLE IF NOT EXISTS note_drafts (
          case_id TEXT PRIMARY KEY REFERENCES cases(id),
          text TEXT NOT NULL, updated TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS deleted_run_outputs (
          run_id TEXT PRIMARY KEY, case_id TEXT NOT NULL
        );
        """)
        for table, additions in {
            "cases": {"source_kind": "TEXT DEFAULT 'memory'", "detect_status": "TEXT DEFAULT 'manual'", "detected_banner": "TEXT DEFAULT ''", "image_format": "TEXT DEFAULT ''", "detect_message": "TEXT DEFAULT ''", "hash_progress": "REAL DEFAULT 0", "hash_error": "TEXT DEFAULT ''", "file_fingerprint": "TEXT"},
            "runs": {"purpose": "TEXT DEFAULT 'analysis'", "memory_peak_bytes": "INTEGER DEFAULT 0", "memory_budget_mb": "INTEGER DEFAULT 0", "pipeline_summary_json": "TEXT DEFAULT '{}'", "worker_command": "TEXT DEFAULT ''", "studio_version": "TEXT DEFAULT ''", "studio_sha256": "TEXT DEFAULT ''",
                     "queue_position": "INTEGER"},
            "timeline_index": {"version": "INTEGER NOT NULL DEFAULT 1"},
        }.items():
            existing = {row[1] for row in c.execute(f"PRAGMA table_info({table})")}
            for name, definition in additions.items():
                if name not in existing:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
        run_columns = {row[1] for row in c.execute('PRAGMA table_info(runs)')}
        if 'legacy_profile' in run_columns:
            # Preserve historical runs and their original engine/command. Stop
            # pending work so it cannot execute under a different engine.
            c.execute("""UPDATE runs SET status='interrupted', finished=?,
                message='Analysis engine is no longer available'
                WHERE legacy_profile IS NOT NULL AND status IN ('queued','running','indexing')""", (now(),))
            c.execute('ALTER TABLE runs DROP COLUMN legacy_profile')
        if 'legacy_source_run' in run_columns:
            c.execute('ALTER TABLE runs DROP COLUMN legacy_source_run')
        c.execute("UPDATE runs SET status='interrupted', finished=?, message='Application restarted during execution' WHERE status IN ('running','indexing')", (now(),))
        # Old versions could queue a new identification after a hash failure.
        # Such a job can never be taken by the worker. Keep the failed job as history.
        c.execute("""UPDATE runs SET status='failed',finished=?,error='Image could not be hashed',
            message='Evidence verification failed' WHERE status='queued' AND purpose LIKE 'detection%'
            AND case_id IN (SELECT id FROM cases WHERE hash_status='failed')""",(now(),))
        c.execute("""UPDATE cases SET detect_status='unknown',detect_message=?
            WHERE hash_status='failed' AND detect_status IN ('banners','windows','queued')""",
            ('Не удалось прочитать и проверить исходный образ',))
        c.execute("""UPDATE cases SET detect_status='interrupted', detect_message=?
            WHERE detect_status IN ('banners','windows','queued') AND NOT EXISTS (
                SELECT 1 FROM runs WHERE case_id=cases.id AND purpose IN ('detection-banners','detection-windows')
                AND status='queued'
            )""", ('Определение ОС прервано. Запустите повторное определение.',))

    with connection() as c:
        c.execute('CREATE TABLE IF NOT EXISTS workspace_revision(id INTEGER PRIMARY KEY,revision INTEGER NOT NULL)')
        c.execute('INSERT OR IGNORE INTO workspace_revision VALUES(1,0)')
        for table in ('cases','runs','bookmarks'):
            for operation in ('INSERT','UPDATE','DELETE'):
                c.execute(f"CREATE TRIGGER IF NOT EXISTS pulse_{table}_{operation} AFTER {operation} ON {table} BEGIN UPDATE workspace_revision SET revision=revision+1 WHERE id=1; END")


        # Separate structural changes from high frequency worker progress.
        # One record per case/scope, never one record per progress tick.
        c.execute('CREATE TABLE IF NOT EXISTS view_revisions(scope TEXT PRIMARY KEY, rev INTEGER NOT NULL)')
        for table in ('cases','runs','bookmarks'):
            for op in ('INSERT','DELETE','UPDATE'):
                row = 'OLD' if op == 'DELETE' else 'NEW'
                scopes = ["'cases'"] if table == 'cases' or op != 'UPDATE' else []
                if table != 'cases':
                    scopes.append(f"'{table}:'||{row}.case_id")
                if table == 'runs':
                    scopes.append("'activity'")
                # Progress-only changes are sent as compact deltas by /pulse.
                event = ('UPDATE OF status,queue_position,created,plugin,columns_json,params,command,finished,error'
                         if table == 'runs' and op == 'UPDATE' else op)
                body = ''.join(f'INSERT INTO view_revisions(scope,rev) VALUES ({scope},1) '
                               'ON CONFLICT(scope) DO UPDATE SET rev=rev+1;' for scope in scopes)
                c.execute(f'CREATE TRIGGER IF NOT EXISTS views_{table}_{op} AFTER {event} ON {table} BEGIN {body} END')


def all_rows(sql, args=()):
    with connection() as c:
        return [dict(r) for r in c.execute(sql, args).fetchall()]


def one(sql, args=()):
    rows = all_rows(sql, args)
    return rows[0] if rows else None


def execute(sql, args=()):
    with LOCK, connection() as c:
        c.execute(sql, args)


def update_run(run_id, **values):
    keys = ",".join(f"{key}=?" for key in values)
    execute(f"UPDATE runs SET {keys} WHERE id=?", (*values.values(), run_id))


def settings():
    # Saved plugin arguments belong to the analyst, not each run's engine snapshot.
    stored = {r["key"]: json.loads(r["value"]) for r in all_rows("SELECT * FROM settings WHERE key NOT GLOB 'batch-profile:*'")}
    return {"offline": False, "symbol_dirs": [], "plugin_dirs": [], "memory_limit_mb":0,"language":default_language(),"theme":default_theme(), **stored}


def save_settings(values):
    with connection() as c:
        for key, value in values.items():
            c.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, json.dumps(value)))


def serialize_run(r):
    return {**r, "params": json.loads(r["params"]), "columns": json.loads(r["columns_json"]),
            "offline": bool(r["offline"]), "settings": json.loads(r["settings_json"]),
            "unsupported_console_build": unsupported_console_build(r['plugin'], r.get('error')) if r['status']=='failed' else None,
            "pipeline_summary": json.loads(r.get("pipeline_summary_json") or '{}')}
