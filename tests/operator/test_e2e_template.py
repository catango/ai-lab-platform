"""The template clone that the end-to-end run reads (CR-39 plan row 12): verified against the pin with local git commands only, then loaded."""
import pathlib
import shutil
import subprocess
import tempfile
import unittest

import helpers
from operator_lib import e2e_pins, e2e_template as tpl

FIXTURES = pathlib.Path(__file__).parent / "fixtures" / "e2e"
IDENT = ("-c", "user.name=fixture", "-c", "user.email=fixture" + helpers.AT + "example.invalid")
URL = "https://github.com/example-owner/example-template"


def git(directory, *args):
    return subprocess.run(["git", *IDENT, "-C", str(directory), *args], check=True, capture_output=True, text=True).stdout.strip()


class Clone(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        git(self.dir, "init", "-q", "-b", "main")
        (self.dir / "template-dev" / "e2e").mkdir(parents=True)
        shutil.copy(FIXTURES / "scenario.toml", self.dir / "template-dev" / "e2e" / "scenario.toml")
        shutil.copy(FIXTURES / "gh-grammar.toml", self.dir / "template-dev" / "e2e" / "gh-grammar.toml")
        (self.dir / "run.sh").write_text("#!/bin/sh\n")
        (self.dir / "run.sh").chmod(0o755)
        git(self.dir, "add", "-A")
        git(self.dir, "commit", "-q", "-m", "one")
        git(self.dir, "remote", "add", "origin", URL)
        git(self.dir, "update-ref", "refs/remotes/origin/main", "HEAD")
        git(self.dir, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        self.pins = e2e_pins.Pins("example-owner/example-template", git(self.dir, "rev-parse", "HEAD"), ("amd64",), "0" * 64)


class TheVerification(Clone):
    def test_a_clean_clone_at_the_pinned_commit_passes(self):
        tpl.verify(self.dir, self.pins)

    def refused(self, pins=None, text=None):
        with self.assertRaises(tpl.TemplateError) as raised:
            tpl.verify(self.dir, pins or self.pins)
        if text:
            self.assertIn(text, str(raised.exception))

    def test_each_departure_is_refused(self):
        self.refused(e2e_pins.Pins(self.pins.template_repo, "f" * 40, ("amd64",), "0" * 64), "pinned commit")
        self.refused(e2e_pins.Pins("example-owner/other", self.pins.template_commit, ("amd64",), "0" * 64), "origin")
        (self.dir / "stray").write_text("x")
        self.refused(text="local changes")
        (self.dir / "stray").unlink()
        (self.dir / "run.sh").write_text("changed")
        self.refused(text="local changes")
        git(self.dir, "checkout", "--", "run.sh")
        tpl.verify(self.dir, self.pins)

    def test_a_commit_that_is_not_in_the_default_branch_is_refused(self):
        git(self.dir, "update-ref", "-d", "refs/remotes/origin/main")
        git(self.dir, "update-ref", "refs/remotes/origin/other", "HEAD~0")
        git(self.dir, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/other")
        (self.dir / "later").write_text("x")
        git(self.dir, "add", "later")
        git(self.dir, "commit", "-q", "-m", "two")
        pins = e2e_pins.Pins(self.pins.template_repo, git(self.dir, "rev-parse", "HEAD"), ("amd64",), "0" * 64)
        self.refused(pins, "default branch")

    def test_a_missing_directory_or_a_directory_that_is_not_a_clone_is_refused(self):
        for path in (self.dir / "missing", pathlib.Path(tempfile.gettempdir()) / "e2e-test-not-a-clone-xyz"):
            with self.assertRaises(tpl.TemplateError):
                tpl.verify(path, self.pins)
        empty = tempfile.TemporaryDirectory()
        self.addCleanup(empty.cleanup)
        with self.assertRaises(tpl.TemplateError):
            tpl.verify(empty.name, self.pins)


class TheTree(Clone):
    def test_the_tree_holds_every_file_with_its_mode(self):
        scenario, read = tpl.load(self.dir)
        files = read()
        self.assertEqual("100755", files["run.sh"][0])
        self.assertEqual("100644", files["template-dev/e2e/scenario.toml"][0])
        self.assertIn("form", scenario)

    def test_a_link_a_changed_file_or_an_empty_tree_is_refused(self):
        (self.dir / "ln").symlink_to("run.sh")
        git(self.dir, "add", "ln")
        with self.assertRaises(tpl.TemplateError):
            tpl.tree(self.dir)
        git(self.dir, "rm", "-q", "-f", "ln")
        (self.dir / "run.sh").write_text("changed after the commit\n")
        git(self.dir, "add", "run.sh")
        (self.dir / "run.sh").write_text("different again\n")
        with self.assertRaises(tpl.TemplateError):
            tpl.tree(self.dir)

    def test_a_bad_scenario_is_refused(self):
        (self.dir / "template-dev" / "e2e" / "scenario.toml").write_text("schema_version = 99\n")
        with self.assertRaises(tpl.TemplateError):
            tpl.load(self.dir)


class TheGrammarComparison(Clone):
    def test_equal_grammars_pass_and_a_changed_one_is_refused(self):
        tpl.check_grammar(self.dir)
        path = self.dir / "template-dev" / "e2e" / "gh-grammar.toml"
        path.write_text(path.read_text() + '\n[[form]]\nid = "extra"\nargv = ["api", "{path}", "--paginate"]\n')
        with self.assertRaises(tpl.TemplateError):
            tpl.check_grammar(self.dir)
        path.unlink()
        with self.assertRaises(tpl.TemplateError):
            tpl.check_grammar(self.dir)


if __name__ == "__main__":
    unittest.main()
