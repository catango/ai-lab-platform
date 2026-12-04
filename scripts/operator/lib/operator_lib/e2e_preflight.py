"""Phase S0 of the end-to-end run (CR-39 design 15.7, plan row 11): the reads and the guards G-1 to G-4, G-8, and G-9 over a policy client.

`preflight` makes only GET calls (it works with a read-only client, mode `--preflight`), records one result per assertion S0.1 to S0.8 through
`record(check_id, ok, facts)`, and raises `Refused` at the first guard that fails, before any write. The users that it reads stay in memory:
the facts that it records hold no login, id, or token.
"""
from dataclasses import dataclass, field

from . import e2e_guards as guards
from . import e2e_phases as phases
from . import e2e_plan as plan
from . import e2e_table as table

_GUARD_CHECK = {"G-1": "S0.1", "G-2": "S0.2", "G-3": "S0.3", "G-4": "S0.4", "G-8": "S0.7"}
_IMPLIED = {"repo": {"public_repo"}}


@dataclass
class Preflight:
    users: dict = field(default_factory=dict, repr=False)
    scopes: dict = field(default_factory=dict)
    remaining: int = 0
    reset: str = ""
    leftovers: int = 0
    invitations: dict = field(default_factory=dict)


def _user(client, role):
    reply = client.request(role, "GET", "/user")
    if reply.status != 200 or not isinstance(reply.body, dict):
        raise guards.Refused("G-3", "a token's user could not be read")
    return reply


def scope_names(reply):
    """The scope names of a classic token from the response header, or 'unknown' (a fine-grained token has no such header)."""
    header = reply.headers.get("x-oauth-scopes")
    if header is None:
        return "unknown"
    return sorted(s.strip() for s in header.split(",") if s.strip())


def scopes_cover(role, scopes):
    """True when the scopes of a classic token cover what the policy table needs of `role`; an unknown set is not judged."""
    if scopes == "unknown":
        return True
    have = set(scopes)
    for scope in list(have):
        have |= _IMPLIED.get(scope, set())
    return set(phases.permission_union(role)[0]) <= have


def preflight(client, typed, production, retyped_owner, record):
    result = Preflight()
    try:
        _run(client, typed, production, retyped_owner, record, result)
    except guards.Refused as refused:
        check = _GUARD_CHECK.get(refused.code)
        if check:
            record(check, False, {"guard": refused.code})
        raise
    return result


def _run(client, typed, production, retyped_owner, record, result):
    guards.g1_typed_logins(typed, production)
    record("S0.1", True, {})
    replies = {role: _user(client, role) for role in table.ROLES}
    result.users = {role: reply.body for role, reply in replies.items()}
    result.scopes = {role: scope_names(replies[role]) for role in table.ROLES}
    guards.g2_user_ids(result.users, production)
    record("S0.2", True, {})
    guards.g3_tokens_agree(typed, result.users)
    record("S0.3", True, {})
    guards.g4_owner(result.users["owner"], typed["owner"], retyped_owner)
    record("S0.4", True, {"owner_type": "User"})
    covered = {role: scopes_cover(role, result.scopes[role]) for role in table.ROLES}
    record("S0.5", all(covered.values()), {"scopes": {role: ("unknown" if s == "unknown" else s) for role, s in result.scopes.items()}})
    rate = client.request("owner", "GET", "/rate_limit").body
    core = (rate.get("resources") or {}).get("core") if isinstance(rate, dict) else None
    result.remaining = core.get("remaining", 0) if isinstance(core, dict) and isinstance(core.get("remaining"), int) else 0
    result.reset = str(core.get("reset", "")) if isinstance(core, dict) else ""
    need = plan.api_budget()
    record("S0.6", result.remaining >= need, {"remaining": result.remaining, "needed": need, "reset": result.reset})
    repos = client.request("owner", "GET", "/user/repos?affiliation=owner&sort=created&direction=desc&per_page=100").body
    invitations = {role: client.request(role, "GET", "/user/repository_invitations").body for role in ("approver", "machine")}
    invitations = {role: body if isinstance(body, list) else [{}] for role, body in invitations.items()}
    result.invitations = {role: len(body) for role, body in invitations.items()}
    result.leftovers = sum(1 for r in repos if isinstance(r, dict) and str(r.get("name", "")).startswith("e2e-")) if isinstance(repos, list) else 0
    guards.g8_single_run(repos if isinstance(repos, list) else [{"name": "e2e-"}], invitations)
    record("S0.7", True, {"leftover_repositories": result.leftovers, "pending_invitations": sum(result.invitations.values())})
    profiles = {}
    for login in sorted({production.approver_login, production.machine_login}, key=str.lower):
        body = client.request("anon", "GET", f"/users/{login}").body
        if isinstance(body, dict):
            profiles[login.lower()] = body
    record("S0.8", guards.public_ids_match(profiles, production), {})
