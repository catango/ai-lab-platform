"""Loader and closed-schema validator of the template's end-to-end scenario (CR-39 design 15.2 and 15.5, plan row 11).

The scenario is data in the template repository (`template-dev/e2e/scenario.toml`, merged in the template's PR 21). The engine reads it from
a clone at the pinned commit and follows the table of `template-dev/docs/e2e.md`: a table, key, placeholder, edit kind, or role that the table
does not list is refused, and so is a cross-reference that does not hold. The file holds no login, id, address, or token; a run supplies them
through placeholders. Standard library only.

    scenario = load(path)                       # validated plain dict, or ScenarioError with the location of the first problem
    changed = apply_edits(files, edits, values)  # edits {path: bytes} in memory; returns the sorted changed paths
"""
import re
import tomllib
from pathlib import Path

SCHEMA_VERSION = 1
MANIFEST = ".template/manifest.toml"
SCRIPTS = ("initialize-project", "pr-body", "pr-checkpoint", "review-threads", "template-sync")
COPY_VALUES = ("version", "owner", "approver_login", "approver_id", "machine_login")
FORM_VALUES = ("config", "commit", "item", "pr", "thread", "tag")
PLACEHOLDERS = {
    "edit.with": COPY_VALUES,
    "edit.line": (),
    "violation.expected_message": ("path",),
    "violation.override_pr": ("pr",),
    "form.args": FORM_VALUES,
}
_LOGIN = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})"
_SEMVER = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
_TEXT = r"[^\x00-\x1f\x7f\"\\]"
# What a value may be, per placeholder: no line break, NUL, quote, or backslash reaches a file or a command line.
VALUE_PATTERNS = {
    "version": _SEMVER, "owner": _LOGIN, "approver_login": _LOGIN, "machine_login": _LOGIN, "approver_id": r"[1-9][0-9]{0,18}",
    "config": _TEXT + "{1,500}", "commit": r"[0-9a-f]{40}", "item": _TEXT + "{1,200}", "pr": r"[1-9][0-9]{0,8}",
    "thread": r"PRRT_[A-Za-z0-9_-]{1,90}", "tag": "v" + _SEMVER, "path": r"[A-Za-z0-9._/-]{1,200}",
}
_VERSION = re.compile(_SEMVER)
_ID = re.compile(r"[a-z][a-z0-9-]{0,39}")
_BRANCH = re.compile(r"change/[a-z0-9][a-z0-9-]{0,59}")
_PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")
_ROLES = ("overwritten", "overridden")
_MAX_TEXT = 400


class ScenarioError(ValueError):
    """The scenario does not follow the schema, or an edit does not apply. The message names the location, never a value."""


def _fail(where, message):
    raise ScenarioError(f"{where}: {message}")


def _table(value, where, required):
    if not isinstance(value, dict):
        _fail(where, "must be a table")
    for key in value:
        if key not in required:
            _fail(where, f"unknown key {key!r}")
    for key in required:
        if key not in value:
            _fail(where, f"missing key {key!r}")
    return value


def _text(value, where, field=None, allow_empty=False):
    if not isinstance(value, str) or (not value and not allow_empty) or len(value) > _MAX_TEXT:
        _fail(where, f"must be a non-empty string of at most {_MAX_TEXT} characters")
    if any(ch in value for ch in "\n\r\0"):
        _fail(where, "must be one line")
    allowed = PLACEHOLDERS.get(field, ()) if field else ()
    for name in _PLACEHOLDER.findall(value):
        if name not in allowed:
            _fail(where, f"unknown placeholder {{{name}}}")
    if "{" in _PLACEHOLDER.sub("", value) or "}" in _PLACEHOLDER.sub("", value):
        _fail(where, "a brace that is not a known placeholder")


def _path(value, where):
    _text(value, where)
    parts = value.split("/")
    if value.startswith("/") or "\\" in value or any(p in ("", ".", "..") or not p.strip() for p in parts):
        _fail(where, "must be a relative path with '/' separators inside the tree")


def _version(value, where):
    if not isinstance(value, str) or not _VERSION.fullmatch(value):
        _fail(where, "must be <MAJOR>.<MINOR>.<PATCH>")
    return tuple(int(part) for part in value.split("."))


