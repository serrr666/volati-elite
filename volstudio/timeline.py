"""Derived timeline index. Source rows remain authoritative and unmodified."""
from __future__ import annotations
import json
from datetime import datetime, timedelta, timezone
from itertools import chain
from threading import Lock
from fastapi import HTTPException
from . import db

INDEX_VERSION = 2
INDEX_BATCH_SIZE = 2000
MIGRATION_LOCK = Lock()
MFT_FIELDS = {'updated', 'accessed'}
FIELDS = {'createtime', 'exittime', 'created', 'loadtime', 'lastwritetime',
          'modified', 'timestamp', 'time', 'lastwrite'} | MFT_FIELDS


def field_key(field):
    return field.lower().replace(' ', '')


def utc_time(value):
    try:
        date = datetime.fromisoformat(value.replace('Z', '+00:00').replace(' UTC', '+00:00'))
        if date.utcoffset() is not None:
            return date.astimezone(timezone.utc).isoformat(timespec='microseconds')
    except (ValueError, OverflowError):
        pass
    return None


def index_row(c,run_id,index,data):
    events=[]
    for field,value in data.items():
        if field_key(field) not in FIELDS or not isinstance(value,str):continue
        timestamp = utc_time(value)
        if timestamp is not None:
            events.append((run_id,index,field,timestamp,value))
    c.executemany('INSERT OR REPLACE INTO timeline_events(run_id,row_idx,field,time,original) VALUES (?,?,?,?,?)',events)

def mark_indexed(c,run_id,count):
    c.execute('INSERT OR REPLACE INTO timeline_index(run_id,row_count,version) VALUES (?,?,?)',
              (run_id,count,INDEX_VERSION))


def add_mft_dates(c, run_id, columns, after, through):
    placeholders = ','.join('?' for _ in columns)
    c.execute(f"""WITH dates AS MATERIALIZED (
        SELECT r.idx,j.key,j.value,studio_utc_time(j.value) AS utc FROM result_rows r
        JOIN json_each(r.data) j
        WHERE r.run_id=? AND r.idx>? AND r.idx<=? AND j.type='text' AND j.key IN ({placeholders})
        )
        INSERT OR REPLACE INTO timeline_events(run_id,row_idx,field,time,original)
        SELECT ?,idx,key,utc,value FROM dates WHERE utc IS NOT NULL""",
        (run_id,after,through,*columns,run_id))


def missing_indexes(c, case_id, run_ids):
    return c.execute("""SELECT r.id,r.row_count,r.columns_json,t.version,t.row_count AS indexed_rows
        FROM runs r LEFT JOIN timeline_index t ON t.run_id=r.id
        WHERE r.case_id=? AND r.status='completed'
        AND (?='' OR r.id IN (SELECT value FROM json_each(?)))
        AND (t.run_id IS NULL OR t.row_count!=r.row_count OR t.version<?)""",
        (case_id,run_ids,run_ids or '[]',INDEX_VERSION)).fetchall()


def write_index_batch(c, run_id, rows, after, mft_columns):
    through = rows[-1]['idx']
    # SQLite's legacy transaction control does not implicitly begin a
    # transaction for the WITH ... INSERT used by the MFT migration.
    c.execute('BEGIN IMMEDIATE')
    if mft_columns:
        add_mft_dates(c, run_id, mft_columns, after, through)
    else:
        c.execute("DELETE FROM timeline_events WHERE run_id=? AND row_idx>? AND row_idx<=?",
                  (run_id,after,through))
        for row in rows:
            index_row(c,run_id,row['idx'],json.loads(row['data']))
    # Let note saves, cancellation and worker progress acquire the writer lock.
    c.commit()
    return through


def migrate_index(c, run):
    run_id = run['id']
    columns = json.loads(run['columns_json'])
    can_extend = run['version'] == 1 and run['indexed_rows'] == run['row_count'] and columns
    mft_columns = [column for column in columns if field_key(column) in MFT_FIELDS]
    if can_extend and mft_columns:
        c.create_function('studio_utc_time', 1, utc_time, deterministic=True)
    if not can_extend or mft_columns:
        after = -1
        selected = 'idx' if can_extend else 'idx,data'
        while True:
            rows = c.execute(f"""SELECT {selected} FROM result_rows WHERE run_id=? AND idx>?
                ORDER BY idx LIMIT ?""", (run_id,after,INDEX_BATCH_SIZE)).fetchall()
            if not rows:
                break
            after = write_index_batch(c, run_id, rows, after, mft_columns if can_extend else None)
    # Timeline readers wait for this marker. Retrying after an interruption
    # revisits the committed chunks safely until it can publish a complete index.
    mark_indexed(c,run_id,run['row_count'])
    c.commit()


def ensure_index(case_id, run_id=''):
    run_ids = json.dumps([run_id] if isinstance(run_id, str) else run_id) if run_id else ''
    with db.connection() as c:
        if not missing_indexes(c, case_id, run_ids):
            return
    with MIGRATION_LOCK, db.connection() as c:
        for run in missing_indexes(c, case_id, run_ids):
            migrate_index(c, run)

