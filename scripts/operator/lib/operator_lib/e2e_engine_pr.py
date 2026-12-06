"""Phases S5 to S10 of the end-to-end run (CR-39 design 15.7, plan row 11): the init run and rulesets, the PRs, the review round, the second
release, and the sync. A mixin of `e2e_engine.Engine`: it uses the engine's `call`, `git`, `script`, `check`, `poll`, and `state`.

What a script printed arrives as `Outcome.facts` (parsed by the executor of row 12, supplied by a fake in the tests); the names of the facts are the
contract between the two: `line` of the git step `S7.edit` (the new-file line number of the added line; S8 comments on it, because a review comment outside the
diff is refused); `removals_listed`, `wrote_nothing`, `template_only_left`, `unfilled_placeholders`, `rulesets` (S5); `sha` of a push; `kept_roles`,
`excluded_machine`, `excluded_edited_by_other`, `thread_ids`, `reply_posted` (S8); `lag_releases`, `created_branch`, `created_pr`, `pr_number`, `head_sha`,
`draft`, `overwritten`, `overrides_honoured`, `seeded_files_changed`, `up_to_date`, `nothing_to_do`, `state_version`, `state_commit`, `tags` (S9, S10).
"""
import json

from . import e2e_graphql
from . import e2e_policy as pol
from . import e2e_scenario as scenario_lib


class StepFailed(Exception):
    """A step of the table did not do what the run needs. The message is fixed text, never a response body."""


RULESETS = ("main-protection", "release-tags")
GRAPHQL_THREADS = e2e_graphql.THREADS
# The checks that a PR waits for, by exact name: `pr-contract` is a workflow of its own, `quality-gate` is the aggregate of ci.yml (it needs the
# legs `quality-gate-<arch>`, which are the jobs that run the gate script).
REQUIRED = ("pr-contract", "quality-gate")


def subset(want, got):
    """True when everything in `want` is in `got` with the same value: dicts by key, lists of typed objects by their `type`, other lists in order.
    GitHub may add fields and defaults; it may not drop or change what was sent."""
    if isinstance(want, dict):
        return isinstance(got, dict) and all(k in got and subset(v, got[k]) for k, v in want.items())
    if isinstance(want, list):
        if not isinstance(got, list) or len(want) > len(got):
            return False
        if all(isinstance(w, dict) and "type" in w for w in want):
            return all(any(g.get("type") == w["type"] and subset(w, g) for g in got if isinstance(g, dict)) for w in want)
        return all(subset(w, g) for w, g in zip(want, got))
    return want == got


