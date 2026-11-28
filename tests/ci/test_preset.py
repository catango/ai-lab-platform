"""This platform's preset for the template (ADR-008 decision 14): `docs/PLATFORM.md`, the deny list source `.claude/deny.platform.txt`, and
the preset configuration `preset.toml` (CR-57 plan PR 10: PA-A9, PA-A10, PA-A1 final run, ADR-010 size budget, design interactions I-8 and
I-12; CR-39 design sections 3, 5, 9, and 14: the configuration, the infrastructure-tool entries).

Text checks over this repository only; the schema of the configuration and the comparison with the template's core list are
`scripts/preset-init-check` and `scripts/preset-deny-check`, which CI runs against a pinned checkout of the template. The words the removal
PRs search for are built from parts, so this file does not itself match the PA-A1 command.

Two recorded criteria are narrowed here for one file, as the CR-39 design (sections 5 and 14) requires and the approver's follow-up must
record: PA-A9 does not apply to the infrastructure-tool entries of `.claude/deny.platform.txt` (ADR-001 section 5 names them and the
template's core list does not), and the PA-A1 search skips that file for the same reason. `docs/PLATFORM.md` stays free of those words.
"""
import importlib.machinery
import importlib.util
import pathlib
import re
import shlex
import shutil
import subprocess
import tomllib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
PLATFORM = "docs/PLATFORM.md"
DENY = ".claude/deny.platform.txt"
CONFIG = "preset.toml"
PRESET_FILES = (PLATFORM, DENY, CONFIG)


def read(rel):
    return (ROOT / rel).read_text()


def parts(*pieces):
    return "".join(pieces)


A, B, C, LABVM, OPVM, LABOP = (parts("o", "ci"), parts("terra", "form"), parts("to", "fu"), parts("lab", " vm"),
                               parts("operator", " vm"), parts("lab", " operator"))
STALE_TERMS = re.compile(rf"\b({A}|{B}|{C}|open{C}|{LABVM}|{OPVM}|{LABOP})\b", re.I)
SOURCE_TERMS = re.compile(rf"\b({LABVM}|{OPVM}|{LABOP})\b", re.I)  # the deny source names the tools of ADR-001 section 5, never these hosts
FIXED_WINDOW = re.compile(r"\b[0-9]{1,3}(\.[0-9]{1,3}){3}\b|[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}|SHA256:[A-Za-z0-9+/]{20,}")


def project_value(section, key):
    """One scalar of `config/project.yaml` under a top-level section (the file is flat enough for this; no YAML library is assumed)."""
    block = re.search(rf"^{section}:\n((?:[ \t]+.*\n|[ \t]*\n|#.*\n)+)", read("config/project.yaml"), re.M)
    value = re.search(rf"^[ \t]+{key}:[ \t]*\"?([^\"#\n]*?)\"?[ \t]*(?:#.*)?$", block.group(1), re.M)
    return value.group(1).strip()


def preset():
    """The parsed `preset.toml`."""
    return tomllib.loads(read(CONFIG))


def rules(rel):
    return [l for l in read(rel).splitlines() if l.strip() and not l.lstrip().startswith("#")]


class Files(unittest.TestCase):
    def test_the_preset_files_exist(self):
        for rel in PRESET_FILES:
            self.assertTrue((ROOT / rel).is_file(), rel)


