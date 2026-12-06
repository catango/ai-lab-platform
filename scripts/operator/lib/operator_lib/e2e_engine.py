"""The engine of the end-to-end run (CR-39 design 15.7, plan row 11): it runs the phase table S0 to S11 through the policy client.

The engine looks every step up by its ID in the phase table (`e2e_phases.STEPS`), so it makes no REST call that the plan does not list. A step
that fails raises `StepFailed`: the assertion that it belongs to is recorded as a failure, the other assertions of the phase are `skip`, the phases
that need it are `skip`, and S11 runs always, also after an interrupt. Git operations and the template scripts go through an `Executors` object (row 12
brings the real one; the tests bring a fake); it returns an `Outcome` whose `facts` the assertions read. Nothing here starts a process, opens a
socket, or reads a token: the policy client does the calls, the caller supplies the client and the executors.

S0 is `e2e_preflight`; S5 to S10 are `e2e_engine_pr`; this module holds the loop, the repository phases S1 to S4, and the cleanup S11.
"""
import base64
import re
from dataclasses import dataclass, field

from pr_contract.errors import ApiError, NotFound

from . import e2e_phases as phases
from . import e2e_plan as plan
from . import e2e_policy as pol
from . import e2e_preflight as preflight
from . import e2e_report as report_lib
from . import e2e_scenario as scenario_lib
from . import e2e_table as table
from . import e2e_template as template_lib
from . import githubstate
from .e2e_engine_pr import PullPhases, StepFailed


# What ends a step: a refusal of the run's own rules, a failed call, or a response that does not have the shape that the step reads.
FAILURES = (StepFailed, pol.PolicyViolation, pol.RateLimited, ApiError, NotFound, KeyError, TypeError, AttributeError, IndexError, ValueError)


def describe(error):
    """Fixed text for the report: the message of our own exceptions, the type name of anything else (never a value of a response)."""
    return str(error) if isinstance(error, (StepFailed, pol.PolicyViolation)) else type(error).__name__


class CleanupReserve(StepFailed):
    """RL-5: an account has fewer calls left than S11 and the next phase need. The run stops as on a 429; S11 still runs."""


@dataclass
class Outcome:
    exit_code: int = 0
    text: str = ""
    facts: dict = field(default_factory=dict)


class Executors:
    """What row 12 supplies: git operations and template scripts, run as the machine account. Tests supply a fake."""

    def git(self, step, params):  # pragma: no cover - interface
        raise NotImplementedError

    def script(self, step, argv, params):  # pragma: no cover - interface
        raise NotImplementedError


@dataclass
class Config:
    scenario: dict
    production: object
    typed: dict
    retyped_owner: str
    run_id: str
    template_files: object      # callable -> {path: (mode, bytes)}: the pinned commit's tree
    template_commit: str
    executors: Executors
    config_path: str = "run-config.toml"
    desired_state_path: str = ""
    sleep: object = lambda seconds: None
    tool: dict = field(default_factory=dict)
    gate_arches: tuple = ("amd64",)   # the legs of ci.yml are named quality-gate-<arch>
    non_text: int = 0                 # the files of the template clone that are not text: one S1.blob call each (the owner's S0.6 `needed`)


UNSUPPORTED_STATUS = (403, 422)


def diff_group(key):
    """The write that a difference needs: settings and the two secret-scanning flags share one PATCH, each other flag and each Actions group has its own."""
    if key.startswith("settings.") or key in ("is_template", "security.secret_scanning", "security.secret_scanning_push_protection"):
        return "patch"
    if key.startswith("actions."):
        name = key[len("actions."):]
        return next((g for g, keys in githubstate.ACTIONS_GROUPS.items() if name in keys), key)
    return key


