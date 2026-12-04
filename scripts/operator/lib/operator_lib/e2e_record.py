"""The post-ready record of the end-to-end run, `record.md` (CR-39 design 15.8, Q40, acceptance T-49; plan row 11).

The one text that is meant to leave the machine: the approver posts it by hand as a comment on the CR issue. It is rendered from typed fields of
the report only: counts, `pass`/`fail`/`skip`, `yes`/`no`, the fixed phase names and assertion IDs of the phase table, public version identifiers
(the platform release tag and two commit SHAs), the date, and durations. Free text (the first error of a failed assertion, the message of an
expected failure) is never in it. A value outside its closed set becomes `<withheld>`. The leak check runs over the result; if it finds a
login, an id, or a token, no record is returned. The text is ASCII and at most 6 KiB. This module has no network code and nothing in the
engine posts the record: it only returns text (`tests/operator/test_e2e_record.py` scans for that).
"""
import re
from dataclasses import dataclass

from . import e2e_phases as phases
from . import e2e_pseudo as pseudo
from . import e2e_report as report_lib

FORMAT = "e2e-record/1"
MAX_BYTES = 6 * 1024
WITHHELD = "<withheld>"
_CLOSED = {
    "run": re.compile(r"e2e-[a-z0-9]{8}"), "date": re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}"), "tag": re.compile(r"v[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}"),
    "sha": re.compile(r"[0-9a-f]{40}"), "sha256": re.compile(r"[0-9a-f]{64}"), "key": re.compile(r"(?:settings|security|actions)\.[a-z0-9_]{1,60}|is_template"),
}


@dataclass
class Record:
    text: str          # empty when withheld
    withheld_values: int
    status: str        # "written" or "record withheld"


class _Fields:
    def __init__(self):
        self.withheld = 0

    def closed(self, kind, value):
        if isinstance(value, str) and _CLOSED[kind].fullmatch(value):
            return value
        self.withheld += 1
        return WITHHELD

    def number(self, value, upper=10**7):
        if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= upper:
            return str(int(value))
        self.withheld += 1
        return WITHHELD

    def word(self, value, allowed):
        if value in allowed:
            return value
        self.withheld += 1
        return WITHHELD


def _unsupported(report, fields):
    names = []
    for key in (report["facts"].get("S3") or {}).get("unsupported", []) if isinstance(report["facts"].get("S3"), dict) else []:
        names.append(fields.closed("key", key))
    return ", ".join(sorted(set(names))) or "none"


def render(report, report_sha256, identities):
    """The record of a validated report. Returns a Record: its text, how many values were withheld, and whether the leak check refused it."""
    report_lib.validate(report)
    f = _Fields()
    c = report_lib.counts(report)
    run, tool = report["run"], report["tool"]
    failed = [a["id"] for p in report["phases"] for a in p["assertions"] if a["result"] == "fail"]
    failed_text = ", ".join(i if i in phases.CHECKS else f.closed("run", i) for i in failed) or "none"
    lines = [
        f"E2E record ({FORMAT})",
        f"result: {f.word(run['result'], ('pass', 'fail'))}",
        f"run: {f.closed('run', run['id'])}",
        f"date (UTC): {f.closed('date', str(run['start'])[:10])}",
        f"duration: {f.number(run['duration_s'])} s",
        f"platform release tag: {f.closed('tag', tool.get('platform_tag'))}",
        f"platform commit: {f.closed('sha', tool.get('platform_commit'))}",
        f"template pinned commit: {f.closed('sha', tool.get('template_commit'))}",
        f"phases: {c['phases_passed']} of {c['phases']} passed",
        f"assertions: {c['passed']} of {c['assertions']} passed, {c['failed']} failed, {c['skipped']} skipped",
        f"cleanup verified: {'yes' if report_lib.cleanup_verified(report['phases']) else 'no'}",
        "",
        "phase | result | assertions | seconds",
    ]
    for item in report["phases"]:
        passed = sum(a["result"] == "pass" for a in item["assertions"])
        lines.append(f"{item['id']} {item['name']} | {f.word(item['result'], report_lib.RESULTS)} | {passed}/{len(item['assertions'])} | "
                     f"{f.number(item['duration_s'])}")
    lines += ["", f"failed assertions: {failed_text}", f"unsupported keys (names only): {_unsupported(report, f)}",
              f"report sha256: {f.closed('sha256', report_sha256)}"]
    text = "\n".join(lines) + "\n"
    if pseudo.leak_count(text, identities) or not text.isascii() or len(text.encode("ascii")) > MAX_BYTES:
        return Record("", f.withheld, "record withheld")
    return Record(text, f.withheld, "written")


def summary_note(record):
    """The line the summary adds about the record."""
    if record.status != "written":
        return "record withheld"
    return f"record written ({record.withheld_values} values withheld)" if record.withheld_values else "record written"
