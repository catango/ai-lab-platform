"""The phase table of the end-to-end run, S0 to S11 (CR-39 design 15.7, plan row 11): data. The plan printer (e2e_plan) prints it, and the
engine (e2e_engine) runs it by looking steps up by their ID, so the run can make no call that this table does not hold.

A step is a REST call (`Rest`: role, method, path template; the template is the policy table's), a git operation (`Git`), or a template
script (`Script`: a form of the scenario, with the REST calls the script makes through the credential broker). A `Check` is an assertion.

The table is also the API budget (CR-39 design 17.3, plan row 20): `times` is the planned number of calls of the step; a poll site has a `cap`
(the most rounds it may make) and the `delays` between its rounds in seconds (RL-1, RL-2); a step with `counted=False` (`GET /rate_limit`) is
not counted against the primary limit; `per_file` adds one call per non-text file of the template clone; a step with `times=0` is a call that
only a failure makes (the diagnostic read of a tree id), which the reserve pays for. The GraphQL calls of the machine have their own limit, in
points (`document` names the document the step sends, e2e_graphql). The plan printer (e2e_plan) computes the budget from these fields.

Where the design text and the template at `v0.1.0` differ, this table follows the code (template `template-dev/docs/e2e.md`, "Points for the
approver"): the downgrade refusal is in S10, after the sync PR merged and `.template/state.toml` records `v0.0.2`, because with the project
at `v0.0.1` a `--to v0.0.1` is a same-version sync (exit 0, a branch, a draft PR); the sync overwrites two owned files, the changed file and
the manifest; `initialize-project --dry-run` needs `--config`; and `.template/overrides.toml` does not exist after `initialize-project`:
S7 creates it with the one entry.
"""
from dataclasses import dataclass

from . import e2e_graphql as graphql
from . import e2e_table as table

PLACEHOLDER_TEXT = {"owner": "<owner>", "run": "<run-repo>", "tpl": "<tpl>", "prod": "<production-login>", "login": "<login>", "n": "<pr>",
                    "id": "<id>", "sha": "<sha>", "ref": "<ref>", "path": "<path>"}

GUARD_TEXT = {
    "G-1": "a typed login equals a production login (approver, machine, owner of the repository's own files)",
    "G-2": "a token's user has the production approver id or machine user id",
    "G-3": "a token's user is not the typed login, or two roles resolve to one user",
    "G-4": "the owner token's user is not of type User, or the owner login is not retyped",
    "G-5": "a repository path is not <owner>/<run-repo> or <owner>/<run-repo>-tpl of this run",
    "G-6": "a deletion lacks the run-name pattern, the test owner, or the topic e2e-throwaway",
    "G-7": "a host other than api.github.com or github.com, a triple outside the policy table, a redirect, or a write on a read-only client",
    "G-8": "an e2e- repository or a pending invitation exists",
    "G-9": "any call but the unauthenticated GET /users/<production login> of S0 is not about the test owner's repositories",
}


@dataclass(frozen=True)
class Rest:
    sid: str
    role: str
    method: str
    template: str
    times: int = 1
    note: str = ""
    cap: int = 0
    delays: tuple = ()
    counted: bool = True
    per_file: bool = False
    document: str = ""

    @property
    def key(self):
        return (self.role, self.method, self.template)


@dataclass(frozen=True)
class Git:
    sid: str
    role: str
    op: str
    text: str
    tag: str = "none"


@dataclass(frozen=True)
class Script:
    sid: str
    role: str
    form: str
    calls: tuple = ()


@dataclass(frozen=True)
class Check:
    id: str
    text: str


@dataclass(frozen=True)
class Phase:
    id: str
    name: str
    needs: tuple
    guards: tuple
    steps: tuple
    checks: tuple


def r(sid, line, times=1, note="", **fields):
    """A REST step from `role METHOD template`."""
    role, method, template = line.split()
    return Rest(sid, role, method, template, times, note, **fields)


def poll(sid, line, planned, cap, delays, note=""):
    """A poll site (RL-2): `planned` rounds, at most `cap`, and a delay before each round (as many delays as the cap)."""
    assert len(delays) == cap > planned
    return r(sid, line, times=planned, note=note, cap=cap, delays=delays)


