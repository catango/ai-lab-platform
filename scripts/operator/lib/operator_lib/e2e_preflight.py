"""Phase S0 of the end-to-end run (CR-39 design 15.7 and 17.6, plan rows 11 and 20): the reads and the guards G-1 to G-4, G-8, and G-9 over a policy client.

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


@dataclass
class Preflight:
    users: dict = field(default_factory=dict, repr=False)
    scopes: dict = field(default_factory=dict)
    remaining: int = 0          # the owner's `core` remaining (the report's `rate_limit_start`)
    reset: str = ""
    rate: dict = field(default_factory=dict)    # "owner", "approver", "machine", "machine graphql" -> role, resource, limit, remaining, needed, reset
    mark: int = 0               # the number of calls of the client when S0.6 read the limits (RL-5 counts the calls made since)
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


def scope_findings(role, scopes):
    """(missing, extra) scope names of a classic token against the policy table's union for `role`, both sorted; ([], []) for an unknown set.

    The allowed set is exactly the table's union: no scope stands in for another (`repo` is not `public_repo`), so a token with more than its
    role needs is refused, as the runbook says ("no other scope"). A fine-grained token has no scope header and is not judged.
    """
    if scopes == "unknown":
        return [], []
    need = set(phases.permission_union(role)[0])
    have = set(scopes)
    return sorted(need - have), sorted(have - need)


def not_classic(role, scopes):
    """True when `role` must hold a classic token (the table's `TOKEN_TYPE`) and its token sent no scope header, so it is not classic.

    TE-A and TE-M are classic because a fine-grained token cannot act on a repository where the account is only a collaborator; only the
    owner may hold either type, and its unknown set is not judged.
    """
    return scopes == "unknown" and table.TOKEN_TYPE[role] == "classic"


def scopes_match(role, scopes):
    """True when a classic token holds exactly the scopes that the policy table needs of `role`, and a role that must be classic has a classic
    token (an unknown set of a role that may hold a fine-grained token is not judged)."""
    return not (any(scope_findings(role, scopes)) or not_classic(role, scopes))


def _count(block, key):
    """An integer of a rate-limit block, or None when the block or the key is absent or not an integer (a bool is not one)."""
    value = block.get(key) if isinstance(block, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def rate_limits(client, non_text):
    """S0.6 (design 17.6): each role reads its own `GET /rate_limit` (not counted against the primary limit), and every role and resource is held
    against its `needed` of the budget table. Returns ({label: facts}, refusal text or None). The facts of a line are `role`, `resource`, `limit`,
    `remaining`, `needed`, `reset` (the time at which the window resets, as the response gives it); a value that is missing or not an integer is None."""
    facts, unreadable, below, short = {}, [], [], []
    resources = {}
    for role in table.ROLES:
        body = client.request(role, "GET", "/rate_limit").body
        found = body.get("resources") if isinstance(body, dict) else None
        resources[role] = found if isinstance(found, dict) else {}
    for row in plan.budget(non_text):
        block = resources[row.role].get(row.resource)
        limit, remaining = _count(block, "limit"), _count(block, "remaining")
        reset = block.get("reset") if isinstance(block, dict) else None
        reset = str(reset) if isinstance(reset, (int, str)) and not isinstance(reset, bool) else ""
        label = row.label
        facts[label] = {"role": row.role, "resource": row.resource, "limit": limit, "remaining": remaining, "needed": row.needed, "reset": reset}
        if not limit or remaining is None:     # a limit missing, not an integer, or zero, or a remaining missing or not an integer: no judgement is possible
            unreadable.append(label)           # (a remaining of zero under a usable limit is a role that is short, below)
        elif limit < row.needed:
            below.append(label)
        elif remaining < row.needed:
            short.append((label, reset))
    reasons = []
    if unreadable:
        reasons.append("no judgement possible: limit or remaining is missing, not an integer, or zero for " + ", ".join(unreadable))
    if below:
        reasons.append("limit below the budget: waiting does not help (" + ", ".join(below) + ")")
    if short:
        # the latest reset is the time to wait for; resets are Unix times (digits), anything else sorts first
        latest = max((reset for _, reset in short), key=lambda value: (value.isdigit(), int(value) if value.isdigit() else 0))
        reasons.append("wait for the reset: until " + (latest or "unknown") + " (" + ", ".join(label for label, _ in short) + ")")
    return facts, ("; ".join(reasons) or None)


def preflight(client, typed, production, retyped_owner, record, non_text=0):
    result = Preflight()
    try:
        _run(client, typed, production, retyped_owner, record, result, non_text)
    except guards.Refused as refused:
        check = _GUARD_CHECK.get(refused.code)
        if check:
            record(check, False, {"guard": refused.code})
        raise
    return result


def _run(client, typed, production, retyped_owner, record, result, non_text):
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
    findings = {role: scope_findings(role, result.scopes[role]) for role in table.ROLES}
    fine_grained = [role for role in table.ROLES if not_classic(role, result.scopes[role])]
    record("S0.5", not (fine_grained or any(missing or extra for missing, extra in findings.values())), {
        "scopes": {role: ("unknown" if s == "unknown" else s) for role, s in result.scopes.items()},
        "missing": {role: missing for role, (missing, _) in findings.items() if missing},
        "extra": {role: extra for role, (_, extra) in findings.items() if extra},
        "not_classic": fine_grained,
    })
    result.rate, refusal = rate_limits(client, non_text)
    result.mark = len(client.calls)
    result.remaining, result.reset = result.rate["owner"]["remaining"] or 0, result.rate["owner"]["reset"]
    record("S0.6", refusal is None, {**result.rate, **({"refusal": refusal} if refusal else {})})
    if refusal:   # before any write, in --preflight and in --apply; nothing is called afterwards
        raise guards.Refused("S0.6", refusal)
    repos = client.request("approver", "GET", f"/users/{typed['owner']}/repos?per_page=100").body   # C-2: the public list, read by the approver
    if isinstance(repos, list) and len(repos) >= 100:
        raise guards.Refused("G-8", "the owner's public list is a full page: it cannot show that no e2e- repository exists")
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
