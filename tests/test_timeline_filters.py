import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from volstudio import db, timeline
from volstudio.app import app
from volstudio.security import API_TOKEN, TOKEN_HEADER


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DATA', tmp_path)
    db.init()
    with db.connection() as c:
        for case in ('A', 'B'):
            c.execute("""INSERT INTO cases(id,name,path,os,size,created)
                         VALUES (?,?,?,'windows',0,?)""", (case, case, case, db.now()))
    # Exercise the route against stored data without starting background workers.
    session = TestClient(app, headers={TOKEN_HEADER: API_TOKEN})
    yield session
    session.close()


def add_run(rid, rows, plugin='windows.pslist.PsList', case='A', status='completed', purpose='analysis', params=None):
    with db.connection() as c:
        c.execute("""INSERT INTO runs(id,case_id,plugin,params,status,created,row_count,purpose)
                     VALUES (?,?,?,?,?,?,?,?)""",
                  (rid, case, plugin, json.dumps(params or {}), status, db.now(), len(rows), purpose))
        c.executemany('INSERT INTO result_rows VALUES (?,?,0,?)',
                      [(rid, i, json.dumps(row)) for i, row in enumerate(rows)])


def fetch(client, **params):
    response = client.get('/api/cases/A/timeline', params={
        'deduplicate': True, 'histogram': True, 'scope': 'analysis', **params,
    })
    assert response.status_code == 200, response.text
    result = response.json()
    assert sum(b['count'] for b in result['histogram']) == result['total']
    return result


def test_process_rerun_does_not_hide_unfiltered_rows_and_each_source_opens(client):
    at = '2026-03-20T08:00:00Z'
    process = {'PID': 42, 'ImageFileName': 'tool.exe', 'CreateTime': at}
    add_run('full', [process, {**process, 'PID': 4242, 'PPID': 42}])
    add_run('filtered', [process], params={'pid': [42]})
    add_run('scan', [{**process, 'Offset(P)': '0xff', 'CreateTime': '2026-03-20T10:00:00+02:00'}],
            plugin='windows.psscan.PsScan')
    add_run('pipeline', [process], 'studio.Pipeline', purpose='pipeline')
    add_run('foreign', [process], case='B')
    add_run('failed', [process], status='failed')
    result = fetch(client)
    assert result['total'] == 2 and result['examined_rows'] == 4
    first = fetch(client, pid='042')
    assert first['total'] == 1
    sources = first['events'][0]['sources']
    assert [s['run_id'] for s in sources] == ['filtered', 'full', 'scan']
    for source in sources:
        row = client.get(f"/api/runs/{source['run_id']}/rows/{source['row_idx']}").json()
        assert row['data'][source['field']] == source['original']
    assert fetch(client, deduplicate=False)['total'] == 4
    assert fetch(client, scope='all', deduplicate=False)['total'] == 5
    assert fetch(client, scope='all', run_id=['full', 'filtered', 'full'])['total'] == 2
    assert fetch(client, scope='all', run_id='pipeline')['total'] == 1
    for rid in ('foreign', 'failed', 'missing'):
        assert client.get('/api/cases/A/timeline', params={'run_id': ['full', rid]}).status_code == 404


def test_utc_inclusive_bounds_pid_zero_fields_and_distinct_artifacts(client):
    at = '2026-01-02T03:00:00.000001+03:00'
    module = {'PID': 0, 'Process': 'same', 'Name': 'a.dll', 'LoadTime': at}
    add_run('modules', [module, {**module, 'Name': 'b.dll'}, {**module, 'PID': '00', 'Name': 'c.dll'},
                        {'PPID': 0, 'LoadTime': at}, {**module, 'PID': False}, {**module, 'PID': '0x10'}],
            'windows.dlllist.DllList')
    add_run('more', [dict(reversed(list(module.items())))], 'windows.dlllist.DllList')
    add_run('days', [{'PID': 0, 'CreateTime': '2026-01-01T23:59:59.999999Z',
                      'ExitTime': '2026-01-03T00:00:00Z'}])
    result = fetch(client, start='2026-01-02', end='2026-01-02', pid=0)
    assert result['total'] == 3
    assert sorted(len(e['sources']) for e in result['events']) == [1, 1, 2]
    assert fetch(client, pid=0, start=at, end='2026-01-02T00:00:00.000001Z', q='A.DLL')['total'] == 1
    assert fetch(client, pid=0, end='2026-01-02T00:00:00Z')['total'] == 1
    assert fetch(client, pid=0, start='2026-01-02T00:00:00.000002Z')['total'] == 1
    for bad in ({'start': '2026-01-01T11:00'}, {'end': 'wrong'}, {'pid': '-1'}, {'pid': '1.0'},
                {'start': '2026-01-03', 'end': '2026-01-01'}):
        assert client.get('/api/cases/A/timeline', params=bad).status_code == 422


