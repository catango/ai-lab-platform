"""The run directories of the end-to-end run (CR-39 design 15.8, plan row 12): `<operator state>/e2e/<run-id>/` with `report.json`, `summary.txt`,
`record.md`. `--facts --last` and `--record` read them, with no network call and no token. Files are mode 0600 in directories of mode 0700 (the writer
of `report.json` is `e2e_report.write_run`).
"""
import json
import os
import re
import stat

from . import e2e_report as report_lib

_RUN = re.compile(r"e2e-[a-z0-9]{8}")
MAX_REPORT = 4 * 1024 * 1024


class StoreError(Exception):
    """No stored report can be used. The message is fixed text."""


def run_dir(out_root, run_id):
    if not _RUN.fullmatch(run_id or ""):
        raise StoreError("not a run ID")
    return os.path.join(out_root, "e2e", run_id)


def last_run_id(out_root):
    """The run ID of the newest stored report, or None."""
    base = os.path.join(out_root, "e2e")
    try:
        names = [n for n in os.listdir(base) if _RUN.fullmatch(n)]
    except OSError:
        return None
    found = []
    for name in names:
        try:
            found.append((os.lstat(os.path.join(base, name, "report.json")).st_mtime, name))
        except OSError:
            continue
    return max(found)[1] if found else None


def load_report(out_root, run_id):
    """(report, bytes of report.json): a validated `e2e-report/1`; a counts-only file (a withheld report) is refused."""
    path = os.path.join(run_dir(out_root, run_id), "report.json")
    try:
        info = os.lstat(path)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_REPORT:
            raise StoreError("the stored report is not a plain file of a usable size")
        with open(path, "rb") as handle:
            data = handle.read()
        report = json.loads(data.decode("ascii"))
        report_lib.validate(report)
    except (OSError, ValueError, report_lib.ReportError):
        raise StoreError("there is no usable stored report for this run (it may have been withheld by the leak check)") from None
    return report, data


def write_record(out_root, run_id, text):
    """Write (or replace) `record.md` of a stored run: mode 0600, no link followed."""
    directory = run_dir(out_root, run_id)
    path = os.path.join(directory, "record.md")
    if os.path.islink(path):
        raise StoreError("the record path is a link")
    if os.path.lexists(path):
        os.unlink(path)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(text.encode("ascii"))
    os.chmod(path, 0o600)
    return path