def time_bound(value, upper=False):
    if not value:
        return None
    if len(value) == 10:
        value += 'T23:59:59.999999Z' if upper else 'T00:00:00Z'
    result = utc_time(value)
    if not result:
        raise HTTPException(422, 'Use an ISO date or a timestamp with a UTC offset')
    return result


PID_FIELDS = ('PID', 'Pid', 'pid', 'ProcessId', 'Process ID')


def process_id(data):
    for key in PID_FIELDS:
        value = str(data.get(key))
        if value.isascii() and value.isdecimal():
            return value.lstrip('0') or '0'
    return None


def identity(plugin, field, encoded):
    """Time is grouped separately. Keep distinct modules, sockets and files separate."""
    data = json.loads(encoded)
    kind = field_key(field)
    if kind in ('createtime', 'exittime') and plugin.rsplit('.', 1)[-1] in (
        'PsList', 'PsScan', 'PsTree', 'PsXView'
    ):
        pid = process_id(data)
        image = data.get('ImageFileName') or data.get('Process')
        if pid is not None and image:
            # Process plugins expose different address spaces and extra columns.
            return json.dumps(('process', kind, pid, image))
    # Other artifacts require a matching source row. Ignore key order and the
    # spelling of the indexed instant, but preserve all the other typed values.
    data.pop(field, None)
    return json.dumps(('row', field, data), sort_keys=True)


def select_runs(c, case_id, scope, selected):
    sql = """SELECT r.id,r.row_count,r.created,r.plugin,r.columns_json FROM runs r
             WHERE r.case_id=? AND r.status='completed'"""
    args = [case_id]
    if selected:
        sql += ' AND r.id IN (SELECT value FROM json_each(?))'
        args.append(json.dumps(selected))
    elif scope == 'analysis':
        sql += " AND coalesce(r.purpose,'analysis')='analysis' AND r.plugin!='studio.Pipeline'"
    elif scope == 'latest':
        sql += """ AND NOT EXISTS (SELECT 1 FROM runs newer WHERE newer.case_id=r.case_id
            AND newer.plugin=r.plugin AND newer.status='completed'
            AND (newer.created>r.created OR (newer.created=r.created AND newer.id>r.id)))"""
    rows = c.execute(sql + ' ORDER BY r.id', args).fetchall()
    if selected and len(rows) != len(selected):
        raise HTTPException(404, 'Completed run not found in this case')
    return tuple(map(tuple, rows))


# Completed result rows are immutable. Reuse just counts and sparse time
# boundaries across pages of the same snapshot, never cached evidence or links.
_SUMMARIES = {}
_SUMMARY_LOCK = Lock()
STRIDE = 100
BINS = 36


def summary(c, key, joins, args, deduplicate):
    with _SUMMARY_LOCK:
        if key in _SUMMARIES:
            return _SUMMARIES[key]
    count = 'COUNT(DISTINCT studio_identity(r.plugin,e.field,d.data))' if deduplicate else 'COUNT(*)'
    # Count by instant before pagination, including events on other pages.
    # Bins have equal width, use integer UTC microseconds and include both ends.
    # Compute bounds on the already grouped instants. A separate MIN/MAX over
    # the joins would parse every result a second time for text/PID filters.
    sql = f"""WITH instants AS (SELECT e.time AS at,{count} AS n {joins} GROUP BY e.time)
              SELECT at,n,MAX(at) OVER () FROM instants ORDER BY at"""
    cursor = c.execute(sql, args)
    head = cursor.fetchone()
    if head is None:
        return cache_summary(key, (0, [], []))
    first, _, last = head
    start = datetime.fromisoformat(first)
    span = (datetime.fromisoformat(last) - start) // timedelta(microseconds=1) + 1
    width = (span + BINS - 1) // BINS
    bins = []
    for pos in range(0, span, width):
        lo = start + timedelta(microseconds=pos)
        hi = start + timedelta(microseconds=min(span, pos + width) - 1)
        bins.append({'start': lo.isoformat(timespec='microseconds'),
                     'end': hi.isoformat(timespec='microseconds'), 'count': 0})
    ends = [b['end'] for b in bins]
    total, marks, index = 0, [], 0
    for at, size, _last in chain((head,), cursor):
        while at > ends[index]:
            index += 1
        bins[index]['count'] += size
        # A timestamp can span several pages. Record where its first event
        # falls so a later page can seek to the right tie without skipping any.
        while len(marks) * STRIDE < total + size:
            marks.append((at, total))
        total += size
    return cache_summary(key, (total, bins, marks))


def cache_summary(key, result):
    with _SUMMARY_LOCK:
        if len(_SUMMARIES) >= 4:
            _SUMMARIES.pop(next(iter(_SUMMARIES)))
        _SUMMARIES[key] = result
    return result


