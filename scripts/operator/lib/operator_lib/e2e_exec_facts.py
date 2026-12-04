"""What the real executors read from the output and the trees of the template's scripts (CR-39 plan row 12): pure functions, no process, no network.

The names of the facts are the contract with the engine (`e2e_engine_pr`, and the fake in `tests/operator/e2e_fake_executors.py` is its specification).
The formats follow the scripts of the template at the pinned commit (`initialize-project`, `review-threads`, `template-sync`); where a format changes,
a fact is `None` and the assertion that reads it fails, which a pin move shows (the pin is v0.1.1 since plan row 14). Standard library only.
"""
import json
import re
import tomllib

_STATE_VERSION = re.compile(r'^version = "([0-9]+\.[0-9]+\.[0-9]+)"$', re.M)
_STATE_COMMIT = re.compile(r'^commit = "([0-9a-f]{40})"$', re.M)
_HEADING = re.compile(r"(.+?) \(([0-9]+)\):")
_PLACEHOLDER = re.compile(rb"@@[A-Z][A-Z0-9_]*@@")
_ROLE = re.compile(r"by the (approver|machine)")
_PATH = re.compile(r"  ([^\s].*)")
RULESETS = ("main-protection", "release-tags")


def _segment(part):
    return "".join("[^/]*" if c == "*" else "[^/]" if c == "?" else re.escape(c) for c in part)


def glob_regex(pattern):
    """The manifest's pattern syntax: an exact path, `dir/` for everything below, `*` and `?` inside one segment, `**` as a whole segment."""
    if pattern.endswith("/"):
        return re.compile(re.escape(pattern) + ".*", re.S)
    parts = pattern.split("/")
    out = []
    for number, part in enumerate(parts):
        last = number == len(parts) - 1
        if part == "**":
            out.append(".*" if last else "(?:[^/]+/)*")
        else:
            out.append(_segment(part) + ("" if last else "/"))
    return re.compile("".join(out), re.S)


def manifest_class(manifest_text, name):
    """The compiled patterns of one class (`owned`, `seeded`, `template-only`) of a manifest."""
    data = tomllib.loads(manifest_text)
    return [glob_regex(p) for p in (data.get("classes") or {}).get(name, []) if isinstance(p, str)]


def in_class(patterns, path):
    return any(p.fullmatch(path) for p in patterns)


def parse_removals(stdout):
    """The paths that `initialize-project --dry-run` says it would remove (`  remove <path>` lines), and the count it announces (or None)."""
    announced = re.search(r"^Would remove ([0-9]+) template-only file", stdout, re.M)
    return [m.group(1) for m in re.finditer(r"^  remove (.+)$", stdout, re.M)], int(announced.group(1)) if announced else None


def count_placeholders(files):
    """How many of `files` ({path: bytes}) hold an unfilled `@@NAME@@` placeholder."""
    return sum(1 for data in files.values() if _PLACEHOLDER.search(data))


def parse_rulesets(stdout):
    """{name: body} of the two ruleset bodies that `initialize-project` prints (indented JSON objects after `POST /repos/<repo>/rulesets:`), or {}."""
    lines, found, block = stdout.splitlines(), {}, None
    for line in lines:
        if block is None and line == "   {":
            block = ["{"]
        elif block is not None:
            block.append(line[3:] if line.startswith("   ") else line)
            if line == "   }":
                try:
                    body = json.loads("\n".join(block))
                except ValueError:
                    body = None
                if isinstance(body, dict) and body.get("name") in RULESETS:
                    found[body["name"]] = body
                block = None
    return found


def parse_threads(stdout):
    """(kept_roles, excluded) of the one-line JSON that `review-threads <pr>` prints, or None. The script keeps only the approver's items and prints no
    author, so the role of a kept item is read from the text that the run wrote ("... by the approver", "... by the machine")."""
    for line in stdout.splitlines():
        if line.startswith("{"):
            try:
                data = json.loads(line)
            except ValueError:
                return None
            if not isinstance(data, dict) or not isinstance(data.get("excluded"), dict):
                return None
            roles = []
            for item in [*data.get("threads", []), *data.get("reviews", [])]:
                found = _ROLE.search(str(item.get("text", ""))) if isinstance(item, dict) else None
                roles.append(found.group(1) if found else "unknown")
            return sorted(roles), data["excluded"]
    return None


def parse_lag(stdout):
    """(lag_releases, up_to_date) from the first line of `template-sync --check`; (None, None) when it is neither."""
    first = stdout.splitlines()[0] if stdout.splitlines() else ""
    behind = re.match(r"behind by ([0-9]+) release", first)
    if behind:
        return int(behind.group(1)), False
    if first.startswith("up to date at "):
        return 0, True
    return None, None


def parse_sync_plan(stdout):
    """(overwritten, honoured, seeded) path lists from the plan that `template-sync` prints: sections `<heading> (<n>):` with indented paths."""
    sections, current = {"overwritten": [], "honoured": [], "seeded": []}, None
    for line in stdout.splitlines():
        heading = _HEADING.fullmatch(line)
        if heading:
            text = heading.group(1)
            current = "honoured" if text.startswith("Overrides honoured") else "seeded" if text.startswith("Seeded") else "overwritten"
            continue
        path = _PATH.fullmatch(line)
        if current and path and not path.group(1).startswith("and "):
            sections[current].append(path.group(1))
        elif not line.startswith("  "):
            current = None
    return sorted(sections["overwritten"]), sorted(sections["honoured"]), sorted(sections["seeded"])


def parse_state(text):
    """(version, commit) of `.template/state.toml`, each None when absent."""
    version, commit = _STATE_VERSION.search(text), _STATE_COMMIT.search(text)
    return (version.group(1) if version else None), (commit.group(1) if commit else None)
