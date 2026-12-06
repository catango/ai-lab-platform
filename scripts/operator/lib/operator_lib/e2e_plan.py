"""The plan printer of the end-to-end run (CR-39 design 15.3, plan row 11): the dry-run text, from the same phase table that the engine runs.

One line per item, `would: S2 owner POST /repos/<owner>/<tpl>/generate`: for each phase the REST calls (role, method, path template), the git
operations, the template scripts with their arguments (and the REST calls they make through the broker), the guards, and the assertions;
then the totals, the permission union per token, the new-token links of the classic tokens, and the closing line. The printer calls nothing and writes nothing.
"""
import re
from dataclasses import dataclass
from urllib.parse import quote

from . import e2e_graphql as graphql
from . import e2e_phases as phases
from . import e2e_scenario as scenario_lib
from . import e2e_table as table

# The limit that the budget assumes for every role (design 17.3): the limits of the approver and the machine account are not known.
LIMIT_ASSUMED, FLOOR, GRAPHQL_LIMIT = 60, 5, 5000
CLOSING = "dry run: nothing was called and nothing was written. Run again with --apply."
TOKENS = {"owner": "TE-O", "approver": "TE-A", "machine": "TE-M"}
# GitHub's page for a new classic token; the host and the path are fixed. The query only pre-ticks (`scopes`) and pre-names (`description`).
CLASSIC_TOKEN_PAGE = "https://github.com/settings/tokens/new"
# Where the table follows the template's code and not the design text (template-dev/docs/e2e.md, "Points for the approver").
NOTES = {
    "S5": ("initialize-project needs --config for its dry run, so the form is `--config <config> --dry-run`; the template has no `--from-dir` "
           "option, the run uses the public copy over https",),
    "S7": ("`.template/overrides.toml` does not exist after initialize-project: the override step creates it with the one entry",),
    "S9": ("the downgrade refusal of design 15.7 is not here: with the project at the first version, `--to <first tag>` is a same-version "
           "sync (exit 0, a branch, a draft PR); see S10",
           "the sync overwrites two owned files, the changed file and .template/manifest.toml; .template/state.toml is seeded and updated by every sync"),
    "S10": ("the downgrade refusal runs here: only once .template/state.toml records the second version, after the sync PR merged, "
            "does `--to <first tag>` exit 1",),
}
_BRACE = re.compile(r"\{([a-z_]+)\}")


def show_template(template):
    return _BRACE.sub(lambda m: phases.PLACEHOLDER_TEXT.get(m.group(1), f"<{m.group(1)}>"), template)


def show_args(form):
    return " ".join(_BRACE.sub(lambda m: f"<{m.group(1)}>", arg) for arg in form["args"])


def _rest_line(phase_id, step, indent="would"):
    note = f"  ({step.note})" if step.note else ""
    count = f"  [x{step.times}, cap {step.cap}]" if step.cap else (f"  [x{step.times}]" if step.times != 1 else "")
    count += "  [not counted]" if not step.counted else ""
    return f"{indent}: {phase_id} {step.role} {step.method} {show_template(step.template)}{count}{note}"


def _show_scopes(fine):
    return ", ".join(f"{name} {'read and write' if level == 'write' else 'read'}" for name, level in fine.items()) or "none"


def permission_lines():
    lines = ["permissions per token (derived from the policy table; GitHub's page decides the final names):"]
    for role in table.ROLES:
        classic, fine = phases.permission_union(role)
        kind = table.TOKEN_TYPE[role]
        if kind == "fine-grained":
            lines.append(f"  {TOKENS[role]} {role} (fine-grained): {_show_scopes(fine)}")
            lines.append(f"  {TOKENS[role]} {role} (classic, if a fine-grained token cannot make a call): {', '.join(classic)}")
        else:
            lines.append(f"  {TOKENS[role]} {role} (classic): {', '.join(classic) or 'none'}")
    return lines


