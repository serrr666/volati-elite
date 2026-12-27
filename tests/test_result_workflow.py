import csv
import hashlib
import io
import json
import os
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from volstudio import catalog, db, run_deletion, runner
from volstudio.app import app
from volstudio.security import API_TOKEN, TOKEN_HEADER


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DATA', tmp_path / 'profile')
    monkeypatch.setattr(catalog, 'refresh', lambda *_: None)
    monkeypatch.setattr(runner, 'start', lambda: None)
    monkeypatch.setattr(runner, 'shutdown', lambda: None)
    with TestClient(app, headers={TOKEN_HEADER: API_TOKEN}) as api:
        db.execute("""INSERT INTO cases(id,name,path,os,kind,size,created,hash_status,notes)
            VALUES('case','QA','SYNTHETIC','windows','demo',0,?,'complete','keep notes')""", (db.now(),))
        yield api


def insert_run(run_id, plugin, *, sha='a' * 64, status='completed', error=None, output=None):
    db.execute("""INSERT INTO runs(id,case_id,plugin,params,status,created,input_sha256,error,output_dir)
        VALUES(?,'case',?,'{}',?,?,?,?,?)""", (run_id, plugin, status, db.now(), sha, error, output))


def insert_row(run_id, data):
    db.execute('INSERT INTO result_rows VALUES(?,0,0,?)', (run_id, json.dumps(data)))


def test_failed_image_verification_keeps_saved_result_pipelines_usable(client,tmp_path):
    db.execute("UPDATE cases SET path=?,kind='evidence',hash_status='pending' WHERE id='case'",(str(tmp_path/'missing.mem'),))
    insert_run('saved','windows.pslist.PsList')
    insert_row('saved',{'PID':17})
    db.update_run('saved',row_count=1,columns_json='["PID"]')
    insert_run('waiting','windows.pslist.PsList',status='queued')
    saved_pipeline={'source':'results','source_run':'saved','steps':[{'op':'select','fields':['PID']}]}
    image_pipeline={'source':'image','steps':[{'op':'select','fields':['Text']}]}
    endpoint='/api/cases/case/pipeline'
    first=client.post(endpoint,json=saved_pipeline)
    second=client.post(endpoint,json=image_pipeline)
    assert first.status_code == second.status_code == 201
    runner.hash_case('case')
    assert db.one("SELECT hash_status FROM cases WHERE id='case'")['hash_status']=='failed'
    runs={r['id']:r['status'] for r in client.get('/api/cases/case/runs').json()}
    assert runs['saved']=='completed' and runs[first.json()['id']]=='queued'
    assert runs['waiting']==runs[second.json()['id']]=='failed'
    assert client.post(endpoint,json=image_pipeline).status_code==409
    assert client.post(endpoint,json=saved_pipeline).status_code==201
    assert client.post('/api/cases/case/runs',json={'plugin':'windows.pslist.PsList'}).status_code==409


def test_exact_values_survive_sort_filter_display_bookmark_and_copy(client):
    insert_run('exact', 'windows.pslist.PsList')
    addresses = [2**64-1, str(2**64-2), 2**53+3, str(2**53+2), -(2**63)-2, -(2**63)-1]
    db.update_run('exact', row_count=len(addresses), columns_json='["Address","Score","CreateTime"]')
    base = '/api/runs/exact'
    for i, address in enumerate(addresses):
        db.execute("INSERT INTO result_rows VALUES('exact',?,0,?)", (i, json.dumps({
            'Address': address, 'Score': 1.0000000000000002 if i else 1.0,
            'CreateTime': '2026-01-01T00:00:00Z',
        })))
    for direction in ('asc','desc'):
        params = {'sort':'Address','direction':direction,'display':True}
        page = client.get(base+'/rows',params=params).json()
        expected = sorted(map(int, addresses),reverse=direction=='desc')
        assert [r['data']['Address'] for r in page['rows']] == list(map(str,expected))
        exported = client.get(base+'/export', params={'format':'json','sort':'Address','direction':direction}).json()
        assert [r['Address'] for r in exported] == sorted(addresses,key=int,reverse=direction=='desc')
    values = client.get(base+'/values', params={'column':'Score'}).json()['values']
    assert [(v['token'],v['count']) for v in values] == [('real:1.0',1), ('real:1.0000000000000002',5)]
    filtered = client.get(base+'/rows', params={'filters':json.dumps({'Score':{'exclude':False,'values':[values[0]['token']]}})})
    assert filtered.json()['rows'][0]['data']['Address'] == addresses[0]
    assert json.loads(client.get(base+'/rows/0/json').json())['Address'] == addresses[0]
    assert client.get(base+'/rows/0',params={'display':True}).json()['data']['Address'] == str(addresses[0])
    assert client.post('/api/cases/case/bookmarks',json={'run_id':'exact','row_idx':0,'note':'check address'}).status_code == 201
    assert client.get('/api/cases/case/bookmarks?display=true').json()[0]['data']['Address'] == str(addresses[0])
    events=client.get('/api/cases/case/timeline?display=true').json()['events']
    assert next(e for e in events if e['row_idx']==0)['data']['Address'] == str(addresses[0])


