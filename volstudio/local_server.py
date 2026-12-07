"""Workspace ownership and discovery shared by desktop and headless sessions."""
import json
import os
import socket

from . import __version__


def acquire_profile(data):
    from PySide6.QtCore import QLockFile
    data.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(data.resolve() / '.studio.lock'))
    lock.setStaleLockTime(0)
    return lock if lock.tryLock(0) else None


def publish_ready(data, port):
    from .security import API_TOKEN
    temporary = data / 'desktop-ready.json.tmp'
    temporary.write_text(json.dumps({
        'port': port, 'pid': os.getpid(), 'version': __version__, 'token': API_TOKEN,
    }), encoding='utf-8')
    temporary.replace(data / 'desktop-ready.json')


def serve(data, port, **options):
    import uvicorn

    lock = acquire_profile(data)
    if lock is None:
        import sys
        print('This workspace is already open.', file=sys.stderr)
        return 1
    ready = data / 'desktop-ready.json'
    try:
        ready.unlink(missing_ok=True)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(('127.0.0.1', port))
            listener.listen(128)
            bound_port = listener.getsockname()[1]

            class LocalServer(uvicorn.Server):
                async def startup(self, sockets=None):
                    await super().startup(sockets=sockets)
                    if self.started:
                        publish_ready(data, bound_port)

            server = LocalServer(uvicorn.Config('volstudio.app:app', host='127.0.0.1', port=bound_port, **options))
            server.run(sockets=[listener])
            return 0 if server.started else 1
    finally:
        try:
            ready.unlink(missing_ok=True)
        finally:
            lock.unlock()
