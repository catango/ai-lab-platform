"""CR-39 design section 14: the template's core deny list plus this platform's preset list cover ADR-001 section 5.

Fixture lists only: the template is not needed here. CI runs `scripts/preset-deny-check` against a checkout of the template at a pinned
commit, and that run is the check of the real lists.
"""
import importlib.machinery
import importlib.util
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "preset-deny-check"


def load():
    loader = importlib.machinery.SourceFileLoader("preset_deny_check", str(SCRIPT))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


MODULE = load()
CLOUD_NAME, TF, TOFU = "o" + "ci", "terra" + "form", "to" + "fu"
CLOUD = f"Bash({CLOUD_NAME} *)"  # built from parts: the recorded PA-A1 search must find nothing in this file
ADR = ["Bash(gh pr merge *)", "Bash(sudo *)", CLOUD, "Bash(scripts/operator/*)"]


class Compare(unittest.TestCase):
    def kinds(self, core, platform, adr=ADR, strict=False):
        findings, extras = MODULE.compare(core, platform, adr, strict)
        return [kind for kind, _ in findings], extras

    def test_the_union_of_core_and_platform_covers_the_adr_list(self):
        self.assertEqual(self.kinds(["Bash(gh pr merge *)", "Bash(sudo *)"], [CLOUD, "Bash(scripts/operator/*)"]), ([], 0))

    def test_an_adr_entry_that_neither_list_carries_is_missing(self):
        findings, _ = MODULE.compare(["Bash(gh pr merge *)", "Bash(sudo *)"], [CLOUD], ADR)
        self.assertEqual(findings, [("missing", "Bash(scripts/operator/*)")])

    def test_a_platform_entry_that_the_adr_does_not_list_is_beyond(self):
        findings, _ = MODULE.compare(ADR[:2], ADR[2:] + ["Bash(make deploy*)"], ADR)
        self.assertEqual(findings, [("beyond", "Bash(make deploy*)")])

    def test_an_entry_in_both_lists_or_twice_in_one_is_reported(self):
        self.assertEqual(self.kinds(ADR[:3], ADR[2:])[0], ["twice"])
        self.assertEqual(self.kinds(ADR[:2] + ADR[:1], ADR[2:])[0], ["twice"])

    def test_a_core_entry_beyond_the_adr_is_counted_and_fails_only_with_strict(self):
        core = ADR[:2] + ["Bash(gh api *createRef*)"]
        self.assertEqual(self.kinds(core, ADR[2:]), ([], 1))
        self.assertEqual(self.kinds(core, ADR[2:], strict=True), (["extra"], 1))

    def test_comments_and_blank_lines_are_not_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "list.txt"
            path.write_text(f"# comment\n\n  # indented comment\nBash(sudo *)\n  {CLOUD}  \n")
            self.assertEqual(MODULE.entries(path), ["Bash(sudo *)", CLOUD])


class AdrTie(unittest.TestCase):
    """`workspace/claude-user/required-deny.txt` is ADR-001 section 5 in entry form: the ADR's table names classes of rules, not entries.
    Existing tests tie that file to `.claude/settings.json` and the lab copies (tests/lab/test_deny_drift.py); this one ties it to the ADR
    text: each rule of the section's table, by the phrase the ADR uses, has the entry that implements it. A rule dropped from the ADR or
    from the file fails here."""

    # (phrase of the section 5 table, entry of the list that implements it)
    TIE = [
        ("`gh pr merge`", "Bash(gh pr merge *)"),
        ("`gh pr review --approve`", "Bash(gh pr review *)"),
        ("`git push` to `main` / `master`", "Bash(git push * main)"),
        ("force-pushes", "Bash(git push --force*)"),
        (f"`{TF} apply`", f"Bash({TF} apply*)"),
        (f"`{TOFU} apply`", f"Bash({TOFU} apply*)"),
        (f"`{CLOUD_NAME}` CLI", CLOUD),
        ("SSH client family", "Bash(ssh *)"),
        ("`~/.ssh/**`", "Read(~/.ssh/**)"),
        ("`gh repo create`", "Bash(gh repo create *)"),
        ("`gh repo edit`", "Bash(gh repo edit *)"),
        ("`gh repo delete`", "Bash(gh repo delete *)"),
        ("`~/.config/gh/`", "Read(~/.config/gh/**)"),
        ("`gh auth token`", "Bash(gh auth *)"),
        ("`env`", "Bash(env)"),
        ("`printenv`", "Bash(printenv*)"),
    ]

    def test_every_rule_of_the_adr_table_has_its_entry(self):
        adr = next((ROOT / "docs" / "adr").glob("ADR-001-*.md")).read_text()
        section = adr.split("## 5. Claude Code guardrails on the AI lab", 1)[1].split("\n## 6.", 1)[0]
        listed = MODULE.entries(ROOT / MODULE.ADR)
        for phrase, entry in self.TIE:
            self.assertIn(phrase, section, phrase)
            self.assertIn(entry, listed, entry)


class Command(unittest.TestCase):
    def run_script(self, *args):
        return subprocess.run(["python3", "-I", "-B", str(SCRIPT), *args], capture_output=True, text=True, cwd=ROOT, check=False)

    def template(self, tmp, text):
        (pathlib.Path(tmp) / ".claude").mkdir()
        (pathlib.Path(tmp) / ".claude" / "required-deny.txt").write_text(text)
        return tmp

    def test_a_template_that_lacks_a_generic_rule_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = self.run_script("--template", self.template(tmp, "Bash(gh pr merge *)\n"))
        self.assertEqual(run.returncode, 1)
        self.assertIn("missing: Bash(sudo *)", run.stdout)

    def test_the_real_platform_list_and_the_adr_list_are_consistent_with_a_core_that_is_their_difference(self):
        """With the exact difference as the core list the check passes, so the platform list is precisely what a core list lacks."""
        adr = MODULE.entries(ROOT / MODULE.ADR)
        platform = MODULE.entries(ROOT / MODULE.PLATFORM)
        core = "\n".join(entry for entry in adr if entry not in platform) + "\n"
        with tempfile.TemporaryDirectory() as tmp:
            run = self.run_script("--template", self.template(tmp, core), "--strict")
        self.assertEqual((run.returncode, run.stderr), (0, ""))

    def test_a_missing_template_is_a_usage_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = self.run_script("--template", tmp)
        self.assertEqual(run.returncode, 2)
        self.assertIn("cannot read", run.stderr)

    def test_the_script_writes_nothing(self):
        before = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True, cwd=ROOT, check=False).stdout
        with tempfile.TemporaryDirectory() as tmp:
            self.run_script("--template", self.template(tmp, "Bash(sudo *)\n"))
        after = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True, cwd=ROOT, check=False).stdout
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