def test_delete_run_removes_only_its_results(client, tmp_path):
    source = tmp_path / 'evidence.mem'
    source.write_bytes(b'evidence')
    db.execute("UPDATE cases SET path=?,kind='evidence' WHERE id='case'", (str(source),))
    for run_id in ('delete-one', 'keep-one'):
        output = db.DATA / 'cases' / 'case' / 'runs' / run_id
        output.mkdir(parents=True)
        (output / 'artifact.bin').write_bytes(run_id.encode())
        insert_run(run_id, 'windows.pslist.PsList', output=str(output))
        insert_row(run_id, {'PID': 4})
        assert client.post('/api/cases/case/bookmarks', json={
            'run_id': run_id, 'row_idx': 0, 'note': run_id,
        }).status_code == 201
        db.execute('INSERT INTO timeline_events VALUES (?,0,?,?,?)',
                   (run_id, 'CreateTime', db.now(), db.now()))
        db.execute('INSERT INTO timeline_index(run_id,row_count) VALUES (?,1)', (run_id,))

    result = client.delete('/api/runs/delete-one')
    assert result.status_code == 200
    assert result.json() == {'ok': True, 'cleanup_pending': False}
    assert client.delete('/api/runs/delete-one').status_code == 404
    assert [run['id'] for run in client.get('/api/cases/case/runs').json()] == ['keep-one']
    assert client.get('/api/cases/case/notebook').json()['text'] == 'keep notes'
    assert source.read_bytes() == b'evidence'
    root = db.DATA / 'cases' / 'case' / 'runs'
    assert not (root / 'delete-one').exists()
    assert (root / 'keep-one' / 'artifact.bin').read_bytes() == b'keep-one'
    for table in ('result_rows', 'bookmarks', 'timeline_events', 'timeline_index'):
        assert db.all_rows(f'SELECT run_id FROM {table}') == [{'run_id': 'keep-one'}]


def test_delete_run_guards_active_work_and_retries_file_cleanup(client, monkeypatch):
    insert_run('empty', 'windows.pslist.PsList')
    insert_run('dependent', 'studio.Pipeline', status='queued')
    db.execute("UPDATE runs SET purpose='pipeline',params=? WHERE id='dependent'",
               (json.dumps({'source': 'results', 'source_run': 'empty'}),))
    assert client.delete('/api/runs/dependent').status_code == 409
    assert client.delete('/api/runs/empty').status_code == 409
    db.update_run('dependent', status='completed')
    output = db.DATA / 'cases' / 'case' / 'runs' / 'empty'
    output.mkdir(parents=True)
    evidence = output / 'evidence.mem'
    evidence.write_bytes(b'keep')
    db.execute("UPDATE cases SET path=?,kind='evidence' WHERE id='case'", (str(evidence),))
    assert client.delete('/api/runs/empty').status_code == 409
    assert evidence.read_bytes() == b'keep'
    db.execute("UPDATE cases SET kind='demo' WHERE id='case'")

    def blocked(_):
        raise PermissionError('locked')

    with monkeypatch.context() as patch:
        patch.setattr(run_deletion.shutil, 'rmtree', blocked)
        assert client.delete('/api/runs/empty').json() == {'ok': True, 'cleanup_pending': True}
    assert output.exists()
    run_deletion.cleanup_pending()
    assert not output.exists()
    assert db.all_rows('SELECT run_id FROM deleted_run_outputs') == []
    assert [run['id'] for run in client.get('/api/cases/case/runs').json()] == ['dependent']


