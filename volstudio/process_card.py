"""Read-only, case-scoped links to rows. PID matches are leads, not identities."""
import json
from array import array
from collections import OrderedDict
from datetime import datetime, timezone
from threading import Lock

from . import db
from .timeline import PID_FIELDS

PROCESS = {'pslist', 'psscan', 'pstree', 'psxview', 'psaux'}
PAGE = 12
_MAX_INDICES = 250_000
_PAGES = OrderedDict()
_LOCK = Lock()


def _matching(conn, job, column, pid, offset, process_table):
    """Keep only index numbers to avoid rescanning large, immutable runs on 'more'."""
    cacheable = not process_table and job['row_count'] >= 5000
    key = (str(db.DATA), job['id'], job['created'], job['finished'], job['row_count'], column, pid)
    if cacheable:
        with _LOCK:
            indices = _PAGES.get(key)
            if indices is not None:
                _PAGES.move_to_end(key)
        if indices is not None:
            window = indices[offset:offset+PAGE]
            slots = ','.join('?' for _ in window)
            rows = dict(conn.execute(
                f'SELECT idx,data FROM result_rows WHERE run_id=? AND idx IN ({slots})',
                (job['id'], *window))) if window else {}
            for idx in indices:
                yield idx, rows.get(idx)
            return
    indices = array('q')
    # Match the timeline's decimal IDs, including zero-padded strings. The
    # JSON type guard prevents a boolean from becoming PID 0 or 1.
    path = '$.' + column
    rows = conn.execute("""SELECT idx,data FROM result_rows
        WHERE run_id=? AND ltrim(CAST(json_extract(data,?) AS TEXT),'0')=?
          AND json_type(data,?) IN ('integer','text') AND json_extract(data,?)!=''
        ORDER BY idx""", (job['id'], path, str(pid).lstrip('0'), path, path))
    for idx, data in rows:
        if cacheable:
            indices.append(idx)
            if len(indices) > _MAX_INDICES:
                cacheable = False
        yield idx, data
    if cacheable:
        with _LOCK:
            _PAGES[key] = indices
            while len(_PAGES) > 24 or sum(map(len, _PAGES.values())) > _MAX_INDICES:
                _PAGES.popitem(last=False)


def _instant(value):
    if not isinstance(value, str):
        return None
    try:
        t = datetime.fromisoformat(value.replace(' UTC', '+00:00').replace('Z', '+00:00'))
        return t.astimezone(timezone.utc) if t.tzinfo else None
    except (ValueError, OverflowError):
        return None


def _first(data, *keys):
    for k in keys:
        v = data.get(k)
        if isinstance(v, (int, str)) and str(v).strip() and str(v) not in ('N/A', '-'):
            return str(v)[:512]
    return ''


def _preview(data, name):
    process = _first(data, 'ImageFileName', 'Process', 'Owner', 'COMM', 'Comm', 'ProcessName')
    if name in PROCESS:
        bits = [process, 'PID ' + _first(data, *PID_FIELDS)]
        if ppid := _first(data, 'PPID', 'Ppid', 'ppid'):
            bits.append('PPID ' + ppid)
        bits.append(_first(data, 'CreateTime', 'StartTime'))
    elif name in ('netscan', 'netstat', 'sockstat', 'lsof', 'sockscan') and 'LocalAddr' in data:
        bits = [_first(data, 'Proto'), f"{data.get('LocalAddr')}:{data.get('LocalPort')} → "
                 f"{data.get('ForeignAddr')}:{data.get('ForeignPort')}", _first(data, 'State')]
    else:
        bits = [_first(data, 'Args', 'CommandLine', 'Path', 'Name', 'FileName', 'Start VPN', 'Virtual',
                       'Offset', 'HandleValue', 'Base', 'Address'), _first(data, 'Type', 'Protection', 'Size')]
    return ' · '.join(v for v in bits if v) or process


def related(case_id, pid, only_run='', child=False, offset=0):
    """Bound previews per group. Matching is exact and never scans unrelated cases."""
    groups = []
    identities = set()
    lifetimes = {}
    seen_names = set()
    bookmarks = 0
    with db.connection() as conn:
        conn.execute('BEGIN')
        sql = """SELECT id,plugin,columns_json,created,finished,row_count FROM runs
            WHERE case_id=? AND status='completed' AND coalesce(purpose,'analysis')!='pipeline'
            AND plugin!='studio.Pipeline' AND row_count>0"""
        args = [case_id]
        jobs = conn.execute(sql + " ORDER BY created DESC,id DESC", args).fetchall()
        saved = {(r[0],r[1]) for r in conn.execute(
            "SELECT run_id,row_idx FROM bookmarks WHERE case_id=?", (case_id,))}
        # Read process tables first, so that later rows can be checked against their lifetimes.
        for job in sorted(jobs, key=lambda r: r["plugin"].split('.')[-1].lower() not in PROCESS):
            name = job['plugin'].split('.')[-1].lower()
            other = only_run and job['id'] != only_run
            if other and name not in PROCESS:
                continue
            columns = json.loads(job['columns_json'])
            for children in ([False] if other else [False,True] if not only_run or child else [False]):
                if children and name not in PROCESS:
                    continue
                choices = ('PPID','Ppid','ppid') if children else PID_FIELDS
                column = next((key for key in choices if key in columns), None)
                if not column:
                    continue
                items = []
                hits = 0
                for idx, encoded in _matching(conn, job, column, pid, offset, name in PROCESS):
                    marked = (job['id'],idx) in saved
                    bookmarks += int(marked and not other and (not only_run or children == child))
                    hits += 1
                    keep = offset < hits <= offset + PAGE
                    if not keep and (children or name not in PROCESS):
                        continue
                    data = json.loads(encoded)
                    if name in PROCESS and not children:
                        started = _instant(data.get('CreateTime') or data.get('StartTime'))
                        ended = _instant(data.get('ExitTime'))
                        if started:
                            identities.add(started)
                            lifetimes[started] = ended or lifetimes.get(started)
                        label = _first(data,'ImageFileName','Process','COMM','Comm')
                        if label:
                            seen_names.add(label.casefold())
                    if keep:
                        when = _instant(data.get('Created') or data.get('LoadTime') or
                                        ((data.get('CreateTime') or data.get('StartTime')) if children else None))
                        items.append({'index':idx,'preview':_preview(data,name),'bookmarked':marked,'when':when})
                if hits and not other and (not only_run or children == child):
                    groups.append({'run':job['id'],'plugin':job['plugin'],'created':job['created'],
                                   'children':children,'total':hits,'rows':items})
    # An earlier run may contain a missing lifetime for a reused PID. Decide
    # only after all parent rows have been collected, including paged requests.
    for group in groups:
        for item in group['rows']:
            when = item.pop('when')
            item['outside'] = bool(when and lifetimes and not any(
                start <= when and (not end or when <= end) for start,end in lifetimes.items()))
    return {'pid':pid, 'groups':groups, 'bookmarks':bookmarks,
            'ambiguous':len(identities)>1 or len(seen_names)>1}