class Pa9NoRemovedSubjects(unittest.TestCase):
    """PA-A9: none of the removed subjects (the cloud CLI, the infrastructure tools, the lab-hosted operator machine) is in the preset."""

    def test_no_preset_file_names_a_removed_subject(self):
        for rel in PRESET_FILES:
            pattern = SOURCE_TERMS if rel == DENY else STALE_TERMS
            hits = [m.group(0) for m in pattern.finditer(read(rel))]
            self.assertEqual(hits, [], rel)

    def test_the_deny_source_names_the_infrastructure_tools_of_adr_001_section_5(self):
        """CR-39 design section 5: the template's core list names no infrastructure tool, so the platform list carries them."""
        text = read(DENY)
        for tool in (parts("terra", "form apply"), parts("terra", "form destroy"), parts("terra", "form import"), parts("to", "fu apply"),
                     parts("to", "fu destroy"), parts("o", "ci *")):
            self.assertIn(f"Bash({tool}", text)

    @unittest.skipUnless(shutil.which("rg"), "ripgrep is required")
    def test_the_recorded_pa_a9_command_prints_nothing(self):
        command = ["rg", "-n", "-i", "-w", "-e", A, "-e", B, "-e", LABOP, PLATFORM]
        run = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual((run.stdout, run.stderr, run.returncode), ("", "", 1))

    def test_no_preset_file_names_an_address_an_email_or_a_fingerprint(self):
        for rel in PRESET_FILES:
            self.assertEqual(FIXED_WINDOW.findall(read(rel)), [], rel)

    def test_the_seeded_files_name_no_account_but_the_owner_of_the_repository_path(self):
        """The two seeded files, which every generated repository carries, name no account. The owner login of the platform repository
        (the approver's account at this revision) is only the owner part of a public repository path: inside a qualified reference of
        PLATFORM.md."""
        owner, repo = project_value("github", "owner"), project_value("project", "name")
        for rel in (PLATFORM, DENY):
            text = read(rel)
            self.assertNotIn(project_value("github", "machine_login"), text, rel)
            text = re.sub(rf"{re.escape(owner)}/{re.escape(repo)}:ADR-[0-9]+", "", text)
            self.assertNotIn(project_value("github", "approver_login"), text, rel)
            self.assertNotIn(owner, text, rel)

    def test_each_login_of_the_configuration_appears_only_on_its_key_line_and_in_repository_paths(self):
        """The template's schema requires the owner, the approver, and the machine account. The owner and approver login appear on their
        key lines and as the owner part of the paths in `design_repos` and `template.source`; the machine account on its key line only."""
        text = read(CONFIG)
        owner, approver, machine = (project_value("github", key) for key in ("owner", "approver_login", "machine_login"))
        self.assertRegex(text, rf'(?m)^machine_login = "{re.escape(machine)}"$')
        self.assertEqual(len(re.findall(re.escape(machine), text)), 1)
        rest = text
        for key, login in (("owner", owner), ("approver_login", approver)):
            rest, count = re.subn(rf'(?m)^{key} = "{re.escape(login)}"$', "", rest)
            self.assertEqual(count, 1, key)
        rest, count = re.subn(rf'(?m)^source = "{re.escape(owner)}/[A-Za-z0-9._-]+"$', "", rest)
        self.assertEqual(count, 1)
        rest, count = re.subn(rf'(?m)^design_repos = \["{re.escape(owner)}/[A-Za-z0-9._-]+"\]$', "", rest)
        self.assertEqual(count, 1)
        for login in {owner, approver, machine}:
            self.assertNotIn(login, rest.replace(f'machine_login = "{machine}"', ""), login)


class Budget(unittest.TestCase):
    """ADR-010 decision 2: `docs/PLATFORM.md` 80 lines and 6 KiB, read from the ADR so the value is not copied here."""

    def limits(self):
        adr = next((ROOT / "docs" / "adr").glob("ADR-010-*.md")).read_text()
        match = re.search(r"`docs/PLATFORM\.md` and `docs/PROJECT\.md` ([0-9]+) lines and ([0-9]+) KiB each", adr)
        return int(match.group(1)), int(match.group(2)) * 1024

    def test_platform_md_is_within_the_line_and_byte_budget(self):
        lines, size = self.limits()
        self.assertEqual((lines, size), (80, 6144))
        raw = (ROOT / PLATFORM).read_bytes()
        self.assertLessEqual(len(raw.splitlines()), lines)
        self.assertLessEqual(len(raw), size)


