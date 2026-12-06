import dataclasses
import os
import pathlib
import re
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import helpers  # noqa: F401
from operator_lib import e2e_graphql as graphql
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
        counted = [s for s in phases.all_rest() if s.counted and s.role != "anon" and s.template != "/graphql"]
        self.assertEqual(sum(total["calls"].values()), sum(s.times for s in counted))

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
        calls = re.search(r"calls per role: owner (\d+), approver (\d+), machine (\d+), anon (\d+); graphql queries of the machine (\d+)", text)
        self.assertEqual([int(n) for n in calls.groups()], [*(total["calls"].get(role, 0) for role in plan.table.ROLES), total["anon"], total["graphql"]])
        other = re.search(r"git operations: (\d+); template scripts: (\d+); assertions: (\d+)", text)
        self.assertEqual([int(n) for n in other.groups()], [total["git"], total["scripts"], total["assertions"]])
        self.assertNotIn("S0 needs", text)    # the line of the old rule (150 percent of the sum over all roles) is gone: the budget is per role
        self.assertIn("api budget per role", text)


def printed_budget(lines):
    """{label: {"phases": {phase: n}, "planned": n, "poll reserve": n, ...}} read from the budget lines of the output, not from the code."""
    rows = {}
    for line in lines:
        found = re.match(r"^  (owner|approver|machine core|machine graphql) \((?:calls|points)\): (.*)$", line)
        if found:
            parts = found.group(2).split("; ")
            phase_counts = {p.split()[0]: int(p.split()[1]) for p in parts[0].split(", ")}
            rows[found.group(1)] = {"phases": phase_counts, **{k: int(v) for k, v in (part.rsplit(" ", 1) for part in parts[1:])}}
    return rows