class Engine(PullPhases):
    def __init__(self, cfg, client, recorder, identities):
        self.cfg, self.client, self.rec, self.ids = cfg, client, recorder, identities
        self.scope = client.scope
        self.run_name, self.tpl_name = self.scope.run, self.scope.tpl
        self.created, self.broken, self.state = set(), set(), {}
        self.stop = False
        self.budget_refused = False   # S0.6 refused the run: nothing was created and nothing is called afterwards (design 17.6)
        self.interrupted = False
        self.pre = None
        self.mark = 0     # the number of calls made when S0.6 read the limits: RL-5 counts the calls since
        self.scenario = cfg.scenario
        self.executors = cfg.executors

    # -- the loop
    def run(self):
        """Run S0 to S10, then S11. Returns the report. An interrupt stops the phases and still cleans up."""
        try:
            for phase in phases.PHASES[:-1]:
                self.run_phase(phase)
        except KeyboardInterrupt:
            self.interrupted = True
        finally:
            try:
                self.run_phase(phases.BY_ID["S11"], cleanup=True)
            except KeyboardInterrupt:
                self.interrupted = True
        report = self.rec.build(mode="apply", exit_code=0, tool=self.tool_facts(), actors=self.actors())
        report["run"]["exit_code"] = 130 if self.interrupted else (0 if report["run"]["result"] == "pass" else 1)
        return report

    def run_phase(self, phase, cleanup=False):
        self.rec.begin(phase.id)
        try:
            blocked = [n for n in phase.needs if n in self.broken]
            if (self.stop or blocked) and not cleanup:
                self.skip_rest(phase, "a phase that this one needs did not complete" if blocked else "the run was stopped")
                self.broken.add(phase.id)
                return
            try:
                if not cleanup:
                    self.keep_cleanup_reserve(phase)
                getattr(self, phase.id.lower())()
                if any(self.rec.results.get(c.id, {}).get("result") == "fail" for c in phase.checks):
                    self.broken.add(phase.id)
            except FAILURES as error:
                self.fail_next(phase, describe(error))
                self.broken.add(phase.id)
                if isinstance(error, (pol.RateLimited, CleanupReserve)):
                    self.stop = True
            except preflight.guards.Refused as refused:
                self.budget_refused = refused.code == "S0.6"
                self.skip_rest(phase, f"refused ({refused.code})")
                self.broken.add(phase.id)
                self.stop = True
        finally:
            self.rec.end(phase.id)

    def remaining(self, role):
        """The calls that `role` has left in its window (RL-5): the `x-ratelimit-remaining` of its last response; before the role's first response
        the `remaining` that S0.6 read, less the calls the role has made since. None when neither is known (S0.6 has not run)."""
        seen = self.client.rate.get(role)
        if seen:
            return seen[0]
        start = next((row["remaining"] for row in (self.pre.rate.values() if self.pre else ()) if row["role"] == role and row["resource"] == "core"), None)
        if start is None:
            return None
        made = sum(1 for call in self.client.calls[self.mark:] if call.role == role and call.template != "/rate_limit" and call.status)
        return start - made   # an attempt without an answer (status 0) is not subtracted: it is in the report's counts, not in this estimate

    def keep_cleanup_reserve(self, phase):
        """RL-5, before each phase but S11: for every role, the calls left must cover that role's calls of S11 plus its planned calls in this phase.
        If one role is short the run stops (`CleanupReserve`), S11 runs, and nothing waits."""
        for role in table.ROLES:
            left = self.remaining(role)
            need = phases.role_calls("S11", role) + phases.role_calls(phase.id, role, self.cfg.non_text)
            if left is not None and left < need:
                raise CleanupReserve(f"{phase.id}: cleanup reserve, the {role} account has {left} call(s) left and S11 with this phase need {need}")

    def fail_next(self, phase, message):
        pending = [c for c in phase.checks if c.id not in self.rec.results]
        failed = any(self.rec.results.get(c.id, {}).get("result") == "fail" for c in phase.checks)
        if pending and not failed:  # the assertion that the step belongs to; when one has failed already, the rest is skipped, not failed
            self.rec.record(pending[0].id, "fail", {}, error=message)
        self.rec.note(phase.id, "stopped", message)  # also where every assertion was evaluated already (a step after the last one failed)
        self.skip_rest(phase, "an earlier step of the phase failed")

    def skip_rest(self, phase, reason):
        for check in phase.checks:
            if check.id not in self.rec.results:
                self.rec.record(check.id, "skip", {"reason": reason})

    # -- helpers
    def check(self, check_id, ok, facts=None, error="the assertion did not hold"):
        self.rec.record(check_id, "pass" if ok else "fail", facts or {}, error=None if ok else error)
        return ok

    def path(self, template, **params):
        values = {"owner": self.scope.owner, "run": self.run_name, "tpl": self.tpl_name, **params}
        return table_sub(template, values)

    def call(self, sid, *, body=None, query="", ok=None, **params):
        """One REST step of the table by its ID. `ok` is a predicate on the status (default: 2xx) or 'any'. Returns the Reply."""
        step = phases.STEPS[sid]
        if not isinstance(step, phases.Rest):
            raise KeyError(sid)
        reply = self.client.request(step.role, step.method, self.path(step.template, **params) + query, body)
        good = ok == "any" or (ok(reply.status) if callable(ok) else 200 <= reply.status < 300)
        if not good:
            raise StepFailed(f"{sid}: HTTP {reply.status}")
        return reply

    def poll(self, sid, attempt):
        """Call `attempt()` until it returns a truthy value at the poll site `sid` of the phase table (RL-1, RL-2): the first round is made after the
        first delay, the delays grow, and the site stops at its cap with `not ready within <cap> polls`. Returns (what it found, rounds made)."""
        step = phases.STEPS[sid]
        for count, delay in enumerate(step.delays, start=1):
            self.cfg.sleep(delay)
            found = attempt()
            if found:
                return found, count
        raise StepFailed(f"{sid}: not ready within {step.cap} polls")

    def values(self, **extra):
        users = {"version": self.scenario["copy"]["first_version"], "owner": self.scope.owner, "approver_login": self.cfg.typed["approver"],
                 "approver_id": str(self.ids.ids.get("approver", 1)), "machine_login": self.cfg.typed["machine"], "config": self.cfg.config_path,
                 "commit": self.state.get("copy_commit", "0" * 40)}
        users.update({k: str(v) for k, v in extra.items()})
        return users

    def git(self, sid, **params):
        outcome = self.executors.git(phases.STEPS[sid], params)
        if outcome.exit_code != 0:
            raise StepFailed(f"{sid}: exit {outcome.exit_code}")
        return outcome

    def script_ok(self, sid, **params):
        """A script whose success the later steps need (no assertion reads its facts): a non-zero exit ends the step."""
        outcome = self.script(sid, **params)
        if outcome.exit_code != 0:
            raise StepFailed(f"{sid}: exit {outcome.exit_code}")
        return outcome

    def script(self, sid, **params):
        """Run one script step; returns its Outcome (a non-zero exit is data: the caller judges)."""
        step = phases.STEPS[sid]
        form = scenario_lib.form_by_id(self.scenario, step.form)
        try:
            argv = scenario_lib.render_form(form, self.values(**params))
        except scenario_lib.ScenarioError as error:
            raise StepFailed(f"{sid}: {error}") from None
        return self.executors.script(step, argv, params)

    def tool_facts(self):
        by_role, by_outcome = {}, {}
        for call in self.client.calls:
            by_role[call.role] = by_role.get(call.role, 0) + 1
            cls = pol.status_class(call.status)
            by_outcome[cls] = by_outcome.get(cls, 0) + 1
        counted = {role: sum(1 for call in self.client.calls if call.role == role and call.template != "/rate_limit") for role in table.ROLES}
        vs_needed = {role: {"calls": counted[role], "needed": plan.needed(role, "core", self.cfg.non_text)} for role in table.ROLES}   # T-55 reads these
        facts = dict(self.cfg.tool)
        facts.update({"calls_by_role": by_role, "calls_by_outcome": by_outcome, "calls_vs_needed": vs_needed, "template_tags": self.state.get("tags", []),
                      "rate_limit_start": self.pre.remaining if self.pre else None, "rate_limit_end": min((v[0] for v in self.client.rate.values()), default=None)})
        return {key: facts.get(key) for key in report_lib.TOOL_KEYS}

    def actors(self):
        scopes = self.pre.scopes if self.pre else {}
        return {role: {"pseudonym": role, "token_type": table.TOKEN_TYPE[role], "scopes": scopes.get(role, "unknown")} for role in table.ROLES}

    # -- S0
    def s0(self):
        def record(check_id, ok, facts):
            self.rec.record(check_id, "pass" if ok else "fail", facts, error=None if ok else "the assertion did not hold")
        self.pre = preflight.preflight(self.client, self.cfg.typed, self.cfg.production, self.cfg.retyped_owner, record, self.cfg.non_text)
        self.mark = self.pre.mark
        self.ids.ids = {role: user["id"] for role, user in self.pre.users.items()}
        self.rec.note("S0", "leftover_repositories", self.pre.leftovers)

    def public_list(self, sid):
        """The owner's public repositories, read by another account (C-2, C-18). A full page of 100 could hide an `e2e-` repository on the next
        page, so it fails closed."""
        listed = self.call(sid, query="?per_page=100").body
        if not isinstance(listed, list) or len(listed) >= 100:
            raise StepFailed(f"{sid}: the list is full or not a list, so it cannot show that no e2e- repository exists")
        return listed

    # -- S1
    def s1(self):
        scenario = self.scenario
        first, files = scenario["copy"]["first_version"], {p: (m, b) for p, (m, b) in self.cfg.template_files().items()}
        content = {p: b for p, (m, b) in files.items()}
        edited = scenario_lib.apply_edits(content, scenario["copy"]["edit"], self.values())
        modes = {p: m for p, (m, b) in files.items()}
        expected = {p: (modes[p], template_lib.blob_id(b)) for p, b in content.items()}
        local_tree = template_lib.tree_id(expected)  # C-5: the id that the tree of the copy must have, computed here with git
        self.state.update(copy_files=content, copy_modes=modes, copy_expected=expected)
        repo = self.call("S1.create", body={"name": self.tpl_name, "auto_init": True, "private": False}).body
        self.created.add(self.tpl_name)
        default = repo.get("default_branch") if isinstance(repo, dict) else None
        if not isinstance(default, str):
            raise StepFailed("S1.create: no default branch")
        self.state["default_branch"] = default
        self.call("S1.topics", body={"names": [pol.TOPIC]})
        actions = self.call("S1.actions", body={"enabled": False})
        entries = []
        for path, data in sorted(content.items()):
            text = template_lib.as_text(data)
            if text is None:
                sha = self.call("S1.blob", body={"content": base64.b64encode(data).decode("ascii"), "encoding": "base64"}).body["sha"]
                entries.append({"path": path, "mode": modes[path], "type": "blob", "sha": sha})
            else:
                entries.append({"path": path, "mode": modes[path], "type": "blob", "content": text})
        tree = self.call("S1.tree", body={"tree": entries}).body["sha"]
        made = self.call("S1.commit", body={"message": f"Release {first} of the end-to-end copy", "tree": tree, "parents": []}).body
        commit = made["sha"]
        moved = self.call("S1.ref", ref=default, body={"sha": commit, "force": True}).body
        tag = f"v{first}"
        tagged = self.call("S1.tag", body={"ref": f"refs/tags/{tag}", "sha": commit}).body
        self.call("S1.template", body={"is_template": True})
        self.state.update(copy_tree=tree, copy_commit=commit, first_tag=tag, tags=[tag])
        shown = self.call("S1.read.repo").body
        extra = missing = differ = []
        if tree != local_tree:  # the one diagnostic read (C-5): which files differ; the reserve pays for the call
            read = self.call("S1.diag.tree", ref=default, query="?recursive=1").body
            got = {e["path"]: (e["mode"], e["sha"]) for e in read.get("tree", []) if e.get("type") == "blob"}
            extra, missing, differ = sorted(set(got) - set(expected)), sorted(set(expected) - set(got)), sorted(p for p in got if p in expected and got[p] != expected[p])
        self.check("S1.1", shown.get("private") is False and shown.get("is_template") is True, {"public": shown.get("private") is False,
                                                                                            "template": shown.get("is_template") is True})
        self.check("S1.2", tree == local_tree and not (extra or missing or differ),
                   {"files": len(expected), "edited_paths": edited, "tree_matches": tree == local_tree, "extra": len(extra), "missing": len(missing),
                    "different": len(differ), "template_commit": self.cfg.template_commit})
        # S1.3 by echoes (C-4): the commit has no parent, and the forced ref update names it, so the branch holds exactly that root commit
        self.check("S1.3", made.get("parents") == [] and (moved.get("object") or {}).get("sha") == commit, {"parents": len(made.get("parents") or [])})
        self.check("S1.4", not self.identity_hits(content), {"identity_files": len(scenario["copy"]["identity_files"])})
        self.check("S1.5", (tagged.get("object") or {}).get("sha") == commit, {"tag_commit": commit})
        self.check("S1.6", pol.TOPIC in shown.get("topics", []) and actions.status == 204, {})

    def identity_hits(self, content):
        """Identity files of the copy that still hold a production login or id (the declared edits must have replaced them)."""
        hits = []
        prod = self.cfg.production
        for path in self.scenario["copy"]["identity_files"]:
            text = content[path].decode("utf-8", "replace")
            if any(_found(login, text, ignore_case=True) for login in prod.logins) or any(_found(str(i), text, digits=True) for i in prod.ids):
                hits.append(path)
        return hits

    # -- S2
    def s2(self):
        default = self.state["default_branch"]
        generated = self.call("S2.generate", body={"owner": self.scope.owner, "name": self.run_name, "private": False, "include_all_branches": False})
        self.created.add(self.run_name)
        self.call("S2.topics", body={"names": [pol.TOPIC]})
        commits, tries = self.poll("S2.poll", lambda: (lambda r: r.body if r.status == 200 else None)(self.call("S2.poll", query="?per_page=2", ok="any")))
        shown = self.call("S2.read.repo").body
        self.state["run_default"] = shown.get("default_branch", default)
        self.state["run_head"] = commits[0]["sha"]
        tree = ((commits[0].get("commit") or {}).get("tree") or {}).get("sha")
        same = tree == self.state["copy_tree"]
        files = None
        if not same:  # the one diagnostic read (C-5)
            read = self.call("S2.diag.tree", ref=self.state["run_default"], query="?recursive=1").body
            files = len([e for e in read.get("tree", []) if e.get("type") == "blob"])
        self.check("S2.1", shown.get("private") is False and generated.status == 201, {"polls": tries})
        self.check("S2.2", isinstance(commits, list) and len(commits) == 1, {"commits": len(commits)})
        self.check("S2.3", same, {"tree_matches": same, "files": files})
        self.check("S2.4", pol.TOPIC in shown.get("topics", []), {})

    # -- S3
    def s3(self):
        desired = githubstate.load_desired(self.cfg.desired_state_path)
        desired["rulesets"], desired["collaborator"] = [], {}
        desired["repositories"] = {self.run_name: {"is_template": False}}
        view = self.client.view("owner")
        # C-10: no read before the writes. Every managed group is written, as if the repository had none of the wanted values.
        wanted = [f"settings.{k}" for k in desired["settings"]] + [f"security.{k}" for k in desired["security"]]
        wanted += [f"actions.{k}" for k in desired["actions"]] + ["is_template"]
        blank = githubstate.RepoState(True, {key: "\0unset" for key in wanted}, {}, "yes")
        diffs, _ = githubstate.compute_diffs(desired, self.run_name, blank)
        unsupported, refused, broken, accepted = set(), 0, 0, 0
        for group in dict.fromkeys(diff_group(d.key) for d in diffs):
            mine = [d for d in diffs if diff_group(d.key) == group]
            for step in githubstate.build_steps(view, self.scope.owner, self.run_name, desired, mine, blank, ""):
                try:
                    step.apply()
                    accepted += 1
                except NotFound:
                    unsupported.update(d.key for d in mine)
                    refused += 1
                except pol.HttpStatus as error:
                    if error.status in UNSUPPORTED_STATUS:  # GitHub does not offer the setting to this account or repository
                        unsupported.update(d.key for d in mine)
                        refused += 1
                    else:
                        broken += 1
                except ApiError:
                    broken += 1  # a server failure or a network error is not "unsupported"
        state = githubstate.read_state(view, self.scope.owner, self.run_name, desired, "")
        if not state.reachable:
            raise StepFailed("S3: the repository cannot be read")
        left, unknown = githubstate.compute_diffs(desired, self.run_name, state)
        unreadable = sorted(k for k, v in state.values.items() if v == githubstate.UNKNOWN)
        failed = [d.key for d in left if d.key not in unsupported]
        self.rec.note("S3", "unsupported", sorted(set(unreadable) | unsupported))
        self.check("S3.1", not failed, {"differences": len(failed), "writes_accepted": accepted, "failed_writes": broken})
        self.check("S3.2", len(unreadable) == unknown, {"unsupported": len(unreadable) + len(unsupported), "refused_writes": refused})

    # -- S4
    def s4(self):
        owner, run = self.scope.owner, self.run_name
        logins = {"machine": self.cfg.typed["machine"], "approver": self.cfg.typed["approver"]}
        echoes = {role: self.call("S4.invite", login=logins[role], body={"permission": "push"}) for role in ("machine", "approver")}
        found, counts = {}, {}
        for role in ("machine", "approver"):
            sid = f"S4.list.{role}"

            def listed(role=role, sid=sid):
                items = self.call(sid, ok="any").body
                return next((i for i in items if (i.get("repository") or {}).get("full_name") == f"{owner}/{run}"), None) if isinstance(items, list) else None
            found[role], counts[role] = self.poll(sid, listed)
        self.check("S4.1", True, {"polls": counts})
        # S4.2 (C-12): the echo of each PUT is the invitation (201, the invitee, `write`), and the invitee's own list shows the same invitation before
        # the accept; the accept that follows is what takes it away
        pending = all(echoes[role].status == 201 and (echoes[role].body.get("invitee") or {}).get("login") == logins[role]
                      and echoes[role].body.get("id") == found[role].get("id") for role in logins)
        self.check("S4.2", pending, {"pending": len(found)})
        accepted = [self.call(f"S4.accept.{role}", id=found[role]["id"], ok="any").status for role in ("machine", "approver")]
        self.check("S4.3", all(200 <= s < 300 for s in accepted), {"statuses": [pol.status_class(s) for s in accepted]})
        seen = {role: self.call(f"S4.visible.{role}", ok="any") for role in ("machine", "approver")}
        # S4.4 (C-13): the role is derived from the flags of the invitee's own read: push, and neither maintain nor admin
        flags = {role: (reply.body or {}).get("permissions") or {} for role, reply in seen.items()}
        write = {role: f.get("push") is True and f.get("maintain") is False and f.get("admin") is False for role, f in flags.items()}
        self.check("S4.4", all(write.values()) and all(e.body.get("permissions") == "write" for e in echoes.values()), {"write": write})
        self.check("S4.5", [seen["machine"].status, seen["approver"].status] == [200, 200], {})

    # -- S11
    def s11(self):
        """Cleanup: delete what this run created (G-6 inside the client), then read back that nothing is left."""
        if self.budget_refused and not self.created:   # S0.6 refused before any write: there is nothing to clean, and no call is made
            self.skip_rest(phases.BY_ID["S11"], "S0.6 refused the run before anything was created")
            return
        leftover = []
        for name, sid in ((self.run_name, "run"), (self.tpl_name, "tpl")):
            try:
                topics = self.call(f"S11.topics.{sid}", ok="any")
                if topics.status == 404:
                    continue
                self.call(f"S11.delete.{sid}")
            except FAILURES:
                leftover.append(name)
        absent = []
        for name, sid in ((self.run_name, "run"), (self.tpl_name, "tpl")):
            try:
                absent.append(self.call(f"S11.get.{sid}", ok="any").status == 404)
            except FAILURES:
                absent.append(False)
        message = "leftover: run --cleanup e2e-"
        self.check("S11.1", all(absent) and not leftover, {"deleted": sum(absent), "leftover": len(leftover)}, error=message)
        try:
            mine = self.public_list("S11.list.public")
            invitations = {role: self.call(f"S11.inv.{role}").body for role in ("approver", "machine")}
            repos = {role: self.call(f"S11.repos.{role}", query="?affiliation=collaborator&per_page=100").body for role in ("approver", "machine")}
        except FAILURES:
            self.fail_next(phases.BY_ID["S11"], message)
            return
        names = {self.run_name, self.tpl_name}
        self.check("S11.2", not any(str(r.get("name", "")).startswith("e2e-") for r in mine), {"leftovers": sum(str(r.get("name", "")).startswith("e2e-") for r in mine)},
                   error=message)
        self.check("S11.3", all(not v for v in invitations.values()), {"pending": sum(len(v) for v in invitations.values())}, error=message)
        self.check("S11.4", not any(r.get("name") in names for v in repos.values() for r in v), {}, error=message)


def table_sub(template, values):
    out = template
    for key, value in values.items():
        out = out.replace("{" + key + "}", str(value))
    if "{" in out:
        raise KeyError("a placeholder without a value")
    return out


def _found(needle, text, ignore_case=False, digits=False):
    flags = re.IGNORECASE if ignore_case else 0
    pattern = rf"(?<![0-9]){re.escape(needle)}(?![0-9])" if digits else rf"(?<![A-Za-z0-9-]){re.escape(needle)}(?![A-Za-z0-9-])"
    return re.search(pattern, text, flags) is not None
