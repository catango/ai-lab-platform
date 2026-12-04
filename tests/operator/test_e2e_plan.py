import pathlib
import unittest

import helpers  # noqa: F401
from operator_lib import e2e_phases as phases
from operator_lib import e2e_plan as plan
from operator_lib import e2e_scenario as sc

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "e2e" / "scenario.toml"


class Plan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scenario = sc.load(FIXTURE)
        cls.lines = plan.plan_lines(cls.scenario)
        cls.text = "\n".join(cls.lines)

    def test_it_ends_with_the_closing_line_and_is_deterministic(self):
        self.assertEqual(self.lines[-1], "dry run: nothing was called and nothing was written. Run again with --apply.")
        self.assertEqual(plan.render(self.scenario), plan.render(sc.load(FIXTURE)))

    def test_every_rest_call_is_listed_with_role_method_and_template(self):
        for step in phases.all_rest():
            phase = step.sid.split(".")[0]
            self.assertTrue(any(line.lstrip().startswith(f"would: {phase} {step.role} {step.method} {plan.show_template(step.template)}")
                                or line.lstrip().startswith(f"via broker: {phase} {step.role} {step.method} {plan.show_template(step.template)}")
                                for line in self.lines), step.sid)

    def test_every_git_operation_script_guard_and_assertion_is_listed(self):
        for step in phases.git_ops():
            self.assertIn(step.text, self.text)
        for script in phases.scripts():
            form = sc.form_by_id(self.scenario, script.form)
            self.assertIn(f"script {form['script']} {plan.show_args(form)}", self.text)
        for phase in phases.PHASES:
            self.assertIn(f"phase {phase.id} {phase.name}", self.text)
            for guard in phase.guards:
                self.assertIn(f"guard {guard}:", self.text)
        for check in phases.CHECKS.values():
            self.assertIn(f"assert {check.id}: {check.text}", self.text)

    def test_the_example_line_of_the_design(self):
        self.assertIn("would: S2 owner POST /repos/<owner>/<tpl>/generate", self.text)

    def test_totals_and_the_permission_union(self):
        self.assertIn("assertions: 65", self.text)
        self.assertIn("TE-O owner (fine-grained): Actions read and write, Administration read and write", self.text)
        self.assertIn("TE-A approver (classic): public_repo", self.text)
        self.assertIn("TE-M machine (classic): public_repo, workflow", self.text)
        total = plan.totals()
        self.assertEqual(sum(total["calls"].values()), sum(s.times for s in phases.all_rest()))
        self.assertGreater(plan.api_budget(), total["budget"])

    def test_the_downgrade_text_says_where_it_runs(self):
        self.assertIn("same-version", self.text)
        self.assertIn("see S10", self.text)

    def test_only_placeholders_for_repositories_and_no_identity(self):
        for line in self.lines:
            if "/repos/" in line:
                self.assertRegex(line, r"/repos/<owner>/(<run-repo>|<tpl>)")
        self.assertNotIn("://", self.text)
        self.assertNotIn("ai-lab-" + "infrastructure", self.text)

    def test_a_scenario_that_is_not_valid_is_refused(self):
        with self.assertRaises(sc.ScenarioError):
            plan.render({"schema_version": 1})


if __name__ == "__main__":
    unittest.main()
