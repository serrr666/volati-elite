"""Report outcomes for explicit DumpFiles addresses using engine rows and diagnostics."""
import json
import logging
import re

from .artifact_files import public_name

DUMPFILES = 'windows.dumpfiles.DumpFiles'
DIAGNOSTICS = 'dumpfiles-diagnostics.jsonl'
READ_ERROR = re.compile(r'(?:Cannot extract file at|Unable to dump file at) (0x[0-9a-f]+)\Z')
NO_DATA = re.compile(r'No data is cached for the file at (0x[0-9a-f]+)\Z')


class DumpDiagnostics(logging.Handler):
    def __init__(self, path):
        super().__init__()
        self.path = path

    def emit(self, record):
        text = record.getMessage()
        error = READ_ERROR.fullmatch(text)
        empty = NO_DATA.fullmatch(text)
        if error or empty:
            try:
                with self.path.open('a', encoding='utf8') as stream:
                    item = {'address': (error or empty)[1], 'status': 'read_error' if error else 'no_data'}
                    stream.write(json.dumps(item)+'\n')
            except OSError:
                self.handleError(record)


def addresses(parameters):
    # FileObject does not label the address space in engine rows or diagnostics.
    # A mixed CLI run can use the same number in both layers, so leave that
    # ambiguous run to the original table instead of guessing its provenance.
    if parameters.get('virtaddr') and parameters.get('physaddr'):
        return []
    if parameters.get('pid') is not None:
        return []
    for kind in ('virtaddr', 'physaddr'):
        values = parameters.get(kind, [])
        if values:
            return [(kind, hex(value)) for value in dict.fromkeys(v for v in values if type(v) is int)]
    return []


def diagnostics(root):
    if root is None:
        return {}
    result = {}
    path = root / DIAGNOSTICS
    if path.is_file() and not path.is_symlink():
        with path.open(encoding='utf8') as stream:
            for line in stream:
                try:
                    item = json.loads(line)
                    result.setdefault(item['address'], set()).add(item['status'])
                except (ValueError, KeyError, TypeError):
                    continue
    return result


def outcome(status, attempted, rows, artifacts, messages):
    files = {address: {} for _, address in attempted}
    errors = set()
    for row in rows:
        address = row.get('FileObject')
        if type(address) is int:
            address = hex(address)
        elif isinstance(address, str):
            address = address.lower()
        if not isinstance(address, str) or address not in files:
            continue
        name = row.get('Result')
        if isinstance(name, str) and public_name(name) and name in artifacts:
            files[address][name] = artifacts[name]
        else:
            errors.add(address)
    entries = []
    for kind, address in attempted:
        states = messages.get(address, set())
        saved = [name for name, available in files[address].items() if available]
        missing = [name for name, available in files[address].items() if not available]
        extraction_error = address in errors and 'no_data' not in states
        if status != 'completed':
            state = status
        elif saved:
            state = 'saved'
        elif missing:
            state = 'unavailable'
        elif 'read_error' in states:
            state = 'read_error'
        elif extraction_error:
            state = 'extraction_error'
        else:
            state = 'no_data'
        entries.append({'address': address, 'kind': kind, 'status': state, 'files': saved,
                        'missing_files': missing,
                        'partial': state == 'saved' and (extraction_error or 'read_error' in states)})
    return entries


SIGNATURES = ((b'MZ', 'MZ'), (b'\x7fELF', 'ELF'), (b'%PDF-', 'PDF'),
              (b'PK\x03\x04', 'ZIP'), (b'PK\x05\x06', 'ZIP'), (b'\x89PNG\r\n\x1a\n', 'PNG'),
              (b'GIF87a', 'GIF'), (b'GIF89a', 'GIF'), (b'\xff\xd8\xff', 'JPEG'),
              (b'\x1f\x8b', 'gzip'), (b'7z\xbc\xaf\x27\x1c', '7-Zip'),
              (b'Rar!\x1a\x07', 'RAR'), (b'regf', 'Windows registry hive'), (b'ElfFile\0', 'Windows EVTX'))


def preview(path):
    with path.open('rb') as stream:
        prefix = stream.read(128)
    signature = next((name for magic,name in SIGNATURES if prefix.startswith(magic)), None)
    return {'signature':signature, 'hex':prefix.hex(' '), 'bytes_read':len(prefix)}
