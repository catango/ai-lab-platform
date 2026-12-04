"""The argument grammar of the `gh` stand-in (CR-39 design 15.3, Q25 option A, plan row 12; T-27).

The grammar is data: `scripts/operator/e2e-gh-grammar.toml`, the platform's copy of the template's `template-dev/e2e/gh-grammar.toml`. A form is the
argument list after `gh`; a token in braces is a kind (`{path}`, `{method}`, `{field}`, `{typed}`, `{query}`) with a pattern or a value list, and
`more` lists the pairs that may follow the fixed tokens of a form, in any order and any number. `parse` returns the request that the stand-in
forwards, or raises `Refused`: any argument list that no form accepts is refused, and so is a list that a form accepts but that cannot be turned
into a request (an input that is not a JSON object, a repeated field key, a second `query`). Standard library only: the stand-in runs in a child.
"""
import json
import os
import re
import tomllib
from dataclasses import dataclass

DEFAULT_PATH = os.path.normpath(os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "..", "e2e-gh-grammar.toml"))
SCHEMA_VERSION = 1
KINDS = ("path", "method", "field", "typed", "query")
MAX_STDIN = 1 << 20
_BRACE = re.compile(r"\{([a-z]+)\}")
_INT = re.compile(r"[+-]?[0-9]+")
_KEY = re.compile(r"([A-Za-z][A-Za-z0-9_]*)(\[\])?=(.*)", re.S)


class Refused(Exception):
    """The arguments are not a form of the grammar. The message is fixed text and holds no argument."""


class GrammarError(ValueError):
    """The grammar file does not follow its closed schema."""


@dataclass(frozen=True)
class Form:
    id: str
    argv: tuple
    more: tuple


@dataclass(frozen=True)
class Grammar:
    patterns: dict      # kind -> compiled pattern (path, field, typed, query)
    methods: tuple      # the values of the kind `method`
    forms: tuple

    def accepts_token(self, token, value):
        """True when `value` is of the kind that the brace token `{name}` names."""
        kind = _BRACE.fullmatch(token).group(1)
        if kind == "method":
            return value in self.methods
        return self.patterns[kind].fullmatch(value) is not None


def _fail(where, message):
    raise GrammarError(f"{where}: {message}")


def parse_grammar(data):
    """The `Grammar` of a parsed TOML table, with the closed schema of the template's file."""
    if not isinstance(data, dict) or set(data) - {"schema_version", "kind", "form"} or data.get("schema_version") != SCHEMA_VERSION:
        _fail("grammar", "unknown key or wrong schema_version")
    kinds = data.get("kind")
    if not isinstance(kinds, dict) or set(kinds) != set(KINDS):
        _fail("kind", f"must define exactly {', '.join(KINDS)}")
    patterns = {}
    for name in ("path", "field", "typed", "query"):
        entry = kinds[name]
        if not isinstance(entry, dict) or set(entry) != {"pattern"} or not isinstance(entry["pattern"], str):
            _fail(f"kind.{name}", "must have exactly a pattern")
        try:
            patterns[name] = re.compile(entry["pattern"])
        except re.error:
            _fail(f"kind.{name}", "pattern is not a regular expression")
    method = kinds["method"]
    if not isinstance(method, dict) or set(method) != {"values"} or not isinstance(method["values"], list) \
            or not all(isinstance(v, str) for v in method["values"]):
        _fail("kind.method", "must have exactly a list of values")
    forms, seen = [], set()
    for entry in data.get("form") or []:
        if not isinstance(entry, dict) or not {"id", "argv"} <= set(entry) or set(entry) - {"id", "argv", "more"}:
            _fail("form", "unknown or missing key")
        argv, more = entry["argv"], entry.get("more", [])
        if not isinstance(entry["id"], str) or entry["id"] in seen or not isinstance(argv, list) or not argv or not all(isinstance(t, str) for t in argv):
            _fail("form", "bad id or argv")
        if not isinstance(more, list) or not all(isinstance(p, list) and len(p) == 2 and all(isinstance(t, str) for t in p) for p in more):
            _fail(f"form.{entry['id']}", "more must be a list of pairs")
        for token in [*argv, *(t for pair in more for t in pair)]:
            if _BRACE.search(token) and (not _BRACE.fullmatch(token) or _BRACE.fullmatch(token).group(1) not in KINDS):
                _fail(f"form.{entry['id']}", "unknown kind")
        seen.add(entry["id"])
        forms.append(Form(entry["id"], tuple(argv), tuple(tuple(p) for p in more)))
    if not forms:
        _fail("form", "no form")
    return Grammar(patterns, tuple(method["values"]), tuple(forms))


