"""The report of the end-to-end run, schema `e2e-report/1`, its recorder, validator, summary, and writer (CR-39 design 15.8, plan row 11).

`Recorder` collects phases and assertions as the engine runs (every string goes through the pseudonymiser as it is recorded) and builds the
report dict. `validate` is the closed schema: an unknown key, a result outside pass/fail/skip, a missing phase or assertion of the phase table, or
a string that is not short ASCII is refused. `write_run` writes `report.json`, `summary.txt`, and (when given) `record.md` as mode 0600 files in a
run directory of mode 0700 and no other file, after the final leak check: a report that holds a real login, id, or token is not written, and a
counts-only document takes its place.
"""
import hashlib
import json
import os
import re
import stat
import time

from . import e2e_phases as phases
from . import e2e_pseudo as pseudo

SCHEMA = "e2e-report/1"
RESULTS = ("pass", "fail", "skip")
# A skip that is part of a passing run: the machine account's edit of the approver's comment was refused, so there is nothing to check (design S8).
ALLOWED_SKIPS = frozenset({"S8.5"})
MODES = ("dry-run", "preflight", "apply", "facts", "cleanup")
_ASCII = re.compile(r"[ -~]{0,200}")
_RUN = re.compile(r"e2e-[a-z0-9]{8}")
_SHA = re.compile(r"[0-9a-f]{40}")
_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
TOP = ("schema", "run", "tool", "actors", "phases", "facts")
RUN_KEYS = ("id", "start", "end", "duration_s", "mode", "result", "exit_code")
TOOL_KEYS = ("platform_tag", "platform_commit", "template_commit", "python", "git", "os", "arch", "template_tags", "calls_by_role",
             "calls_by_outcome", "calls_vs_needed", "rate_limit_start", "rate_limit_end")
ACTOR_KEYS = ("pseudonym", "token_type", "scopes")


class ReportError(ValueError):
    """The report does not follow the schema. The message names the location, never a value."""


def utc(seconds=None):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(seconds))


class Recorder:
    def __init__(self, identities, run_id, clock=time.time):
        self.identities = identities
        self.run_id = run_id
        self.clock = clock
        self.started = clock()
        self.results = {}     # check id -> {"result", "facts", "error"}
        self.phase_times = {}  # phase id -> (start, duration)
        self.facts = {}

    def begin(self, phase_id):
        self.phase_times[phase_id] = [self.clock(), 0.0]

    def end(self, phase_id):
        if phase_id in self.phase_times:
            self.phase_times[phase_id][1] = max(0.0, self.clock() - self.phase_times[phase_id][0])

    def record(self, check_id, result, facts=None, error=None):
        if check_id not in phases.CHECKS or result not in RESULTS:
            raise ReportError("an assertion that the phase table does not hold")
        entry = {"result": result, "facts": pseudo.clean_value(facts or {}, self.identities)}
        if result == "fail":
            entry["error"] = pseudo.clean_text(error or "failed", self.identities)
        self.results[check_id] = entry

    def note(self, phase_id, key, value):
        self.facts.setdefault(phase_id, {})[pseudo.clean_text(key, self.identities, 60)] = pseudo.clean_value(value, self.identities)

    def build(self, *, mode, exit_code, tool, actors):
        phase_list = []
        for phase in phases.PHASES:
            checks = []
            for check in phase.checks:
                got = self.results.get(check.id)
                if got is None:
                    got = {"result": "skip", "facts": {"reason": "not reached"}}
                checks.append({"id": check.id, "text": check.text, **got})
            start, duration = self.phase_times.get(phase.id, [self.started, 0.0])
            phase_list.append({"id": phase.id, "name": phase.name, "start": utc(start), "duration_s": round(duration, 1),
                               "result": phase_result(checks), "assertions": checks})
        ended = self.clock()
        result = run_result(phase_list)
        return {"schema": SCHEMA,
                "run": {"id": self.run_id, "start": utc(self.started), "end": utc(ended),
                        "duration_s": round(ended - self.started, 1), "mode": mode, "result": result, "exit_code": exit_code},
                "tool": pseudo.clean_value(tool, self.identities), "actors": actors, "phases": phase_list,
                "facts": self.facts}