def test_preferences_hide_recent_without_losing_case_and_preserve_favorites(client):
    favorite = 'windows.filescan.FileScan'
    result = client.put('/api/preferences', json={'hidden_recent_cases': ['case'], 'favorite_plugins': [favorite]})
    assert result.status_code == 200
    assert result.json()['hidden_recent_cases'] == ['case']
    assert client.put('/api/preferences', json={'theme': 'light'}).json()['favorite_plugins'] == [favorite]
    assert client.get('/api/cases/case/notebook').json()['text'] == 'keep notes'
    restored = client.put('/api/preferences', json={'hidden_recent_cases': []}).json()
    assert restored['hidden_recent_cases'] == [] and restored['favorite_plugins'] == [favorite]


@pytest.mark.parametrize('major,info_sha,offset,parameter', [
    ('6', 'a' * 64, '0x12abcd', 'physaddr'),
    ('10', 'a' * 64, '0xfffff80001800008', 'virtaddr'),
    ('6', 'b' * 64, '0x12abcd', None),
])
def test_dumpfiles_uses_address_kind_from_matching_snapshot(client, major, info_sha, offset, parameter):
    insert_run('info', 'windows.info.Info', sha=info_sha)
    insert_run('files', 'windows.filescan.FileScan')
    insert_row('info', {'Variable': 'NtMajorVersion', 'Value': major})
    insert_row('files', {'Offset': offset, 'Name': 'example.txt'})
    assert client.get('/api/runs/files/rows/0/dumpfiles').json() == {'address': offset, 'parameter': parameter}
    assert client.get('/api/runs/info/rows/0/dumpfiles').status_code == 409


def test_case_search_scans_saved_rows_and_keeps_source_identity(client):
    insert_run('older', 'qa.First')
    insert_run('newer', 'qa.Second')
    insert_run('unfinished', 'qa.Partial', status='indexing')
    insert_row('unfinished', {'Name': 'Straße.exe'})
    db.update_run('unfinished', row_count=1)
    db.update_run('older', row_count=1)
    db.update_run('newer', row_count=3002)
    insert_row('older', {'Args': ['prefix', r'C:\Temp\Straße.exe']})
    with db.connection() as conn:
        conn.executemany("INSERT INTO result_rows VALUES('newer',?,0,?)", (
            (idx,json.dumps({'STRASSE':'unrelated'} if idx<3000 else {'PID':2**64-1,'Name':'Straße.exe'}))
            for idx in range(3002)))
        conn.execute("INSERT INTO cases(id,name,path,os,size,created) VALUES('other','Other','fixture','windows',1,?)",(db.now(),))
        conn.execute("INSERT INTO runs(id,case_id,plugin,params,status,created,row_count) VALUES('elsewhere','other','qa.Elsewhere','{}','completed',?,1)",(db.now(),))
        conn.execute("INSERT INTO result_rows VALUES('elsewhere',0,0,?)",(json.dumps({'Name':'Straße.exe'}),))
    endpoint = '/api/cases/case/result-search'
    first = client.get(endpoint, params={'q':'STRASSE'}).json()
    assert first['matches'] == [] and first['next_cursor']
    second = client.get(endpoint, params={'q':'STRASSE','cursor':first['next_cursor']}).json()
    assert [(row['run_id'],row['index'],row['column']) for row in second['matches']] == [
        ('newer',3000,'Name'), ('newer',3001,'Name'), ('older',0,'Args')]
    assert second['next_cursor'] is None
    found = client.get(endpoint, params={'q':str(2**64-1),'cursor':first['next_cursor']}).json()['matches']
    assert found[0]['preview'] == str(2**64-1)
    assert client.get('/api/runs/newer/rows/3000?display=true').json()['data']['Name']=='Straße.exe'
    assert client.get(endpoint, params={'q':'STRASSE','cursor':'[1,2,3]'}).status_code==422


def test_case_search_has_no_empty_final_page_and_keeps_context(client):
    insert_run('network','windows.netscan.NetScan')
    records = [{'PID':2048+i,'Owner':f'proc{i}.exe','ForeignAddr':'192.0.2.123'} for i in range(50)]
    with db.connection() as conn:
        conn.executemany("INSERT INTO result_rows VALUES('network',?,0,?)", (
            (idx,json.dumps(row)) for idx,row in enumerate(records)))
    db.update_run('network',row_count=len(records))
    endpoint = '/api/cases/case/result-search'
    result = client.get(endpoint, params={'q':'192.0.2.123'}).json()
    assert len(result['matches']) == 50 and result['next_cursor'] is None
    assert result['matches'][0]['context'] == 'proc0.exe · PID 2048'
    assert client.get(endpoint, params={'q':'2048'}).json()['matches'][0]['context'] == 'proc0.exe'


