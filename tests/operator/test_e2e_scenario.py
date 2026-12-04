import copy
import pathlib
import tomllib
import unittest

import helpers  # noqa: F401
from operator_lib import e2e_scenario as sc

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "e2e" / "scenario.toml"


def data():
    return tomllib.loads(FIXTURE.read_text(encoding="utf-8"))


def refused(mutate):
    d = data()
    mutate(d)
    with unittest.TestCase().assertRaises(sc.ScenarioError) as ctx:
        sc.validate(d)
    return str(ctx.exception)


class Loader(unittest.TestCase):
    def test_the_fixture_loads(self):
        scenario = sc.load(FIXTURE)
        self.assertEqual(scenario["copy"]["first_version"], "0.0.1")
        self.assertEqual(len(scenario["form"]), 11)

    def test_the_fixture_holds_no_identity(self):
        text = FIXTURE.read_text(encoding="utf-8")
        for needle in ("@" + "users.noreply", "ghp" + "_", "github" + "_pat_", "://"):
            self.assertNotIn(needle, text)

    def test_unreadable_files_are_refused(self):
        with self.assertRaises(sc.ScenarioError):
            sc.load(FIXTURE.parent / "missing.toml")

    def test_unknown_table_key_and_missing_key(self):
        self.assertIn("unknown key 'extra'", refused(lambda d: d.update(extra={})))
        self.assertIn("unknown key 'x'", refused(lambda d: d["copy"].update(x=1)))
        self.assertIn("missing key 'release'", refused(lambda d: d.pop("release")))
        self.assertIn("schema_version", refused(lambda d: d.update(schema_version=2)))

    def test_unknown_placeholder_and_stray_brace(self):
        self.assertIn("unknown placeholder {nope}", refused(lambda d: d["copy"]["edit"][1].update({"with": "* @{nope}"})))
        self.assertIn("unknown placeholder {pr}", refused(lambda d: d["copy"]["edit"][1].update({"with": "* @{pr}"})))
        self.assertIn("brace", refused(lambda d: d["violation"].update(add_line="a } b")))
        self.assertIn("unknown placeholder", refused(lambda d: d["form"][0]["args"].append("{owner}")))

    def test_unknown_edit_kind_and_role(self):
        self.assertIn("kind must be", refused(lambda d: d["copy"]["edit"][1].update(kind="delete-line")))
        self.assertIn("only for the second release", refused(lambda d: d["copy"]["edit"].append(
            {"path": "a", "kind": "append-line", "line": "x", "role": "overwritten"})))
        self.assertIn("role must be", refused(lambda d: d["release"]["edit"][1].update(role="seeded")))

    def test_cross_references(self):
        self.assertIn("no declared edit", refused(lambda d: d["copy"].update(identity_files=[".github/CODEOWNERS", "a/b", "config/project.yaml"])))
        self.assertIn("must be greater", refused(lambda d: d["release"].update(version="0.0.1")))
        self.assertIn("role overridden", refused(lambda d: d["violation"].update(path=".claude/rules/other.md")))
        self.assertIn("expected_sync.overwritten", refused(lambda d: d["expected_sync"].update(overwritten=[".claude/rules/bash.md"])))
        self.assertIn("expected_sync.overrides_honoured", refused(lambda d: d["expected_sync"].update(overrides_honoured=[])))
        self.assertIn("seeded_files_changed", refused(lambda d: d["expected_sync"].update(seeded_files_changed=["a"])))
        self.assertIn("manifest", refused(lambda d: d["copy"]["edit"].pop(0)))

    def test_forms_are_closed(self):
        self.assertIn("script must be one of", refused(lambda d: d["form"][0].update(script="rm")))
        self.assertIn("id must be unique", refused(lambda d: d["form"][1].update(id=d["form"][0]["id"])))
        self.assertIn("unknown key", refused(lambda d: d["form"][0].update(shell=True)))
        self.assertIn("relative path", refused(lambda d: d["violation"].update(path="../x")))
        self.assertIn("one line", refused(lambda d: d["violation"].update(add_line="a\nb")))

    def test_the_validator_does_not_change_its_input(self):
        d = data()
        before = copy.deepcopy(d)
        sc.validate(d)
        self.assertEqual(d, before)


VALUES = {"version": "0.0.1", "owner": "ownerx", "approver_login": "approverx", "approver_id": "4242", "machine_login": "machinex"}


class Edits(unittest.TestCase):
    def tree(self):
        return {
            ".template/manifest.toml": b'name = "t"\nversion = "0.1.0"\n',
            ".github/CODEOWNERS": b"* @someone\n",
            "config/project.yaml": (b'github:\n  owner: "o"\n  approver_login: "a"\n  approver_id: 1\n  machine_login: "m"\n'
                                    b'workflow:\n  design_repos:\n    - "x/y"\n'),
        }

    def test_copy_edits_apply_once_each(self):
        files = self.tree()
        changed = sc.apply_edits(files, sc.load(FIXTURE)["copy"]["edit"], VALUES)
        self.assertEqual(changed, [".github/CODEOWNERS", ".template/manifest.toml", "config/project.yaml"])
        self.assertIn(b'version = "0.0.1"', files[".template/manifest.toml"])
        self.assertIn(b'    - "ownerx/design-records"', files["config/project.yaml"])

    def test_refusals(self):
        edits = sc.load(FIXTURE)["copy"]["edit"]
        files = self.tree()
        del files[".github/CODEOWNERS"]
        with self.assertRaises(sc.ScenarioError):
            sc.apply_edits(files, edits, VALUES)
        files = self.tree()
        files["config/project.yaml"] += b'  owner: "again"\n'
        with self.assertRaises(sc.ScenarioError):  # the pattern matches two lines
            sc.apply_edits(files, edits, VALUES)
        files = self.tree()
        with self.assertRaises(sc.ScenarioError):  # a value with a line break
            sc.apply_edits(files, edits, dict(VALUES, owner="a\nb"))
        with self.assertRaises(sc.ScenarioError):  # a value that is no login
            sc.apply_edits(files, edits, dict(VALUES, owner='a"b'))
        files = self.tree()
        files[".template/manifest.toml"] = b'version = "0.0.1"\n'
        with self.assertRaises(sc.ScenarioError):  # an edit that changes nothing
            sc.apply_edits(files, edits[:1], VALUES)

    def test_release_append_needs_a_final_line_break(self):
        edit = [{"path": "a", "kind": "append-line", "line": "x", "role": "overwritten"}]
        files = {"a": b"one"}
        with self.assertRaises(sc.ScenarioError):
            sc.apply_edits(files, edit, VALUES)
        files = {"a": b"one\n"}
        sc.apply_edits(files, edit, VALUES)
        self.assertEqual(files["a"], b"one\nx\n")

    def test_forms_render_with_checked_values(self):
        scenario = sc.load(FIXTURE)
        form = sc.form_by_id(scenario, "init-dry-run")
        self.assertEqual(sc.render_form(form, {"config": "cfg.toml"}), ["--config", "cfg.toml", "--dry-run"])
        with self.assertRaises(sc.ScenarioError):
            sc.render_form(sc.form_by_id(scenario, "sync"), {"tag": "latest"})
        with self.assertRaises(sc.ScenarioError):
            sc.render_form(sc.form_by_id(scenario, "sync"), {})
        with self.assertRaises(sc.ScenarioError):
            sc.form_by_id(scenario, "nope")


if __name__ == "__main__":
    unittest.main()
