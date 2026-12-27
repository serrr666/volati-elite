"""Typed column-value filters; SQL identifiers and values are never interpolated."""
import json
from fastapi import HTTPException
from .db import compact_filter_token

BIG = "j.type='integer' AND (j.value>9007199254740991 OR j.value< -9007199254740991)"
EXACT = f"CASE WHEN {BIG} THEN studio_exact_number(result_rows.data,j.key) ELSE j.value END"
# SQLite's default formatting of REAL rounds to 15 significant digits. The
# stored JSON has the shortest round-trip spelling used by the renderer.
SPELLING = f"CASE WHEN j.type='real' OR ({BIG}) THEN studio_exact_number(result_rows.data,j.key) ELSE CAST(j.value AS TEXT) END"
TOKEN = "studio_filter_token(coalesce(j.type,'missing')||':'||coalesce(("+SPELLING+"),''))"

# Newer renderers store large integers as decimal strings. Older cases may
# contain actual JSON integers exceeding SQLite's signed 64-bit range.
WIDE_TEXT = "j.type='text' AND length(j.value)>=16 AND (j.value GLOB '[0-9]*' OR j.value GLOB '-[0-9]*')"
VALUE_ORDER = f"""CASE WHEN {WIDE_TEXT} THEN coalesce(studio_wide_integer(j.value),studio_text_sort_key(j.value))
    WHEN {BIG} THEN CAST(j.value AS REAL)
    WHEN typeof(j.value)='text' THEN studio_text_sort_key(j.value) ELSE j.value END"""
TIE_ORDER = f"""CASE WHEN (j.type IN ('integer','real') AND (j.value>9007199254740991 OR j.value< -9007199254740991))
    OR ({WIDE_TEXT} AND studio_wide_integer(j.value) IS NOT NULL)
    THEN studio_wide_order_key(result_rows.data,j.key) END"""

def ordering(columns, column, direction):
    if not column:
        return '', 'idx', ()
    if column not in columns:
        raise HTTPException(422, 'Unknown sort column')
    sql_direction = 'DESC' if direction == 'desc' else 'ASC'
    join = ' LEFT JOIN json_each(result_rows.data) j ON j.key=? '
    return join, f'{VALUE_ORDER} {sql_direction},{TIE_ORDER} {sql_direction},idx', (column,)

def decode(encoded,columns):
    if not encoded:return {}
    try:
        if len(encoded)>16000:raise ValueError()
        rules=json.loads(encoded)
        if not isinstance(rules,dict) or len(rules)>32:raise ValueError()
        for column,rule in rules.items():
            if column not in columns or not isinstance(rule,dict) or set(rule)!={'exclude','values'}:raise ValueError()
            if type(rule['exclude']) is not bool or not isinstance(rule['values'],list) or len(rule['values'])>1000:raise ValueError()
            # Older versions returned the entire typed value as the token.
            # The overall request limit already bounds normalization of those values.
            if any(not isinstance(v,str) for v in rule['values']):raise ValueError()
        return rules
    except (ValueError,TypeError):raise HTTPException(422,'Invalid column value filters')

def predicate(run_id,columns,q='',encoded='',ignore=None):
    if len(q)>1000:raise HTTPException(422,'Search text exceeds the 1,000 character limit')
    where='result_rows.run_id=?';args=[run_id]
    if q:where+=' AND studio_contains(result_rows.data,?)';args.append(q)
    for column,rule in decode(encoded,columns).items():
        if column==ignore:continue
        values=list(dict.fromkeys(compact_filter_token(token) for token in rule['values']))
        if not values:
            if not rule['exclude']:where+=' AND 0'
            continue
        # LEFT JOIN includes rows where a plugin omitted the selected field.
        where+=" AND (SELECT "+TOKEN+" FROM (SELECT 1) LEFT JOIN json_each(result_rows.data) j ON j.key=?) "+('NOT IN' if rule['exclude'] else 'IN')+' ('+','.join('?' for _ in values)+')'
        args.extend([column,*values])
    return where,args

def values_page(db,run_id,columns,column,q,encoded,search,offset,limit):
    if column not in columns:raise HTTPException(422,'Unknown result column')
    if len(search)>1000:raise HTTPException(422,'Value search is too long')
    where,args=predicate(run_id,columns,q,encoded,ignore=column)
    if search:
        searchable = f"CASE WHEN j.type IN ('true','false') THEN j.type ELSE {SPELLING} END"
        where += f" AND instr(studio_casefold(coalesce(({searchable}),'')),studio_casefold(?))>0"
        args.append(search)
    offset=max(0,offset);limit=min(200,max(1,limit))
    rows=db.all_rows("SELECT "+TOKEN+" token,j.type type,"+EXACT+" value,COUNT(*) count FROM result_rows LEFT JOIN json_each(result_rows.data) j ON j.key=? WHERE "+where+f" GROUP BY token ORDER BY {VALUE_ORDER},{TIE_ORDER},token LIMIT ? OFFSET ?",[column,*args,limit+1,offset])
    return {'values':rows[:limit],'has_more':len(rows)>limit,'offset':offset}


