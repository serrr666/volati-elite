"""File-based worker protocol also works in a windowed, frozen executable."""
import json
import logging
import sys
import traceback
from pathlib import Path
from .artifact_files import MANIFEST, tracked_file_handler
from .file_extraction import DIAGNOSTICS, DUMPFILES, DumpDiagnostics


def run_with_artifact_history(output_dir):
    from volatility3.cli import CommandLine
    is_dumpfiles = DUMPFILES in sys.argv
    if is_dumpfiles and {'--virtaddr', '--physaddr'}.intersection(sys.argv):
        from volatility3.framework import constants
        handler = DumpDiagnostics(output_dir / DIAGNOSTICS)
        for namespace in ('volatility3.plugins', 'volatility3.framework.plugins'):
            logger = logging.getLogger(f'{namespace}.windows.dumpfiles')
            logger.addHandler(handler)
            logger.setLevel(constants.LOGLEVEL_VVV)

    with (output_dir / MANIFEST).open('w', encoding='utf-8', buffering=1) as manifest:
        class TrackingCLI(CommandLine):
            def file_handler_class_factory(self, direct=True):
                handler = super().file_handler_class_factory(direct)
                return tracked_file_handler(handler, manifest, direct=direct, discard_abandoned=is_dumpfiles)

        TrackingCLI().run()


def run(job_path):
    job = json.loads(Path(job_path).read_text(encoding="utf-8"))
    with open(job["stdout"], "w", encoding="utf-8") as out, open(job["stderr"], "w", encoding="utf-8", buffering=1) as err:
        sys.stdout, sys.stderr = out, err
        sys.argv = ["vol", *job["args"]]
        try:
            for warning in job.get("warnings", []):
                print(warning, file=err)
            from . import rendering  # register the streaming renderer through Volatility's public interface
            from . import vmware  # register read-only monolithic checkpoint support
            run_with_artifact_history(Path(job["stdout"]).parent)
        except SystemExit as exc:
            return exc.code if isinstance(exc.code, int) else 1
        except BaseException:
            traceback.print_exc(file=err)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(run(sys.argv[1]))
