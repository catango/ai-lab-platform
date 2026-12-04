"""The parsers of what the real executors read from the template's scripts (CR-39 plan row 12): pure functions on invented outputs."""
import json
import unittest

import helpers  # noqa: F401
from operator_lib import e2e_exec_facts as facts

MANIFEST = '''[classes]
owned = ["README.md", "docs/**", "scripts/*.sh"]
seeded = [".template/state.toml"]
template-only = ["template-dev/", "scripts/initialize-project", "x/**/y.txt"]
'''


class TheManifestPatterns(unittest.TestCase):
    def test_the_pattern_syntax(self):
        template_only = facts.manifest_class(MANIFEST, "template-only")
        for path in ("template-dev/e2e/scenario.toml", "template-dev/a", "scripts/initialize-project", "x/y.txt", "x/a/b/y.txt"):
            self.assertTrue(facts.in_class(template_only, path), path)
        for path in ("template-dev", "scripts/initialize-project2", "x/y.txt.bak", "other/template-dev/a"):
            self.assertFalse(facts.in_class(template_only, path), path)
        owned = facts.manifest_class(MANIFEST, "owned")
        self.assertTrue(facts.in_class(owned, "scripts/a.sh"))
        self.assertFalse(facts.in_class(owned, "scripts/a/b.sh"))
        self.assertTrue(facts.in_class(owned, "docs/a/b/c.md"))
        self.assertEqual([], facts.manifest_class(MANIFEST, "unknown"))


class TheOutputParsers(unittest.TestCase):
    def test_removals_and_the_announced_count(self):
        out = "Would remove 2 template-only files:\n  remove template-dev/a\n  remove scripts/initialize-project\nWould write nothing else\n"
        self.assertEqual((["template-dev/a", "scripts/initialize-project"], 2), facts.parse_removals(out))
        self.assertEqual(([], None), facts.parse_removals("nothing"))

    def test_placeholders(self):
        files = {"a": b"x @@PROJECT_NAME@@ y", "b": b"@@ nope @@", "c": b"@@A@@ @@B@@", "d": b""}
        self.assertEqual(2, facts.count_placeholders(files))

    def test_the_ruleset_bodies(self):
        body = json.dumps({"name": "main-protection", "rules": [{"type": "deletion"}]}, indent=2)
        tag = json.dumps({"name": "release-tags", "rules": []}, indent=2)
        other = json.dumps({"name": "other"}, indent=2)
        out = "POST /repos/o/r/rulesets:\n" + "\n".join("   " + l for l in body.splitlines()) + "\n" \
              + "\n".join("   " + l for l in other.splitlines()) + "\n" + "\n".join("   " + l for l in tag.splitlines()) + "\n"
        found = facts.parse_rulesets(out)
        self.assertEqual({"main-protection", "release-tags"}, set(found))
        self.assertEqual({}, facts.parse_rulesets("nothing printed"))

    def test_threads_keep_the_role_that_the_text_names(self):
        line = json.dumps({"threads": [{"text": "A remark by the approver"}], "reviews": [{"text": "A summary by the approver"}, {"text": "no role"}],
                           "excluded": {"machine": 2, "edited": 1}})
        self.assertEqual((["approver", "approver", "unknown"], {"machine": 2, "edited": 1}), facts.parse_threads("noise\n" + line + "\n"))
        for bad in ("", "{not json", '{"excluded": 3}', "[1]"):
            self.assertIsNone(facts.parse_threads(bad), bad)

    def test_the_lag(self):
        self.assertEqual((2, False), facts.parse_lag("behind by 2 releases (v0.0.3)\nmore"))
        self.assertEqual((0, True), facts.parse_lag("up to date at v0.0.1"))
        self.assertEqual((None, None), facts.parse_lag(""))
        self.assertEqual((None, None), facts.parse_lag("something else"))

    def test_the_sync_plan_sections(self):
        out = ("Plan for v0.0.2:\nOverwritten (2):\n  .claude/rules/a.md\n  README.md\nOverrides honoured (1):\n  .github/CODEOWNERS\n"
               "Seeded files that changed (1):\n  config/project.yaml\n  and 3 more\nDone\n")
        self.assertEqual(([".claude/rules/a.md", "README.md"], [".github/CODEOWNERS"], ["config/project.yaml"]), facts.parse_sync_plan(out))
        self.assertEqual(([], [], []), facts.parse_sync_plan("nothing"))

    def test_the_state_file(self):
        self.assertEqual(("0.0.2", "a" * 40), facts.parse_state('version = "0.0.2"\ncommit = "' + "a" * 40 + '"\n'))
        self.assertEqual((None, None), facts.parse_state('version = "x"\ncommit = "short"\n'))


if __name__ == "__main__":
    unittest.main()
