"""Pseudonymisation and the leak check of the end-to-end report (CR-39 design 15.8, plan row 11).

Before a string is recorded, every login of the three accounts becomes `owner`, `approver`, or `machine` (a production login becomes
`<production>`), every account id becomes `<id:role>`, the run repository names become `<run-repo>` and `<tpl>`, a token (a value that
was typed, or a string shaped like a GitHub token) becomes `<token>`, and the text goes through `scrub` of the operator library (emails,
IPv4 and IPv6 addresses, OCIDs, control characters). Free text is cut to 200 printable ASCII characters. The final leak check looks for
each real login, id, and token in the finished text and returns a count only, never the value.
"""
import re

from .sanitize import scrub

MAX_FREE_TEXT = 200
_TOKEN_SHAPE = re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,})")


class Identities:
    """What must never leave the machine. Built from the typed logins, the ids read from `GET /user`, the tokens, and the production values."""

    def __init__(self, logins=None, ids=None, run_repo=None, tokens=(), production_logins=(), production_ids=()):
        self.logins = {role: login for role, login in (logins or {}).items() if login}
        self.ids = {role: int(uid) for role, uid in (ids or {}).items() if uid is not None}
        self.run_repo = run_repo
        self.tokens = tuple(t for t in tokens if t)
        self.production_logins = tuple(login for login in production_logins if login)
        self.production_ids = tuple(int(i) for i in production_ids)

    def __repr__(self):
        return "Identities(<withheld>)"

    def secrets(self):
        """Every (kind, pattern) that the leak check looks for."""
        found = [("login", _word(login)) for login in (*self.logins.values(), *self.production_logins)]
        found += [("id", re.compile(rf"(?<![0-9]){uid}(?![0-9])")) for uid in (*self.ids.values(), *self.production_ids)]
        found += [("token", re.compile(re.escape(token))) for token in self.tokens]
        found.append(("token", _TOKEN_SHAPE))
        return found


def _word(login):
    return re.compile(rf"(?<![A-Za-z0-9-]){re.escape(login)}(?![A-Za-z0-9-])", re.IGNORECASE)


def leak_count(text, identities):
    """How many distinct secrets of `identities` occur in `text`. Never says which."""
    return sum(1 for _, pattern in identities.secrets() if pattern.search(text))


def clean_text(text, identities, limit=MAX_FREE_TEXT):
    text = scrub(str(text))
    text = _TOKEN_SHAPE.sub("<token>", text)
    for token in sorted(identities.tokens, key=len, reverse=True):
        text = text.replace(token, "<token>")
    if identities.run_repo:
        text = re.sub(re.escape(identities.run_repo) + "-tpl", "<tpl>", text)
        text = text.replace(identities.run_repo, "<run-repo>")
    for role, login in identities.logins.items():
        text = _word(login).sub(role, text)
    for login in identities.production_logins:
        text = _word(login).sub("<production>", text)
    for role, uid in identities.ids.items():
        text = re.sub(rf"(?<![0-9]){uid}(?![0-9])", f"<id:{role}>", text)
    for uid in identities.production_ids:
        text = re.sub(rf"(?<![0-9]){uid}(?![0-9])", "<id:production>", text)
    text = "".join(ch if 32 <= ord(ch) < 127 else "?" for ch in text.replace("\n", " ").replace("\t", " "))
    return text[:limit]


def clean_value(value, identities, depth=0):
    """Pseudonymise every string of a JSON-like value (dict keys too). Anything that is not a scalar, list, or dict becomes its text."""
    if depth > 4:
        return "<deep>"
    if isinstance(value, bool) or value is None or isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        return clean_text(value, identities)
    if isinstance(value, (list, tuple)):
        return [clean_value(v, identities, depth + 1) for v in value][:200]
    if isinstance(value, dict):
        return {clean_text(k, identities, 60): clean_value(v, identities, depth + 1) for k, v in list(value.items())[:200]}
    return clean_text(value, identities)