def test_filescan_alternatives_only_include_same_path_and_unique_addresses(client):
    insert_run('files', 'windows.filescan.FileScan')
    rows = [('0x10',r'C:\Temp\Sample.exe'),(32,r'c:\temp\sample.exe'),
            ('0X20',r'C:\Temp\SAMPLE.EXE'),('0x30',r'C:\Other\Sample.exe'),(0,r'C:\Temp\Sample.exe')]
    with db.connection() as conn:
        conn.executemany("INSERT INTO result_rows VALUES('files',?,0,?)", (
            (idx,json.dumps({'Offset':address,'Name':path})) for idx,(address,path) in enumerate(rows)))
    result = client.get('/api/runs/files/rows/0/dumpfiles?candidates=true').json()
    assert result == {'address':'0x10','parameter':None,'path':rows[0][1],'alternatives':['0x20'],'next_after':None}


def test_dumpfiles_outcomes_and_binary_preview(client,tmp_path):
    import logging
    from volstudio.file_extraction import DIAGNOSTICS, DumpDiagnostics

    root = tmp_path / 'extracted'
    root.mkdir()
    artifact = root/'sample.dat'
    artifact.write_bytes(b'%PDF-'+b'X'*500)
    insert_run('dump','windows.dumpfiles.DumpFiles',output=str(root))
    db.update_run('dump',params=json.dumps({'virtaddr':[32,64,96,128]}),row_count=2,columns_json='["FileObject","Result"]')
    insert_row('dump',{'FileObject':'0x20','Result':artifact.name})
    db.execute("INSERT INTO result_rows VALUES('dump',1,0,?)", (json.dumps({'FileObject':'0x80','Result':'Error dumping file'}),))
    handler = DumpDiagnostics(root/DIAGNOSTICS)
    for msg in ('Unable to dump file at 0x20','Cannot extract file at 0x60','No data is cached for the file at 0x80'):
        handler.handle(logging.LogRecord('dumpfiles',logging.DEBUG,__file__,1,msg,(),None))
    base = '/api/runs/dump'
    rows = client.get(base+'/dumpfiles-outcome').json()
    assert [(row['address'],row['status'],row['partial']) for row in rows] == [
        ('0x20','saved',True), ('0x40','no_data',False), ('0x60','read_error',False), ('0x80','no_data',False)]
    assert rows[0]['files']==[artifact.name]
    assert client.get(base+'/artifact-preview',params={'name':artifact.name}).json() == {
        'signature':'PDF','bytes_read':128,'hex':artifact.read_bytes()[:128].hex(' ')}
    assert client.get(base+'/artifact-preview',params={'name':DIAGNOSTICS}).status_code==404
    assert client.get(base+'/artifact-preview',params={'name':'../private.db'}).status_code==404
    db.update_run('dump',status='failed')
    assert all(row['status']=='failed' for row in client.get(base+'/dumpfiles-outcome').json())


def test_extracted_file_digests_refresh_when_file_changes(client, tmp_path):
    root = tmp_path / 'extracted'
    root.mkdir()
    artifact = root / 'sample.bin'
    insert_run('dump', 'windows.dumpfiles.DumpFiles', output=str(root))
    endpoint = '/api/runs/dump/artifact-hashes'
    for content in (b'test-one', b'test-two'):
        artifact.write_bytes(content)
        stamp = artifact.stat().st_mtime_ns + 2_000_000_000
        os.utime(artifact, ns=(stamp, stamp))
        result = client.get(endpoint, params={'name': artifact.name}).json()
        assert result == {'md5': hashlib.md5(content).hexdigest(), 'sha256': hashlib.sha256(content).hexdigest()}
    (root / 'engine.log').write_text('internal output')
    assert client.get(endpoint, params={'name': 'engine.log'}).status_code == 404


