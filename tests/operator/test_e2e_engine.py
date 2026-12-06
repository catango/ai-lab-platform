"""The engine of the end-to-end run against the fake GitHub (CR-39 plan row 11, T-23 engine part): the plan and the run agree both ways, a
failure of any phase leaves S11 running and the repositories removed, the behaviour switches of the fake give the results the design expects,
an interrupt cleans up, and the engine library holds no entry point and no network or process module."""
import ast
import json
import pathlib
import tomllib
import unittest

import e2e_helpers as h
import e2e_run as run
from operator_lib import e2e_phases as phases
from operator_lib.e2e_engine_pr import PullPhases
from operator_lib import e2e_plan as plan
from operator_lib import e2e_pseudo as pseudo
from operator_lib import e2e_report as rep

LIB = run.ROOT / "scripts" / "operator" / "lib" / "operator_lib"


def e2e_repos(result):
    return [name for name in result.world.fake.repos if "/e2e-" in name]


def fail_requests(*items):
    def setup(world):
        world.fake.b["fail_requests"] = list(items)
    return setup


class PlanAndRun(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = run.run_engine()

    def test_run_passes_and_is_valid(self):
        self.assertEqual({}, {k: v for k, v in self.result.results().items() if v != "pass"})
        self.assertEqual(0, self.result.report["run"]["exit_code"])
        self.assertEqual("pass", self.result.report["run"]["result"])
        rep.validate(self.result.report)

    def test_every_assertion_of_the_table_is_reported(self):
        self.assertEqual(list(phases.CHECKS), list(self.result.results()))

    def test_the_run_makes_no_call_the_plan_does_not_list(self):
        made = {(c.role, c.method, c.template) for c in self.result.client.calls}
        self.assertEqual(set(), made - phases.rest_keys())

    def test_the_plan_lists_no_call_the_run_does_not_make(self):
        """Every call of the table is made, but the ones that only a failure makes (the diagnostic reads of a tree id, `times=0`)."""
        made = {(c.role, c.method, c.template) for c in self.result.client.calls}
        planned = {step.key for step in phases.all_rest() if step.times or step.per_file}
        self.assertEqual(set(), planned - made)
        self.assertEqual({"S1.diag.tree", "S2.diag.tree"}, {s.sid for s in phases.all_rest() if not (s.times or s.per_file)})

    def test_the_fake_saw_exactly_the_calls_the_client_recorded(self):
        self.assertEqual(len(self.result.client.calls), len(self.result.world.fake.log))
        roles = [(c.role, c.method) for c in self.result.client.calls]
        self.assertEqual(roles, [(r, m) for r, m, _ in self.result.world.fake.log])

    def test_each_role_stays_inside_its_needed_and_a_run_without_extra_rounds_inside_its_planned(self):
        """T-50: the fake counts the calls of each account against its limit (no `GET /rate_limit`); no role exceeds `needed`, and this run has
        no extra poll round and no resend, so none exceeds the planned count either. The machine's GraphQL points are counted apart."""
        for row in plan.budget(non_text=1):
            counters = self.result.world.fake.counters(row.role)
            used = counters["graphql"] if row.resource == "graphql" else counters["core"]
            self.assertLessEqual(used, row.planned, (row.label, used, row.planned))
            self.assertLessEqual(used, row.needed, row.label)

    def test_get_rate_limit_is_counted_for_no_role(self):
        calls = self.result.client.calls
        self.assertEqual(3, sum(c.template == "/rate_limit" for c in calls))   # one read per role in S0
        fake = self.result.world.fake
        for role in ("owner", "approver", "machine"):
            made = sum(1 for r, m, p in fake.log if r == role and p not in ("/rate_limit", "/graphql"))
            self.assertEqual(made, fake.counters(role)["core"], role)

    def test_every_script_was_started_with_a_form_of_the_scenario(self):
        forms = {f["id"] for f in self.result.engine.scenario["form"]}
        started = {form for _, form, _ in self.result.executors.invocations}
        self.assertTrue(started <= forms)
        self.assertEqual({s.form for s in phases.scripts()}, started)

    def test_the_report_holds_no_identity_and_no_token(self):
        text = json.dumps(self.result.report)
        self.assertEqual(0, pseudo.leak_count(text, h.identities()))

    def test_the_tool_facts_count_the_calls(self):
        facts = self.result.report["tool"]
        self.assertEqual(len(self.result.client.calls), sum(facts["calls_by_role"].values()))
        self.assertEqual(["v0.0.1", "v0.0.2"], facts["template_tags"])

    def test_nothing_is_left_on_the_fake(self):
        self.assertEqual([], e2e_repos(self.result))
        self.assertEqual([], [i for i in self.result.world.fake.invitations if i["state"] == "pending"])

    def test_the_machine_account_deletes_nothing_and_creates_no_repository(self):
        machine = [(c.method, c.template) for c in self.result.client.calls if c.role == "machine"]
        self.assertEqual([], [m for m in machine if m[0] == "DELETE" or m == ("POST", "/user/repos")])

    def test_the_second_release_reached_the_project_through_a_sync_pr(self):
        self.assertEqual({"pass"}, {self.result.results()[c] for c in phases.CHECKS if c.startswith(("S9.", "S10."))})


class Failures(unittest.TestCase):
    def assert_cleaned(self, result):
        self.assertEqual([], e2e_repos(result))
        self.assertEqual("pass", result.phase_results()["S11"])

    def assert_dependents_skipped(self, result, broken):
        results = result.phase_results()
        for phase in phases.PHASES[:-1]:
            if set(phase.needs) & set(broken):
                self.assertEqual("skip", results[phase.id], phase.id)
                broken = broken | {phase.id}

    def test_a_red_check_fails_the_run_and_still_cleans_up(self):
        result = run.run_engine("red-check")
        self.assertEqual("fail", result.results()["S6.2"])
        self.assertEqual("fail", result.report["run"]["result"])
        self.assertEqual(1, result.report["run"]["exit_code"])
        self.assert_cleaned(result)

    def test_a_refused_ruleset_is_recorded_and_the_run_goes_on_to_cleanup(self):
        result = run.run_engine("ruleset-422")
        self.assertEqual("fail", result.results()["S5.4"])
        self.assertEqual("skip", result.results()["S5.5"])
        self.assertEqual(1, result.report["run"]["exit_code"])
        self.assert_cleaned(result)

    def test_an_invitation_that_never_appears_stops_the_phases_that_need_it(self):
        result = run.run_engine("invitation-never")
        self.assertEqual("fail", result.results()["S4.1"])
        self.assertEqual("skip", result.phase_results()["S5"])
        self.assert_dependents_skipped(result, {"S4"})
        self.assert_cleaned(result)

    def test_a_rate_limit_stops_the_run_and_reports_a_leftover(self):
        result = run.run_engine("rate-limit")
        self.assertEqual("fail", result.report["run"]["result"])
        self.assertEqual("fail", result.phase_results()["S11"])
        self.assertIn("run --cleanup", json.dumps(result.report))

    def test_a_refused_edit_of_the_others_comment_is_a_recorded_fact_not_a_failure(self):
        result = run.run_engine("edit-refused")
        self.assertEqual("pass", result.results()["S8.4"])
        self.assertEqual("skip", result.results()["S8.5"])
        self.assertEqual("pass", result.report["run"]["result"])

    def test_an_organisation_as_owner_is_refused_before_anything_is_created(self):
        result = run.run_engine("owner-organisation", owner_type="Organization")
        self.assertEqual("fail", result.results()["S0.4"])
        self.assertEqual("skip", result.phase_results()["S1"])
        self.assertEqual([], [m for _, m, _ in result.world.fake.log if m != "GET"])
        self.assert_cleaned(result)

    def test_a_redirect_is_not_followed_and_nothing_is_written(self):
        result = run.run_engine("redirect")
        self.assertEqual("fail", result.report["run"]["result"])
        self.assertEqual([], [m for _, m, _ in result.world.fake.log if m != "GET"])

    def test_a_leftover_repository_refuses_the_run_before_it_creates_one(self):
        result = run.run_engine(setup=lambda w: w.fake.new_repo(h.OWNER, "e2e-zzzzzzzz"))
        self.assertEqual("fail", result.results()["S0.7"])
        self.assertEqual("skip", result.phase_results()["S1"])
        self.assertEqual([], [m for _, m, _ in result.world.fake.log if m != "GET"])
        self.assertEqual(["exampleowner/e2e-zzzzzzzz"], e2e_repos(result))

    def test_a_failure_of_each_repository_phase_skips_what_needs_it_and_cleans_up(self):
        cases = {"S1": ("POST", "/git/trees"), "S2": ("POST", "/generate"), "S4": ("PUT", "/collaborators/")}
        for phase, (method, fragment) in cases.items():
            with self.subTest(phase=phase):
                result = run.run_engine(setup=fail_requests((method, fragment, 500)))
                self.assertEqual("fail", result.phase_results()[phase])
                self.assert_dependents_skipped(result, {phase})
                self.assertEqual(1, result.report["run"]["exit_code"])
                self.assert_cleaned(result)

    def test_a_failure_of_each_script_or_git_step_skips_what_needs_it_and_cleans_up(self):
        cases = {"S5": "S5.init", "S6": "S6.ready", "S7": "S7.push", "S8": "S8.push", "S9": "S9.sync", "S10": "S10.pull"}
        for phase, sid in cases.items():
            with self.subTest(step=sid):
                result = run.run_engine(fail={sid: 2})
                self.assertEqual("fail", result.phase_results()[phase])
                self.assert_dependents_skipped(result, {phase})
                self.assertEqual("fail", result.report["run"]["result"])
                self.assert_cleaned(result)

    def test_a_script_that_exits_non_zero_where_the_design_expects_zero_is_a_failed_assertion(self):
        result = run.run_engine(fail={"S10.downgrade": 0}, facts={"S10.downgrade": {}})
        self.assertEqual("fail", result.results()["S10.4"])

    def test_a_wrong_fact_fails_the_assertion_that_reads_it(self):
        for sid, check, facts in (("S8.list", "S8.1", {"kept_roles": ["approver", "machine"]}), ("S9.sync", "S9.5", {"overwritten": ["x"]}),
                                  ("S10.check", "S10.1", {"up_to_date": False}), ("S5.dry-run", "S5.1", {"wrote_nothing": False})):
            with self.subTest(check=check):
                result = run.run_engine(facts={sid: facts})
                self.assertEqual("fail", result.results()[check])
                self.assert_cleaned(result)


def error_of(result, check):
    return next(c for p in result.report["phases"] for c in p["assertions"] if c["id"] == check).get("error")


class Review(unittest.TestCase):
    """Findings of the review of PR 91 on the engine."""

    def test_the_inline_comments_are_on_the_line_the_change_pr_added(self):
        result = run.run_engine()
        line = result.engine.state["edit_line"]
        self.assertGreater(line, 3)
        self.assertEqual("pass", result.phase_results()["S8"])

    def test_a_comment_on_a_line_outside_the_diff_is_refused_with_422_and_fails_the_phase(self):
        result = run.run_engine(facts={"S7.edit": {"line": 1}})
        self.assertEqual("fail", result.results()["S8.1"])
        self.assertIn(422, [c.status for c in result.client.calls if c.template.endswith("/reviews")])
        self.assertEqual("skip", result.phase_results()["S9"])

    def test_an_executor_that_reports_no_line_fails_s7(self):
        result = run.run_engine(facts={"S7.edit": {"line": None}})
        self.assertEqual("fail", result.phase_results()["S7"])

    def test_the_gate_as_the_template_writes_it_hides_the_finding_from_the_annotations(self):
        result = run.run_engine("real-gate-shape")
        self.assertEqual("pass", result.results()["S7.1"])
        self.assertEqual("fail", result.results()["S7.2"])
        self.assertEqual("skip", result.phase_results()["S8"])
        self.assertEqual("pass", result.phase_results()["S11"])

    def test_checks_are_matched_by_exact_name(self):
        runs = {"quality-gate-amd64": {"conclusion": "failure"}}
        self.assertIsNone(PullPhases.conclusion(runs, "quality-gate"))
        self.assertEqual("failure", PullPhases.conclusion(runs, "quality-gate-amd64"))

    def test_the_run_waits_until_both_workflows_have_reported(self):
        result = run.run_engine()
        self.assertEqual(3, result.engine.state["polls"]["S6.checks"])
        self.assertEqual("pass", result.results()["S6.1"])

    def test_a_partial_list_of_checks_is_not_a_result(self):
        sleeps = []
        result = run.run_engine("checks-never", sleeps=sleeps)
        self.assertEqual("fail", result.results()["S6.1"])
        self.assertIn("not ready within 5 polls", error_of(result, "S6.1"))
        self.assertEqual("skip", result.results()["S6.2"])
        self.assertEqual("pass", result.phase_results()["S11"])   # T-53: the cap fails the site, the dependent assertions are skip, S11 runs

    def test_a_malformed_body_is_a_failed_assertion_with_the_type_name_only(self):
        cases = {"S6": ("POST", "/pulls", 201, {"unexpected": 1}), "S1": ("POST", "/git/commits", 201, "text"), "S5": ("GET", "/rulesets", 200, [{"x": 1}])}
        for phase, case in cases.items():
            with self.subTest(phase=phase):
                result = run.run_engine(setup=fail_requests(case))
                self.assertEqual("fail", result.phase_results()[phase])
                self.assertEqual("pass", result.phase_results()["S11"])
                self.assertEqual([], e2e_repos(result))
                rep.validate(result.report)
                text = json.dumps(result.report)
                self.assertTrue(any(name in text for name in ("KeyError", "TypeError")))
                self.assertNotIn("unexpected", text)

    def test_a_refused_setting_is_unsupported_but_a_server_error_or_a_dropped_connection_fails_s3(self):
        for status, expected in ((403, "pass"), (422, "pass"), (404, "pass"), (500, "fail"), (503, "fail"), (0, "fail")):
            with self.subTest(status=status):
                result = run.run_engine(setup=fail_requests(("PUT", "/vulnerability-alerts", status)))
                self.assertEqual(expected, result.results()["S3.1"])

    def test_one_refused_write_does_not_hide_another_failed_write(self):
        result = run.run_engine(setup=fail_requests(("PUT", "/vulnerability-alerts", 403), ("PUT", "/automated-security-fixes", 500)))
        self.assertEqual("fail", result.results()["S3.1"])

    def test_s8_7_is_recorded_before_the_merge_and_a_failed_merge_is_noted(self):
        result = run.run_engine(setup=fail_requests(("PUT", "/pulls/2/merge", 405)))
        self.assertEqual("pass", result.results()["S8.7"])
        self.assertEqual("skip", result.phase_results()["S9"])
        self.assertEqual("fail", result.report["run"]["result"])
        self.assertIn("S8.merge: HTTP 405", result.report["facts"]["S8"]["stopped"])

    def test_s9_needs_the_review_round(self):
        self.assertEqual(("S6", "S8"), phases.BY_ID["S9"].needs)

    def test_a_failed_s5_3_fails_one_assertion_and_skips_the_rest(self):
        result = run.run_engine(facts={"S5.init": {"rulesets": {}}})
        self.assertEqual("fail", result.results()["S5.3"])
        self.assertEqual("skip", result.results()["S5.4"])

    def test_s9_1_and_s9_2_are_recorded_although_the_sync_failed(self):
        result = run.run_engine(fail={"S9.sync": 1})
        self.assertEqual(("pass", "pass"), (result.results()["S9.1"], result.results()["S9.2"]))
        self.assertEqual("fail", result.results()["S9.3"])
        self.assertEqual("skip", result.results()["S9.4"])

    def test_a_script_that_exits_non_zero_without_an_assertion_ends_the_step(self):
        for sid, phase in (("S6.tick", "S6"), ("S6.ready", "S6"), ("S6.body", "S6"), ("S7.body", "S7"), ("S9.ready", "S9")):
            with self.subTest(step=sid):
                result = run.run_engine(fail={sid: 3})
                self.assertEqual("fail", result.phase_results()[phase])
                self.assertIn(f"{sid}: exit 3", json.dumps(result.report))

    def test_the_override_entry_is_a_toml_string_whatever_the_scenario_holds(self):
        tricky = 'It has "quotes", a \\ backslash, and a\nnewline.'
        result = run.run_engine(scenario_edit=lambda sc: sc["violation"].update(override_reason=tricky))
        entry = tomllib.loads(result.executors.written[".template/overrides.toml"])["override"][0]
        self.assertEqual(tricky, entry["reason"])
        self.assertEqual(result.engine.scenario["violation"]["path"], entry["path"])

    def test_the_invitation_polls_are_the_real_counts(self):
        result = run.run_engine()
        facts = next(a for p in result.report["phases"] for a in p["assertions"] if a["id"] == "S4.1")["facts"]
        self.assertEqual({"machine", "approver"}, set(facts["polls"]))
        self.assertTrue(all(isinstance(n, int) and n >= 1 for n in facts["polls"].values()))


# T-52: the source of every assertion of design 15.7 after the call decisions of 17.4: the steps of the phase table that it reads (`S1.read.repo`),
# an echo (`echo:S1.tree`, the answer of that step's write), a script's facts (`script:S5.init`), a git operation (`git:S9.tag-read`), or the local
# files (`local`). A step that has left the table makes its assertion "without a source".
SOURCES = {
    "S0.1": ["local"], "S0.2": ["S0.user.owner", "S0.user.approver", "S0.user.machine"], "S0.3": ["S0.user.owner", "S0.user.approver", "S0.user.machine"],
    "S0.4": ["S0.user.owner"], "S0.5": ["S0.user.owner", "S0.user.approver", "S0.user.machine"],
    "S0.6": ["S0.rate.owner", "S0.rate.approver", "S0.rate.machine"], "S0.7": ["S0.leftovers", "S0.inv.approver", "S0.inv.machine"], "S0.8": ["S0.prod"],
    "S1.1": ["S1.read.repo"], "S1.2": ["echo:S1.tree", "local"], "S1.3": ["echo:S1.commit", "echo:S1.ref"], "S1.4": ["local"], "S1.5": ["echo:S1.tag"],
    "S1.6": ["S1.read.repo", "echo:S1.actions"],
    "S2.1": ["S2.poll", "S2.read.repo"], "S2.2": ["S2.poll"], "S2.3": ["S2.poll", "local"], "S2.4": ["S2.read.repo"],
    "S3.1": ["S3.read.repo", "S3.read.alerts", "S3.read.fixes", "S3.read.reporting", "S3.read.permissions", "S3.read.selected", "S3.read.workflow",
             "S3.read.fork", "S3.read.retention"],
    "S3.2": ["S3.read.repo", "S3.read.alerts", "S3.read.fixes", "S3.read.reporting", "S3.read.permissions", "S3.read.selected", "S3.read.workflow",
             "S3.read.fork", "S3.read.retention"],
    "S4.1": ["S4.list.machine", "S4.list.approver"], "S4.2": ["echo:S4.invite", "S4.list.machine", "S4.list.approver"],
    "S4.3": ["S4.accept.machine", "S4.accept.approver"], "S4.4": ["S4.visible.machine", "S4.visible.approver"],
    "S4.5": ["S4.visible.machine", "S4.visible.approver"],
    "S5.1": ["script:S5.dry-run"], "S5.2": ["script:S5.init"], "S5.3": ["script:S5.init"], "S5.4": ["echo:S5.create"], "S5.5": ["S5.read", "echo:S5.create"],
    "S5.6": ["S5.refused.ruleset"], "S5.7": ["S5.refused.tag"],
    "S6.1": ["S6.checks"], "S6.2": ["S6.checks"], "S6.3": ["S6.early-merge"], "S6.4": ["echo:S6.open", "S6.read.pr"], "S6.5": ["S6.approve"],
    "S6.6": ["S6.merge"], "S6.7": ["S6.tree"],
    "S7.1": ["S7.checks.first"], "S7.2": ["S7.annotations"], "S7.3": ["S7.checks.first"], "S7.4": ["S7.checks.second"],
    "S8.1": ["script:S8.list"], "S8.2": ["script:S8.list"], "S8.3": ["script:S8.list2"], "S8.4": ["S8.edit.other"], "S8.5": ["script:S8.list3"],
    "S8.6": ["script:S8.reply"], "S8.7": ["S8.graphql"],
    "S9.1": ["script:S9.check"], "S9.2": ["script:S9.dry-run"], "S9.3": ["script:S9.sync", "S9.read.pr"], "S9.4": ["S9.checks"],
    "S9.5": ["script:S9.sync"], "S9.6": ["S9.approve", "S9.merge"], "S9.7": ["git:S9.tag-read", "echo:S9.tag"],
    "S10.1": ["script:S10.check"], "S10.2": ["script:S10.dry-run"], "S10.3": ["git:S10.pull"], "S10.4": ["script:S10.downgrade"],
    "S11.1": ["S11.get.run", "S11.get.tpl", "S11.topics.run", "S11.topics.tpl", "S11.delete.run", "S11.delete.tpl"], "S11.2": ["S11.list.public"],
    "S11.3": ["S11.inv.approver", "S11.inv.machine"], "S11.4": ["S11.repos.approver", "S11.repos.machine"],
}


def without_source(sources, steps):
    """The assertion IDs of the table that have no source, or a source that names a step that is not in `steps` (a dropped call with no echo)."""
    missing = [cid for cid in phases.CHECKS if not sources.get(cid)]
    for cid, names in sources.items():
        for name in names:
            sid = name.split(":", 1)[1] if ":" in name else name
            if name != "local" and sid not in steps:
                missing.append(cid)
    return sorted(set(missing))


class CallDecisions(unittest.TestCase):
    """T-52 (design 17.4): every assertion keeps a source; the calls that moved are made by the role named there; S3 writes every group with no read
    before; the tree ids are compared with the one computed locally and only a mismatch makes the diagnostic read; S4.4 reads the `permissions` flags;
    the table rows carry only `meta` (test_e2e_phases)."""

    @classmethod
    def setUpClass(cls):
        cls.result = run.run_engine()
        cls.calls = [(c.role, c.method, c.template) for c in cls.result.client.calls]

    def made(self, role, method, template):
        return self.calls.count((role, method, template))

    def test_every_assertion_of_15_7_has_a_source_in_the_table_or_an_echo(self):
        self.assertEqual(sorted(SOURCES), sorted(phases.CHECKS))
        self.assertEqual([], without_source(SOURCES, phases.STEPS))

    def test_mutation_check_a_dropped_call_without_an_echo_fails_the_source_test(self):
        steps = {sid: step for sid, step in phases.STEPS.items() if sid != "S2.read.repo"}
        self.assertEqual(["S2.1", "S2.4"], without_source(SOURCES, steps))
        steps = {sid: step for sid, step in phases.STEPS.items() if sid != "S1.tree"}      # an echo needs the write that it echoes
        self.assertEqual(["S1.2"], without_source(SOURCES, steps))

    def test_every_assertion_is_evaluated_in_a_full_run(self):
        self.assertEqual({"S8.5": "pass"} | {c: "pass" for c in phases.CHECKS}, self.result.results())

    def test_the_moved_reads_are_made_by_the_role_of_the_design(self):
        self.assertEqual(2, self.made("approver", "GET", "/users/{owner}/repos"))            # C-2 in S0, C-18 in S11
        self.assertEqual(2, self.made("machine", "GET", "/repos/{owner}/{tpl}"))             # C-3 in S1 and C-17's 404 in S11
        self.assertEqual(2, self.made("machine", "GET", "/repos/{owner}/{run}"))             # S4.visible.machine and C-17's 404 in S11
        self.assertEqual(2, self.made("approver", "GET", "/repos/{owner}/{run}"))            # C-9 in S2 and S4.visible.approver
        self.assertEqual(2, self.made("approver", "GET", "/repos/{owner}/{run}/commits"))    # C-8: the poll answered 409 once and then 200
        owner_reads = [c for c in self.calls if c[0] == "owner" and c[1] == "GET"]
        for gone in ("/user/repos", "/repos/{owner}/{tpl}", "/repos/{owner}/{tpl}/commits", "/repos/{owner}/{tpl}/git/trees/{ref}",
                     "/repos/{owner}/{tpl}/git/ref/tags/{ref}", "/repos/{owner}/{run}/commits", "/repos/{owner}/{run}/git/trees/{ref}",
                     "/repos/{owner}/{run}/invitations", "/repos/{owner}/{run}/collaborators/{login}/permission", "/repos/{owner}/{run}/rulesets"):
            self.assertEqual([], [c for c in owner_reads if c[2] == gone], gone)

    def test_s3_writes_every_group_and_reads_only_after_the_writes(self):
        owner = [(m, p) for r, m, p in self.result.world.fake.log if r == "owner"]
        start = owner.index(("PUT", f"/repos/{h.OWNER}/{h.RUN_ID}/topics")) + 1      # after S2's last call
        end = next(i for i, (m, p) in enumerate(owner) if m == "PUT" and "/collaborators/" in p)   # before S4's first
        s3 = owner[start:end]
        writes = [i for i, (m, _) in enumerate(s3) if m != "GET"]
        reads = [i for i, (m, _) in enumerate(s3) if m == "GET"]
        self.assertEqual(9, len(writes))               # the repository PATCH and the eight PUTs
        self.assertGreater(min(reads), max(writes))    # no read before the last write: nothing is read to decide what to write
        self.assertEqual(9, len(reads))

    def test_the_tree_ids_match_and_make_no_diagnostic_read_in_a_clean_run(self):
        self.assertEqual(0, self.made("owner", "GET", "/repos/{owner}/{tpl}/git/trees/{ref}"))
        self.assertEqual(1, self.made("approver", "GET", "/repos/{owner}/{run}/git/trees/{ref}"))   # S6.tree only
        facts = next(a for p in self.result.report["phases"] for a in p["assertions"] if a["id"] == "S1.2")["facts"]
        self.assertIs(facts["tree_matches"], True)

    def test_a_tree_that_the_server_changed_fails_s1_2_after_one_diagnostic_read_inside_the_reserve(self):
        result = run.run_engine("alter-blob")
        self.assertEqual("fail", result.results()["S1.2"])
        calls = [(c.role, c.method, c.template) for c in result.client.calls]
        self.assertEqual(1, calls.count(("owner", "GET", "/repos/{owner}/{tpl}/git/trees/{ref}")))
        facts = next(a for p in result.report["phases"] for a in p["assertions"] if a["id"] == "S1.2")["facts"]
        self.assertEqual((facts["tree_matches"], facts["different"]), (False, 1))
        owner = next(r for r in plan.budget(non_text=1) if r.label == "owner")
        self.assertLessEqual(result.world.fake.counters("owner")["core"], owner.needed)

    def test_a_generated_repository_that_differs_fails_s2_3_after_one_diagnostic_read(self):
        result = run.run_engine("generate-differs")
        self.assertEqual("fail", result.results()["S2.3"])
        calls = [(c.role, c.method, c.template) for c in result.client.calls]
        self.assertEqual(1, calls.count(("approver", "GET", "/repos/{owner}/{run}/git/trees/{ref}")))   # the diagnostic read; the phases after S2 are skipped
        facts = next(a for p in result.report["phases"] for a in p["assertions"] if a["id"] == "S2.3")["facts"]
        self.assertIs(facts["tree_matches"], False)

    def test_s4_4_reads_the_permission_flags_of_the_invitees_own_repository(self):
        self.assertEqual("pass", self.result.results()["S4.4"])
        self.assertEqual(0, self.made("owner", "GET", "/repos/{owner}/{run}/collaborators/{login}/permission"))
        result = run.run_engine("approver-admin")      # an account that can administer the repository is not the write role
        self.assertEqual("fail", result.results()["S4.4"])
        self.assertEqual("pass", result.results()["S4.5"])

    def test_the_second_tag_and_the_first_are_read_from_their_echoes(self):
        self.assertEqual(0, self.made("owner", "GET", "/repos/{owner}/{tpl}/git/ref/tags/{ref}"))
        self.assertEqual("pass", self.result.results()["S9.7"])
        self.assertEqual("pass", self.result.results()["S1.5"])

    def test_cleanup_stays_verified_the_topic_is_read_before_every_deletion(self):
        log = [(m, p) for r, m, p in self.result.world.fake.log if r == "owner" and (m == "DELETE" or p.endswith("/topics")) and m != "PUT"]
        for name in (h.RUN_ID, f"{h.RUN_ID}-tpl"):
            at = [i for i, (m, p) in enumerate(log) if p.endswith(name + "/topics") or (m == "DELETE" and p.endswith(name))]
            self.assertEqual(["GET", "DELETE"], [log[i][0] for i in at], name)
        self.assertEqual(2, self.made("owner", "GET", "/repos/{owner}/{run}/topics") + self.made("owner", "GET", "/repos/{owner}/{tpl}/topics"))

    def test_the_machine_reads_the_two_404s_and_the_approver_the_public_list_in_s11(self):
        s11 = {"S11.get.run": ("machine", "GET", "/repos/{owner}/{run}"), "S11.get.tpl": ("machine", "GET", "/repos/{owner}/{tpl}"),
               "S11.list.public": ("approver", "GET", "/users/{owner}/repos")}
        for sid, key in s11.items():
            self.assertEqual(key, (phases.STEPS[sid].role, phases.STEPS[sid].method, phases.STEPS[sid].template), sid)
        self.assertEqual("pass", self.result.results()["S11.1"])


class Interrupt(unittest.TestCase):
    def test_an_interrupt_stops_the_phases_and_cleanup_still_runs(self):
        for sid in ("S6.commit", "S7.edit", "S9.sync", "S5.init"):
            with self.subTest(step=sid):
                result = run.run_engine(interrupt_at=sid)
                self.assertEqual(130, result.report["run"]["exit_code"])
                self.assertEqual("pass", result.phase_results()["S11"])
                self.assertEqual([], e2e_repos(result))

    def test_cleanup_twice_is_harmless(self):
        result = run.run_engine(cleanup_twice=True)
        self.assertEqual({"pass"}, set(result.second_cleanup.values()))
        self.assertEqual([], e2e_repos(result))


class Library(unittest.TestCase):
    FORBIDDEN = {"socket", "ssl", "http", "http.client", "urllib.request", "subprocess", "ftplib", "smtplib", "telnetlib", "asyncio", "multiprocessing"}

    # The library of plan row 11. The modules of row 12 (the wrapper, the broker, the executors) start processes, read the environment, and open
    # sockets by design; tests/operator/test_e2e_portability.py holds them to their own rules.
    ENGINE = ("e2e_engine", "e2e_engine_pr", "e2e_graphql", "e2e_guards", "e2e_phases", "e2e_plan", "e2e_policy", "e2e_preflight", "e2e_pseudo",
              "e2e_record", "e2e_report", "e2e_scenario", "e2e_table")

    def modules(self):
        return [LIB / f"{name}.py" for name in self.ENGINE]

    def all_modules(self):
        return sorted(LIB.glob("e2e_*.py"))

    def test_the_engine_modules_import_no_network_or_process_module(self):
        for path in self.modules():
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) and node.level == 0 else []
                for name in names:
                    self.assertNotIn(name, self.FORBIDDEN, path.name)
                    self.assertFalse(name.startswith(("http.", "urllib.request")), path.name)

    def test_the_engine_modules_read_no_environment_and_start_no_process(self):
        for path in self.modules():
            text = path.read_text(encoding="utf-8")
            for banned in ("os.environ", "os.system", "os.popen", "getenv", "Popen", "subprocess"):
                self.assertNotIn(banned, text, f"{path.name}: {banned}")

    def test_no_engine_module_is_an_entry_point(self):
        for path in self.modules():
            self.assertNotIn("__main__", path.read_text(encoding="utf-8"), path.name)

    def test_the_modules_name_no_login_id_or_address(self):
        prod = h.production()
        for path in self.all_modules():
            text = path.read_text(encoding="utf-8").lower()
            for login in (prod.approver_login, prod.machine_login):
                self.assertNotIn(login.lower(), text, path.name)


if __name__ == "__main__":
    unittest.main()
