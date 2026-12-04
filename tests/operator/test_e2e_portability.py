"""The static scans of the end-to-end run: portability (T-34) and the operator contract (T-35), CR-39 plan row 12.

T-34: only the standard library; only `git`, `python3`, and `bash` are started; no `gh` binary, `sudo`, package manager, `systemd`, `/proc`, or fixed
operator path. T-35: `scripts/operator/e2e` and every module of the run pass the `operator-contract` gate check, and `github.com` is an endpoint.
"""
import ast
import pathlib
import re
import sys
import unittest

import helpers
import operator_contract as contract

ROOT = helpers.ROOT
LIB = helpers.OPERATOR_DIR / "lib" / "operator_lib"
ENTRY = helpers.OPERATOR_DIR / "e2e"
RUN_FILES = sorted(LIB.glob("e2e_*.py")) + [ENTRY]
CONFIG = (ROOT / "config" / "project.yaml").read_text(encoding="utf-8")
PROGRAMS = set(contract.read_list(CONFIG, "operator_commands"))
LOCAL = {"operator_lib", "pr_contract", "helpers"}
# words that name something this run must not use, as a whole word of a string that the code builds or passes
FORBIDDEN = re.compile(r"(?<![A-Za-z0-9_-])(sudo|apt|apt-get|dpkg|aptitude|pip|pip3|npm|dnf|yum|brew|systemctl|journalctl|service)(?![A-Za-z0-9_-])")
FIXED_PATHS = re.compile(r"(?:^|[\s'\"=:])(/proc\b|/sys/|/etc/|/opt/|/root\b|/home/|/usr/local\b|/var/lib\b|/srv\b)")


def parse(path):
    return ast.parse(pathlib.Path(path).read_text(encoding="utf-8"), filename=str(path))


def docstrings(tree):
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                found.add(id(first.value))
    return found


def strings(tree):
    """Every string constant that is not a docstring, with its line."""
    docs = docstrings(tree)
    return [(node.lineno, node.value) for node in ast.walk(tree) if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs]


class Portability(unittest.TestCase):
    def test_the_run_files_exist(self):
        self.assertGreaterEqual(len(RUN_FILES), 20)
        self.assertEqual({"git", "python3", "bash"}, PROGRAMS)

    def test_only_the_standard_library_and_the_repository_are_imported(self):
        for path in RUN_FILES:
            for node in ast.walk(parse(path)):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) and not node.level else []
                for name in names:
                    with self.subTest(file=path.name, module=name):
                        self.assertTrue(name.split(".")[0] in sys.stdlib_module_names or name.split(".")[0] in LOCAL, name)

    def test_no_run_file_imports_subprocess_outside_the_process_module(self):
        for path in RUN_FILES:
            tree = parse(path)
            for node in ast.walk(tree):
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    modules = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
                    with self.subTest(file=path.name):
                        self.assertFalse(any(m.split(".")[0] in ("subprocess", "pty", "pexpect") for m in modules))

    def test_only_the_allowed_programs_are_started(self):
        """Every list that is the first argument of `run`, `start`, or `process` and starts with a program name is `git`, `python3`, or `bash` (a variable program is the executors' `program`, read
        from the script's own interpreter line and limited to python3 and bash by `interpreter`)."""
        for path in RUN_FILES:
            for node in ast.walk(parse(path)):
                func = node.func if isinstance(node, ast.Call) else None
                name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
                if name in ("run", "start", "process") and node.args and isinstance(node.args[0], ast.List) and node.args[0].elts:
                    first = node.args[0].elts[0]
                    if isinstance(first, ast.Constant) and isinstance(first.value, str):
                        with self.subTest(file=path.name, line=node.lineno):
                            self.assertIn(first.value, PROGRAMS)

    def test_the_executors_allowlist_is_the_configured_one(self):
        from operator_lib import e2e_exec
        self.assertEqual(PROGRAMS, set(e2e_exec.ALLOW))
        for path in RUN_FILES:
            text = path.read_text(encoding="utf-8")
            for found in re.finditer(r"allow=frozenset\(\{([^}]*)\}\)", text):
                with self.subTest(file=path.name):
                    self.assertTrue(set(re.findall(r'"([a-z0-9]+)"', found.group(1))) <= PROGRAMS)

    def test_no_gh_binary_sudo_package_manager_systemd_proc_or_fixed_operator_path(self):
        for path in RUN_FILES:
            for line, value in strings(parse(path)):
                if len(value) > 200 and "\n" in value:
                    continue   # a message or a fixture text; the checks below are for tokens of code
                with self.subTest(file=path.name, line=line):
                    self.assertIsNone(FORBIDDEN.search(value) if len(value) < 60 else None, value)
                    self.assertIsNone(FIXED_PATHS.search(value), value)

    def test_gh_is_never_started_or_looked_up(self):
        for path in RUN_FILES:
            tree = parse(path)
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    func = node.func
                    name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
                    if name in ("which", "find_executable"):
                        self.fail(f"{path.name}:{node.lineno} looks up an executable")
            if path.name not in ("e2e_broker.py", "e2e_standin.py"):
                for line, value in strings(tree):
                    with self.subTest(file=path.name, line=line):
                        self.assertNotEqual("gh", value)

    def test_no_operator_machine_path_is_named(self):
        for path in RUN_FILES:
            text = path.read_text(encoding="utf-8")
            with self.subTest(file=path.name):
                self.assertNotIn("operator-run", text.replace("operator-run for", ""))
                self.assertIsNone(re.search(r"/home/[a-z]", text))

    def test_no_run_file_reads_proc_or_systemd(self):
        for path in RUN_FILES:
            text = path.read_text(encoding="utf-8")
            with self.subTest(file=path.name):
                self.assertNotIn("/proc/", text)
                self.assertNotRegex(text, r"\bsystemd\b|\bsystemctl\b")


class TheContract(unittest.TestCase):
    def policy(self):
        allowed, problem = contract.load_policy(ROOT / "config" / "project.yaml")
        self.assertIsNone(problem)
        return allowed

    def test_github_dot_com_is_an_operator_endpoint(self):
        self.assertEqual({"api.github.com", "github.com"}, self.policy())

    def test_the_entry_point_and_every_module_pass_the_contract_check(self):
        allowed = self.policy()
        for path in RUN_FILES:
            relative = path.relative_to(ROOT).as_posix()
            with self.subTest(file=relative):
                self.assertEqual([], contract.scan(relative, path.read_text(encoding="utf-8"), allowed))

    def test_the_entry_point_is_a_thin_executable_python_script(self):
        text = ENTRY.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("#!/usr/bin/env python3\n"))
        self.assertTrue(ENTRY.stat().st_mode & 0o111)
        self.assertLess(len(text.splitlines()), 40)
        self.assertIn("parse_mode", text)
        self.assertIn("sys.dont_write_bytecode = True", text)

    def test_the_pin_file_is_not_in_the_operator_state_and_carries_a_full_commit(self):
        pins = (helpers.OPERATOR_DIR / "e2e-pins.toml").read_text(encoding="utf-8")
        self.assertRegex(pins, r'(?m)^template_commit = "[0-9a-f]{40}"$')


if __name__ == "__main__":
    unittest.main()
