import os
import pathlib
import re
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import helpers  # noqa: F401
from operator_lib import e2e_phases as phases
from operator_lib import e2e_plan as plan
from operator_lib import e2e_scenario as sc

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "e2e" / "scenario.toml"


def without_link_block(lines):
    """The printed lines minus the block that starts at the `token links` heading (the heading and the indented lines under it), found in the
    output itself and not by asking the printer for its lines."""
    start = next(i for i, line in enumerate(lines) if line.startswith("token links"))
    end = next(i for i in range(start + 1, len(lines)) if not lines[i].startswith("  "))
    return lines[:start] + lines[end:]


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
        # the only addresses are in the block of new-token links (its content is checked in class Links)
        self.assertEqual([line for line in without_link_block(self.lines) if "://" in line], [])
        self.assertNotIn("ai-lab-" + "infrastructure", self.text)

    def test_a_scenario_that_is_not_valid_is_refused(self):
        with self.assertRaises(sc.ScenarioError):
            plan.render({"schema_version": 1})


class Links(unittest.TestCase):
    """The new-token links of the dry run: one per classic token, the scopes of the printed union, and nothing else in the address."""

    PRINTED = re.compile(r"^  (TE-[OAM]) (\w+) \(classic[^)]*\): (.+)$")

    @classmethod
    def setUpClass(cls):
        cls.scenario = sc.load(FIXTURE)
        cls.lines = plan.plan_lines(cls.scenario)

    def block(self, heading):
        start = next(i for i, line in enumerate(self.lines) if line.startswith(heading))
        end = next(i for i in range(start + 1, len(self.lines)) if not self.lines[i].startswith("  "))
        return self.lines[start + 1:end]

    def printed_union(self):
        """{token label: scope list} as the permission block of the output prints it (not from the code that builds it)."""
        union = {}
        for line in self.block("permissions per token"):
            found = self.PRINTED.match(line)
            if found:
                union[found.group(1)] = found.group(3).split(", ")
        return union

    def links(self):
        links = {}
        for line in self.block("token links"):
            found = self.PRINTED.match(line)
            if found:
                links[found.group(1)] = found.group(3)
        return links

    def scope_differences(self):
        """The labels whose link's `scopes` parameter differs from the union printed above it (both read from the lines)."""
        union, links = self.printed_union(), self.links()
        self.assertEqual(sorted(union), ["TE-A", "TE-M", "TE-O"])
        self.assertEqual(sorted(links), sorted(union))
        return [label for label, link in links.items()
                if parse_qs(urlsplit(link).query, strict_parsing=True)["scopes"] != [",".join(union[label])]]

    def test_a_link_is_printed_for_te_a_te_m_and_the_classic_te_o_with_the_scopes_of_the_printed_union(self):
        self.assertEqual(self.scope_differences(), [])
        self.assertEqual(self.printed_union()["TE-A"], ["public_repo"])   # the union is read, not empty

    def test_mutation_check_the_comparison_fails_for_a_link_that_has_its_own_list(self):
        """A link built from a second list (here `repo` for everyone) is caught by the same comparison, so the test above can fail."""
        with mock.patch.object(plan, "token_link", lambda role, scopes: f"{plan.CLASSIC_TOKEN_PAGE}?scopes=repo&description=e2e-{plan.TOKENS[role]}"):
            self.lines = plan.plan_lines(self.scenario)
        self.assertEqual(sorted(self.scope_differences()), ["TE-A", "TE-M", "TE-O"])

    def test_a_link_holds_only_the_fixed_host_the_scopes_and_the_description(self):
        for label, link in self.links().items():
            parts = urlsplit(link)
            self.assertEqual((parts.scheme, parts.netloc, parts.path, parts.fragment, parts.username, parts.port), ("https", "github.com", "/settings/tokens/new", "", None, None))
            query = parse_qs(parts.query, strict_parsing=True)
            self.assertEqual(sorted(query), ["description", "scopes"])
            self.assertEqual(query["description"], [f"e2e-{label}"])
            self.assertRegex(query["scopes"][0], r"^[a-z_]+(,[a-z_]+)*$")

    def test_no_fine_grained_link_is_printed(self):
        text = "\n".join(self.block("token links"))
        self.assertNotIn("personal-access-tokens", text)
        self.assertEqual(len(self.links()), 3)

    def test_the_permission_lines_are_unchanged_and_the_links_follow_them_before_the_closing_line(self):
        permissions = plan.permission_lines()
        start = self.lines.index(permissions[0])
        self.assertEqual(self.lines[start:start + len(permissions)], permissions)
        self.assertEqual(self.lines[start + len(permissions)], plan.link_lines()[0])
        self.assertEqual(self.lines[-1], plan.CLOSING)
        self.assertEqual(self.lines[start + len(permissions):-1], plan.link_lines())

    def test_two_dry_runs_print_the_same_links_whatever_the_environment(self):
        first = plan.render(self.scenario)
        with mock.patch.dict(os.environ, {"GITHUB_USER": "someone-else", "USER": "someone-else", "HOME": "/nonexistent"}):
            second = plan.render(sc.load(FIXTURE))
        self.assertEqual(first, second)
        self.assertEqual(plan.link_lines(), plan.link_lines())

    def test_the_rest_of_the_output_is_what_it_was_before_the_links(self):
        """Without the link block the output ends with the permission block and the closing line, as before, and the totals that it prints are
        the totals of the plan."""
        rest = without_link_block(self.lines)
        permissions = plan.permission_lines()
        self.assertEqual(rest[-len(permissions) - 1:], [*permissions, plan.CLOSING])
        self.assertLess(len(rest), len(self.lines))
        text = "\n".join(rest)
        total = plan.totals()
        calls = re.search(r"calls per role: owner (\d+), approver (\d+), machine (\d+), anon (\d+)", text)
        self.assertEqual([int(n) for n in calls.groups()], [total["calls"].get(role, 0) for role in (*plan.table.ROLES, "anon")])
        other = re.search(r"git operations: (\d+); template scripts: (\d+); assertions: (\d+)", text)
        self.assertEqual([int(n) for n in other.groups()], [total["git"], total["scripts"], total["assertions"]])
        budget = re.search(r"expected API budget: (\d+) authenticated calls .*; S0 needs (\d+)", text)
        self.assertEqual([int(n) for n in budget.groups()], [total["budget"], plan.api_budget()])


if __name__ == "__main__":
    unittest.main()
