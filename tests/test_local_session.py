import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QUrl

from volstudio.desktop_runtime import local_download
from volstudio.local_server import acquire_profile, publish_ready, serve


@pytest.mark.parametrize('headless_args', [
    ['desktop_entry.py', '--serve', '0'],
    ['-m', 'volstudio', '--web', '--no-browser', '--port', '0'],
])
def test_second_session_leaves_running_workspace_untouched(tmp_path, headless_args):
    owner = acquire_profile(tmp_path)
    assert owner is not None
    try:
        publish_ready(tmp_path, 5050)
        ready = tmp_path / 'desktop-ready.json'
        first = ready.read_bytes()
        second = subprocess.run([sys.executable, *headless_args], cwd=Path(__file__).resolve().parents[1],
                                env={**os.environ, 'VOLSTUDIO_DATA': str(tmp_path)},
                                capture_output=True, timeout=20)
        assert second.returncode == 1 and b'already open' in second.stderr
        assert ready.read_bytes() == first and json.loads(first)['port'] == 5050
        assert not (tmp_path / 'studio.sqlite3').exists()
    finally:
        owner.unlock()


def test_busy_port_does_not_start_recovery_or_announce_ready(tmp_path):
    with socket.socket() as taken:
        taken.bind(('127.0.0.1', 0))
        taken.listen()
        with pytest.raises(OSError):
            serve(tmp_path, taken.getsockname()[1])
    assert not (tmp_path / 'desktop-ready.json').exists()
    assert not (tmp_path / 'studio.sqlite3').exists()
    assert not (tmp_path / '.studio.lock').exists()


def test_exports_are_bound_to_session_and_text_notes_to_their_page():
    page = object()

    def allowed(address, mime='text/plain;charset=utf-8', source=page):
        class Download:
            def url(self): return QUrl(address)
            def page(self): return source
            def mimeType(self): return mime
        return local_download(Download(), page, 5050)

    assert allowed('http://127.0.0.1:5050/api/runs/example/export', 'text/csv')
    assert allowed('blob:http://127.0.0.1:5050/note')
    assert not allowed('blob:http://127.0.0.1:5051/note')
    assert not allowed('blob:http://127.0.0.1:5050/note', source=object())
    assert not allowed('blob:http://127.0.0.1:5050/note', 'application/octet-stream')
