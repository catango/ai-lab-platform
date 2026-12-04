import ast
import pathlib
import unittest

import e2e_helpers as h
from operator_lib import e2e_phases as phases
from operator_lib import e2e_plan as plan
from operator_lib import e2e_record as rec
from operator_lib import e2e_scenario as sc
from operator_lib import e2e_table as table

LIB = pathlib.Path(__file__).resolve().parents[2] / "scripts" / "operator" / "lib" / "operator_lib"
DIGEST = "c" * 64


def render(report=None, ids=None):
    return rec.render(report or h.fake_report(), DIGEST, ids or h.identities())


class Content(unittest.TestCase):
    def test_a_passing_run(self):
        record = render()
        self.assertEqual((record.status, record.withheld_values), ("written", 0))
        lines = record.text.splitlines()
        self.assertEqual(lines[0], "E2E record (e2e-record/1)")
        self.assertIn("result: pass", lines)
        self.assertIn("run: " + h.RUN_ID, lines)
        self.assertIn("platform release tag: v1.2.3", lines)
        self.assertIn("platform commit: " + "a" * 40, lines)
        self.assertIn("template pinned commit: " + "b" * 40, lines)
        self.assertIn("phases: 12 of 12 passed", lines)
        self.assertIn(f"assertions: {len(phases.CHECKS)} of {len(phases.CHECKS)} passed, 0 failed, 0 skipped", lines)
        self.assertIn("cleanup verified: yes", lines)
        self.assertIn("failed assertions: none", lines)
        self.assertIn("report sha256: " + DIGEST, lines)
        self.assertTrue(any(line.startswith("S6 Init PR | pass | 7/7 | ") for line in lines))

    def test_a_failed_run_lists_failed_assertions_by_id_only(self):
        record = render(h.fake_report(overrides={"S6.3": "fail", "S7.1": "fail", "S11.2": "fail"}))
        self.assertIn("result: fail", record.text)
        self.assertIn("failed assertions: S6.3, S7.1, S11.2", record.text)
        self.assertIn("cleanup verified: no", record.text)
        self.assertNotIn(phases.CHECKS["S6.3"].text, record.text)

    def test_free_text_fields_with_logins_ids_addresses_and_a_token_do_not_reach_the_record(self):
        # the fake report's facts, errors, and phase facts hold all of them (see e2e_helpers.fake_report); the typed fields do not
        report = h.fake_report(overrides={"S6.3": "fail"}, free_text=True)
        text = render(report).text
        self.assertTrue(text)
        for secret in (h.OWNER, h.APPROVER, h.MACHINE, str(h.IDS["owner"]), h.TOKEN_SHAPED, ".".join(["192", "0", "2", "7"]), "@", "x@y"):
            self.assertNotIn(secret, text)
        self.assertNotIn("note", text)

    def test_the_record_is_ascii_and_small(self):
        text = render().text
        self.assertTrue(text.isascii())
        self.assertLess(len(text.encode()), rec.MAX_BYTES)

    def test_the_unsupported_keys_are_names_only(self):
        report = h.fake_report()
        report["facts"]["S3"] = {"unsupported": ["settings.has_wiki", "security.secret_scanning", "free text with a space"]}
        text = render(report)
        self.assertIn("unsupported keys (names only): <withheld>, security.secret_scanning, settings.has_wiki", text.text)
        self.assertEqual(text.withheld_values, 1)


class Closed(unittest.TestCase):
    def test_a_value_outside_a_closed_set_becomes_withheld_and_the_summary_says_so(self):
        for field, value in (("platform_tag", "latest; rm -rf"), ("platform_commit", "main"), ("template_commit", "b" * 39)):
            with self.subTest(field=field):
                report = h.fake_report()
                report["tool"][field] = value
                record = render(report)
                self.assertEqual(record.status, "written")
                self.assertEqual(record.withheld_values, 1)
                self.assertIn(rec.WITHHELD, record.text)
                self.assertEqual(rec.summary_note(record), "record written (1 values withheld)")

    def test_the_digest_is_a_digest(self):
        record = rec.render(h.fake_report(), "not a digest", h.identities())
        self.assertIn("report sha256: <withheld>", record.text)


class Leak(unittest.TestCase):
    def test_a_value_that_the_leak_check_finds_withholds_the_whole_record(self):
        ids = h.identities(ids={"owner": h.fake_report()["run"]["duration_s"] and int(h.fake_report()["run"]["duration_s"])})
        record = render(ids=ids)
        self.assertEqual((record.text, record.status), ("", "record withheld"))
        self.assertEqual(rec.summary_note(record), "record withheld")

    def test_a_record_over_6_kib_is_withheld(self):
        report = h.fake_report()
        report["facts"]["S3"] = {"unsupported": [f"settings.{'k' * 50}{n:03d}" for n in range(200)]}
        self.assertEqual(render(report).status, "record withheld")

    def test_an_invalid_report_is_refused(self):
        report = h.fake_report()
        report["extra"] = 1
        with self.assertRaises(ValueError):
            render(report)


class NothingPosts(unittest.TestCase):
    """T-49: no code path of the engine posts the record. The dry run lists no such call and the code has none."""

    NETWORK = {"urllib", "http", "socket", "ssl", "ftplib", "smtplib", "subprocess", "os.system"}
    POSTING = {"e2e_policy", "github", "httpclient", "process"}

    def imports(self, name):
        tree = ast.parse((LIB / f"{name}.py").read_text())
        found = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                found |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                found |= {(node.module or "").split(".")[0]} | {a.name for a in node.names}
        return found

    def test_the_record_report_and_pseudonym_modules_have_no_network_or_client_code(self):
        for name in ("e2e_record", "e2e_report", "e2e_pseudo"):
            with self.subTest(module=name):
                found = self.imports(name)
                self.assertEqual(found & self.NETWORK, set())
                self.assertEqual(found & self.POSTING, set())

    def test_no_table_entry_writes_to_an_issue_or_to_any_repository_but_the_runs(self):
        for rule in table.RULES:
            self.assertNotIn("/issues", rule.template)
            if rule.template.startswith("/repos/"):
                self.assertTrue(rule.template.startswith(("/repos/{owner}/{run}", "/repos/{owner}/{tpl}")))
        writes = [r for r in table.RULES if r.method != "GET" and not r.template.startswith("/repos/")]
        self.assertEqual(sorted(r.template for r in writes), ["/graphql", "/user/repos", "/user/repository_invitations/{id}", "/user/repository_invitations/{id}"])

    def test_no_engine_module_names_an_issue_comment_endpoint(self):
        for path in sorted(LIB.glob("e2e_*.py")):
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    self.assertNotIn("/issues", node.value, path.name)

    def test_the_dry_run_lists_no_issue_call(self):
        text = plan.render(sc.load(pathlib.Path(__file__).parent / "fixtures" / "e2e" / "scenario.toml"))
        self.assertNotIn("issues", text)
        self.assertFalse([s for s in phases.all_rest() if "issues" in s.template])


if __name__ == "__main__":
    unittest.main()