def _path_list(value, where):
    if not isinstance(value, list) or len(value) > 50:
        _fail(where, "must be a list of at most 50 paths")
    for number, item in enumerate(value, start=1):
        _path(item, f"{where}[{number}]")
    if len(set(value)) != len(value) or value != sorted(value):
        _fail(where, "must be sorted and without duplicates")


def _edit(value, where, release):
    kind = value.get("kind") if isinstance(value, dict) else None
    if kind == "replace-line":
        _table(value, where, ("path", "kind", "pattern", "with"))
        try:
            re.compile(value["pattern"])
        except (re.error, TypeError):
            _fail(where, "pattern must be a regular expression")
        _text(value["pattern"], f"{where}.pattern")
        _text(value["with"], f"{where}.with", "edit.with", allow_empty=True)
    elif kind == "append-line":
        if not release:
            _fail(where, "append-line is only for the second release")
        _table(value, where, ("path", "kind", "line", "role"))
        _text(value["line"], f"{where}.line", "edit.line")
        if value["role"] not in _ROLES:
            _fail(where, f"role must be one of {', '.join(_ROLES)}")
    else:
        _fail(where, "kind must be replace-line or append-line")
    _path(value["path"], f"{where}.path")


def _edits(value, where, release):
    if not isinstance(value, list) or not value or len(value) > 40:
        _fail(where, "must be a non-empty list of at most 40 edits")
    for number, item in enumerate(value, start=1):
        _edit(item, f"{where}[{number}]", release)
    found = [e for e in value if e["path"] == MANIFEST]
    if len(found) != 1 or found[0]["kind"] != "replace-line" or found[0]["with"] != 'version = "{version}"':
        _fail(where, f'needs exactly one edit of {MANIFEST} that writes `version = "{{version}}"`')


def _violation(value):
    _table(value, "violation", ("branch", "path", "add_line", "check", "expected_message", "override_reason", "override_pr"))
    if not isinstance(value["branch"], str) or not _BRANCH.fullmatch(value["branch"]):
        _fail("violation.branch", "must be change/<slug>")
    _path(value["path"], "violation.path")
    _text(value["add_line"], "violation.add_line", "edit.line")
    if not isinstance(value["check"], str) or not _ID.fullmatch(value["check"]):
        _fail("violation.check", "must be a check ID")
    _text(value["expected_message"], "violation.expected_message", "violation.expected_message")
    _text(value["override_reason"], "violation.override_reason")
    _text(value["override_pr"], "violation.override_pr", "violation.override_pr")
    if value["override_pr"] != "#{pr}":
        _fail("violation.override_pr", "must be #{pr}")


def _forms(forms):
    if not isinstance(forms, list) or not forms or len(forms) > 60:
        _fail("form", "must be a non-empty list of at most 60 forms")
    seen = set()
    for number, form in enumerate(forms, start=1):
        where = f"form[{number}]"
        _table(form, where, ("id", "script", "args"))
        if not isinstance(form["id"], str) or not _ID.fullmatch(form["id"]) or form["id"] in seen:
            _fail(where, "id must be unique and of lower-case letters, digits, and hyphens")
        seen.add(form["id"])
        if form["script"] not in SCRIPTS:
            _fail(where, f"script must be one of {', '.join(SCRIPTS)}")
        if not isinstance(form["args"], list) or len(form["args"]) > 12:
            _fail(where, "args must be a list of at most 12 strings")
        for index, arg in enumerate(form["args"], start=1):
            _text(arg, f"{where}.args[{index}]", "form.args")