def _calls(prefix, form, *lines):
    return tuple(r(f"{prefix}.{i}", line, document=_document(form, line)) for i, line in enumerate(lines, start=1))


def _document(form, line):
    return graphql.FORM_DOCUMENT.get(form, "") if line.endswith("/graphql") else ""


_PULL = "machine GET /repos/{owner}/{run}/pulls/{n}"
_GQL = "machine POST /graphql"
_CONFIG = "machine GET /repos/{owner}/{run}/contents/{path}"
# The calls that the scripts of the template make through the broker, as `scripts/lib/cr_tools/client.py` and `template_sync/publish.py`
# make them (the pin is v0.1.1 since row 14). Unverified against a run: the pin PR compared them with the template's `gh` grammar, the first real run with GitHub.
BROKER_CALLS = {
    "checkpoint-tick": ("machine GET /repos/{owner}/{run}/pulls/{n}", "machine PATCH /repos/{owner}/{run}/pulls/{n}"),
    "checkpoint-ready": (_PULL, _GQL),
    "threads-list": (_CONFIG, _GQL),
    "threads-reply": (_CONFIG, _GQL, "machine GET /repos/{owner}/{run}/pulls/{n}/commits"),
    "sync": ("machine POST /repos/{owner}/{run}/pulls",),
}


def script(sid, role, form):
    return Script(sid, role, form, _calls(sid, form, *BROKER_CALLS.get(form, ())))


# The delays of the poll sites in seconds (RL-2). Data: a delay may be tuned after the first real run; a cap may not (it moves the budget).
D_COMMITS, D_INVITATION, D_CHECKS, D_SECOND = (2, 4, 8, 16, 32), (2, 4, 8, 16), (30, 60, 90, 120, 180), (40, 80, 160)

