"""The engine of the end-to-end run (CR-39 design 15.7, plan row 11): it runs the phase table S0 to S11 through the policy client.

The engine looks every step up by its ID in the phase table (`e2e_phases.STEPS`), so it makes no REST call that the plan does not list. A step
that fails raises `StepFailed`: the assertion that it belongs to is recorded as a failure, the other assertions of the phase are `skip`, the phases
that need it are `skip`, and S11 runs always, also after an interrupt. Git operations and the template scripts go through an `Executors` object (row 12
brings the real one; the tests bring a fake); it returns an `Outcome` whose `facts` the assertions read. Nothing here starts a process, opens a
socket, or reads a token: the policy client does the calls, the caller supplies the client and the executors.

S0 is `e2e_preflight`; S5 to S10 are `e2e_engine_pr`; this module holds the loop, the repository phases S1 to S4, and the cleanup S11.
"""
import base64
import hashlib
import re
from dataclasses import dataclass, field

from pr_contract.errors import ApiError, NotFound

from . import e2e_phases as phases
from . import e2e_policy as pol
from . import e2e_preflight as preflight
from . import e2e_report as report_lib
from . import e2e_scenario as scenario_lib
from . import e2e_table as table
from . import githubstate
from .e2e_engine_pr import PullPhases, StepFailed


# What ends a step: a refusal of the run's own rules, a failed call, or a response that does not have the shape that the step reads.
FAILURES = (StepFailed, pol.PolicyViolation, pol.RateLimited, ApiError, NotFound, KeyError, TypeError, AttributeError, IndexError, ValueError)


def describe(error):
    """Fixed text for the report: the message of our own exceptions, the type name of anything else (never a value of a response)."""
    return str(error) if isinstance(error, (StepFailed, pol.PolicyViolation)) else type(error).__name__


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
    polls: int = 60
    interval: float = 5.0
    tool: dict = field(default_factory=dict)
    gate_arches: tuple = ("amd64",)   # the legs of ci.yml are named quality-gate-<arch>


UNSUPPORTED_STATUS = (403, 422)


def diff_group(key):
    """The write that a difference needs: settings and the two secret-scanning flags share one PATCH, each other flag and each Actions group has its own."""
    if key.startswith("settings.") or key in ("is_template", "security.secret_scanning", "security.secret_scanning_push_protection"):
        return "patch"
    if key.startswith("actions."):
        name = key[len("actions."):]
        return next((g for g, keys in githubstate.ACTIONS_GROUPS.items() if name in keys), key)
    return key