def load(path=DEFAULT_PATH):
    try:
        with open(path, "rb") as handle:
            return parse_grammar(tomllib.load(handle))
    except (OSError, tomllib.TOMLDecodeError):
        raise GrammarError("grammar: cannot be read") from None


def _slot(grammar, token, value):
    return grammar.accepts_token(token, value) if _BRACE.fullmatch(token) else token == value


def _match_form(grammar, form, args):
    """The extra (flag, value) pairs of `args` when the form accepts them, else None."""
    count = len(form.argv)
    if len(args) < count or not all(_slot(grammar, t, a) for t, a in zip(form.argv, args[:count])):
        return None
    rest = args[count:]
    if not rest:
        return []
    if not form.more or len(rest) % 2:
        return None
    pairs = [(rest[i], rest[i + 1]) for i in range(0, len(rest), 2)]
    allowed = all(any(flag == p[0] and _slot(grammar, p[1], value) for p in form.more) for flag, value in pairs)
    return pairs if allowed else None


def typed_value(text):
    """What `gh api -F` makes of a value: true, false, null, an integer, or the text itself."""
    if text in ("true", "false", "null"):
        return json.loads(text)
    return int(text) if _INT.fullmatch(text) else text


def _field(fields, text, typed):
    found = _KEY.fullmatch(text)
    if not found:
        raise Refused("a field is not key=value")
    key, array, value = found.groups()
    value = typed_value(value) if typed else value
    if array:
        fields.setdefault(key, [])
        if not isinstance(fields[key], list):
            raise Refused("a field key is repeated")
        fields[key].append(value)
    else:
        if key in fields:
            raise Refused("a field key is repeated")
        fields[key] = value


def parse(grammar, args, stdin=None):
    """The request {"method", "path", "body"} (path with a leading slash, body a dict or None) of the arguments after `gh`, or Refused. `stdin` is a
    function that returns the standard input as text; only the form that takes `--input -` calls it."""
    args = list(args)
    if not all(isinstance(a, str) and "\0" not in a for a in args):
        raise Refused("an argument is not text")
    for form in grammar.forms:
        pairs = _match_form(grammar, form, args)
        if pairs is None:
            continue
        return _request(form, args, pairs, stdin)
    raise Refused("this argument form is not one that the end-to-end run's template scripts use")


def _request(form, args, pairs, stdin):
    slots = {t: a for t, a in zip(form.argv, args) if _BRACE.fullmatch(t)}
    if form.id == "graphql":
        query = args[3][len("query="):]
        fields = {}
        for flag, text in pairs:
            _field(fields, text, flag == "-F")
        if "query" in fields:
            raise Refused("a second query field")
        body = {"query": query}
        if fields:
            body["variables"] = fields
        return {"method": "POST", "path": "/graphql", "body": body}
    path = "/" + slots["{path}"]
    if form.id == "rest-get":
        return {"method": "GET", "path": path, "body": None}
    if form.id == "rest-write-input":
        stdin_text = stdin() if stdin is not None else None
        if stdin_text is None or len(stdin_text) > MAX_STDIN:
            raise Refused("the input is missing or too large")
        try:
            body = json.loads(stdin_text)
        except (ValueError, RecursionError):
            raise Refused("the input is not JSON") from None
        if not isinstance(body, dict):
            raise Refused("the input is not a JSON object")
        return {"method": slots["{method}"], "path": path, "body": body}
    if form.id == "rest-write-field":
        fields = {}
        _field(fields, args[5], False)
        return {"method": "POST", "path": path, "body": fields}
    raise Refused("the form has no request")  # a form of the grammar that this module does not know how to send
