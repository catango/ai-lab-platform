"""The installed operator library imports (CR-39 follow-up: the install shipped scripts/operator only, so `operator_lib` could not import
`pr_contract` and no installed operator script could run).

The tree under test holds exactly the paths of the role's variable `operator_project_install_paths` (read from the role defaults, not
listed here: directories and plain files), the way the operator_projects role installs them. A child `python3 -I` with only that tree's scripts/operator/lib on
sys.path imports every module of the package `operator_lib`. Importing runs no script and makes no network call: the modules define
functions and classes only. A tree without scripts/pr_contract must fail the same import (the mutation check).
"""
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from helpers import ROOT

DEFAULTS = ROOT / "ansible" / "roles" / "operator_projects" / "defaults" / "main.yml"
PACKAGE_DIR = ROOT / "scripts" / "operator" / "lib" / "operator_lib"

CHILD = """
import importlib, pkgutil, sys
sys.path.insert(0, sys.argv[1])
import operator_lib
names = sorted(m.name for m in pkgutil.iter_modules(operator_lib.__path__, "operator_lib."))
for name in names:
    importlib.import_module(name)
print("\\n".join(names))
"""


def install_paths():
    """The list of the role's variable, read as the plain block list that the defaults file keeps it in."""
    text = DEFAULTS.read_text()
    block = re.search(r"^operator_project_install_paths:\n((?:  - [A-Za-z0-9_./-]+\n)+)", text, re.M)
    if block is None:
        raise AssertionError("operator_project_install_paths is not a plain block list in the role defaults")
    return re.findall(r"  - (\S+)\n", block.group(1))


def build_tree(target, paths):
    """Copy exactly these paths of the repository (a directory or a plain file) into target, as the role does."""
    for path in paths:
        (target / path).parent.mkdir(parents=True, exist_ok=True)
        if (ROOT / path).is_dir():
            shutil.copytree(ROOT / path, target / path, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        else:
            shutil.copy(ROOT / path, target / path)


def import_all(tree):
    """(returncode, stdout, stderr) of a child interpreter in isolated mode that imports every operator_lib module of the tree."""
    lib = tree / "scripts" / "operator" / "lib"
    done = subprocess.run([sys.executable, "-I", "-B", "-c", CHILD, str(lib)], cwd=tree, capture_output=True, text=True, check=False,
                          timeout=60)
    return done.returncode, done.stdout, done.stderr


class InstalledImport(unittest.TestCase):
    def tree(self, paths):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        tree = pathlib.Path(tmp.name)
        build_tree(tree, paths)
        return tree

    def test_the_variable_names_paths_of_this_repository(self):
        paths = install_paths()
        self.assertEqual(len(paths), len(set(paths)))
        self.assertIn("scripts/operator", paths)
        for path in paths:
            self.assertTrue((ROOT / path).exists(), path)
            self.assertIsNotNone(re.fullmatch(r"[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)?", path), "a path is at most one directory below the root")

    def test_every_module_of_operator_lib_imports_from_a_tree_of_the_installed_paths_only(self):
        code, out, err = import_all(self.tree(install_paths()))
        self.assertEqual(code, 0, err)
        expected = sorted("operator_lib." + p.stem for p in PACKAGE_DIR.glob("*.py") if p.stem != "__init__")
        self.assertTrue(expected)
        self.assertEqual(out.split(), expected, "a module of the package was not imported")

    def test_the_production_accounts_load_from_the_installed_files_alone(self):
        # e2e reads config/project.yaml and preset.toml below the installation root (e2e_guards.load_production): both must be in the tree.
        child = ("import sys; sys.path.insert(0, sys.argv[1]); from operator_lib import e2e_guards; "
                 "e2e_guards.load_production(sys.argv[2]); print('loaded')")
        tree = self.tree(install_paths())
        done = subprocess.run([sys.executable, "-I", "-B", "-c", child, str(tree / "scripts" / "operator" / "lib"), str(tree)],
                              cwd=tree, capture_output=True, text=True, check=False, timeout=60)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "loaded"), done.stderr)

    def test_a_tree_without_scripts_pr_contract_cannot_import_the_library(self):
        paths = install_paths()
        self.assertIn("scripts/pr_contract", paths, "the role must install the package that operator_lib imports")
        code, _, err = import_all(self.tree([p for p in paths if p != "scripts/pr_contract"]))
        self.assertNotEqual(code, 0, "the import passed without scripts/pr_contract: the test would not have caught the bug")
        self.assertIn("No module named 'pr_contract'", err)


if __name__ == "__main__":
    unittest.main()
