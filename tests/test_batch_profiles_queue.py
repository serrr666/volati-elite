import pytest
from fastapi.testclient import TestClient

from volstudio import catalog, db, runner
from volstudio.app import app
from volstudio.security import API_TOKEN, TOKEN_HEADER


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DATA', tmp_path / 'profile')
    monkeypatch.setattr(runner, 'start', lambda: None)
    monkeypatch.setattr(runner, 'shutdown', lambda: None)
    monkeypatch.setattr(runner, 'STOP', runner.threading.Event())
    monkeypatch.setattr(runner, 'WAKE', runner.threading.Event())
    monkeypatch.setattr(catalog, 'refresh', lambda *_: None)
    pid = {'name': 'pid', 'optional': True, 'type': 'list_int', 'default': None}
    plugins = [{'id': f'{platform}.pslist.PsList', 'os': platform, 'args': [pid]}
               for platform in ['windows', 'linux']]
    plugins.append({'id': 'banners.Banners', 'os': 'generic', 'args': []})
    monkeypatch.setattr(catalog, 'CATALOG', {'version': 'test', 'plugins': plugins})
    with TestClient(app, headers={TOKEN_HEADER: API_TOKEN}) as api:
        db.execute("""INSERT INTO cases(id,name,path,os,kind,size,created,hash_status)
                      VALUES('win','Case','Synthetic','windows','demo',0,?,'complete')""", (db.now(),))
        yield api


def request(pid='4 0x10', platform='windows'):
    return {'plugin': f'{platform}.pslist.PsList', 'params': {'pid': pid}}


def enqueue(client, count=3):
    response = client.post('/api/cases/win/runs/batch', json={'runs': [request()] * count})
    assert response.status_code == 201
    return [run['id'] for run in response.json()]


def order(client):
    return [run['id'] for run in client.get('/api/workspace/activity').json()['active']]


def test_profile_survives_restart_and_settings_changes_without_leaking_into_runs(client):
    endpoint = '/api/batch-profiles'
    body = {'name': '  Проверка  ', 'runs': [request(), {'plugin': 'banners.Banners', 'params': {}}]}
    profile = client.post(endpoint, json=body).json()
    assert profile['name'] == 'Проверка' and profile['os'] == 'windows'
    assert profile['runs'] == body['runs']
    db.init()
    db.save_settings({'theme': 'light'})
    assert client.get(endpoint).json() == [profile]
    assert client.post(endpoint, json={**body, 'name': 'ПРОВЕРКА'}).status_code == 409
    assert client.get('/api/cases/win/runs').json() == []
    queued = client.post('/api/cases/win/runs/batch', json={'runs': profile['runs']}).json()
    assert queued[0]['params']['pid'] == [4, 16]
    assert not any(key.startswith('batch-profile:') for key in queued[0]['settings'])
    path = endpoint + '/' + profile['id']
    edit = {'name': 'Renamed', 'runs': [request('17')]}
    assert client.put(path, json=edit).json() == {**profile, **edit}
    assert client.delete(path).status_code == 200
    assert client.put(path, json=edit).status_code == 404
    assert client.get(endpoint).json() == []
    assert db.settings()['theme'] == 'light'


@pytest.mark.parametrize('bad', [
    {'name': '  ', 'runs': [request()]}, {'name': 'test', 'runs': []},
    {'name': 'test', 'runs': [request('invalid')]},
    {'name': 'test', 'runs': [request(), request(platform='linux')]},
    {'name': 'test', 'runs': [request(), request()]},
    {'name': 'test', 'runs': [{'plugin': 'absent'}]},
])
def test_bad_profiles_do_not_overwrite_saved_parameters(client, bad):
    endpoint = '/api/batch-profiles'
    saved = client.post(endpoint, json={'name': 'ok', 'runs': [request()]}).json()
    assert client.put(endpoint + '/' + saved['id'], json=bad).status_code == 422
    assert client.get(endpoint).json() == [saved]


def test_reorder_controls_worker_order_across_restart_and_new_arrivals(client, monkeypatch):
    monkeypatch.setattr(db, 'now', lambda: '2026-01-01T00:00:00Z')
    first, second, third = enqueue(client)
    assert order(client) == [first, second, third]
    move = {'direction': 'up', 'neighbor_id': first}
    assert client.post(f'/api/queue/{third}/move', json=move).status_code == 409
    assert client.post(f'/api/queue/{second}/move', json=move).status_code == 200
    db.init()
    last, = enqueue(client, 1)
    assert order(client) == [second, first, third, last]
    assert len(db.all_rows('SELECT DISTINCT created FROM runs')) == 1
    monkeypatch.setattr(runner.time, 'sleep', lambda _seconds: None)
    assert runner.execute()
    assert db.one("SELECT id FROM runs WHERE status='completed'")['id'] == second
    assert client.post(f'/api/queue/{second}/move', json=move).status_code == 409
    assert order(client) == [first, third, last]


def test_cancel_pending_and_all_only_touch_confirmed_active_jobs(client):
    first, pending, done, failed = enqueue(client, 4)
    db.update_run(first, status='running')
    db.update_run(done, status='completed')
    db.update_run(failed, status='failed')
    new, = enqueue(client, 1)
    targets = [first, pending, done, failed]
    endpoint = '/api/queue/cancel'
    assert client.post(endpoint, json={'scope': 'pending', 'ids': targets}).json()['cancelled'] == [pending]
    assert order(client) == [first, new]
    assert client.post(endpoint, json={'scope': 'all', 'ids': targets}).json()['cancelled'] == [first]
    assert order(client) == [new]
    assert db.one('SELECT status FROM runs WHERE id=?', (done,))['status'] == 'completed'
    retry = client.post(f'/api/runs/{failed}/retry')
    assert retry.status_code == 201 and retry.json()['params']['pid'] == [4, 16]
    assert db.one('SELECT status FROM runs WHERE id=?', (failed,))['status'] == 'failed'
    assert order(client) == [new, retry.json()['id']]


def test_cancel_preserves_detection_state_contract(client):
    pending, = enqueue(client, 1)
    db.update_run(pending, purpose='detection-banners')
    db.execute("UPDATE cases SET detect_status='banners'")
    client.post('/api/queue/cancel', json={'scope': 'pending', 'ids': [pending]})
    assert db.one('SELECT detect_status FROM cases')['detect_status'] == 'cancelled'
