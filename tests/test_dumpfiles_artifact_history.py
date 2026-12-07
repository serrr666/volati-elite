import gc
import sys
from types import SimpleNamespace

import pytest
from volatility3.cli import CommandLine
from volatility3.framework import exceptions
from volatility3.plugins.windows.dumpfiles import DumpFiles

from volstudio.artifact_files import MANIFEST, remember_outputs
from volstudio.engine_worker import run_with_artifact_history
from volstudio.file_extraction import DUMPFILES


@pytest.mark.parametrize('direct', [True, False])
def test_dumpfiles_publishes_only_caches_the_plugin_completed(tmp_path, monkeypatch, direct):
    def cache(offset, pages):
        area = SimpleNamespace(vol=SimpleNamespace(offset=offset), is_valid=lambda: True,
                               get_available_pages=lambda: iter(pages))
        return SimpleNamespace(dereference=lambda: SimpleNamespace(cast=lambda _: area))

    def read(offset, size, pad):
        if offset == 100:
            raise exceptions.InvalidAddressException('memory', offset)
        return b'data'[:size]

    layer = SimpleNamespace(config={'memory_layer': 'physical'}, read=read)
    context = SimpleNamespace(layers={'kernel': layer, 'physical': layer})
    caches = SimpleNamespace(DataSectionObject=cache(1, []),
                             ImageSectionObject=cache(2, [(0, 0, 4), (100, 4, 4)]),
                             SharedCacheMap=cache(3, [(0, 0, 4)]))
    file_obj = SimpleNamespace(DeviceObject=SimpleNamespace(DeviceType=7),
                               vol=SimpleNamespace(offset=0x20), SectionObjectPointer=caches,
                               file_name_with_device=lambda: 'sample.bin')
    rows = []

    def run(cli):
        cli.output_dir = str(tmp_path)
        rows.extend(DumpFiles.process_file_object(context, 'kernel',
                                                  cli.file_handler_class_factory(direct), file_obj))
        gc.collect()

    monkeypatch.setattr(CommandLine, 'run', run)
    monkeypatch.setattr(sys, 'argv', ['vol', DUMPFILES])
    run_with_artifact_history(tmp_path)

    saved = 'file.0x20.0x3.SharedCacheMap.sample.bin.vacb'
    assert [row[-1] for row in rows] == ['Error dumping file', 'Error dumping file', saved]
    assert {path.name for path in tmp_path.iterdir()} == {MANIFEST, saved}
    assert remember_outputs(tmp_path) == {saved: 4}
    assert (tmp_path / saved).read_bytes() == b'data'


@pytest.mark.parametrize('direct', [True, False])
def test_plugin_can_deliberately_publish_an_empty_artifact(tmp_path, monkeypatch, direct):
    def run(cli):
        cli.output_dir = str(tmp_path)
        with cli.file_handler_class_factory(direct)('intentional.dat'):
            pass

    monkeypatch.setattr(CommandLine, 'run', run)
    monkeypatch.setattr(sys, 'argv', ['vol', 'windows.memmap.Memmap'])
    run_with_artifact_history(tmp_path)
    assert remember_outputs(tmp_path) == {'intentional.dat': 0}
    assert (tmp_path / 'intentional.dat').read_bytes() == b''