def test_histogram_and_pagination_span_timestamp_ties_and_refresh(client, monkeypatch):
    date = datetime(2026, 1, 1, tzinfo=timezone.utc)
    rows = [{'PID': n, 'CreateTime': (date + timedelta(seconds=n // 175)).isoformat()}
            for n in range(536)]
    add_run('full', rows)
    add_run('again', rows[9:200])
    first = fetch(client, limit=53)
    assert first['total'] == 536
    assert [b['count'] for b in first['histogram'] if b['count']] == [175, 175, 175, 11]
    seen = []
    calls = 0
    original = timeline.identity

    def counted(*args):
        nonlocal calls
        calls += 1
        return original(*args)

    monkeypatch.setattr(timeline, 'identity', counted)
    for offset in range(0, 536, 53):
        page = fetch(client, offset=offset, limit=53)
        assert page['histogram'] == first['histogram']
        seen.extend(event['data']['PID'] for event in page['events'])
    assert sorted(seen) == list(range(536))
    assert calls < (536 + 191) * 11  # no full recount for each page
    assert not fetch(client, offset=536)['events']
    add_run('new', [{'PID': 900, 'CreateTime': date.isoformat()}])
    assert fetch(client)['total'] == 537


def test_timeline_pid_avoids_unrelated_tables_and_repeated_empty_scan(client, monkeypatch):
    at = '2026-03-20T08:00:00Z'
    add_run('files', [{'Name': str(i), 'Created': at} for i in range(500)], 'windows.mftscan.MFTScan')
    db.update_run('files', columns_json='["Name","Created"]')
    add_run('p', [{'PID': 42, 'CreateTime': at}])
    original = timeline.process_id
    checked = []

    def count(data):
        checked.append(data)
        return original(data)

    monkeypatch.setattr(timeline, 'process_id', count)
    assert fetch(client, pid=99)['total'] == 0
    assert checked == [{'PID': 42, 'CreateTime': at}]
    assert fetch(client, pid=99)['total'] == 0
    assert len(checked) == 1
    assert fetch(client, pid=42)['total'] == 1
    add_run('more', [{'ProcessId': 99, 'Created': at}])
    assert fetch(client, pid=99)['total'] == 1


def test_process_card_uses_all_parent_lifetimes_before_flagging_children(client):
    first = '2026-01-01T00:00:00Z'
    later = '2026-01-01T00:10:00Z'
    add_run('old', [{'PID': '0042','CreateTime': first, 'ExitTime': '2026-01-01T00:05:00Z'}])
    add_run('new', [{'PID': 42, 'CreateTime': later},
                    {'PID': 43, 'PPID': '042', 'CreateTime': '2026-01-01T00:04:00Z'},
                    {'PID': 44, 'PPID': 42, 'CreateTime': '2026-01-01T00:06:00Z'}])
    for rid, created in [('old', first), ('new', later)]:
        db.update_run(rid, columns_json='["PID","PPID","CreateTime","ExitTime"]', created=created)
    card = client.get('/api/cases/A/process/42').json()
    assert card['ambiguous'] is True
    children = next(group for group in card['groups'] if group['children'])
    assert [row['outside'] for row in children['rows']] == [False, True]
    query = client.get('/api/cases/A/process/42?run_id=new&children=true').json()
    assert query['groups'] == [children]


def test_process_card_cached_indices_keep_live_bookmark_state_and_exact_id(client):
    rows = [{'ProcessId': value} for value in (0, False, '', '000', '00x', None, '01', 1.0, True)]
    rows.extend({'ProcessId': '001', 'Name': str(i)} for i in range(5001))
    add_run('m', rows, 'windows.dlllist.DllList')
    db.update_run('m', columns_json='["ProcessId","Name"]')
    assert client.get('/api/cases/A/process/0').json()['groups'][0]['total'] == 2
    card = client.get('/api/cases/A/process/1').json()
    assert card['groups'][0]['total'] == 5002
    assert card['bookmarks'] == 0
    db.execute("""INSERT INTO bookmarks(id,case_id,run_id,row_idx,created)
                  VALUES('bookmark','A','m',20,?)""", (db.now(),))
    more = client.get('/api/cases/A/process/1?run_id=m&offset=12').json()
    assert more['bookmarks'] == 1
    assert more['groups'][0]['rows'][0]['index'] == 20
    assert more['groups'][0]['rows'][0]['bookmarked'] is True


def test_timeline_page_excludes_following_large_tie(client, monkeypatch):
    a = '2026-03-20T08:00:00Z'
    b = '2026-03-20T08:00:01Z'
    add_run('p', [{'PID': i, 'CreateTime': a if i < 100 else b} for i in range(1250)])
    assert fetch(client, limit=100)['total'] == 1250
    original = timeline.identity
    calls = []

    def counted(plugin, field, encoded):
        calls.append(json.loads(encoded)['PID'])
        return original(plugin, field, encoded)

    monkeypatch.setattr(timeline, 'identity', counted)
    first = fetch(client, limit=100)
    assert [row['data']['PID'] for row in first['events']] == list(range(100))
    assert max(calls) < 100
    mixed = fetch(client, offset=88, limit=53)
    assert [row['data']['PID'] for row in mixed['events']] == list(range(88, 141))
    last = fetch(client, offset=1200)
    assert [row['data']['PID'] for row in last['events']] == list(range(1200, 1250))