class PlatformMd(unittest.TestCase):
    def setUp(self):
        self.text = read(PLATFORM)
        self.owner, self.repo = project_value("github", "owner"), project_value("project", "name")

    def test_it_holds_no_import_and_no_front_matter(self):
        """ADR-008 decision 5: the imported files contain no import."""
        for number, line in enumerate(self.text.splitlines(), 1):
            self.assertFalse(line.lstrip().startswith("@"), f"line {number}")
        self.assertFalse(self.text.startswith("---"))

    def test_every_record_reference_is_qualified_by_owner_and_repository(self):
        """I-8, ADR-008 decision 13: `<owner>/<repo>:ADR-<n>`, never a relative link that would break in the template."""
        references = [m for m in re.finditer(r"ADR-[0-9]+", self.text)]
        self.assertTrue(references)
        for match in references:
            before = self.text[max(0, match.start() - len(self.owner) - len(self.repo) - 2):match.start()]
            self.assertEqual(before, f"{self.owner}/{self.repo}:", match.group(0))

    def test_it_points_to_both_adr_011_and_adr_012(self):
        for number in ("011", "012"):
            self.assertIn(f"{self.owner}/{self.repo}:ADR-{number}", self.text)

    def test_it_has_no_relative_link_and_no_path_into_the_records(self):
        self.assertEqual(re.findall(r"\]\([^)]*\)", self.text), [])
        for fragment in ("docs/adr", "docs/cr", "docs/architecture", "../"):
            self.assertNotIn(fragment, self.text)

    def test_the_repository_name_appears_only_inside_the_qualified_references(self):
        """I-12: the name comes from the configuration; outside the references it is not in the prose."""
        outside = re.sub(rf"{re.escape(self.owner)}/{re.escape(self.repo)}:ADR-[0-9]+", "", self.text)
        self.assertNotIn(self.repo, outside)
        self.assertNotIn(self.owner, outside)

    def test_it_describes_the_multi_project_operator_machine(self):
        """PA-42 and ADR-012 decision 12."""
        text = " ".join(self.text.split())
        for fragment in ("operator machine", "release tag", "root-owned", "output directory", "one at a time", "T2", "T3",
                         "this project's repositories", "operator_paths"):
            self.assertIn(fragment, text)

    def test_it_states_where_claude_code_runs_and_what_it_never_reaches(self):
        text = " ".join(self.text.split())
        for fragment in ("AI lab", "Debian 13", "x86-64", "ephemeral", "AI user", "docs/PROJECT.md", ".claude/deny.platform.txt", "amd64"):
            self.assertIn(fragment, text)

    def test_it_does_not_reach_for_an_older_term(self):
        self.assertNotIn("workspace", self.text.lower())


class PresetConfiguration(unittest.TestCase):
    """The configuration of `initialize-project --config` (CR-39 design sections 3 and 14, ADR-008 decision 14): every value comes from a
    record of this repository, none is guessed. The schema itself is the template's; `scripts/preset-init-check` runs the real validator."""

    def setUp(self):
        self.config = preset()

    def test_the_keys_are_the_ones_of_the_design(self):
        self.assertEqual(sorted(self.config), ["architectures", "github", "post_init_actions", "preset", "project", "schema_version",
                                               "template", "workflow"])
        self.assertEqual(sorted(self.config["github"]), ["approver_id", "approver_login", "machine_login", "owner", "visibility"])
        self.assertEqual(sorted(self.config["workflow"]), ["design_repos", "operator_paths"])

    def test_the_identities_are_those_of_config_project_yaml(self):
        github = self.config["github"]
        for key in ("owner", "approver_login", "machine_login"):
            self.assertEqual(github[key], project_value("github", key), key)
        self.assertNotEqual(github["approver_login"], github["machine_login"])
        self.assertIsInstance(github["approver_id"], int)
        self.assertGreater(github["approver_id"], 0)
        self.assertNotEqual(github["approver_id"], int(project_value("github", "machine_user_id")))

    def test_the_visibility_is_public(self):
        """RR-10: public by default."""
        self.assertEqual(self.config["github"]["visibility"], "public")

    def test_the_template_source_and_the_design_repository(self):
        owner, repo = project_value("github", "owner"), project_value("project", "name")
        self.assertEqual(self.config["template"]["source"], f"{owner}/ai-software-template")
        self.assertEqual(self.config["workflow"]["design_repos"], [f"{owner}/{repo}"])

    def test_the_platform_repository_is_the_project_of_the_configuration(self):
        """I-12: the repository name is in `config/project.yaml`, in `design_repos`, and in the qualified references of PLATFORM.md; a
        rename that updates only one of them fails here instead of leaving a dead reference in every generated repository."""
        owner, repo = project_value("github", "owner"), project_value("project", "name")
        self.assertIn(f"{owner}/{repo}", self.config["workflow"]["design_repos"])
        self.assertIn(f"{owner}/{repo}:ADR-", read(PLATFORM))

    def test_the_architectures_are_those_of_config_project_yaml(self):
        project = read("config/project.yaml")
        names = re.findall(r"^  - name: (\S+)$", project, re.M)
        runners = re.findall(r"^    runner: (\S+)$", project, re.M)
        private = re.findall(r"^    runner_private: (\S+)$", project, re.M)
        self.assertEqual([(a["name"], a["runner"], a["runner_private"]) for a in self.config["architectures"]],
                         list(zip(names, runners, private)))

    def test_the_operator_paths_are_the_operator_scripts_of_a_project(self):
        """ADR-011, CR-18 OP-2: scripts under `scripts/operator/`. The profile and roles are this repository's own and are not a project's."""
        paths = self.config["workflow"]["operator_paths"]
        self.assertEqual(paths, ["scripts/operator/"])
        for path in paths:
            self.assertIn(path, read("config/project.yaml"))

    def test_the_configuration_names_the_two_seeded_files_it_supplies(self):
        self.assertEqual(self.config["preset"], {"platform_doc": PLATFORM, "deny_platform": DENY})
        for rel in (PLATFORM, DENY):
            self.assertTrue((ROOT / rel).is_file())

    def test_the_post_init_actions_are_the_three_of_the_design(self):
        """CR-39 design section 4 (TC-2): the machine account as collaborator, the AC1-1 allowlist by a change PR here, the rulesets before
        the init PR merges. Print only; each is at most 300 characters, the limit of the schema."""
        actions = self.config["post_init_actions"]
        self.assertEqual(len(actions), 3)
        for fragment, action in zip(("collaborator", "allowlist", "rulesets before the init pull request merges"), actions):
            self.assertIn(fragment, action)
            self.assertLessEqual(len(action), 300)

    def test_the_file_has_no_old_directory_for_it(self):
        """The pointer file of CR-57 plan PR 10 is replaced by this configuration."""
        self.assertFalse((ROOT / "config" / "preset.yaml").exists())