def matching_preview(row, needle):
    def find(value):
        if isinstance(value, dict):
            value = value.values()
        elif not isinstance(value, list):
            if value is None:
                return None
            text = str(value)
            offset = text.casefold().find(needle)
            if offset < 0:
                return None
            # Case folding can expand a character, for example ß into ss.
            start = 0
            if offset > 72:
                folded_length = 0
                for start, char in enumerate(text):
                    folded_length += len(char.casefold())
                    if folded_length > offset - 72:
                        break
            stop = min(len(text), start + max(240, len(needle) + 145))
            return ('…' if start else '') + text[start:stop] + ('…' if stop < len(text) else '')
        return next((match for item in value if (match := find(item)) is not None), None)

    for column, value in row.items():
        if (match := find(value)) is not None:
            return column, match
    return None


def match_context(row, matched_column):
    process = next((name for name in ('Process','Owner','ImageFileName','Comm','COMM')
                    if name != matched_column and isinstance(row.get(name), str) and row[name].strip()), None)
    pid = row.get('PID')
    pieces = []
    if process:
        pieces.append(row[process][:96])
    if matched_column != 'PID' and str(pid).isdecimal():
        pieces.append(f'PID {pid}')
    return ' · '.join(pieces)


def search_case(db, case_id, query, cursor, *, extended=False):
    """Scan a bounded range of saved rows per request, in stable run and row order."""
    try:
        boundary = json.loads(cursor) if cursor else None
        if (boundary is not None and (not isinstance(boundary, list) or len(boundary) != 3
                or not all(isinstance(item, str) for item in boundary[:2])
                or type(boundary[2]) is not int or not 0 <= boundary[2] <= 2**63 - 1)):
            raise ValueError()
    except ValueError:
        raise HTTPException(422, 'Invalid search cursor') from None

    limit = 50
    budget = 24000 if extended else 3000
    scanned = 0
    remaining_bytes = 12 * 1024 * 1024
    matches = []
    needle = query.casefold()
    # Resume even when a run was removed between requests. The boundary cannot
    # expand the case filter, and newly completed/saved runs appear on refresh.
    where = "case_id=? AND status='completed' AND row_count>0"
    args = [case_id]
    if boundary:
        where += ' AND (created,id)<=(?,?)'
        args.extend(boundary[:2])
    with db.connection() as conn:
        # A stable read snapshot prevents concurrent run deletion from changing
        # the data between the run lookup and its row reads.
        conn.execute('BEGIN')
        runs = conn.execute('SELECT id,plugin,created FROM runs WHERE '+where+' ORDER BY created DESC,id DESC', args)
        previous_run = None
        previous_index = -1
        for run in runs:
            after = boundary[2] if boundary and [run['created'],run['id']] == boundary[:2] else -1
            rows = conn.execute('SELECT idx,data FROM result_rows WHERE run_id=? AND idx>? ORDER BY idx LIMIT ?',
                                (run['id'], after, budget+1))
            for row in rows:
                budget -= 1
                scanned += 1
                encoded = row['data']
                if extended:
                    remaining_bytes -= len(encoded)
                match = None
                if not db.unlikely_match(encoded, needle):
                    data = json.loads(encoded)
                    match = matching_preview(data, needle)
                if match is not None:
                    if len(matches) == limit:
                        # Resume just before the unreturned match. Rows between
                        # hits 50 and 51 have already been counted and scanned.
                        checkpoint = [previous_run['created'],previous_run['id'],previous_index]
                        return {'matches':matches, 'scanned':scanned-1, 'next_cursor':json.dumps(checkpoint)}
                    column, preview = match
                    matches.append({'run_id':run['id'], 'plugin':run['plugin'], 'created':run['created'],
                                    'index':row['idx'], 'column':column, 'preview':preview,
                                    'context':match_context(data,column)})
                previous_run,previous_index = run,row['idx']
                if not budget or remaining_bytes <= 0:
                    remaining = next(rows,None) is not None or next(runs,None) is not None
                    return {'matches':matches, 'scanned':scanned, 'next_cursor':json.dumps([run['created'],run['id'],row['idx']]) if remaining else None}
    return {'matches':matches, 'scanned':scanned, 'next_cursor':None}