class Budget(unittest.TestCase):
    """T-50 (design 17.3): the dry run prints, per role, the planned calls per phase, the reserves, and `needed`; the figures are those of the phase
    table and the poll sites; the owner's S1 includes the non-text files of the clone; `GET /rate_limit` is counted for no role."""

    @classmethod
    def setUpClass(cls):
        cls.scenario = sc.load(FIXTURE)

    def lines(self, non_text=0):
        return plan.plan_lines(self.scenario, non_text)

    def independent(self, role, non_text=0):
        """(per phase, poll reserve, resend reserve) of a role's `core` calls, computed here from the steps of the phase table."""
        per_phase, poll = {}, 0
        for phase in phases.PHASES:
            calls = [s for s in phases.all_steps() if s[0] == phase.id and s[1].role == role and s[1].counted and s[1].template != "/graphql"]
            n = sum(step.times + (non_text if step.per_file else 0) for _, step in calls)
            if n:
                per_phase[phase.id] = n
            poll += sum(step.cap - step.times for _, step in calls if step.cap)
        return per_phase, poll, len(per_phase)

    def test_the_printed_figures_equal_the_phase_table_for_every_role(self):
        printed = printed_budget(self.lines(non_text=2))
        self.assertEqual(sorted(printed), ["approver", "machine core", "machine graphql", "owner"])
        for role, label in (("owner", "owner"), ("approver", "approver"), ("machine", "machine core")):
            per_phase, poll, resend = self.independent(role, non_text=2)
            row = printed[label]
            self.assertEqual(row["phases"], per_phase, label)
            self.assertEqual((row["planned"], row["poll reserve"], row["resend reserve"]), (sum(per_phase.values()), poll, resend), label)
            self.assertEqual(row["needed"], row["planned"] + row["poll reserve"] + row["resend reserve"], label)
            self.assertEqual(row["one preflight"], per_phase["S0"], label)
            self.assertEqual((row["total"], row["spare"]), (row["needed"] + row["preflight"] if "preflight" in row else row["needed"] + per_phase["S0"],
                                                          60 - row["needed"] - per_phase["S0"]), label)

    def test_the_budget_is_the_table_of_design_17_3(self):
        """The numbers of design 17.3 are the specification (decision A of the brief): a different count is a finding, not a table to adjust."""
        rows = {row.label: row for row in plan.budget()}
        self.assertEqual((rows["owner"].planned, rows["owner"].poll_reserve, rows["owner"].resend_reserve, rows["owner"].needed), (43, 0, 8, 51))
        self.assertEqual((rows["approver"].planned, rows["approver"].poll_reserve, rows["approver"].resend_reserve, rows["approver"].needed), (32, 10, 7, 49))
        self.assertEqual((rows["machine core"].planned, rows["machine core"].poll_reserve, rows["machine core"].resend_reserve,
                          rows["machine core"].needed), (37, 4, 10, 51))
        self.assertEqual(rows["owner"].per_phase, {"S0": 1, "S1": 8, "S2": 2, "S3": 18, "S4": 2, "S5": 4, "S9": 4, "S11": 4})
        self.assertEqual(rows["approver"].per_phase, {"S0": 3, "S2": 4, "S4": 4, "S6": 6, "S8": 7, "S9": 5, "S11": 3})
        self.assertEqual(rows["machine core"].per_phase, {"S0": 2, "S1": 1, "S4": 4, "S5": 2, "S6": 6, "S7": 6, "S8": 8, "S9": 3, "S10": 1, "S11": 4})

    def test_for_each_role_needed_plus_one_preflight_plus_five_is_at_most_the_limit_assumed(self):
        for row in plan.budget():
            self.assertLessEqual(row.needed + row.preflight + plan.FLOOR, row.limit_assumed, row.label)

    def test_mutation_check_a_raised_cap_or_an_added_call_breaks_the_floor(self):
        """The floor test above can fail: one poll site with a cap of 12 for the approver, or twelve calls more for the owner, break it."""
        steps = phases.all_steps()
        raised = [(pid, dataclasses.replace(s, cap=s.cap + 10) if s.sid == "S6.checks" else s) for pid, s in steps]
        extra = [(pid, dataclasses.replace(s, times=s.times + 12) if s.sid == "S3.patch" else s) for pid, s in steps]
        for mutated, label in ((raised, "approver"), (extra, "owner")):
            with mock.patch.object(phases, "all_steps", lambda mutated=mutated: mutated):
                row = next(r for r in plan.budget() if r.label == label)
            self.assertGreater(row.needed + row.preflight + plan.FLOOR, row.limit_assumed, label)

    def test_get_rate_limit_is_counted_for_no_role(self):
        steps = [s for s in phases.all_rest() if s.template == "/rate_limit"]
        self.assertEqual(sorted(s.role for s in steps), ["approver", "machine", "owner"])
        self.assertTrue(all(not s.counted for s in steps))
        row = next(r for r in plan.budget() if r.label == "owner")
        self.assertEqual(row.per_phase["S0"], 1)     # GET /user only
        self.assertEqual(plan.totals()["calls"]["owner"], row.planned)

    def test_the_owners_s1_includes_one_call_per_non_text_file_of_the_clone(self):
        for count in (0, 1, 4):
            owner = next(r for r in plan.budget(count) if r.label == "owner")
            self.assertEqual((owner.per_phase["S1"], owner.planned), (8 + count, 43 + count))
            self.assertIn(f"the owner's S1 includes {count} call(s) for files of the template clone that are not text", "\n".join(self.lines(count)))
        self.assertEqual(printed_budget(self.lines(4))["owner"]["phases"]["S1"], 12)

    def test_the_machines_graphql_documents_are_costed_from_their_own_text(self):
        text = "\n".join(self.lines())
        for step in (s for s in phases.all_rest() if s.template == "/graphql"):
            document = getattr(graphql, step.document)
            self.assertIn(f"{step.sid} {step.document}: {graphql.cost(document)} point(s) x {step.times}", text)
        points = {s.document: graphql.cost(getattr(graphql, s.document)) for s in phases.all_rest() if s.template == "/graphql"}
        self.assertEqual(points, {"TEMPLATE_READY": 1, "TEMPLATE_THREADS": 26, "TEMPLATE_REPLY": 1, "THREADS": 11})

    def test_the_cost_formula_changes_with_the_text(self):
        """Not a table of numbers: the same document with other page sizes costs another amount, and a document with no connection costs one."""
        small = "query { repository { pullRequest { reviewThreads(first: 50) { nodes { comments(first: 50) { nodes { id } } } } } } }"
        large = small.replace("first: 50", "first: 100")
        self.assertEqual((graphql.cost(small), graphql.cost(large)), (1, 2))     # 1 + 50 requests is 1 point; 1 + 100 requests is 2
        deep = "query { r { a(first: 50) { b(first: 50) { c(first: 20) { id } } } } }"
        self.assertEqual(graphql.cost(deep), 26)     # 1 + 50 + 2500 requests, divided by 100, rounded up
        self.assertEqual(graphql.cost("mutation($id: ID!) { markPullRequestReadyForReview(input: {pullRequestId: $id}) { pullRequest { isDraft } } }"), 1)

    def test_a_machine_graphql_row_has_its_own_limit_of_5000_points_and_no_reserve(self):
        row = next(r for r in plan.budget() if r.label == "machine graphql")
        self.assertEqual((row.limit_assumed, row.poll_reserve, row.resend_reserve), (5000, 0, 0))
        self.assertEqual(row.needed, sum(s.times * graphql.cost(getattr(graphql, s.document)) for s in phases.all_rest() if s.template == "/graphql"))

    def test_the_poll_sites_are_those_of_rl_2_with_s7_as_two_sites_and_the_reserve_is_cap_minus_planned(self):
        sites = {(s.sid, s.role): (s.times, s.cap) for s, _ in plan.poll_sites()}
        self.assertEqual(sites, {("S2.poll", "approver"): (3, 5), ("S4.list.approver", "approver"): (2, 4), ("S6.checks", "approver"): (3, 5),
                                 ("S8.checks", "approver"): (3, 5), ("S9.checks", "approver"): (3, 5), ("S4.list.machine", "machine"): (2, 4),
                                 ("S7.checks.first", "machine"): (2, 3), ("S7.checks.second", "machine"): (2, 3)})
        delays = {s.sid: s.delays for s, _ in plan.poll_sites()}
        self.assertEqual(delays["S2.poll"], (2, 4, 8, 16, 32))
        self.assertEqual(delays["S4.list.machine"], (2, 4, 8, 16))
        self.assertEqual(delays["S8.checks"], (30, 60, 90, 120, 180))
        self.assertEqual(delays["S7.checks.second"], (40, 80, 160))
        for step, _ in plan.poll_sites():
            self.assertEqual(len(step.delays), step.cap, step.sid)
        reserve = {r.label: r.poll_reserve for r in plan.budget()}
        self.assertEqual((reserve["owner"], reserve["approver"], reserve["machine core"]), (0, 10, 4))
        text = "\n".join(self.lines())
        self.assertIn("S7.checks.first machine: planned 2, cap 3, delays 40 80 160", text)
        self.assertIn("S2.poll approver: planned 3, cap 5, delays 2 4 8 16 32", text)


if __name__ == "__main__":
    unittest.main()