def token_link(role, scopes):
    """The new-token link of a classic token of `role`: the fixed page, the scopes of the same union that `permission_lines` prints, and the
    token's label as the description. Nothing else goes in: no account, address, run id, or date, so the link is the same on every dry run."""
    return f"{CLASSIC_TOKEN_PAGE}?scopes={quote(','.join(scopes), safe=',:')}&description={quote('e2e-' + TOKENS[role], safe='')}"


def link_lines():
    """The links of the classic tokens, one line each, from `phases.permission_union` (one source with the lines above). A fine-grained link is
    not printed: the names of GitHub's pre-fill parameters for it are not all confirmed by its documentation (see the PR), so that row stays text."""
    lines = ["token links (open each one signed in as that account; check the ticked scopes against the line above before you generate):"]
    for role in table.ROLES:
        classic, _ = phases.permission_union(role)
        if table.TOKEN_TYPE[role] == "fine-grained":
            lines.append(f"  {TOKENS[role]} {role} (fine-grained): no link, set the permissions listed above on GitHub's page")
            lines.append(f"  {TOKENS[role]} {role} (classic, if a fine-grained token cannot make a call): {token_link(role, classic)}")
        else:
            lines.append(f"  {TOKENS[role]} {role} (classic): {token_link(role, classic)}")
    return lines


@dataclass(frozen=True)
class Budget:
    """One row of the budget table of design 17.3: a role and a resource (`core` calls, or the machine's `graphql` points)."""
    role: str
    resource: str
    per_phase: dict
    planned: int
    poll_reserve: int
    resend_reserve: int
    preflight: int
    limit_assumed: int

    @property
    def needed(self):
        return self.planned + self.poll_reserve + self.resend_reserve

    @property
    def total(self):
        return self.needed + self.preflight

    @property
    def spare(self):
        return self.limit_assumed - self.total

    @property
    def label(self):
        return self.role if self.role != "machine" else f"machine {self.resource}"


def _is_graphql(step):
    return step.template == "/graphql"


def document_points(step):
    """The points of one call of a GraphQL step, computed from the text of the document that it sends (e2e_graphql.cost)."""
    return graphql.cost(getattr(graphql, step.document))


def budget(non_text=0):
    """The budget table of design 17.3, per role, from the phase table: the owner's S1 includes one call per non-text file of the clone, a poll
    reserve is the sum of `cap - planned`, a resend reserve is one per phase in which the role makes calls, and a call with `counted=False`
    (`GET /rate_limit`) is counted for no role. The machine's GraphQL calls are a row of their own, in points."""
    rows = []
    for role in table.ROLES:
        per_phase, poll, preflight = {}, 0, 0
        for phase_id, step in phases.all_steps():
            if step.role != role or _is_graphql(step) or not step.counted:
                continue
            count = step.times + (non_text if step.per_file else 0)
            per_phase[phase_id] = per_phase.get(phase_id, 0) + count
            poll += step.cap - step.times if step.cap else 0
            preflight += count if phase_id == "S0" else 0
        per_phase = {k: v for k, v in per_phase.items() if v}
        rows.append(Budget(role, "core", per_phase, sum(per_phase.values()), poll, len(per_phase), preflight, LIMIT_ASSUMED))
    points = {}
    for phase_id, step in phases.all_steps():
        if _is_graphql(step):
            points[phase_id] = points.get(phase_id, 0) + step.times * document_points(step)
    rows.append(Budget("machine", "graphql", points, sum(points.values()), 0, 0, 0, GRAPHQL_LIMIT))
    return rows


def needed(role, resource="core", non_text=0):
    return next(row.needed for row in budget(non_text) if row.role == role and row.resource == resource)


