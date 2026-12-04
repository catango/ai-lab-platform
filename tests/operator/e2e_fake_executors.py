"""Fake executors of the end-to-end engine tests (CR-39 design 15.3 and 15.9, plan row 11): what the git operations and the template scripts of
row 12 do, simulated on the fake GitHub. A git operation works on a local checkout held in memory and moves branches of the fake directly (it is
not a REST call). A script makes the calls that the phase table lists for it (`step.calls`, the broker calls) through the policy client as the
machine account, and prints the facts that the engine's assertions read (the contract of `e2e_engine_pr`). Switches for failure injection:
`fail` (step ID -> exit code), `facts` (step ID -> facts to overlay), `interrupt_at` (step ID: raises KeyboardInterrupt before it runs).
No network, no process, no token: the fake is a loopback server and the policy client is the engine's own."""
import re

import helpers  # noqa: F401
from operator_lib import e2e_graphql as graphql
from operator_lib.e2e_engine import Executors, Outcome, table_sub

SEEDED = ".template/state.toml"
READY, REPLY = graphql.TEMPLATE_READY, graphql.TEMPLATE_REPLY


def template_files(prod):
    """A small template tree: identity files with the production values, two owned files, a script, a binary file, and the template-only scenario."""
    config = (f'project:\n  owner: "{prod.approver_login}"\n  approver_login: "{prod.approver_login}"\n  approver_id: {prod.approver_id}\n'
              f'  machine_login: "{prod.machine_login}"\nworkflow:\n  design_repos:\n    - "{prod.approver_login}/records"\n')
    return {
        ".template/manifest.toml": ("100644", b'name = "template"\nversion = "0.0.0"\n'),
        ".github/CODEOWNERS": ("100644", f"* @{prod.approver_login}\n".encode()),
        "config/project.yaml": ("100644", config.encode()),
        ".claude/rules/bash.md": ("100644", b"# Bash\n- Use set -euo pipefail.\n"),
        ".claude/rules/workflows.md": ("100644", ("# Workflows\n" + "".join(f"- Rule {i} of the workflows.\n" for i in range(1, 13))).encode()),
        "scripts/tool": ("100755", b"#!/bin/sh\nexit 0\n"),
        "assets/logo.bin": ("100644", b"\x89PNG\0\1\2\3"),
        "template-dev/e2e/scenario.toml": ("100644", b"schema_version = 1\n"),
        "README.md": ("100644", b"# Template\n"),
    }


def _version(files):
    match = re.search(rb'version = "([0-9.]+)"', files.get(SEEDED, b""))
    return match.group(1).decode() if match else None


