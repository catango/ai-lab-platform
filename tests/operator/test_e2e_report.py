import copy
import json
import os
import pathlib
import tempfile
import unittest

import e2e_helpers as h
from operator_lib import e2e_phases as phases
from operator_lib import e2e_pseudo as pseudo
from operator_lib import e2e_report as rep

SECRETS = [h.OWNER, h.APPROVER, h.MACHINE, *map(str, h.IDS.values()), *h.TOKENS.values(), h.TOKEN_SHAPED]


class Schema(unittest.TestCase):
    def test_a_complete_report_validates_and_holds_every_field_of_15_8(self):
        report = h.fake_report()
        rep.validate(report)
        self.assertEqual(report["schema"], "e2e-report/1")
        self.assertEqual(list(report), ["schema", "run", "tool", "actors", "phases", "facts"])
        self.assertEqual(set(report["run"]), set(rep.RUN_KEYS))
        self.assertEqual([p["id"] for p in report["phases"]], [p.id for p in phases.PHASES])
        self.assertEqual(sum(len(p["assertions"]) for p in report["phases"]), len(phases.CHECKS))
        self.assertEqual(report["run"]["result"], "pass")
        self.assertEqual(set(report["actors"]["owner"]), {"pseudonym", "token_type", "scopes"})

    def refused(self, mutate):
        report = h.fake_report()
        mutate(report)
        with self.assertRaises(rep.ReportError):
            rep.validate(report)

    def test_the_schema_is_closed(self):
        self.refused(lambda r: r.update(extra=1))
        self.refused(lambda r: r["run"].update(extra=1))
        self.refused(lambda r: r.pop("facts"))
        self.refused(lambda r: r["phases"].pop())
        self.refused(lambda r: r["phases"][2]["assertions"].pop())
        self.refused(lambda r: r["phases"][2]["assertions"][0].update(result="maybe"))
        self.refused(lambda r: r["phases"][2]["assertions"][0].update(extra=1))
        self.refused(lambda r: r["actors"]["owner"].update(pseudonym="a-login"))
        self.refused(lambda r: r["run"].update(id="not-a-run"))
        self.refused(lambda r: r["phases"][0]["assertions"][0]["facts"].update(text="é"))
        self.refused(lambda r: r["phases"][0]["assertions"][0]["facts"].update(text="x" * 201))
        self.refused(lambda r: r["phases"][0]["assertions"][0].update(text="another text"))

    def test_the_recorder_refuses_an_assertion_that_the_table_does_not_hold(self):
        with self.assertRaises(rep.ReportError):
            rep.Recorder(h.identities(), h.RUN_ID).record("S99.1", "pass")

    def test_an_assertion_that_was_not_reached_is_a_skip(self):
        rec = rep.Recorder(h.identities(), h.RUN_ID)
        report = rec.build(mode="apply", exit_code=1, tool={k: None for k in rep.TOOL_KEYS},
                           actors={r: {"pseudonym": r, "token_type": "x", "scopes": "unknown"} for r in ("owner", "approver", "machine")})
        self.assertTrue(all(a["result"] == "skip" for p in report["phases"] for a in p["assertions"]))
        self.assertEqual(report["run"]["result"], "fail")


class Result(unittest.TestCase):
    def result(self, overrides):
        return h.fake_report(overrides=overrides)["run"]["result"]

    def test_pass_needs_every_assertion_and_a_verified_cleanup(self):
        self.assertEqual(self.result({}), "pass")
        self.assertEqual(self.result({"S6.3": "fail"}), "fail")
        self.assertEqual(self.result({"S7.1": "skip"}), "fail")
        self.assertEqual(self.result({"S11.1": "fail"}), "fail")

    def test_a_refused_edit_is_the_one_skip_that_passes(self):
        self.assertEqual(self.result({"S8.5": "skip"}), "pass")

    def test_the_summary_holds_counts_and_yes_or_no(self):
        report = h.fake_report(overrides={"S6.3": "fail"})
        text = "\n".join(rep.summary_lines(report))
        self.assertIn("S6 Init PR: fail 6/7", text)
        self.assertIn("(failed: S6.3)", text)
        self.assertIn("cleanup: verified yes", text)
        self.assertIn("result=fail", text)
        self.assertIn(f"assertions: {len(phases.CHECKS) - 1} of {len(phases.CHECKS)} passed, 1 failed, 0 skipped", text)