class PullPhases:
    def legs(self):
        return [f"quality-gate-{arch}" for arch in self.cfg.gate_arches]

    def wait_checks(self, sid, sha, names=REQUIRED):
        """Poll until every check in `names` exists, by its exact name, and is completed (the checks come from different workflows, so a list with
        some of them is normal for a while). Returns {name: run} of all the runs listed; a name that never shows fails the step."""
        def done():
            body = self.call(sid, sha=sha, query="?per_page=100", ok="any").body
            listed = body.get("check_runs", []) if isinstance(body, dict) else []
            runs = {}
            for run in listed:
                if isinstance(run, dict) and isinstance(run.get("name"), str) and run.get("id", 0) >= runs.get(run["name"], {}).get("id", 0):
                    runs[run["name"]] = run
            return runs if all(runs.get(n, {}).get("status") == "completed" for n in names) else None
        runs, count = self.poll(sid, done)
        self.state.setdefault("polls", {})[sid] = count
        return runs

    @staticmethod
    def conclusion(runs, name):
        return runs.get(name, {}).get("conclusion")

    def default(self):
        return self.state.get("run_default") or self.state["default_branch"]

    # -- S5
    def s5(self):
        first = self.scenario["copy"]["first_version"]
        branch = f"init/v{first}"
        self.state["init_branch"] = branch
        self.git("S5.clone", repo=self.run_name)
        self.git("S5.branch", branch=branch, base=self.default())
        dry, init = self.script("S5.dry-run"), self.script("S5.init")
        self.check("S5.1", dry.exit_code == 0 and dry.facts.get("removals_listed") is True and dry.facts.get("wrote_nothing") is True,
                   {"exit_code": dry.exit_code})
        self.check("S5.2", init.exit_code == 0 and init.facts.get("template_only_left") == 0 and init.facts.get("unfilled_placeholders") == 0,
                   {"template_only_left": init.facts.get("template_only_left"), "unfilled_placeholders": init.facts.get("unfilled_placeholders")})
        printed = init.facts.get("rulesets")
        named = isinstance(printed, dict) and set(printed) == set(RULESETS) and all(isinstance(b, dict) for b in printed.values())
        self.check("S5.3", named, {"rulesets": sorted(printed) if isinstance(printed, dict) else None})
        if not named:
            raise StepFailed("S5.init: no ruleset was printed")
        replies = {name: self.call("S5.create", body=printed[name], ok="any") for name in RULESETS}
        accepted = all(r.status == 201 for r in replies.values())
        self.check("S5.4", accepted, {"statuses": [pol.status_class(r.status) for r in replies.values()]},
                   error="GitHub refused a ruleset (HTTP %s)" % next((r.status for r in replies.values() if r.status != 201), 0))
        if accepted:
            ids = {r.body["name"]: r.body["id"] for r in replies.values()}  # C-14: the ids and names come from the two 201 answers
            added, dropped = {}, {}
            for name in RULESETS:
                echoed = self.call("S5.read", id=ids[name]).body
                dropped[name] = sorted(k for k, v in printed[name].items() if k not in echoed or not subset(v, echoed[k]))
                added[name] = sorted(k for k in echoed if k not in printed[name])
            self.rec.note("S5", "added_fields", added)
            self.rec.note("S5", "dropped_fields", dropped)
            self.check("S5.5", not any(dropped.values()), {"added": added, "dropped": dropped})
        else:
            self.rec.record("S5.5", "skip", {"reason": "a ruleset was refused"})
        refused = self.call("S5.refused.ruleset", body=printed[RULESETS[0]], ok="any")
        self.check("S5.6", 400 <= refused.status < 500, {"status_class": pol.status_class(refused.status)})
        tag = self.call("S5.refused.tag", body={"ref": "refs/tags/v9.9.9", "sha": self.state["run_head"]}, ok="any")
        self.check("S5.7", 400 <= tag.status < 500, {"status_class": pol.status_class(tag.status)})

    # -- S6
    def s6(self):
        branch = self.state["init_branch"]
        self.git("S6.commit", branch=branch, message="Initialize the project")
        head = self.git("S6.push", branch=branch).facts["sha"]
        body = self.script_ok("S6.body").text or "-"
        pr = self.call("S6.open", body={"title": "Initialize the project", "head": branch, "base": self.default(), "body": body, "draft": True}).body
        n = pr["number"]
        self.script_ok("S6.tick", item="Plan item 1", pr=n)
        self.script_ok("S6.ready", pr=n)
        shown = self.call("S6.read.pr", n=n).body
        early = self.call("S6.early-merge", n=n, body={"merge_method": "squash"}, ok="any")
        runs = self.wait_checks("S6.checks", head)
        approve = self.call("S6.approve", n=n, body={"event": "APPROVE", "body": "Approved by the end-to-end run."}, ok="any")
        merge = self.call("S6.merge", n=n, body={"merge_method": "squash"}, ok="any")
        tree = self.call("S6.tree", ref=self.default(), query="?recursive=1").body
        self.rec.note("S6", "checks", {name: run.get("conclusion") for name, run in runs.items()})
        self.check("S6.1", self.conclusion(runs, "pr-contract") == "success", {"pr_number": n, "conclusion": self.conclusion(runs, "pr-contract")})
        self.check("S6.2", self.conclusion(runs, "quality-gate") == "success", {"conclusion": self.conclusion(runs, "quality-gate")})
        self.check("S6.3", 400 <= early.status < 500, {"status_class": pol.status_class(early.status), "status": early.status})
        self.check("S6.4", pr.get("draft") is True and shown.get("draft") is False, {"draft_at_open": pr.get("draft") is True,
                                                                                     "draft_after": shown.get("draft") is True})
        self.check("S6.5", approve.status == 200, {"status_class": pol.status_class(approve.status)})
        self.check("S6.6", merge.status == 200 and (merge.body or {}).get("merged") is True, {"status_class": pol.status_class(merge.status)})
        self.check("S6.7", not any(str(e.get("path", "")).startswith("template-dev/") for e in tree.get("tree", [])), {"files": len(tree.get("tree", []))})

    # -- S7
    def s7(self):
        v = self.scenario["violation"]
        branch = v["branch"]
        self.git("S7.branch", branch=branch, base=self.default())
        line = self.git("S7.edit", branch=branch, path=v["path"], line=v["add_line"], message="Edit an owned file").facts.get("line")
        if isinstance(line, bool) or not isinstance(line, int) or line < 1:
            raise StepFailed("S7.edit: the executor reported no line number for the added line")
        self.state["edit_line"] = line  # S8 comments on a line that is in the diff
        sha1 = self.git("S7.push", branch=branch).facts["sha"]
        body = self.script_ok("S7.body").text or "-"
        n = self.call("S7.open", body={"title": "Change an owned file", "head": branch, "base": self.default(), "body": body}).body["number"]
        self.state["change_pr"] = n
        runs1 = self.wait_checks("S7.checks.first", sha1, (*REQUIRED, *self.legs()))
        gate = runs1.get("quality-gate", {})
        messages = []
        for leg in self.legs():  # the jobs that run the gate script; their annotations are where a finding can show
            if runs1[leg].get("conclusion") == "failure":
                found = self.call("S7.annotations", id=runs1[leg]["id"]).body
                messages += [a.get("message") for a in found if isinstance(a, dict)] if isinstance(found, list) else []
        expected = scenario_lib.substitute(v["expected_message"], {"path": v["path"]}, ("path",))
        self.rec.note("S7", "message", messages[:3])
        self.check("S7.1", gate.get("conclusion") == "failure", {"conclusion": gate.get("conclusion"), "findings": len(messages)})
        self.check("S7.2", expected in messages, {"message": messages[0] if messages else None})
        self.check("S7.3", self.conclusion(runs1, "pr-contract") is not None, {"conclusion": self.conclusion(runs1, "pr-contract")})
        reason = scenario_lib.substitute(v["override_pr"], {"pr": n}, ("pr",))
        entry = f"[[override]]\npath = {json.dumps(v['path'])}\nreason = {json.dumps(v['override_reason'])}\npr = {json.dumps(reason)}\n"
        self.git("S7.override", branch=branch, path=".template/overrides.toml", content=entry, message="Declare the override")
        sha2 = self.git("S7.push2", branch=branch).facts["sha"]
        runs2 = self.wait_checks("S7.checks.second", sha2)
        green = self.conclusion(runs2, "quality-gate") == "success" and self.conclusion(runs2, "pr-contract") == "success"
        self.check("S7.4", green, {"quality_gate": self.conclusion(runs2, "quality-gate"), "pr_contract": self.conclusion(runs2, "pr-contract")})

    # -- S8
    def read_threads(self, n):
        body = self.call("S8.graphql", body={"query": GRAPHQL_THREADS, "variables": {"owner": self.scope.owner, "name": self.run_name, "number": n}}).body
        nodes = (((((body or {}).get("data") or {}).get("repository") or {}).get("pullRequest") or {}).get("reviewThreads") or {}).get("nodes", [])
        roles = {login.lower(): role for role, login in self.cfg.typed.items()}
        found = []
        for node in nodes:
            comment = ((node.get("comments") or {}).get("nodes") or [{}])[0]
            found.append({"thread": node.get("id"), "comment": comment.get("databaseId"), "resolved": node.get("isResolved") is True,
                          "role": roles.get(str((comment.get("author") or {}).get("login", "")).lower()),
                          "last_edited": comment.get("lastEditedAt") is not None, "editor": comment.get("editor") is not None,
                          "edits": (comment.get("userContentEdits") or {}).get("totalCount", 0)})
        return found

    def s8(self):
        v = self.scenario["violation"]
        n = self.state["change_pr"]
        for role, sid in (("approver", "S8.approver.review"), ("machine", "S8.machine.review")):
            self.call(sid, n=n, body={"event": "COMMENT", "body": f"Review by the {role}.",
                                      "comments": [{"path": v["path"], "line": self.state["edit_line"], "side": "RIGHT",
                                                    "body": f"A remark by the {role}."}]})
        threads = {t["role"]: t for t in self.read_threads(n)}
        if "approver" not in threads or "machine" not in threads:
            raise StepFailed("S8.review: the review threads were not created")
        first = self.script("S8.list", pr=n)
        self.check("S8.1", "approver" in first.facts.get("kept_roles", []) and "machine" not in first.facts.get("kept_roles", []),
                   {"kept_roles": first.facts.get("kept_roles")})
        self.check("S8.2", first.facts.get("excluded_machine") == 1, {"excluded_machine": first.facts.get("excluded_machine")})
        self.git("S8.fix", branch=v["branch"], path=v["path"], line="- A fix of the approver's remark.", message="Fix the approver's remark")
        sha = self.git("S8.push", branch=v["branch"]).facts["sha"]
        reply = self.script("S8.reply", thread=threads["approver"]["thread"], commit=sha)
        comment = threads["approver"]["comment"]
        self.call("S8.edit.own", id=comment, body={"body": "A remark by the approver (edited)."})
        second = self.script("S8.list2", pr=n)
        self.check("S8.3", "approver" in second.facts.get("kept_roles", []), {"kept_roles": second.facts.get("kept_roles")})
        other = self.call("S8.edit.other", id=comment, body={"body": "A remark by the approver (edited by the machine)."}, ok="any")
        third = self.script("S8.list3", pr=n)
        cls = pol.status_class(other.status)
        self.rec.note("S8", "machine_edit_status_class", cls)
        self.check("S8.4", cls in ("2xx", "4xx"), {"status_class": cls})
        if cls == "2xx":
            self.check("S8.5", "approver" not in third.facts.get("kept_roles", []) and third.facts.get("excluded_edited_by_other") == 1,
                       {"excluded_edited_by_other": third.facts.get("excluded_edited_by_other")})
        else:
            self.rec.record("S8.5", "skip", {"reason": "the edit was refused"})
        self.check("S8.6", reply.exit_code == 0 and reply.facts.get("reply_posted") is True, {"exit_code": reply.exit_code})
        final = self.read_threads(n)
        stamps = [self.call("S8.read.comment", id=comment, ok="any")]  # C-15: the approver's comment only
        mine = next((t for t in final if t["role"] == "approver"), {})
        self.rec.note("S8", "edited_comment", {"lastEditedAt_present": mine.get("last_edited", False), "editor_present": mine.get("editor", False),
                                               "edit_records": mine.get("edits", 0),
                                               "updated_at_present": [bool((s.body or {}).get("updated_at")) for s in stamps]})
        self.check("S8.7", not any(t["resolved"] for t in final), {"threads": len(final), "resolved": sum(t["resolved"] for t in final)})
        # The override entry of S7 is on the change PR's branch; S9 can honour it only from the default branch, so the change PR merges here.
        self.wait_checks("S8.checks", sha)
        self.call("S8.approve", n=n, body={"event": "APPROVE", "body": "Approved by the end-to-end run."})
        self.call("S8.merge", n=n, body={"merge_method": "squash"})

    # -- S9
    def s9(self):
        rel = self.scenario["release"]
        second, tag2 = rel["version"], f"v{rel['version']}"
        files = dict(self.state["copy_files"])
        changed = scenario_lib.apply_edits(files, rel["edit"], self.values(version=second))
        modes = self.state["copy_modes"]
        entries = [{"path": p, "mode": modes[p], "type": "blob", "content": files[p].decode("utf-8")} for p in changed]
        tree = self.call("S9.tree", body={"base_tree": self.state["copy_tree"], "tree": entries}).body["sha"]
        commit = self.call("S9.commit", body={"message": f"Release {second} of the end-to-end copy", "tree": tree, "parents": [self.state["copy_commit"]]}).body["sha"]
        self.call("S9.ref", ref=self.state["default_branch"], body={"sha": commit, "force": False})
        ref = self.call("S9.tag", body={"ref": f"refs/tags/{tag2}", "sha": commit}).body  # C-16: the echo of the creation names the commit
        self.state.update(second_tag=tag2, second_commit=commit, tags=[self.state["first_tag"], tag2])
        self.git("S9.pull", branch=self.default())
        check = self.script("S9.check")
        dry = self.script("S9.dry-run", tag=tag2)
        sync = self.script("S9.sync", tag=tag2)
        self.check("S9.1", check.facts.get("lag_releases") == 1, {"lag_releases": check.facts.get("lag_releases")})
        self.check("S9.2", dry.exit_code == 0 and dry.facts.get("created_branch") is False and dry.facts.get("created_pr") is False, {"exit_code": dry.exit_code})
        n, head = sync.facts.get("pr_number"), sync.facts.get("head_sha")
        if sync.exit_code != 0 or not isinstance(n, int) or not isinstance(head, str):
            raise StepFailed("S9.sync: template-sync did not open a PR")
        self.script_ok("S9.ready", pr=n)
        shown = self.call("S9.read.pr", n=n).body
        runs = self.wait_checks("S9.checks", head)
        approve = self.call("S9.approve", n=n, body={"event": "APPROVE", "body": "Approved by the end-to-end run."}, ok="any")
        merge = self.call("S9.merge", n=n, body={"merge_method": "squash"}, ok="any")
        listed = self.git("S9.tag-read", repo=self.tpl_name)
        want = self.scenario["expected_sync"]
        self.check("S9.3", sync.facts.get("draft") is True and shown.get("draft") is False, {"pr_number": n})
        self.check("S9.4", self.conclusion(runs, "pr-contract") == "success" and self.conclusion(runs, "quality-gate") == "success",
                   {"pr_contract": self.conclusion(runs, "pr-contract"), "quality_gate": self.conclusion(runs, "quality-gate")})
        self.check("S9.5", sorted(sync.facts.get("overwritten", [])) == want["overwritten"] and sorted(sync.facts.get("overrides_honoured", [])) == want["overrides_honoured"]
                   and sync.facts.get("seeded_files_changed") == [], {"overwritten": len(sync.facts.get("overwritten", [])),
                                                                      "overrides_honoured": len(sync.facts.get("overrides_honoured", []))})
        self.check("S9.6", approve.status == 200 and merge.status == 200, {"approve": pol.status_class(approve.status), "merge": pol.status_class(merge.status)})
        self.check("S9.7", tag2 in listed.facts.get("tags", []) and (ref.get("object") or {}).get("sha") == commit, {"tag_commit": commit})

    # -- S10
    def s10(self):
        tag2, tag1 = self.state["second_tag"], self.state["first_tag"]
        pull = self.git("S10.pull", branch=self.default())
        check = self.script("S10.check")
        dry = self.script("S10.dry-run", tag=tag2)
        down = self.script("S10.downgrade", tag=tag1)
        self.check("S10.1", check.facts.get("up_to_date") is True, {})
        self.check("S10.2", dry.facts.get("nothing_to_do") is True, {})
        self.check("S10.3", pull.facts.get("state_version") == tag2.lstrip("v") and pull.facts.get("state_commit") == self.state["second_commit"],
                   {"state_version": pull.facts.get("state_version")})
        self.check("S10.4", down.exit_code == 1 and "downgrade" in down.text.lower(), {"exit_code": down.exit_code})