def test_dumpfiles_outcomes_mark_missing_previously_saved_artifacts(client, tmp_path):
    insert_run('dump', 'windows.dumpfiles.DumpFiles', output=str(tmp_path))
    db.update_run('dump', params=json.dumps({'physaddr': [32, 64]}),
                  row_count=3, columns_json='["FileObject","Result"]')
    records = [(32, 'sample.dat'), (32, 'sample.img'), (64, 'missing.dat')]
    with db.connection() as conn:
        conn.executemany("INSERT INTO result_rows VALUES('dump',?,0,?)", (
            (idx, json.dumps({'FileObject': address, 'Result': filename}))
            for idx, (address, filename) in enumerate(records)
        ))
    (tmp_path / 'sample.dat').write_bytes(b'cached bytes')
    endpoint = '/api/runs/dump/dumpfiles-outcome'
    assert client.get(endpoint).json() == [
        {'address': '0x20', 'kind': 'physaddr', 'status': 'saved',
         'files': ['sample.dat'], 'missing_files': ['sample.img'], 'partial': False},
        {'address': '0x40', 'kind': 'physaddr', 'status': 'unavailable',
         'files': [], 'missing_files': ['missing.dat'], 'partial': False},
    ]


def test_extracted_file_digests_do_not_reuse_hash_after_rewrite_with_restored_mtime(client, tmp_path):
    artifact = tmp_path / 'same-size.bin'
    artifact.write_bytes(b'original')
    metadata = artifact.stat()
    insert_run('dump', 'windows.memmap.Memmap', output=str(tmp_path))
    endpoint = '/api/runs/dump/artifact-hashes'
    initial = client.get(endpoint, params={'name': artifact.name}).json()

    artifact.write_bytes(b'replaced')
    os.utime(artifact, ns=(metadata.st_atime_ns, metadata.st_mtime_ns))
    assert artifact.stat().st_mtime_ns == metadata.st_mtime_ns
    assert artifact.stat().st_size == metadata.st_size
    fresh = client.get(endpoint, params={'name': artifact.name}).json()
    assert initial['sha256'] == hashlib.sha256(b'original').hexdigest()
    assert fresh == {'md5': hashlib.md5(b'replaced').hexdigest(),
                     'sha256': hashlib.sha256(b'replaced').hexdigest()}


def test_exports_match_filtered_table_sort_across_pages(client):
    insert_run('sorted', 'qa.Sort')
    records = [
        {'Offset': hex((index % 13) * 16), 'Group': 'выбранная' if index % 5 else 'скрытая',
         'Text': f'след {index}, "quoted"\nnext' if index % 7 else 'skip'}
        for index in range(1800)
    ]
    with db.connection() as conn:
        conn.executemany('INSERT INTO result_rows VALUES(?,?,?,?)',
                         [('sorted',i,i%4,json.dumps(row,ensure_ascii=False)) for i,row in enumerate(records)])
    db.update_run('sorted', row_count=len(records), columns_json=json.dumps(list(records[0])))
    params = {'sort':'Offset', 'direction':'desc', 'q':'СЛЕД',
              'filters':json.dumps({'Group':{'exclude':False,'values':['text:выбранная']}},ensure_ascii=False)}
    base = '/api/runs/sorted'
    expected = sorted((i for i in range(len(records)) if i%5 and i%7),
                      key=lambda i: (-int(records[i]['Offset'],16), i))
    actual = []
    for offset in range(0,len(expected),200):
        table = client.get(base+'/rows',params={**params,'offset':offset,'limit':200}).json()
        assert table['total'] == len(expected)
        actual.extend(row['index'] for row in table['rows'])
    assert actual == expected

    def export(format):
        response = client.get(base+'/export',params={**params,'format':format})
        assert response.status_code == 200
        if format == 'json':
            assert response.json() == [{**records[i],'__depth':i%4} for i in expected]
        else:
            rows = list(csv.DictReader(io.StringIO(response.content.decode('utf-8-sig'))))
            assert [(int(row['_row']),int(row['_depth']),row['Text']) for row in rows] == [
                (i,i%4,records[i]['Text']) for i in expected]

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(export, ('csv','json')))
    assert client.get(base+'/export',params={'format':'jsonl','sort':'Offset'}).status_code == 422
    assert client.get(base+'/export',params={'sort':'unknown'}).status_code == 422


def test_value_search_uses_exact_legacy_unsigned_integer(client):
    insert_run('numbers', 'qa.Legacy')
    db.update_run('numbers', row_count=2, columns_json='["Address"]')
    numbers = [18446744073709551614,18446744073709551615]
    with db.connection() as conn:
        conn.executemany("INSERT INTO result_rows VALUES('numbers',?,0,?)",
                         [(i,json.dumps({'Address':number})) for i,number in enumerate(numbers)])
    result = client.get('/api/runs/numbers/values',params={'column':'Address','search':'551615'})
    assert result.json()['values'] == [{'token':f'integer:{numbers[1]}','type':'integer',
                                       'value':str(numbers[1]),'count':1}]