class Pseudonymisation(unittest.TestCase):
    def test_every_identity_becomes_a_pseudonym(self):
        ids = h.identities()
        text = pseudo.clean_text(f"{h.OWNER} {h.APPROVER.upper()} {h.MACHINE}/{h.RUN_ID}-tpl {h.RUN_ID} id {h.IDS['approver']} "
                                 f"{h.production().machine_login} {h.production().machine_id}", ids)
        self.assertEqual(text, "owner approver machine/<tpl> <run-repo> id <id:approver> <production> <id:production>")

    def test_addresses_tokens_controls_and_length(self):
        ids = h.identities()
        text = pseudo.clean_text("a@" + "b.example" + " " + ".".join(["192", "0", "2", "9"]) + f" {h.TOKEN_SHAPED} {h.TOKENS['machine']}\x1b[0m\né", ids)
        self.assertNotIn("@", text)
        self.assertIn("<ip>", text)
        self.assertEqual(text.count("<token>"), 2)
        self.assertTrue(text.isascii() and "\n" not in text and "\x1b" not in text)
        self.assertEqual(len(pseudo.clean_text("x" * 500, ids)), 200)

    def test_a_longer_login_is_not_cut_inside_a_word(self):
        ids = h.identities()
        self.assertEqual(pseudo.clean_text(f"{h.OWNER}-bot and {h.OWNER}x", ids), f"{h.OWNER}-bot and {h.OWNER}x")

    def test_values_are_cleaned_in_depth(self):
        cleaned = pseudo.clean_value({h.OWNER: [h.MACHINE, {"k": h.APPROVER}], "n": 5, "b": True}, h.identities())
        self.assertEqual(cleaned, {"owner": ["machine", {"k": "approver"}], "n": 5, "b": True})

    def test_the_repr_of_the_identities_holds_nothing(self):
        self.assertNotIn(h.OWNER, repr(h.identities()))


class Leak(unittest.TestCase):
    def test_a_fake_run_with_known_secrets_in_free_text_leaks_none(self):
        report = h.fake_report()
        with tempfile.TemporaryDirectory() as tmp:
            run_dir, withheld, _ = rep.write_run(tmp, report, h.identities())
            self.assertFalse(withheld)
            text = "".join(pathlib.Path(run_dir, name).read_text() for name in ("report.json", "summary.txt"))
        for secret in SECRETS + [h.production().approver_login, str(h.production().approver_id)]:
            self.assertNotIn(secret, text)
        self.assertIn("<run-repo>", text)

    def test_a_doctored_report_is_refused_and_counts_only_are_written(self):
        for where, mutate in {
            "a fact": lambda r: r["phases"][0]["assertions"][0]["facts"].update(note=f"x {h.OWNER} y"),
            "a tool field": lambda r: r["tool"].update(os=f"{h.IDS['machine']}"),
            "a phase fact": lambda r: r["facts"].update(S1={"t": h.TOKEN_SHAPED}),
            "an error": lambda r: r["phases"][0]["assertions"][0].update(error=h.TOKENS["owner"], result="fail"),
        }.items():
            with self.subTest(where=where):
                report = h.fake_report()
                mutate(report)
                with tempfile.TemporaryDirectory() as tmp:
                    run_dir, withheld, _ = rep.write_run(tmp, report, h.identities(), record_text="would be the record\n")
                    self.assertTrue(withheld)
                    written = json.loads(pathlib.Path(run_dir, "report.json").read_text())
                    self.assertEqual(set(written), {"schema", "withheld", "result", "counts"})
                    summary = pathlib.Path(run_dir, "summary.txt").read_text()
                    self.assertIn("report refused: leak check", summary)
                    self.assertEqual(sorted(os.listdir(run_dir)), ["report.json", "summary.txt"], "no record is written either")
                    for secret in SECRETS:
                        self.assertNotIn(secret, summary + json.dumps(written))

    def test_the_leak_check_counts_and_never_names(self):
        self.assertEqual(pseudo.leak_count(f"{h.OWNER} {h.IDS['owner']}", h.identities()), 2)
        self.assertEqual(pseudo.leak_count("nothing here", h.identities()), 0)


class Files(unittest.TestCase):
    def test_modes_and_no_other_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.chmod(tmp, 0o755)
            run_dir, _, digest = rep.write_run(tmp, h.fake_report(), h.identities(), record_text="record\n")
            self.assertEqual(rep.mode_of(run_dir), 0o700)
            self.assertEqual(rep.mode_of(os.path.dirname(run_dir)), 0o700)
            self.assertEqual(sorted(os.listdir(run_dir)), ["record.md", "report.json", "summary.txt"])
            for name in os.listdir(run_dir):
                self.assertEqual(rep.mode_of(os.path.join(run_dir, name)), 0o600)
            self.assertEqual(len(digest), 64)

    def test_a_second_write_does_not_overwrite_and_a_link_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            rep.write_run(tmp, h.fake_report(), h.identities())
            with self.assertRaises(FileExistsError):
                rep.write_run(tmp, h.fake_report(), h.identities())
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as other:
            os.symlink(other, os.path.join(tmp, "e2e"))
            with self.assertRaises(rep.ReportError):
                rep.write_run(tmp, h.fake_report(), h.identities())
            self.assertEqual(os.listdir(other), [])

    def test_an_invalid_report_is_not_written(self):
        report = copy.deepcopy(h.fake_report())
        report["extra"] = 1
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(rep.ReportError):
            rep.write_run(tmp, report, h.identities())
        self.assertEqual(os.listdir(tmp) if os.path.isdir(tmp) else [], [])


if __name__ == "__main__":
    unittest.main()