def validate(data):
    """Check a parsed scenario against the closed schema and its cross-references; returns it."""
    _table(data, "scenario", ("schema_version", "copy", "violation", "release", "expected_sync", "form"))
    if data["schema_version"] != SCHEMA_VERSION or isinstance(data["schema_version"], bool):
        _fail("schema_version", f"must be {SCHEMA_VERSION}")
    copy = _table(data["copy"], "copy", ("first_version", "identity_files", "edit"))
    first = _version(copy["first_version"], "copy.first_version")
    _path_list(copy["identity_files"], "copy.identity_files")
    _edits(copy["edit"], "copy.edit", release=False)
    edited = {e["path"] for e in copy["edit"]}
    for path in copy["identity_files"]:
        if path not in edited:
            _fail("copy.identity_files", f"{path} has no declared edit")
    _violation(data["violation"])
    violation = data["violation"]
    release = _table(data["release"], "release", ("version", "edit"))
    if _version(release["version"], "release.version") <= first:
        _fail("release.version", "must be greater than copy.first_version")
    _edits(release["edit"], "release.edit", release=True)
    roles = {}
    for edit in release["edit"]:
        if edit["kind"] == "append-line":
            roles.setdefault(edit["role"], []).append(edit["path"])
    if roles.get("overridden") != [violation["path"]]:
        _fail("release.edit", "exactly one append-line has the role overridden, and its path is violation.path")
    if len(roles.get("overwritten", [])) != 1 or roles["overwritten"][0] == violation["path"]:
        _fail("release.edit", "exactly one append-line has the role overwritten, and it is not the path of the violation")
    expected = _table(data["expected_sync"], "expected_sync", ("overwritten", "overrides_honoured", "seeded_files_changed"))
    for key in expected:
        _path_list(expected[key], f"expected_sync.{key}")
    if expected["overwritten"] != sorted([*roles["overwritten"], MANIFEST]):
        _fail("expected_sync.overwritten", "must be the overwritten file of release.edit and the manifest")
    if expected["overrides_honoured"] != [violation["path"]]:
        _fail("expected_sync.overrides_honoured", "must be [violation.path]")
    if expected["seeded_files_changed"]:
        _fail("expected_sync.seeded_files_changed", "must be empty: a release of the scenario changes no seeded file")
    _forms(data["form"])
    return data


def load(path):
    """Read and validate the scenario file."""
    try:
        data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ScenarioError(f"{Path(path).name}: cannot be read as TOML ({type(error).__name__})") from None
    return validate(data)


def substitute(text, values, allowed):
    """Replace each `{name}` of `allowed` by its value; a name without a value, or a value its pattern refuses, is an error."""
    def one(match):
        name = match.group(1)
        if name not in allowed or name not in values:
            _fail("placeholder", f"no value for {{{name}}}")
        value = str(values[name])
        if not re.fullmatch(VALUE_PATTERNS[name], value):
            _fail("placeholder", f"the value of {{{name}}} is not of the form that the name allows")
        return value
    return _PLACEHOLDER.sub(one, text)


def form_by_id(scenario, form_id):
    for form in scenario["form"]:
        if form["id"] == form_id:
            return form
    raise ScenarioError(f"form: no form {form_id!r}")


def render_form(form, values):
    """The argument list of one form with its placeholders replaced."""
    return [substitute(arg, values, FORM_VALUES) for arg in form["args"]]


def edited_paths(edits):
    return sorted({edit["path"] for edit in edits})


def apply_edits(files, edits, values):
    """Apply the edits, in order, to `files` ({path: bytes}) in place. A replace-line pattern must match exactly one whole line and change
    it; an append-line adds one line to a file that ends with a line break. Returns the sorted changed paths."""
    for number, edit in enumerate(edits, start=1):
        where = f"edit[{number}] {edit['path']}"
        if edit["path"] not in files:
            _fail(where, "no such file in the tree")
        try:
            text = files[edit["path"]].decode("utf-8")
        except UnicodeDecodeError:
            _fail(where, "is not UTF-8 text")
        if edit["kind"] == "replace-line":
            lines = text.split("\n")
            hits = [i for i, line in enumerate(lines) if re.fullmatch(edit["pattern"], line)]
            if len(hits) != 1:
                _fail(where, f"the pattern matches {len(hits)} lines, not 1")
            new = substitute(edit["with"], values, COPY_VALUES)
            if lines[hits[0]] == new:
                _fail(where, "the edit changes nothing")
            lines[hits[0]] = new
            text = "\n".join(lines)
        else:
            if not text.endswith("\n"):
                _fail(where, "does not end with a line break")
            text += edit["line"] + "\n"
        files[edit["path"]] = text.encode("utf-8")
    return edited_paths(edits)