def test_artifact_history_survives_file_removal_and_keeps_manifest_private(client, tmp_path):
    from volstudio.artifact_files import MANIFEST

    root = tmp_path / 'artifacts'
    root.mkdir()
    artifact = root / 'sample.dmp'
    artifact.write_bytes(b'example')
    (root / MANIFEST).write_text(json.dumps({'name': artifact.name, 'size': 7}) + '\n', encoding='utf-8')
    insert_run('dump', 'windows.memmap.Memmap', output=str(root))

    url = '/api/runs/dump'
    assert client.get(url + '/artifacts').json() == [{'name': 'sample.dmp', 'size': 7, 'available': True}]
    assert client.get(url + '/artifact', params={'name': MANIFEST}).status_code == 404
    artifact.unlink()
    assert client.get(url + '/artifacts').json() == [{'name': 'sample.dmp', 'size': 7, 'available': False}]
    assert client.get(url + '/artifact-hashes', params={'name': artifact.name}).status_code == 404


def test_previous_dumpfiles_run_lists_an_unavailable_file_from_result(client, tmp_path):
    root = tmp_path / 'artifacts'
    root.mkdir()
    insert_run('dump', 'windows.dumpfiles.DumpFiles', output=str(root))
    db.update_run('dump', columns_json='["FileName", "Result"]')
    insert_row('dump', {'FileName': 'example.exe', 'Result': 'file.0x12.example.exe.img'})
    result = client.get('/api/runs/dump/artifacts').json()
    assert result == [{'name': 'file.0x12.example.exe.img', 'size': None, 'available': False}]


def test_snapshot_inventory_shows_current_state_file_and_missing_siblings(client, tmp_path):
    from hashlib import sha256
    from volstudio.vmsd import FORMAT

    path = tmp_path / 'Snapshot.vmsd'
    companion = tmp_path / 'first.vmsn'
    companion.write_bytes(b'example')
    path.write_text('\n'.join([
        'snapshot.current = "2"',
        'snapshot0.uid = "1"', 'snapshot0.displayName = "First"', 'snapshot0.filename = "first.vmsn"',
        'snapshot1.uid = "2"', 'snapshot1.displayName = "Current"', 'snapshot1.filename = "second.vmsn"',
        'snapshot2.uid = "3"', 'snapshot2.filename = "missing/third.vmsn"',
    ]), encoding='utf-8')
    stat = path.stat()
    db.execute("""UPDATE cases SET path=?,size=?,mtime_ns=?,sha256=?,image_format=?,source_kind='auxiliary'
        WHERE id='case'""", (str(path), stat.st_size, stat.st_mtime_ns, sha256(path.read_bytes()).hexdigest(), FORMAT))
    response = client.get('/api/cases/case/snapshot-inventory')
    assert response.status_code == 200
    assert response.json() == {'truncated': False, 'snapshots': [
        {'name': 'Current', 'filename': 'second.vmsn', 'current': True, 'path': None},
        {'name': 'First', 'filename': 'first.vmsn', 'current': False, 'path': str(companion.resolve())},
        {'name': '', 'filename': 'missing/third.vmsn', 'current': False, 'path': None},
    ]}
    path.write_text('changed', encoding='utf-8')
    assert client.get('/api/cases/case/snapshot-inventory').status_code == 409


def test_existing_console_failures_gain_a_build_specific_diagnosis(client):
    error = 'Volatility failed.\n\nNotImplementedError: This version of Windows is not supported: 6.1 15.7600!'
    for name in ('windows.consoles.Consoles', 'windows.cmdscan.CmdScan', 'windows.info.Info'):
        insert_run(name, name, status='failed', error=error)
    runs = {r['plugin']: r for r in client.get('/api/cases/case/runs').json()}
    assert runs['windows.consoles.Consoles']['unsupported_console_build'] == '6.1.7600'
    assert runs['windows.cmdscan.CmdScan']['unsupported_console_build'] == '6.1.7600'
    assert runs['windows.info.Info']['unsupported_console_build'] is None
    assert runs['windows.consoles.Consoles']['error'] == error


