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
        made = {(c.role, c.method, c.template) for c in self.result.client.calls}
        self.assertEqual(set(), phases.rest_keys() - made)

    def test_the_fake_saw_exactly_the_calls_the_client_recorded(self):
        self.assertEqual(len(self.result.client.calls), len(self.result.world.fake.log))
        roles = [(c.role, c.method) for c in self.result.client.calls]
        self.assertEqual(roles, [(r, m) for r, m, _ in self.result.world.fake.log])

    def test_the_run_stays_inside_the_budget_of_the_plan(self):
        self.assertLessEqual(len(self.result.client.calls) - sum(c.role == "anon" for c in self.result.client.calls), plan.api_budget())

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
        result = run.run_engine(polls=2)
        self.assertEqual("fail", result.results()["S6.1"])
        self.assertIn("did not happen in time", error_of(result, "S6.1"))
        self.assertEqual("skip", result.results()["S6.2"])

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