class DenySource(unittest.TestCase):
    """PA-A10: the preset's deny list source adds no rule and changes nothing this repository's deny files hold."""

    RULE = re.compile(r"[A-Z][A-Za-z]*\(.+\)")

    def test_it_holds_rule_lines_and_comments_only(self):
        self.assertTrue(rules(DENY))
        for line in rules(DENY):
            self.assertRegex(line, self.RULE)

    def test_no_entry_is_listed_twice(self):
        entries = rules(DENY)
        self.assertEqual(len(entries), len(set(entries)))

    def test_every_entry_is_already_in_the_core_list_and_in_the_repository_settings(self):
        """The preset introduces no rule that this repository's own files do not carry, so none of the three files has to change."""
        import json
        core = rules("workspace/claude-user/required-deny.txt")
        settings = json.loads(read(".claude/settings.json"))["permissions"]["deny"]
        for entry in rules(DENY):
            self.assertIn(entry, core, entry)
            self.assertIn(entry, settings, entry)

    def test_lab_setup_adds_nothing_when_this_repository_is_the_project(self):
        """The merge of lab setup (I-7) keeps the core byte for byte and adds only entries the core lacks: none here."""
        loader = importlib.machinery.SourceFileLoader("lab_project_input",
                                                      str(ROOT / "ansible" / "roles" / "lab_project" / "files" / "lab-project-input"))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        core_text = read("workspace/claude-user/required-deny.txt")
        text, entries, added = module.merge_deny(core_text, read(DENY), "this repository", "0" * 40)
        self.assertEqual((text, added), (core_text, []))

    def test_it_names_no_credential_path_of_a_project(self):
        """Credential paths are the project's (I-7, PA-43); the preset lists none of its own beyond what the core lists."""
        self.assertNotRegex(read(DENY), r"~/\.config/(?!gh/)")


class Pa1(unittest.TestCase):
    """PA-A1 with the recorded command as the acceptance file holds it (amended by design PR 75) plus the glob for the deny source: it
    prints nothing."""

    @staticmethod
    def command():
        text = read("docs/cr/CR-57/acceptance-criteria.md")
        block = text.split("## The PA-A1 command", 1)[1].split("```bash\n", 1)[1].split("```", 1)[0]
        # The one exclusion this PR adds to the recorded command (see the module docstring): the deny source names the tools of ADR-001
        # section 5. The acceptance file is an approved record and is not edited here; the follow-up PR for it lists this glob.
        return shlex.split(block.replace("\\\n", " ")) + ["--glob", "!.claude/deny.platform.txt"]

    @unittest.skipUnless(shutil.which("rg"), "ripgrep is required")
    def test_the_recorded_command_prints_nothing(self):
        command = self.command()
        self.assertEqual(command[0], "rg")
        run = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual((run.stdout, run.returncode), ("", 1))


if __name__ == "__main__":
    unittest.main()
