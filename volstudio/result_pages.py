"""Read a filtered snapshot in one pass. Cache only immutable row numbers."""
from array import array
from collections import OrderedDict
from hashlib import sha256
from threading import Lock

from . import db, result_filters

# At most 16 MiB across cases. No row contents, search terms or filter values.
_MAX_INDICES = 2_000_000
_CACHE = OrderedDict()
_LOCK = Lock()


def filtered_page(run, columns, query, filters, sort, direction, offset, limit):
    run_id = run["id"]
    where, args = result_filters.predicate(run_id, columns, query, filters)
    join, order, sort_args = result_filters.ordering(columns, sort, direction)
    digest = sha256(repr((query, filters, sort, direction)).encode('utf-8')).digest()
    key = (str(db.DATA), run_id, run["created"], run.get("finished"), run["row_count"], digest)
    cacheable = run["status"] == "completed" and run["row_count"] <= _MAX_INDICES
    indices = None
    if cacheable:
        with _LOCK:
            indices = _CACHE.get(key)
            if indices is not None:
                _CACHE.move_to_end(key)
    with db.connection() as conn:
        conn.execute("BEGIN")
        if indices is None:
            sql = 'SELECT result_rows.idx FROM result_rows' + join + ' WHERE ' + where + ' ORDER BY ' + order
            stream = conn.execute(sql, [*sort_args, *args])
            if cacheable:
                indices = array('q', (r[0] for r in stream))
                with _LOCK:
                    _CACHE[key] = indices
                    while len(_CACHE) > 24 or sum(map(len, _CACHE.values())) > _MAX_INDICES:
                        _CACHE.popitem(last=False)
            else:
                # The largest results use fixed memory even for very broad filters.
                page, total = [], 0
                for item in stream:
                    if offset <= total < offset + limit:
                        page.append(item[0])
                    total += 1
        if indices is not None:
            total, page = len(indices), indices[offset:offset+limit]
        if not page:
            return total, []
        placeholders = ','.join('?' for _ in page)
        rows = conn.execute(f'SELECT * FROM result_rows WHERE run_id=? AND idx IN ({placeholders})',
                            (run_id, *page))
        by_index = {row['idx']: row for row in rows}
        return total, [by_index[i] for i in page if i in by_index]
