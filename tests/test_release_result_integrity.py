import csv
import io
import json

import pytest
from fastapi.testclient import TestClient

from volstudio import db
from volstudio.app import app
from volstudio.security import API_TOKEN, TOKEN_HEADER


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DATA', tmp_path / 'profile')
    db.init()
    db.execute("""INSERT INTO cases(id,name,path,os,size,created)
        VALUES('case','Synthetic','synthetic','unknown',0,?)""", (db.now(),))
    client = TestClient(app, headers={TOKEN_HEADER: API_TOKEN})
    try:
        yield client
    finally:
        client.close()


def save_rows(records):
    columns = list(dict.fromkeys(key for row in records for key in row))
    with db.connection() as conn:
        conn.execute("""INSERT INTO runs(id,case_id,plugin,params,status,created,row_count,columns_json)
            VALUES('run','case','qa.Synthetic','{}','completed',?,?,?)""",
            (db.now(), len(records), json.dumps(columns)))
        conn.executemany("INSERT INTO result_rows VALUES('run',?,0,?)",
                         ((idx, json.dumps(row)) for idx, row in enumerate(records)))


def test_long_facet_values_round_trip_to_filters_and_exports(api):
    prefix = 'Ж' * 9000
    values = [prefix + 'a', prefix + 'b', prefix + 'a', 'legacy' * 125]
    save_rows([{'Text': value} for value in values])
    items = api.get('/api/runs/run/values', params={'column': 'Text'}).json()['values']
    first = next(item for item in items if item['value'] == values[0])
    assert first['count'] == 2
    assert first['token'] != next(item['token'] for item in items if item['value'] == values[1])

    def selection(token, exclude=False):
        return {'filters': json.dumps({'Text': {'values': [token], 'exclude': exclude}}, ensure_ascii=False)}

    chosen = selection(first['token'])
    table = api.get('/api/runs/run/rows', params=chosen)
    assert table.status_code == 200
    assert [row['index'] for row in table.json()['rows']] == [0, 2]
    csv_response = api.get('/api/runs/run/export', params=chosen)
    rows = csv.DictReader(io.StringIO(csv_response.content.decode('utf-8-sig')))
    assert [row['Text'] for row in rows] == [values[0], values[2]]
    excluded = selection(first['token'], exclude=True)
    result = api.get('/api/runs/run/export', params={**excluded, 'format': 'json'})
    assert [row['Text'] for row in result.json()] == [values[1], values[3]]
    for value, expected in ((values[0], [0, 2]), (values[3], [3])):
        legacy = api.get('/api/runs/run/rows', params=selection('text:' + value))
        assert legacy.status_code == 200
        assert [row['index'] for row in legacy.json()['rows']] == expected

    for endpoint, query, result_key in (
        ('/api/runs/run/values', {'column': 'Text', 'search': 'Жb'}, 'values'),
        ('/api/runs/run/rows', {'q': 'Жb'}, 'rows'),
        ('/api/cases/case/result-search', {'q': 'Жb'}, 'matches'),
    ):
        response = api.get(endpoint, params=query)
        assert response.status_code == 200
        matches = response.json()[result_key]
        assert len(matches) == 1
        if result_key == 'values':
            assert matches[0]['value'] == values[1]
        else:
            assert matches[0]['index'] == 1