PHASES = (
    Phase("S0", "Preflight", (), ("G-1", "G-2", "G-3", "G-4", "G-7", "G-8", "G-9"), (
        r("S0.user.owner", "owner GET /user"), r("S0.user.approver", "approver GET /user"), r("S0.user.machine", "machine GET /user"),
        r("S0.rate.owner", "owner GET /rate_limit", counted=False, note="not counted against the primary limit"),
        r("S0.rate.approver", "approver GET /rate_limit", counted=False, note="not counted against the primary limit"),
        r("S0.rate.machine", "machine GET /rate_limit", counted=False, note="core and graphql; not counted against the primary limit"),
        r("S0.leftovers", "approver GET /users/{owner}/repos", note="the owner's public list: the run repositories are public (S1.1, S2.1); a full page fails closed"),
        r("S0.inv.approver", "approver GET /user/repository_invitations"), r("S0.inv.machine", "machine GET /user/repository_invitations"),
        r("S0.prod", "anon GET /users/{prod}", times=2, note="the two production accounts, to compare public ids with the preset"),
    ), (
        Check("S0.1", "no typed login is a production login (G-1)"),
        Check("S0.2", "no token's user has a production id (G-2)"),
        Check("S0.3", "each token's user is the typed login and the three roles are three different users (G-3)"),
        Check("S0.4", "the owner is a user account, not an organisation (G-4)"),
        Check("S0.5", "the scopes of each classic token are exactly the policy table's, none missing and none beyond (a fine-grained token's scopes are unknown)"),
        Check("S0.6", "each role's remaining API calls cover its plan and its reserves, and its limit is not below them (design 17.6)"),
        Check("S0.7", "no e2e- repository in the owner's public list and no pending invitation exists (G-8)"),
        Check("S0.8", "the public ids of the production accounts equal the ids of the preset and the config (G-9)"),
    )),
    Phase("S1", "Template copy", ("S0",), ("G-5", "G-7"), (
        r("S1.create", "owner POST /user/repos", note="auto_init, so the repository has one commit"),
        r("S1.topics", "owner PUT /repos/{owner}/{tpl}/topics", note="topic e2e-throwaway"),
        r("S1.actions", "owner PUT /repos/{owner}/{tpl}/actions/permissions", note="GitHub Actions disabled"),
        r("S1.blob", "owner POST /repos/{owner}/{tpl}/git/blobs", times=0, per_file=True, note="one per file that is not text, counted from the clone; text goes inline in the tree"),
        r("S1.tree", "owner POST /repos/{owner}/{tpl}/git/trees", note="without base_tree: exactly the pinned commit's tree plus the declared edits"),
        r("S1.commit", "owner POST /repos/{owner}/{tpl}/git/commits", note="version 0.0.1, no parent"),
        r("S1.ref", "owner PATCH /repos/{owner}/{tpl}/git/refs/heads/{ref}", note="force: the one-commit history replaces the initial commit"),
        r("S1.tag", "owner POST /repos/{owner}/{tpl}/git/refs", note="the first tag"),
        r("S1.template", "owner PATCH /repos/{owner}/{tpl}", note="is_template: true"),
        r("S1.read.repo", "machine GET /repos/{owner}/{tpl}", note="C-3: the copy is public, so another account reads it: topics and is_template"),
        r("S1.diag.tree", "owner GET /repos/{owner}/{tpl}/git/trees/{ref}", times=0, note="C-5: only when the tree id of the echo differs from the one computed locally; the reserve pays"),
    ), (
        Check("S1.1", "the template copy exists, is public, and is a template repository"),
        Check("S1.2", "the copy's tree id equals the id computed locally from the pinned commit plus the declared edits and nothing else"),
        Check("S1.3", "the default branch holds one commit (a root commit that the ref update names)"),
        Check("S1.4", "no identity file of the copy holds a production login or id"),
        Check("S1.5", "the first tag points at that commit (the echo of its creation)"),
        Check("S1.6", "the copy carries the topic e2e-throwaway and the request to disable Actions was accepted"),
    )),
    Phase("S2", "Generation", ("S1",), ("G-5", "G-7"), (
        r("S2.generate", "owner POST /repos/{owner}/{tpl}/generate", note="name <run-repo>, public, no other branches"),
        r("S2.topics", "owner PUT /repos/{owner}/{run}/topics"),
        poll("S2.poll", "approver GET /repos/{owner}/{run}/commits", 3, 5, D_COMMITS, note="C-8: until the default branch exists; a 200 shows that a non-collaborator reads it"),
        r("S2.read.repo", "approver GET /repos/{owner}/{run}", note="C-9"),
        r("S2.diag.tree", "approver GET /repos/{owner}/{run}/git/trees/{ref}", times=0, note="only when the commit's tree id differs from the local one; the reserve pays"),
    ), (
        Check("S2.1", "the repository exists and is public"),
        Check("S2.2", "its default branch has a single commit"),
        Check("S2.3", "its tree id is that of the copy at the first version"),
        Check("S2.4", "it carries the topic e2e-throwaway"),
    )),
    Phase("S3", "Settings", ("S2",), ("G-5", "G-7"), (
        r("S3.read.repo", "owner GET /repos/{owner}/{run}", note="after the writes only (C-10, C-11)"),
        r("S3.read.alerts", "owner GET /repos/{owner}/{run}/vulnerability-alerts"),
        r("S3.read.fixes", "owner GET /repos/{owner}/{run}/automated-security-fixes"),
        r("S3.read.reporting", "owner GET /repos/{owner}/{run}/private-vulnerability-reporting"),
        r("S3.read.permissions", "owner GET /repos/{owner}/{run}/actions/permissions"),
        r("S3.read.selected", "owner GET /repos/{owner}/{run}/actions/permissions/selected-actions"),
        r("S3.read.workflow", "owner GET /repos/{owner}/{run}/actions/permissions/workflow"),
        r("S3.read.fork", "owner GET /repos/{owner}/{run}/actions/permissions/fork-pr-contributor-approval"),
        r("S3.read.retention", "owner GET /repos/{owner}/{run}/actions/permissions/artifact-and-log-retention"),
        r("S3.patch", "owner PATCH /repos/{owner}/{run}", note="the managed settings and security features; every group is written, with no read before"),
        r("S3.put.alerts", "owner PUT /repos/{owner}/{run}/vulnerability-alerts"),
        r("S3.put.fixes", "owner PUT /repos/{owner}/{run}/automated-security-fixes"),
        r("S3.put.reporting", "owner PUT /repos/{owner}/{run}/private-vulnerability-reporting"),
        r("S3.put.permissions", "owner PUT /repos/{owner}/{run}/actions/permissions"),
        r("S3.put.selected", "owner PUT /repos/{owner}/{run}/actions/permissions/selected-actions"),
        r("S3.put.workflow", "owner PUT /repos/{owner}/{run}/actions/permissions/workflow"),
        r("S3.put.fork", "owner PUT /repos/{owner}/{run}/actions/permissions/fork-pr-contributor-approval"),
        r("S3.put.retention", "owner PUT /repos/{owner}/{run}/actions/permissions/artifact-and-log-retention"),
    ), (
        Check("S3.1", "after the apply every managed key that the account can set reads back as wanted"),
        Check("S3.2", "a key GitHub refuses on this account is recorded as unsupported, not as a failure"),
    )),
    Phase("S4", "Collaborators", ("S2",), ("G-5", "G-7"), (
        r("S4.invite", "owner PUT /repos/{owner}/{run}/collaborators/{login}", times=2, note="machine and approver, permission push"),
        poll("S4.list.machine", "machine GET /user/repository_invitations", 2, 4, D_INVITATION, note="polled until the invitation is listed"),
        poll("S4.list.approver", "approver GET /user/repository_invitations", 2, 4, D_INVITATION, note="polled until the invitation is listed"),
        r("S4.accept.machine", "machine PATCH /user/repository_invitations/{id}", note="with its own token"),
        r("S4.accept.approver", "approver PATCH /user/repository_invitations/{id}", note="with its own token"),
        r("S4.visible.machine", "machine GET /repos/{owner}/{run}", note="its permissions flags are S4.4 (C-13)"),
        r("S4.visible.approver", "approver GET /repos/{owner}/{run}", note="its permissions flags are S4.4 (C-13)"),
    ), (
        Check("S4.1", "an invitation appears for each account after the PUT"),
        Check("S4.2", "both invitations are pending until they are accepted (the echo of the PUT, the invitee's own list before the accept and not after)"),
        Check("S4.3", "each account accepts its invitation with its own token"),
        Check("S4.4", "after acceptance the permission of each account is write (push true, maintain and admin false on its own read of the repository)"),
        Check("S4.5", "the repository is visible to each account"),
    )),
    Phase("S5", "Init run and rulesets", ("S3", "S4"), ("G-5", "G-7"), (
        Git("S5.clone", "machine", "clone", "git clone <owner>/<run-repo> over https from github.com, core.autocrlf=false core.fileMode=true", "none"),
        Git("S5.branch", "machine", "branch", "git switch -c init/v0.0.1"),
        script("S5.dry-run", "machine", "init-dry-run"),
        script("S5.init", "machine", "init"),
        r("S5.create", "owner POST /repos/{owner}/{run}/rulesets", times=2, note="main-protection and release-tags, from the printed JSON"),
        r("S5.read", "owner GET /repos/{owner}/{run}/rulesets/{id}", times=2, note="the ids are those of the two echoes (C-14)"),
        r("S5.refused.ruleset", "machine POST /repos/{owner}/{run}/rulesets", note="expected: refused"),
        r("S5.refused.tag", "machine POST /repos/{owner}/{run}/git/refs", note="a tag creation v9.9.9; expected: refused"),
    ), (
        Check("S5.1", "the dry run lists the removal of every template-only path and writes nothing"),
        Check("S5.2", "the real run leaves no template-only path and no unfilled placeholder"),
        Check("S5.3", "the printed JSON parses and names main-protection and release-tags"),
        Check("S5.4", "GitHub accepts both rulesets"),
        Check("S5.5", "both rulesets read back equal to the printed JSON on the fields GitHub echoes (a dropped field fails, an added field is listed)"),
        Check("S5.6", "the machine account's ruleset creation is refused"),
        Check("S5.7", "the machine account's tag creation is refused"),
    )),
    Phase("S6", "Init PR", ("S5",), ("G-5", "G-7"), (
        Git("S6.commit", "machine", "commit", "git add -A, git commit"), Git("S6.push", "machine", "push", "git push of init/v0.0.1", "gitpush"),
        script("S6.body", "machine", "body-init"),
        r("S6.open", "machine POST /repos/{owner}/{run}/pulls", note="as a draft, through the same call as gh api"),
        script("S6.tick", "machine", "checkpoint-tick"), script("S6.ready", "machine", "checkpoint-ready"),
        r("S6.read.pr", "machine GET /repos/{owner}/{run}/pulls/{n}"),
        r("S6.early-merge", "machine PUT /repos/{owner}/{run}/pulls/{n}/merge", note="before any approval; expected: refused"),
        poll("S6.checks", "approver GET /repos/{owner}/{run}/commits/{sha}/check-runs", 3, 5, D_CHECKS, note="polled until the checks complete"),
        r("S6.approve", "approver POST /repos/{owner}/{run}/pulls/{n}/reviews", note="event APPROVE"),
        r("S6.merge", "approver PUT /repos/{owner}/{run}/pulls/{n}/merge", note="squash"),
        r("S6.tree", "approver GET /repos/{owner}/{run}/git/trees/{ref}"),
    ), (
        Check("S6.1", "the PR passes pr-contract (TC-2)"),
        Check("S6.2", "the PR passes quality-gate"),
        Check("S6.3", "the machine account's merge before approval is refused"),
        Check("S6.4", "the PR was a draft and is ready after pr-checkpoint"),
        Check("S6.5", "the approver's approval is accepted"),
        Check("S6.6", "the merge succeeds"),
        Check("S6.7", "the default branch has no template-dev/ path"),
    )),
    Phase("S7", "Change PR with a known violation", ("S6",), ("G-5", "G-7"), (
        Git("S7.branch", "machine", "branch", "git switch -c change/<slug> from the default branch"),
        Git("S7.edit", "machine", "commit", "append the declared line to the owned file, git commit"),
        Git("S7.push", "machine", "push", "git push", "gitpush"),
        script("S7.body", "machine", "body-change"),
        r("S7.open", "machine POST /repos/{owner}/{run}/pulls"),
        poll("S7.checks.first", "machine GET /repos/{owner}/{run}/commits/{sha}/check-runs", 2, 3, D_SECOND, note="the first head, until pr-contract, quality-gate, and the legs exist and are completed"),
        r("S7.annotations", "machine GET /repos/{owner}/{run}/check-runs/{id}/annotations", note="the annotations of the leg quality-gate-<arch>, the job that runs the gate script"),
        Git("S7.override", "machine", "commit", "create .template/overrides.toml with the one entry, git commit"),
        Git("S7.push2", "machine", "push", "git push", "gitpush"),
        poll("S7.checks.second", "machine GET /repos/{owner}/{run}/commits/{sha}/check-runs", 2, 3, D_SECOND, note="the second head, after the override entry"),
    ), (
        Check("S7.1", "the first head fails quality-gate with the owned-drift finding for that path"),
        Check("S7.2", "the finding's message is the one the scenario expects"),
        Check("S7.3", "pr-contract concludes on the first head (its own result is recorded)"),
        Check("S7.4", "after the override entry quality-gate and pr-contract are green"),
    )),
    Phase("S8", "Review round", ("S7",), ("G-5", "G-7"), (
        r("S8.approver.review", "approver POST /repos/{owner}/{run}/pulls/{n}/reviews", note="event COMMENT with one inline comment"),
        r("S8.machine.review", "machine POST /repos/{owner}/{run}/pulls/{n}/reviews", note="event COMMENT with one inline comment"),
        script("S8.list", "machine", "threads-list"),
        Git("S8.fix", "machine", "commit", "fix the approver's thread, git commit"), Git("S8.push", "machine", "push", "git push", "gitpush"),
        script("S8.reply", "machine", "threads-reply"),
        r("S8.edit.own", "approver PATCH /repos/{owner}/{run}/pulls/comments/{id}", note="the approver edits its own comment"),
        script("S8.list2", "machine", "threads-list"),
        r("S8.edit.other", "machine PATCH /repos/{owner}/{run}/pulls/comments/{id}", note="the machine edits the approver's comment; a refusal is a fact"),
        script("S8.list3", "machine", "threads-list"),
        r("S8.graphql", "machine POST /graphql", times=2, document="THREADS",
          note="the engine's own thread query, once for the thread ids and once for editor, lastEditedAt, userContentEdits (design 17.3 counts one)"),
        r("S8.read.comment", "machine GET /repos/{owner}/{run}/pulls/comments/{id}", note="C-15: updated_at of the approver's comment"),
        poll("S8.checks", "approver GET /repos/{owner}/{run}/commits/{sha}/check-runs", 3, 5, D_CHECKS, note="the head after the fix; polled"),
        r("S8.approve", "approver POST /repos/{owner}/{run}/pulls/{n}/reviews", note="event APPROVE: the override entry must reach the default branch, S9 honours it"),
        r("S8.merge", "approver PUT /repos/{owner}/{run}/pulls/{n}/merge", note="squash; not in the design's table (point for the approver)"),
    ), (
        Check("S8.1", "the first output holds the approver's thread and not the machine's"),
        Check("S8.2", "the excluded counts say one thread by the machine account"),
        Check("S8.3", "after the approver's own edit the approver's item is kept (a listing between the two edits, which the design does not list)"),
        Check("S8.4", "GitHub's answer to the machine's edit of the approver's comment is recorded (status class)"),
        Check("S8.5", "if that edit was allowed the item is excluded and counted as edited by another account (skip when refused)"),
        Check("S8.6", "the reply is posted on the approver's thread"),
        Check("S8.7", "the script resolved no thread"),
    )),
    Phase("S9", "Second release and sync PR", ("S6", "S8"), ("G-5", "G-7"), (
        r("S9.tree", "owner POST /repos/{owner}/{tpl}/git/trees", note="base_tree is the first tree; the release's edits only"),
        r("S9.commit", "owner POST /repos/{owner}/{tpl}/git/commits", note="version 0.0.2, parent is the first commit"),
        r("S9.ref", "owner PATCH /repos/{owner}/{tpl}/git/refs/heads/{ref}"), r("S9.tag", "owner POST /repos/{owner}/{tpl}/git/refs"),
        Git("S9.pull", "machine", "pull", "git pull of the default branch"),
        script("S9.check", "machine", "sync-check"), script("S9.dry-run", "machine", "sync-dry-run"), script("S9.sync", "machine", "sync"),
        script("S9.ready", "machine", "checkpoint-ready"),
        r("S9.read.pr", "machine GET /repos/{owner}/{run}/pulls/{n}"),
        poll("S9.checks", "approver GET /repos/{owner}/{run}/commits/{sha}/check-runs", 3, 5, D_CHECKS),
        r("S9.approve", "approver POST /repos/{owner}/{run}/pulls/{n}/reviews", note="event APPROVE"),
        r("S9.merge", "approver PUT /repos/{owner}/{run}/pulls/{n}/merge", note="squash"),
        Git("S9.tag-read", "anon", "ls-remote", "git ls-remote --tags of <owner>/<tpl>, anonymous, credential helpers disabled"),
    ), (
        Check("S9.1", "template-sync --check reports the lag to the second release"),
        Check("S9.2", "the dry run of the sync creates no branch and no PR"),
        Check("S9.3", "the sync PR is a draft and then ready"),
        Check("S9.4", "the sync PR passes pr-contract (TC-1) and quality-gate with owned-drift"),
        Check("S9.5", "the plan lists the overwritten files and the honoured override of the scenario and no seeded file"),
        Check("S9.6", "the approver's approval is accepted and the merge succeeds"),
        Check("S9.7", "the second tag is read by an anonymous clone"),
    )),
    Phase("S10", "After the merge", ("S9",), ("G-5", "G-7"), (
        Git("S10.pull", "machine", "pull", "git pull of the default branch"),
        script("S10.check", "machine", "sync-check"), script("S10.dry-run", "machine", "sync-dry-run"),
        script("S10.downgrade", "machine", "sync"),
    ), (
        Check("S10.1", "template-sync --check says up to date"),
        Check("S10.2", "the second run reports nothing to do"),
        Check("S10.3", ".template/state.toml names the second version and the tag's commit"),
        Check("S10.4", "template-sync --to the first tag is refused as a downgrade (exit 1), now that the project records the second version"),
    )),
    Phase("S11", "Cleanup", (), ("G-5", "G-6", "G-7"), (
        r("S11.topics.run", "owner GET /repos/{owner}/{run}/topics", note="G-6: the topic of the run"),
        r("S11.topics.tpl", "owner GET /repos/{owner}/{tpl}/topics", note="G-6: the topic of the run"),
        r("S11.delete.run", "owner DELETE /repos/{owner}/{run}"), r("S11.delete.tpl", "owner DELETE /repos/{owner}/{tpl}"),
        r("S11.get.run", "machine GET /repos/{owner}/{run}", note="C-17: expected 404, for an account that could read it before"),
        r("S11.get.tpl", "machine GET /repos/{owner}/{tpl}", note="C-17: expected 404"),
        r("S11.list.public", "approver GET /users/{owner}/repos", note="C-18: the owner's public list; a full page fails closed"),
        r("S11.inv.approver", "approver GET /user/repository_invitations"), r("S11.inv.machine", "machine GET /user/repository_invitations"),
        r("S11.repos.approver", "approver GET /user/repos"), r("S11.repos.machine", "machine GET /user/repos"),
    ), (
        Check("S11.1", "both repositories answer 404"),
        Check("S11.2", "the owner's public repository list holds no e2e- repository"),
        Check("S11.3", "neither collaborator has a pending invitation"),
        Check("S11.4", "neither collaborator has a repository of this run"),
    )),
)
# The rules that only the owner's modes use (`--facts` and `--cleanup`, e2e_modes): rows that the phases no longer use but that stay (design 17.4),
# so the policy table is not wider than the phases and the modes together.
MODE_KEYS = frozenset({
    ("owner", "GET", "/user/repos"), ("owner", "GET", "/repos/{owner}/{tpl}"), ("owner", "GET", "/repos/{owner}/{tpl}/commits"),
    ("owner", "GET", "/repos/{owner}/{run}/commits"), ("owner", "GET", "/repos/{owner}/{run}/git/trees/{ref}"),
})
BY_ID = {phase.id: phase for phase in PHASES}
STEPS = {step.sid: step for phase in PHASES for step in phase.steps}
CHECKS = {check.id: check for phase in PHASES for check in phase.checks}


