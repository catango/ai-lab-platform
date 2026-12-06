"""The plan printer of the end-to-end run (CR-39 design 15.3, plan row 11): the dry-run text, from the same phase table that the engine runs.

One line per item, `would: S2 owner POST /repos/<owner>/<tpl>/generate`: for each phase the REST calls (role, method, path template), the git
operations, the template scripts with their arguments (and the REST calls they make through the broker), the guards, and the assertions;
then the totals, the permission union per token, the new-token links of the classic tokens, and the closing line. The printer calls nothing and writes nothing.
"""
import re
from urllib.parse import quote

from . import e2e_phases as phases
from . import e2e_scenario as scenario_lib
from . import e2e_table as table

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
    count = f"  [x{step.times}]" if step.times > 1 else ""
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


def totals():
    """Counts of the plan: calls per role (each step with its multiplicity), git operations, scripts, assertions, and the API budget."""
    per_role = {}
    budget = 0
    for step in phases.all_rest():
        per_role[step.role] = per_role.get(step.role, 0) + step.times
        if step.role != "anon":
            budget += step.times
    return {"calls": per_role, "git": len(phases.git_ops()), "scripts": len(phases.scripts()), "assertions": len(phases.CHECKS), "budget": budget}


def api_budget():
    """The number of token-authenticated calls that the plan expects, plus a margin of 50 percent: what S0 needs `remaining` to cover."""
    return -(-totals()["budget"] * 3 // 2)


def plan_lines(scenario):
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
    total = totals()
    lines.append("totals:")
    lines.append("  calls per role: " + ", ".join(f"{role} {total['calls'].get(role, 0)}" for role in (*table.ROLES, "anon")))
    lines.append(f"  git operations: {total['git']}; template scripts: {total['scripts']}; assertions: {total['assertions']}")
    lines.append(f"  expected API budget: {total['budget']} authenticated calls (and one per file that is not text); S0 needs {api_budget()}")
    lines.extend(permission_lines())
    lines.extend(link_lines())
    lines.append(CLOSING)
    return lines


def render(scenario):
    scenario_lib.validate(scenario)
    return "\n".join(plan_lines(scenario)) + "\n"