def phase_result(checks):
    results = [c["result"] for c in checks]
    if "fail" in results:
        return "fail"
    if all(r == "skip" for r in results):
        return "skip"
    return "pass" if all(r == "pass" or c["id"] in ALLOWED_SKIPS for r, c in zip(results, checks)) else "skip"


def cleanup_verified(phase_list):
    cleanup = next((p for p in phase_list if p["id"] == "S11"), None)
    return bool(cleanup) and all(a["result"] == "pass" for a in cleanup["assertions"])


def run_result(phase_list):
    """`pass` only when no assertion failed, none was skipped but the allowed one, and S11 verified the removal."""
    if any(p["result"] != "pass" for p in phase_list):
        return "fail"
    return "pass" if cleanup_verified(phase_list) else "fail"


def counts(report):
    items = [a for p in report["phases"] for a in p["assertions"]]
    return {"phases": len(report["phases"]), "phases_passed": sum(p["result"] == "pass" for p in report["phases"]),
            "assertions": len(items), "passed": sum(a["result"] == "pass" for a in items), "failed": sum(a["result"] == "fail" for a in items),
            "skipped": sum(a["result"] == "skip" for a in items)}


# -- the closed schema
def _fail(where, message):
    raise ReportError(f"{where}: {message}")


def _keys(value, where, keys):
    if not isinstance(value, dict) or set(value) != set(keys):
        _fail(where, "must have exactly the keys of the schema")


def _text(value, where):
    if not isinstance(value, str) or not _ASCII.fullmatch(value):
        _fail(where, "must be printable ASCII of at most 200 characters")


