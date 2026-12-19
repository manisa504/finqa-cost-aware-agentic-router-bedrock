"""Atomic, fail-closed writing of a directory of generated files."""
import os
import shutil
import tempfile
from pathlib import Path


class OutputError(Exception):
    """The output directory cannot be written safely."""


def write_dir(out_dir, files):
    """Write {name: bytes} into a staging directory beside out_dir, then swap it in.

    An existing out_dir is replaced only if it holds nothing but files with the
    same names, so a mistyped --out can never delete unrelated work. On any
    failure the previous directory is left as it was and no staging dir remains.
    """
    out = Path(out_dir)
    if out.exists() or out.is_symlink():
        if out.is_symlink() or not out.is_dir():
            raise OutputError(f'output: {out} exists and is not a directory')
        if any(p.name not in files for p in out.iterdir()):
            raise OutputError(f'output: {out} contains unexpected files; refusing to replace it')
    out.parent.mkdir(parents=True, exist_ok=True)

    staging = Path(tempfile.mkdtemp(prefix=f'.{out.name}.staging-', dir=out.parent))
    retired = None
    try:
        os.chmod(staging, 0o755)
        for name, blob in files.items():
            with open(staging / name, 'wb') as handle:
                handle.write(blob)
                handle.flush()
                os.fsync(handle.fileno())
        if out.exists():
            # A non-empty directory cannot be replaced in one rename on POSIX:
            # move the old one aside, move the new one in, restore on failure.
            retired = out.parent / f'.{out.name}.retired-{staging.name.rsplit("-", 1)[-1]}'
            os.rename(out, retired)
            try:
                os.rename(staging, out)
            except OSError:
                os.rename(retired, out)
                retired = None
                raise
        else:
            os.rename(staging, out)
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        if retired is not None and retired.exists():
            shutil.rmtree(retired, ignore_errors=True)