def page(case_id, offset=0, limit=100, q='', scope='all', run_id='', display=False,
         *, start='', end='', pid=None, deduplicate=False, histogram=False):
    start, end = time_bound(start), time_bound(end, upper=True)
    if start and end and start > end:
        raise HTTPException(422, 'Start time exceeds end time')
    selected = list(dict.fromkeys([run_id] if isinstance(run_id, str) and run_id else run_id or []))
    if selected and (scope != 'all' or any(not rid or len(rid) > 64 for rid in selected)):
        raise HTTPException(422, 'Choose completed runs or a source preset')
    ensure_index(case_id, selected)
    with db.connection() as c:
        c.execute('BEGIN')
        runs = select_runs(c, case_id, scope, selected)
        c.create_function('studio_identity', 3, identity, deterministic=True)
        c.create_function('studio_pid', 1, lambda data: process_id(json.loads(data)), deterministic=True)
        joins = 'FROM timeline_events e JOIN runs r ON r.id=e.run_id'
        if q or pid is not None or deduplicate:
            joins += ' JOIN result_rows d ON d.run_id=e.run_id AND d.idx=e.row_idx'
        joins += ' WHERE e.run_id IN (SELECT value FROM json_each(?))'
        # Skip tables such as MFTScan that cannot contain a PID. Empty column
        # lists occur in legacy snapshots and must still be searched.
        eligible = [r[0] for r in runs if pid is None or
                    (not (columns := json.loads(r[4])) or any(k in columns for k in PID_FIELDS))]
        args = [json.dumps(eligible)]
        for condition, value in (('e.time>=?', start), ('e.time<=?', end),
                                 ('studio_pid(d.data)=?', str(int(pid)) if pid is not None else None)):
            if value is not None:
                joins += ' AND ' + condition
                args.append(value)
        if q:
            joins += """ AND (studio_contains(d.data,?) OR instr(studio_casefold(e.field),?)
                OR instr(studio_casefold(r.plugin),?) OR instr(studio_casefold(e.time),?)
                OR instr(studio_casefold(e.original),?))"""
            args.extend([q, *([q.casefold()] * 4)])

        bins, skip = [], offset
        if histogram or deduplicate:
            key = db.DATA, case_id, tuple(r[:4] for r in runs), start, end, pid, q, deduplicate
            total, bins, marks = summary(c, key, joins, args, deduplicate)
            if offset < total:
                low, base = marks[offset // STRIDE]
                beyond = (offset + limit + STRIDE - 1) // STRIDE
                # Without this hint SQLite frequently walks the entire run
                # index (run_id,row_idx,field) even for a single page.
                if beyond < len(marks) or base:
                    joins = joins.replace('timeline_events e JOIN', 'timeline_events e INDEXED BY timeline_order JOIN', 1)
                joins += ' AND e.time>=?'
                args.append(low)
                if beyond < len(marks):
                    # Do not pull a potentially huge tie from the *next*
                    # page into this one when the boundary is exact.
                    high, first_index = marks[beyond]
                    joins += ' AND e.time<?' if first_index >= offset + limit else ' AND e.time<=?'
                    args.append(high)
                skip -= base
        else:
            total = c.execute('SELECT COUNT(*) ' + joins, args).fetchone()[0]

        if deduplicate:
            # SQLite takes the non-aggregate sort columns from the row with
            # minimum rowid. Each member still points to its original result.
            query = """SELECT MIN(e.rowid) AS anchor, json_group_array(json_object(
                'run_id',e.run_id,'row_idx',e.row_idx,'field',e.field,'original',e.original,
                'plugin',r.plugin,'run_created',r.created)) AS sources """ + joins
            query += ' GROUP BY e.time,studio_identity(r.plugin,e.field,d.data)'
        else:
            query = 'SELECT e.rowid AS anchor,NULL AS sources ' + joins
        order = ' ORDER BY e.time,e.run_id,e.row_idx,e.field'
        query += order + ' LIMIT ? OFFSET ?'
        sql = f"""SELECT e.*,r.plugin,r.created AS run_created,d.data,p.sources
            FROM ({query}) p JOIN timeline_events e ON e.rowid=p.anchor
            JOIN runs r ON r.id=e.run_id JOIN result_rows d ON d.run_id=e.run_id AND d.idx=e.row_idx""" + order
        events = []
        if offset < total:
            for record in c.execute(sql, (*args, limit, skip)):
                item = dict(record)
                item['data'] = db.row_data(item['data'], display)
                sources = item.pop('sources')
                if sources:
                    item['sources'] = sorted(json.loads(sources), key=lambda s: (s['run_id'], s['row_idx'], s['field']))
                events.append(item)
    return {'events': events, 'total': total, 'offset': offset, 'limit': limit,
            'examined_rows': sum(run[1] for run in runs), 'limited': False,
            **({'histogram': bins} if histogram else {})}