def test_upgrade_keeps_results_and_interrupts_jobs_for_removed_engine(client):
    for column in ('legacy_profile', 'legacy_source_run'):
        db.execute(f'ALTER TABLE runs ADD COLUMN {column} TEXT')
    plugin = 'windows.consoles.Consoles'
    insert_run('previous', plugin)
    insert_run('old_queue', plugin, status='queued')
    insert_run('regular_queue', plugin, status='queued')
    db.execute("UPDATE runs SET legacy_profile='Win7SP0x86',engine_version='2.6.1' WHERE id IN ('previous','old_queue')")
    insert_row('previous', {'Command': 'test'})
    db.execute("INSERT INTO bookmarks VALUES('bookmark','case','previous',0,'history',?)", (db.now(),))

    db.init()
    db.init()

    runs = {run['id']: run for run in client.get('/api/cases/case/runs').json()}
    assert runs['old_queue']['status'] == 'interrupted'
    assert runs['regular_queue']['status'] == 'queued'
    assert (runs['previous']['status'], runs['previous']['engine_version']) == ('completed', '2.6.1')
    assert 'legacy_profile' not in runs['previous'] and 'legacy_source_run' not in runs['previous']
    assert client.get('/api/cases/case/bookmarks').json()[0]['note'] == 'history'
    assert client.post('/api/runs/old_queue/legacy').status_code in (404, 405)


def test_restart_exposes_interrupted_detection_and_preserves_queued_detection(client):
    db.execute("UPDATE cases SET detect_status='windows' WHERE id='case'")
    insert_run('detect', 'windows.info.Info', status='queued')
    db.execute("UPDATE runs SET purpose='detection-windows' WHERE id='detect'")
    db.init()
    assert db.one("SELECT detect_status FROM cases WHERE id='case'")['detect_status'] == 'windows'

    db.execute("UPDATE runs SET status='running' WHERE id='detect'")
    db.init()
    assert db.one("SELECT detect_status FROM cases WHERE id='case'")['detect_status'] == 'interrupted'
    assert db.one("SELECT status FROM runs WHERE id='detect'")['status'] == 'interrupted'
    assert client.get('/api/workspace/pulse').json()['busy'] == 0


def test_changing_os_does_not_keep_the_previous_systems_kernel_banner(client):
    db.execute("UPDATE cases SET detected_banner='ntkrnlmp.pdb|OLD|1',detect_status='complete' WHERE id='case'")
    endpoint = '/api/cases/case'
    assert client.patch(endpoint, json={'os': 'windows'}).json()['detected_banner'] == 'ntkrnlmp.pdb|OLD|1'
    case = client.patch(endpoint, json={'os': 'linux'}).json()
    assert (case['os'], case['detect_status'], case['detected_banner']) == ('linux', 'manual', '')


def test_out_of_range_sqlite_pagination_is_rejected(client):
    insert_run('pagination', 'windows.pslist.PsList')
    db.update_run('pagination', row_count=1, columns_json='["PID"]')
    insert_row('pagination', {'PID': 42, 'CreateTime': '2026-01-01T00:00:00Z'})
    beyond_sqlite = 2**63
    for path in (
        f'/api/runs/pagination/rows?offset={beyond_sqlite}',
        f'/api/runs/pagination/values?column=PID&offset={beyond_sqlite}',
        f'/api/runs/pagination/rows/{beyond_sqlite}',
        f'/api/runs/pagination/rows/{beyond_sqlite}/json',
        f'/api/cases/case/timeline?offset={beyond_sqlite}',
    ):
        assert client.get(path).status_code == 422
    assert client.post('/api/cases/case/bookmarks', json={'run_id': 'pagination', 'row_idx': beyond_sqlite}).status_code == 422
    assert client.get(f'/api/runs/pagination/rows?offset={beyond_sqlite-1}').json()['rows'] == []