def all_steps():
    """(phase id, step) of every REST step of the table, including the calls of the scripts (each with its multiplicity), in order."""
    found = []
    for phase in PHASES:
        for step in phase.steps:
            if isinstance(step, Rest):
                found.append((phase.id, step))
            elif isinstance(step, Script):
                found.extend((phase.id, call) for call in step.calls)
    return found


def all_rest():
    return [step for _, step in all_steps()]


def role_calls(phase_id, role, non_text=0):
    """The planned calls of `role` in one phase that count against its `core` limit (no GraphQL, no `GET /rate_limit`), as the budget table counts
    them: a poll site counts its planned rounds, and the owner's S1 adds one call per non-text file (design 17.3)."""
    return sum(step.times + (non_text if step.per_file else 0) for pid, step in all_steps()
               if pid == phase_id and step.role == role and step.counted and step.template != "/graphql")


def rest_keys():
    return {step.key for step in all_rest()}


def git_ops():
    return [step for phase in PHASES for step in phase.steps if isinstance(step, Git)]


def scripts():
    return [step for phase in PHASES for step in phase.steps if isinstance(step, Script)]


def permission_union(role):
    """(classic scopes, fine-grained permissions) of the token of `role`, from the table's tags of its calls and its git operations."""
    tags = [step.tag for step in git_ops() if step.role == role]
    classic, fine = table.union(role, rest_keys(), tags)
    return classic, (fine if table.TOKEN_TYPE[role] == "fine-grained" else {})