def blob_sha(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()  # noqa: S324 (a git object name, not a security hash)


def _text(data):
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return None if "\0" in text else text


class Engine(PullPhases):
    def __init__(self, cfg, client, recorder, identities):
        self.cfg, self.client, self.rec, self.ids = cfg, client, recorder, identities
        self.scope = client.scope
        self.run_name, self.tpl_name = self.scope.run, self.scope.tpl
        self.created, self.broken, self.state = set(), set(), {}
        self.stop = False
        self.interrupted = False
        self.pre = None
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
                getattr(self, phase.id.lower())()
                if any(self.rec.results.get(c.id, {}).get("result") == "fail" for c in phase.checks):
                    self.broken.add(phase.id)
            except FAILURES as error:
                self.fail_next(phase, describe(error))
                self.broken.add(phase.id)
                if isinstance(error, pol.RateLimited):
                    self.stop = True
            except preflight.guards.Refused as refused:
                self.skip_rest(phase, f"refused ({refused.code})")
                self.broken.add(phase.id)
                self.stop = True
        finally:
            self.rec.end(phase.id)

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

    def sleep(self):
        self.cfg.sleep(self.cfg.interval)

    def poll(self, attempt, what):
        """Call `attempt()` until it returns a truthy value, at most `polls` times; raise StepFailed when it never does."""
        for count in range(self.cfg.polls):
            found = attempt()
            if found:
                return found, count + 1
            self.sleep()
        raise StepFailed(f"{what}: did not happen in time")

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
        facts = dict(self.cfg.tool)
        facts.update({"calls_by_role": by_role, "calls_by_outcome": by_outcome, "template_tags": self.state.get("tags", []),
                      "rate_limit_start": self.pre.remaining if self.pre else None, "rate_limit_end": min((v[0] for v in self.client.rate.values()), default=None)})
        return {key: facts.get(key) for key in report_lib.TOOL_KEYS}

    def actors(self):
        scopes = self.pre.scopes if self.pre else {}
        return {role: {"pseudonym": role, "token_type": table.TOKEN_TYPE[role], "scopes": scopes.get(role, "unknown")} for role in table.ROLES}

    # -- S0
    def s0(self):
        def record(check_id, ok, facts):
            self.rec.record(check_id, "pass" if ok else "fail", facts, error=None if ok else "the assertion did not hold")
        self.pre = preflight.preflight(self.client, self.cfg.typed, self.cfg.production, self.cfg.retyped_owner, record)
        self.ids.ids = {role: user["id"] for role, user in self.pre.users.items()}
        self.rec.note("S0", "leftover_repositories", self.pre.leftovers)

    # -- S1
    def s1(self):
        scenario = self.scenario
        first, files = scenario["copy"]["first_version"], {p: (m, b) for p, (m, b) in self.cfg.template_files().items()}
        content = {p: b for p, (m, b) in files.items()}
        edited = scenario_lib.apply_edits(content, scenario["copy"]["edit"], self.values())
        modes = {p: m for p, (m, b) in files.items()}
        expected = {p: (modes[p], blob_sha(b)) for p, b in content.items()}
        self.state.update(copy_files=content, copy_modes=modes, copy_expected=expected)
        repo = self.call("S1.create", body={"name": self.tpl_name, "auto_init": True, "private": False}).body
        self.created.add(self.tpl_name)
        default = repo.get("default_branch") if isinstance(repo, dict) else None
        if not isinstance(default, str):
            raise StepFailed("S1.create: no default branch")
        self.state["default_branch"] = default
        topics = self.call("S1.topics", body={"names": [pol.TOPIC]})
        actions = self.call("S1.actions", body={"enabled": False})
        entries = []
        for path, data in sorted(content.items()):
            text = _text(data)
            if text is None:
                sha = self.call("S1.blob", body={"content": base64.b64encode(data).decode("ascii"), "encoding": "base64"}).body["sha"]
                entries.append({"path": path, "mode": modes[path], "type": "blob", "sha": sha})
            else:
                entries.append({"path": path, "mode": modes[path], "type": "blob", "content": text})
        tree = self.call("S1.tree", body={"tree": entries}).body["sha"]
        commit = self.call("S1.commit", body={"message": f"Release {first} of the end-to-end copy", "tree": tree, "parents": []}).body["sha"]
        self.call("S1.ref", ref=default, body={"sha": commit, "force": True})
        tag = f"v{first}"
        self.call("S1.tag", body={"ref": f"refs/tags/{tag}", "sha": commit})
        self.call("S1.template", body={"is_template": True})
        self.state.update(copy_tree=tree, copy_commit=commit, first_tag=tag, tags=[tag])
        shown = self.call("S1.read.repo").body
        commits = self.call("S1.read.commits", query="?per_page=2").body
        read = self.call("S1.read.tree", ref=default, query="?recursive=1").body
        ref = self.call("S1.read.tag", ref=tag).body
        got = {e["path"]: (e["mode"], e["sha"]) for e in read.get("tree", []) if e.get("type") == "blob"}
        self.state["tpl_paths"] = {p: s for p, (m, s) in got.items()}
        self.check("S1.1", shown.get("private") is False and shown.get("is_template") is True, {"public": shown.get("private") is False,
                                                                                            "template": shown.get("is_template") is True})
        extra, missing, differ = sorted(set(got) - set(expected)), sorted(set(expected) - set(got)), sorted(p for p in got if p in expected and got[p] != expected[p])
        self.check("S1.2", not (extra or missing or differ), {"files": len(expected), "edited_paths": edited, "extra": len(extra), "missing": len(missing),
                                                              "different": len(differ), "template_commit": self.cfg.template_commit})
        self.check("S1.3", isinstance(commits, list) and len(commits) == 1, {"commits": len(commits) if isinstance(commits, list) else None})
        self.check("S1.4", not self.identity_hits(content), {"identity_files": len(scenario["copy"]["identity_files"])})
        self.check("S1.5", (ref.get("object") or {}).get("sha") == commit, {"tag_commit": commit})
        self.check("S1.6", pol.TOPIC in (topics.body or {}).get("names", []) and actions.status == 204, {})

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
        default, tpl_paths = self.state["default_branch"], self.state["tpl_paths"]
        generated = self.call("S2.generate", body={"owner": self.scope.owner, "name": self.run_name, "private": False, "include_all_branches": False})
        self.created.add(self.run_name)
        self.call("S2.topics", body={"names": [pol.TOPIC]})
        commits, tries = self.poll(lambda: (lambda r: r.body if r.status == 200 else None)(self.call("S2.poll", query="?per_page=2", ok="any")), "S2.poll")
        shown = self.call("S2.read.repo").body
        read = self.call("S2.read.tree", ref=default, query="?recursive=1").body
        self.state["run_default"] = shown.get("default_branch", default)
        self.state["run_head"] = commits[0]["sha"]
        got = {e["path"]: e["sha"] for e in read.get("tree", []) if e.get("type") == "blob"}
        self.check("S2.1", shown.get("private") is False and generated.status == 201, {"polls": tries})
        self.check("S2.2", isinstance(commits, list) and len(commits) == 1, {"commits": len(commits)})
        self.check("S2.3", got == tpl_paths, {"files": len(got)})
        self.check("S2.4", pol.TOPIC in shown.get("topics", []), {})

    # -- S3
    def s3(self):
        desired = githubstate.load_desired(self.cfg.desired_state_path)
        desired["rulesets"], desired["collaborator"] = [], {}
        desired["repositories"] = {self.run_name: {"is_template": False}}
        view = self.client.view("owner")

        def read():
            state = githubstate.read_state(view, self.scope.owner, self.run_name, desired, "")
            return state, githubstate.compute_diffs(desired, self.run_name, state)

        state, (diffs, _) = read()
        if not state.reachable:
            raise StepFailed("S3: the repository cannot be read")
        unsupported, refused, broken = set(), 0, 0
        for group in dict.fromkeys(diff_group(d.key) for d in diffs):
            mine = [d for d in diffs if diff_group(d.key) == group]
            for step in githubstate.build_steps(view, self.scope.owner, self.run_name, desired, mine, state, ""):
                try:
                    step.apply()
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
        state2, (left, unknown) = read()
        unreadable = sorted(k for k, v in state2.values.items() if v == githubstate.UNKNOWN)
        failed = [d.key for d in left if d.key not in unsupported]
        self.rec.note("S3", "unsupported", sorted(set(unreadable) | unsupported))
        self.check("S3.1", not failed, {"differences": len(failed), "applied": len(diffs) - len(unsupported), "failed_writes": broken})
        self.check("S3.2", len(unreadable) == unknown, {"unsupported": len(unreadable) + len(unsupported), "refused_writes": refused})

    # -- S4
    def s4(self):
        owner, run = self.scope.owner, self.run_name
        logins = {"machine": self.cfg.typed["machine"], "approver": self.cfg.typed["approver"]}
        for role in ("machine", "approver"):
            self.call("S4.invite", login=logins[role], body={"permission": "push"})
        found, counts = {}, {}
        for role in ("machine", "approver"):
            sid = f"S4.list.{role}"

            def listed(role=role, sid=sid):
                items = self.call(sid, ok="any").body
                return next((i for i in items if (i.get("repository") or {}).get("full_name") == f"{owner}/{run}"), None) if isinstance(items, list) else None
            found[role], counts[role] = self.poll(listed, sid)
        self.check("S4.1", True, {"polls": counts})
        pending = self.call("S4.pending").body
        invitees = {(i.get("invitee") or {}).get("login") for i in pending} if isinstance(pending, list) else set()
        self.check("S4.2", set(logins.values()) <= invitees and all(i.get("state", "pending") == "pending" for i in pending), {"pending": len(invitees)})
        accepted = [self.call(f"S4.accept.{role}", id=found[role]["id"], ok="any").status for role in ("machine", "approver")]
        self.check("S4.3", all(200 <= s < 300 for s in accepted), {"statuses": [pol.status_class(s) for s in accepted]})
        permissions = [self.call("S4.permission", login=logins[role]).body.get("permission") for role in ("machine", "approver")]
        self.check("S4.4", permissions == ["write", "write"], {"permissions": permissions})
        visible = [self.call("S4.visible.machine", ok="any").status, self.call("S4.visible.approver", ok="any").status]
        self.check("S4.5", visible == [200, 200], {})

    # -- S11
    def s11(self):
        """Cleanup: delete what this run created (G-6 inside the client), then read back that nothing is left."""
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
            mine = self.call("S11.list.owner", query="?affiliation=owner&sort=created&direction=desc&per_page=100").body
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