def test_process_card_matches_exact_pid_and_keeps_lifetimes_on_page_two(client):
    insert_run('processes','windows.pslist.PsList')
    start='2026-01-02T00:00:00Z'
    insert_row('processes',{'PID':42,'PPID':4,'CreateTime':start})
    db.execute('INSERT INTO result_rows VALUES(?,1,0,?)',('processes',json.dumps({'PID':142,'PPID':42})))
    db.update_run('processes',row_count=2,columns_json='["PID","PPID","CreateTime"]')
    insert_run('net','windows.netscan.NetScan')
    for idx in range(13):
        db.execute('INSERT INTO result_rows VALUES(?,?,0,?)',('net',idx,json.dumps(
            {'PID':'42','Created':'2026-01-01T22:00:00Z' if idx==12 else start})))
    db.update_run('net',row_count=13,columns_json='["PID","Created"]')
    path='/api/cases/case/process/42'
    card=client.get(path).json()
    assert {(g['run'],g['children'],g['total']) for g in card['groups']} == {
        ('processes',False,1),('processes',True,1),('net',False,13)}
    net=next(g for g in card['groups'] if g['run']=='net')
    assert len(net['rows'])==12 and not any(r['outside'] for r in net['rows'])
    more=client.get(path+'?run_id=net&offset=12').json()['groups']
    assert len(more)==1 and more[0]['rows'][0]['outside']
    assert client.get(path.replace('case/','absent/')).status_code==404
    assert client.get(path+'?offset=-1').status_code==422


def test_recover_stuck_detection_after_failed_hash(client):
    db.execute("UPDATE cases SET kind='evidence',hash_status='failed',detect_status='banners' WHERE id='case'")
    insert_run('stuck','banners.Banners',status='queued')
    db.update_run('stuck',purpose='detection_banners')
    db.init()
    assert client.post('/api/cases/case/detect').status_code==409
    assert db.one("SELECT detect_status,notes FROM cases WHERE id='case'") == {
        'detect_status':'unknown','notes':'keep notes'}
    assert db.one("SELECT status FROM runs WHERE id='stuck'")['status']=='failed'
    assert not db.one("SELECT id FROM runs WHERE status='queued'")


def test_search_resume_counts_each_scanned_row_once_across_jobs(client):
    for run_id, count, text in [('last',1,'hit'),('middle',70,'miss'),('first',50,'hit')]:
        insert_run(run_id,'windows.pslist.PsList')
        db.update_run(run_id,row_count=count,columns_json='["Name"]')
        with db.connection() as conn:
            conn.executemany('INSERT INTO result_rows VALUES(?,?,0,?)',
                [(run_id,i,json.dumps({'Name':text})) for i in range(count)])
    endpoint='/api/cases/case/result-search'
    first=client.get(endpoint,params={'q':'hit','extended':True}).json()
    second=client.get(endpoint,params={'q':'hit','extended':True,'cursor':first['next_cursor']}).json()
    assert len(first['matches'])==50 and len(second['matches'])==1
    assert first['scanned']+second['scanned']==121 and not second['next_cursor']


def test_search_fallback_for_json_escapes_and_float_spellings():
    assert db.contains_value(r'{"path":"file:\/\/data"}','file://data')
    assert db.contains_value(r'{"v":"\u0031\u0032\u0033"}','123')
    assert db.contains_value('{"v":1e4}','10000')
    assert db.contains_value('{"v": 1.23456789012345678}','4567')
    assert not db.contains_value('{"123":"ABC"}','123')
    assert db.unlikely_match('{"PID":321,"path":"файл"}','1000')


def test_reverse_paging_and_exact_sort_cache(client):
    values=['Abc','abc','a','0x100','0x20','0x00020','ab\0c','ABC','ß','ss','汉字','Abc','a\0']
    indices=[2*i+1 for i in range(len(values))]
    insert_run('textsort','test.rows')
    db.update_run('textsort',row_count=len(values),columns_json='["Name"]')
    with db.connection() as conn:
        conn.executemany('INSERT INTO result_rows VALUES(?,?,0,?)',
            [('textsort',i,json.dumps({'Name':v})) for i,v in zip(indices,values)])
    for offset in (0,6,7,9,11,13,14):
        rows=client.get('/api/runs/textsort/rows',params={'offset':offset,'limit':3}).json()['rows']
        assert [row['index'] for row in rows]==indices[offset:offset+3]
    for reverse in [False,True]:
        expected=sorted(zip(indices,values), key=lambda x: (0,int(x[1],16)) if x[1].startswith('0x') else (1,x[1].casefold(),x[1]), reverse=reverse)
        for offset in [0,5,10]:
            rows=client.get('/api/runs/textsort/rows',params={'sort':'Name','direction':'desc' if reverse else 'asc','offset':offset,'limit':5}).json()['rows']
            assert [r['index'] for r in rows]==[x[0] for x in expected[offset:offset+5]]