class FakeExecutors(Executors):
    def __init__(self, world, client, scenario, *, fail=None, facts=None, interrupt_at=None):
        self.world, self.fake, self.client, self.scenario = world, world.fake, client, scenario
        self.owner, self.run, self.tpl = client.scope.owner, client.scope.run, client.scope.tpl
        self.fail, self.facts, self.interrupt_at = dict(fail or {}), dict(facts or {}), interrupt_at
        self.roles = {login.lower(): role for role, login in world.typed.items()}
        self.local = None
        self.last_pr = None
        self.invocations = []
        self.written = {}   # path -> text of the files that the engine itself composed and committed

    # -- helpers
    def repo(self, name):
        return self.fake.repos[f"{self.owner}/{name}"]

    def checkout(self, name, branch):
        repo = self.repo(name)
        head = self.fake.head(repo, branch)
        self.local = {"repo": repo, "branch": branch, "parent": head, "files": self.fake.files_of(repo, head), "modes": self.fake.modes_of(repo, head)}

    def commit(self, message):
        local = self.local
        flat = {p: {"mode": local["modes"].get(p, "100644"), "type": "blob", "sha": self.fake.put_blob(local["repo"], d)} for p, d in local["files"].items()}
        local["parent"] = self.fake.make_commit(local["repo"], self.fake.make_tree(local["repo"], flat), [local["parent"]], message, "machine")

    def push(self, branch):
        repo, sha = self.local["repo"], self.local["parent"]
        repo["refs"][f"refs/heads/{branch}"] = sha
        self.fake.pushes.append((repo["name"], branch, sha))
        return Outcome(0, "", {"sha": sha})

    def tpl_tags(self):
        repo = self.repo(self.tpl)
        return {name.rsplit("/", 1)[1]: sha for name, sha in repo["refs"].items() if name.startswith("refs/tags/")}

    def tpl_files(self, tag):
        return self.fake.files_of(self.repo(self.tpl), self.tpl_tags()[tag])

    def rest(self, step, bodies=None, **params):
        """Make the calls that the table lists for this script, as the machine account."""
        values = {"owner": self.owner, "run": self.run, "n": params.get("n", self.last_pr), "path": "config/project.yaml"}
        replies = []
        for call in step.calls:
            body = (bodies or {}).get((call.method, call.template))
            body = body(replies) if callable(body) else body
            replies.append(self.client.request(call.role, call.method, table_sub(call.template, values), body))
        return replies

    # -- git
    def git(self, step, params):
        outcome = self._git(step, params)
        outcome.facts.update(self.facts.get(step.sid, {}))
        return outcome

    def _git(self, step, params):
        if step.sid == self.interrupt_at:
            raise KeyboardInterrupt
        if step.sid in self.fail:
            return Outcome(self.fail[step.sid], "git failed")
        sid = step.sid
        default = self.repo(self.run)["default_branch"]
        if sid == "S5.clone":
            self.checkout(params["repo"], default)
        elif sid in ("S7.branch", "S9.pull", "S10.pull"):
            self.checkout(self.run, default)
        elif sid in ("S5.branch",):
            self.local["branch"] = params["branch"]
        elif sid == "S7.edit" or sid == "S8.fix":
            self.local["files"][params["path"]] += (params["line"] + "\n").encode()
            self.commit(params["message"])
            if sid == "S7.edit":
                return Outcome(0, "", {"line": len(self.local["files"][params["path"]].decode().splitlines())})
        elif sid == "S7.override":
            self.written[params["path"]] = params["content"]
            self.local["files"][params["path"]] = params["content"].encode()
            self.commit(params["message"])
        elif sid == "S6.commit":
            self.commit(params["message"])
        elif sid.startswith(("S6.push", "S7.push", "S8.push")):
            return self.push(params["branch"])
        elif sid == "S9.tag-read":
            return Outcome(0, "", {"tags": sorted(self.tpl_tags())})
        if sid == "S10.pull":
            state = self.local["files"].get(SEEDED, b"").decode()
            commit = re.search(r'commit = "([0-9a-f]{40})"', state)
            return Outcome(0, "", {"state_version": _version(self.local["files"]), "state_commit": commit.group(1) if commit else None})
        return Outcome(0, "", {})

    # -- scripts
    def script(self, step, argv, params):
        if step.sid == self.interrupt_at:
            raise KeyboardInterrupt
        self.invocations.append((step.sid, step.form, tuple(argv)))
        if params.get("pr") is not None:
            self.last_pr = params["pr"]
        if step.sid in self.fail:
            return Outcome(self.fail[step.sid], "refused")
        outcome = getattr(self, "form_" + step.form.replace("-", "_"))(step, params)
        outcome.facts.update(self.facts.get(step.sid, {}))
        return outcome

    def form_init_dry_run(self, step, params):
        return Outcome(0, "", {"removals_listed": True, "wrote_nothing": True})

    def form_init(self, step, params):
        files = self.local["files"]
        for path in [p for p in files if p.startswith("template-dev/")]:
            del files[path]
        first = self.tpl_tags()[f"v{self.scenario['copy']['first_version']}"]
        files[SEEDED] = f'version = "{self.scenario["copy"]["first_version"]}"\ncommit = "{first}"\n'.encode()
        rules = {"main-protection": {"name": "main-protection", "target": "branch", "enforcement": "active",
                                     "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}}, "bypass_actors": [],
                                     "rules": [{"type": "pull_request", "parameters": {"required_approving_review_count": 1}}, {"type": "deletion"}]},
                 "release-tags": {"name": "release-tags", "target": "tag", "enforcement": "active",
                                  "conditions": {"ref_name": {"include": ["refs/tags/v*"], "exclude": []}}, "bypass_actors": [],
                                  "rules": [{"type": "creation"}, {"type": "update"}]}}
        return Outcome(0, "", {"template_only_left": 0, "unfilled_placeholders": 0, "rulesets": rules})

    def form_body_init(self, step, params):
        return Outcome(0, "## Plan\n\n<!-- checkpoint:start -->\n- [ ] Plan item 1\n<!-- checkpoint:end -->\n", {})

    form_body_change = form_body_init

    def form_checkpoint_tick(self, step, params):
        self.rest(step, {("PATCH", "/repos/{owner}/{run}/pulls/{n}"): {"body": "- [x] Plan item 1"}}, n=params["pr"])
        return Outcome(0, "", {})

    def form_checkpoint_ready(self, step, params):
        body = lambda replies: {"query": READY, "variables": {"id": replies[0].body["node_id"]}}  # noqa: E731
        self.rest(step, {("POST", "/graphql"): body}, n=params["pr"])
        return Outcome(0, "", {})

    def threads(self, step, params):
        body = {"query": graphql.TEMPLATE_THREADS, "variables": {"owner": self.owner, "name": self.run, "number": params["pr"]}}
        reply = self.rest(step, {("POST", "/graphql"): body}, n=params["pr"])[-1].body
        nodes = reply["data"]["repository"]["pullRequest"]["reviewThreads"]["nodes"]
        kept, machine, other = [], 0, 0
        for node in nodes:
            first = node["comments"]["nodes"][0]
            author = first["author"]["login"].lower()
            role = self.roles.get(author)
            if role == "machine":
                machine += 1
            elif first["editor"] and first["editor"]["login"].lower() != author:
                other += 1
            else:
                kept.append(role)
        return Outcome(0, "", {"kept_roles": sorted(kept), "excluded_machine": machine, "excluded_edited_by_other": other})

    form_threads_list = threads

    def form_threads_reply(self, step, params):
        body = {"query": REPLY, "variables": {"thread": params["thread"], "body": f"Fixed in {params['commit']}."}}
        self.rest(step, {("POST", "/graphql"): body})
        return Outcome(0, "", {"reply_posted": True})

    def lag(self):
        state = _version(self.local["files"])
        return sum(1 for tag in self.tpl_tags() if tuple(map(int, tag[1:].split("."))) > tuple(map(int, state.split("."))))

    def form_sync_check(self, step, params):
        if _version(self.local["files"]) is None:
            return Outcome(1, "not a project of the template", {})
        return Outcome(0, "", {"lag_releases": self.lag(), "up_to_date": self.lag() == 0})

    def form_sync_dry_run(self, step, params):
        if _version(self.local["files"]) is None:
            return Outcome(1, "not a project of the template", {})
        return Outcome(0, "", {"created_branch": False, "created_pr": False, "nothing_to_do": params["tag"].lstrip("v") == _version(self.local["files"])})

    def form_sync(self, step, params):
        files, tag = self.local["files"], params["tag"]
        if _version(files) is None:
            return Outcome(1, "not a project of the template", {})
        state = tuple(map(int, _version(files).split(".")))
        if tuple(map(int, tag[1:].split("."))) < state:
            return Outcome(1, "refused: this is a downgrade", {})
        old, new = self.tpl_files(f"v{_version(files)}"), self.tpl_files(tag)
        overrides = files.get(".template/overrides.toml", b"").decode()
        changed = sorted(p for p in new if new[p] != old.get(p))
        honoured = [p for p in changed if f'"{p}"' in overrides]
        overwritten = [p for p in changed if p not in honoured]
        for path in overwritten:
            files[path] = new[path]
        files[SEEDED] = f'version = "{tag[1:]}"\ncommit = "{self.tpl_tags()[tag]}"\n'.encode()
        branch = f"template-sync/{tag}"
        self.local["branch"] = branch
        self.commit(f"Sync with template {tag}")
        head = self.push(branch).facts["sha"]
        body = {"title": f"Sync with template {tag}", "head": branch, "base": self.repo(self.run)["default_branch"], "body": "sync", "draft": True}
        opened = self.rest(step, {("POST", "/repos/{owner}/{run}/pulls"): body})[0].body
        return Outcome(0, "", {"pr_number": opened["number"], "head_sha": head, "draft": opened["draft"], "overwritten": overwritten,
                               "overrides_honoured": honoured, "seeded_files_changed": []})