def totals(non_text=0):
    """Counts of the plan: the calls of each role that count against its primary limit (the owner's with the non-text files, no `GET /rate_limit`),
    the machine's GraphQL queries, the anonymous calls, git operations, scripts, and assertions."""
    calls, queries, anon = {}, 0, 0
    for _, step in phases.all_steps():
        if _is_graphql(step):
            queries += step.times
        elif step.role == "anon":
            anon += step.times
        elif step.counted:
            calls[step.role] = calls.get(step.role, 0) + step.times + (non_text if step.per_file else 0)
    return {"calls": calls, "graphql": queries, "anon": anon, "git": len(phases.git_ops()), "scripts": len(phases.scripts()),
            "assertions": len(phases.CHECKS)}


def poll_sites():
    """[(step, phase id)] of the poll sites of the table (RL-2): the steps with a cap."""
    return [(step, phase_id) for phase_id, step in phases.all_steps() if step.cap]


def budget_lines(non_text):
    lines = ["api budget per role (design 17.3; a call counts against the account's primary limit; GET /rate_limit is counted for no role):"]
    for row in budget(non_text):
        parts = ", ".join(f"{phase} {count}" for phase, count in row.per_phase.items())
        unit = "points" if row.resource == "graphql" else "calls"
        lines.append(f"  {row.label} ({unit}): {parts}; planned {row.planned}; poll reserve {row.poll_reserve}; resend reserve {row.resend_reserve}; "
                     f"needed {row.needed}; one preflight {row.preflight}; total {row.total}; limit assumed {row.limit_assumed}; spare {row.spare}")
    lines.append(f"  the owner's S1 includes {non_text} call(s) for files of the template clone that are not text (one each, S1.blob)")
    lines.append(f"  floor: needed plus one preflight plus {FLOOR} must not exceed the limit assumed")
    lines.append("graphql documents of the machine (points: the requests of the connections, divided by 100, rounded up, at least 1):")
    for _, step in phases.all_steps():
        if _is_graphql(step):
            lines.append(f"  {step.sid} {step.document}: {document_points(step)} point(s) x {step.times}")
    lines.append("poll sites (rounds planned, cap, seconds before each round; at the cap the site fails with `not ready within <cap> polls`):")
    for step, _ in poll_sites():
        lines.append(f"  {step.sid} {step.role}: planned {step.times}, cap {step.cap}, delays {' '.join(str(d) for d in step.delays)}")
    return lines


def plan_lines(scenario, non_text=0):
    lines = ["== end-to-end run: plan (dry run) =="]
    forms = {form["id"]: form for form in scenario["form"]}
    for phase in phases.PHASES:
        after = f" (after {', '.join(phase.needs)})" if phase.needs else (" (always, also on interrupt)" if phase.id == "S11" else "")
        lines.append(f"phase {phase.id} {phase.name}{after}")
        for note in NOTES.get(phase.id, ()):
            lines.append(f"  note: {note}")
        for guard in phase.guards:
            lines.append(f"  guard {guard}: refuses when {phases.GUARD_TEXT[guard]}")
        for step in phase.steps:
            if isinstance(step, phases.Rest):
                lines.append(_rest_line(phase.id, step))
            elif isinstance(step, phases.Git):
                lines.append(f"would: {phase.id} {step.role} {step.text}")
            else:
                lines.append(f"would: {phase.id} {step.role} script {forms[step.form]['script']} {show_args(forms[step.form])}")
                lines.extend(_rest_line(phase.id, call, indent="      via broker") for call in step.calls)
        lines.extend(f"  assert {check.id}: {check.text}" for check in phase.checks)
    total = totals(non_text)
    lines.append("totals:")
    lines.append("  calls per role: " + ", ".join(f"{role} {total['calls'].get(role, 0)}" for role in table.ROLES)
                 + f", anon {total['anon']}; graphql queries of the machine {total['graphql']}")
    lines.append(f"  git operations: {total['git']}; template scripts: {total['scripts']}; assertions: {total['assertions']}")
    lines.extend(budget_lines(non_text))
    lines.extend(permission_lines())
    lines.extend(link_lines())
    lines.append(CLOSING)
    return lines


def render(scenario, non_text=0):
    scenario_lib.validate(scenario)
    return "\n".join(plan_lines(scenario, non_text)) + "\n"