def _json(value, where, depth=0):
    if depth > 5:
        _fail(where, "is nested too deep")
    if isinstance(value, str):
        _text(value, where)
    elif isinstance(value, dict):
        for key, item in value.items():
            _text(key, where)
            _json(item, where, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _json(item, where, depth + 1)
    elif not (value is None or isinstance(value, (bool, int, float))):
        _fail(where, "holds a value that JSON does not have")


def validate(report):
    """Check a report against `e2e-report/1`; every phase and assertion of the phase table must be present, in order."""
    _keys(report, "report", TOP)
    if report["schema"] != SCHEMA:
        _fail("schema", f"must be {SCHEMA}")
    run = report["run"]
    _keys(run, "run", RUN_KEYS)
    if not (isinstance(run["id"], str) and _RUN.fullmatch(run["id"])) or run["mode"] not in MODES or run["result"] not in ("pass", "fail"):
        _fail("run", "id, mode, or result is not of the schema")
    if not all(isinstance(run[k], str) and _TIME.fullmatch(run[k]) for k in ("start", "end")) or not isinstance(run["duration_s"], (int, float)) \
            or not isinstance(run["exit_code"], int):
        _fail("run", "a time, the duration, or the exit code is not of the schema")
    _keys(report["tool"], "tool", TOOL_KEYS)
    _json(report["tool"], "tool")
    actors = report["actors"]
    if not isinstance(actors, dict) or set(actors) != {"owner", "approver", "machine"}:
        _fail("actors", "must name the three roles")
    for role, actor in actors.items():
        _keys(actor, f"actors.{role}", ACTOR_KEYS)
        if actor["pseudonym"] != role:
            _fail(f"actors.{role}", "the pseudonym is the role")
        _json(actor, f"actors.{role}")
    if not isinstance(report["phases"], list) or [p.get("id") for p in report["phases"]] != [p.id for p in phases.PHASES]:
        _fail("phases", "must hold every phase of the table, in order")
    for phase, item in zip(phases.PHASES, report["phases"]):
        where = f"phases.{phase.id}"
        _keys(item, where, ("id", "name", "start", "duration_s", "result", "assertions"))
        if item["name"] != phase.name or item["result"] not in RESULTS or not _TIME.fullmatch(str(item["start"])):
            _fail(where, "name, result, or start is not of the schema")
        if [a.get("id") for a in item["assertions"]] != [c.id for c in phase.checks]:
            _fail(where, "must hold every assertion of the table, in order")
        for check, assertion in zip(phase.checks, item["assertions"]):
            keys = ("id", "text", "result", "facts") + (("error",) if assertion.get("result") == "fail" else ())
            _keys(assertion, f"assertions.{check.id}", keys)
            if assertion["result"] not in RESULTS or assertion["text"] != check.text:
                _fail(f"assertions.{check.id}", "result or text is not of the table")
            _json(assertion["facts"], f"assertions.{check.id}")
            if "error" in assertion:
                _text(assertion["error"], f"assertions.{check.id}")
    if not isinstance(report["facts"], dict):
        _fail("facts", "must be a table")
    _json(report["facts"], "facts")
    return report


# -- summary and writer
def summary_lines(report):
    c = counts(report)
    lines = []
    for p in report["phases"]:
        total = len(p["assertions"])
        failed = [a["id"] for a in p["assertions"] if a["result"] == "fail"]
        got = sum(a["result"] == "pass" for a in p["assertions"])
        lines.append(f"{p['id']} {p['name']}: {p['result']} {got}/{total}, {int(p['duration_s'])} s" + (f" (failed: {', '.join(failed)})" if failed else ""))
    lines.append(f"phases: {c['phases_passed']} of {c['phases']} passed; assertions: {c['passed']} of {c['assertions']} passed, "
                 f"{c['failed']} failed, {c['skipped']} skipped")
    tool = report["tool"]
    lines.append(f"platform release tag: {tool.get('platform_tag')}; template pinned commit: {str(tool.get('template_commit'))[:12]}")
    lines.append(f"cleanup: verified {'yes' if cleanup_verified(report['phases']) else 'no'}")
    lines.append(f"result={report['run']['result']}")
    return lines


def counts_only(report):
    """What is written when the leak check refuses the report: counts and the result, nothing else."""
    return {"schema": SCHEMA, "withheld": "leak check", "result": report["run"]["result"], "counts": counts(report)}


def report_bytes(document):
    return (json.dumps(document, indent=2, sort_keys=True) + "\n").encode("ascii")


def _private_dir(path):
    if os.path.islink(path):
        raise ReportError("the output path is a link")
    os.makedirs(path, mode=0o700, exist_ok=True)
    os.chmod(path, 0o700)


def _write(path, data):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(data)
    os.chmod(path, 0o600)


def write_run(out_root, report, identities, record_text=None):
    """Write the run's files below `<out_root>/e2e/<run-id>`; returns (directory, withheld, report sha256). The final leak check runs over the
    report and the summary; a hit writes the counts-only document and `withheld` is True. No record is written then (`record_text` is dropped)."""
    validate(report)
    summary = "\n".join(summary_lines(report)) + "\n"
    document = report
    withheld = pseudo.leak_count(report_bytes(report).decode("ascii") + summary, identities) > 0
    if withheld:
        document = counts_only(report)
        summary = "report refused: leak check (counts only were written)\n" + "\n".join(
            f"{k}: {v}" for k, v in counts(report).items()) + f"\nresult={report['run']['result']}\n"
        record_text = None
    run_dir = os.path.join(out_root, "e2e", report["run"]["id"])
    _private_dir(os.path.join(out_root, "e2e"))
    _private_dir(run_dir)
    data = report_bytes(document)
    _write(os.path.join(run_dir, "report.json"), data)
    _write(os.path.join(run_dir, "summary.txt"), summary.encode("ascii"))
    if record_text is not None:
        _write(os.path.join(run_dir, "record.md"), record_text.encode("ascii"))
    return run_dir, withheld, hashlib.sha256(data).hexdigest()


def mode_of(path):
    return stat.S_IMODE(os.stat(path).st_mode)
