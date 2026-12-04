"""The engine of the end-to-end run against the fake GitHub (CR-39 plan row 11, T-23 engine part): the plan and the run agree both ways, a
failure of any phase leaves S11 running and the repositories removed, the behaviour switches of the fake give the results the design expects,
an interrupt cleans up, and the engine library holds no entry point and no network or process module."""
import ast
import json
import pathlib
import unittest

import e2e_helpers as h
import e2e_run as run
from operator_lib import e2e_phases as phases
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

    def modules(self):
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

    def test_there_is_no_entry_point_in_this_row(self):
        operator = run.ROOT / "scripts" / "operator"
        self.assertEqual([], [p.name for p in operator.iterdir() if p.name == "e2e" or p.name.startswith("e2e.")])
        for path in self.modules():
            self.assertNotIn("__main__", path.read_text(encoding="utf-8"), path.name)

    def test_the_engine_modules_name_no_login_id_or_address(self):
        prod = h.production()
        for path in self.modules():
            text = path.read_text(encoding="utf-8").lower()
            for login in (prod.approver_login, prod.machine_login):
                self.assertNotIn(login.lower(), text, path.name)


if __name__ == "__main__":
    unittest.main()
