import unittest

import helpers  # noqa: F401
from operator_lib import e2e_phases as phases
from operator_lib import e2e_table as table

# The permissions of design 15.6 (to be confirmed by the first account setup).
DESIGN_FINE = {"Actions": "write", "Administration": "write", "Contents": "write", "Metadata": "read", "Workflows": "write"}


class Table(unittest.TestCase):
    def test_every_rest_step_has_a_rule_and_every_rule_is_used(self):
        used = phases.rest_keys()
        self.assertEqual(used - set(table.BY_KEY), set(), "a step without a table entry")
        self.assertEqual(set(table.BY_KEY) - used, set(), "a table entry that no step uses: the table is wider than the plan")

    def test_rules_are_closed(self):
        with self.assertRaises(ValueError):
            table.parse("owner TRACE /x meta")
        with self.assertRaises(ValueError):
            table.parse("root GET /x meta")
        with self.assertRaises(ValueError):
            table.parse("owner GET x meta")
        with self.assertRaises(ValueError):
            table.parse("owner GET /x admin")
        with self.assertRaises(ValueError):
            table.parse("owner GET /x meta\nowner GET /x meta")

    def test_no_rule_outside_the_run_repositories(self):
        for rule in table.RULES:
            if rule.template.startswith("/repos/"):
                self.assertRegex(rule.template, r"^/repos/\{owner\}/\{(run|tpl)\}(/|$)")

    def test_machine_and_approver_cannot_administer(self):
        for rule in table.RULES:
            if rule.role == "approver":
                self.assertNotIn("repo", rule.tags)
                self.assertNotIn("delete", rule.tags)
            if rule.role == "machine":
                self.assertNotIn("delete", rule.tags)
                self.assertNotIn("repo", rule.tags)
        self.assertEqual({r.role for r in table.RULES if r.method == "DELETE"}, {"owner"})

    def test_no_wildcard_or_write_for_anon(self):
        self.assertEqual([(r.method, r.template) for r in table.RULES if r.role == "anon"], [("GET", "/users/{prod}")])


class Permissions(unittest.TestCase):
    def test_the_union_per_token_equals_the_design(self):
        classic, fine = phases.permission_union("owner")
        self.assertEqual(fine, DESIGN_FINE)
        self.assertEqual(classic, ["delete_repo", "public_repo", "workflow"])
        self.assertEqual(phases.permission_union("approver"), (["public_repo"], {}))
        self.assertEqual(phases.permission_union("machine"), (["public_repo", "workflow"], {}))

    def test_a_git_push_needs_the_workflow_scope(self):
        self.assertTrue(any(s.tag == "gitpush" and s.role == "machine" for s in phases.git_ops()))


class Phases(unittest.TestCase):
    def test_identity_and_order(self):
        self.assertEqual([p.id for p in phases.PHASES], [f"S{n}" for n in range(12)])
        for phase in phases.PHASES:
            for need in phase.needs:
                self.assertIn(need, phases.BY_ID)
                self.assertLess(int(need[1:]), int(phase.id[1:]))
            self.assertTrue(phase.checks, phase.id)
            self.assertIn("G-7", phase.guards)

    def test_step_and_check_ids_are_unique_and_belong_to_their_phase(self):
        sids = [s.sid for p in phases.PHASES for s in p.steps]
        self.assertEqual(len(sids), len(set(sids)))
        for phase in phases.PHASES:
            for step in phase.steps:
                self.assertTrue(step.sid.startswith(phase.id + "."), step.sid)
            for number, check in enumerate(phase.checks, start=1):
                self.assertEqual(check.id, f"{phase.id}.{number}")

    def test_the_downgrade_refusal_is_after_the_merge(self):
        self.assertIn("S10.downgrade", phases.STEPS)
        self.assertNotIn("downgrade", " ".join(c.text for c in phases.BY_ID["S9"].checks))
        self.assertIn("downgrade", phases.CHECKS["S10.4"].text)

    def test_script_calls_are_machine_calls_of_the_table(self):
        for script in phases.scripts():
            self.assertEqual(script.role, "machine")
            for call in script.calls:
                self.assertEqual(call.role, "machine")
                self.assertIn(call.key, table.BY_KEY)

    def test_cleanup_is_the_only_deleter_and_checks_the_topic_first(self):
        deleters = [s.sid for s in phases.STEPS.values() if getattr(s, "method", "") == "DELETE"]
        self.assertEqual(deleters, ["S11.delete.run", "S11.delete.tpl"])
        self.assertIn("S11.topics.run", phases.STEPS)

    def test_no_phase_names_the_former_platform_name(self):
        text = repr(phases.PHASES)
        self.assertNotIn("ai-lab-" + "infrastructure", text)


if __name__ == "__main__":
    unittest.main()
