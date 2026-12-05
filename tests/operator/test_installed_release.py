"""The release check of an installed operator script (the installation has a RELEASE marker and no `.git`).

`facts`, `github-setup`, and `e2e` call `release.require_release_commit(ROOT)` with ROOT the installation directory. Here each entry point's
`main` runs against a temporary tree of exactly the installed paths (the role's variable `operator_project_install_paths`) plus the RELEASE
marker that the operator configuration writes, imported fresh from that tree (no module of the checkout is reused). Nothing starts as a
process, no network is called, and no credential is read: a dry run, a prompt that stops at once, and `--facts --last` on an empty state.
The tree is owned by the user who runs the test, so the trusted uid of the check is that user (the machine's is root).
"""
import contextlib
import importlib
import importlib.machinery
import importlib.util
import io
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

from helpers import ROOT
from test_operator_imports import build_tree, install_paths

import operator_lib.release as checkout_release  # the checkout's module, for the rules of the marker

COMMIT = "a" * 40
MARKER = "# Written by the operator configuration. Do not edit.\nproject={name}\nrelease_tag=v1.2.3\nrelease_commit={commit}\ncontained_in_origin_main=yes\n"
NAME = "proj"
ENTRY = {"facts": [], "github-setup": ["--owner", "o", "--collaborator", "c"], "e2e": ["--facts", "--last"]}


class Stop(Exception):
    """Raised by the prompt of github-setup: the release check has passed and the token prompt came next."""


def make_tree(test, marker=MARKER.format(name=NAME, commit=COMMIT)):
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    base = pathlib.Path(tmp.name)
    root = base / NAME
    root.mkdir()
    build_tree(root, install_paths())
    for current, dirs, files in os.walk(root):  # the umask of the test run must not make anything group-writable
        for name in dirs:
            os.chmod(os.path.join(current, name), 0o755)
        for name in files:
            os.chmod(os.path.join(current, name), 0o644)
    for directory in (base, root):
        os.chmod(directory, 0o755)
    if marker is not None:
        (root / "RELEASE").write_text(marker)
        os.chmod(root / "RELEASE", 0o644)
    return base, root


@contextlib.contextmanager
def installed(base, root, uid=None):
    """Import operator_lib and pr_contract fresh from the tree, with the checkout's modules and path entries out of the way."""
    names = ("operator_lib", "pr_contract")
    saved_modules = {k: v for k, v in sys.modules.items() if k.split(".")[0] in names}
    saved_path = list(sys.path)
    for key in saved_modules:
        del sys.modules[key]
    checkout = {os.path.realpath(ROOT / "scripts"), os.path.realpath(ROOT / "scripts" / "operator" / "lib")}
    sys.path[:] = [str(root / "scripts" / "operator" / "lib")] + [p for p in saved_path if os.path.realpath(p) not in checkout]
    try:
        release = importlib.import_module("operator_lib.release")
        assert os.path.realpath(release.__file__).startswith(os.path.realpath(root)), "the release module is not the installed one"
        release.TRUSTED_UIDS = (os.getuid() if uid is None else uid,)
        release.CHAIN_TOP = str(base)
        yield
    finally:
        for key in [k for k in sys.modules if k.split(".")[0] in names]:
            del sys.modules[key]
        sys.modules.update(saved_modules)
        sys.path[:] = saved_path


def load_script(root, name):
    path = root / "scripts" / "operator" / name
    loader = importlib.machinery.SourceFileLoader("installed_" + name.replace("-", "_"), str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class EntryPoints(unittest.TestCase):
    def call(self, base, root, name, uid=None):
        """(exit status or None when main returned or raised Stop, printed text) of the entry point's main against the installed tree."""
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        text = io.StringIO()
        status = "returned"
        with installed(base, root, uid), mock.patch.dict(os.environ, {"HOME": home.name}), contextlib.redirect_stdout(text):
            module = load_script(root, name)
            kwargs = {}
            if name == "github-setup":
                def prompt(*_args, **_kwargs):
                    raise Stop

                kwargs["getpass_fn"] = prompt
            try:
                result = module.main(list(ENTRY[name]), **kwargs)
                status = result
            except Stop:
                status = "prompted"
            except SystemExit as stop:
                status = stop.code
        return status, text.getvalue()

    def test_an_installation_with_its_marker_passes_the_release_check_in_every_entry_point(self):
        base, root = make_tree(self)
        for name in ENTRY:
            with self.subTest(entry=name):
                status, text = self.call(base, root, name)
                first = text.splitlines()[0]
                self.assertEqual(first, f"commit {COMMIT[:12]} at release tag v1.2.3", text)
                self.assertNotIn("refused", text)
                self.assertNotIn("cannot be read", text)  # e2e: config/project.yaml and preset.toml are in the installation
                self.assertIn(status, {"facts": (0,), "github-setup": ("prompted",), "e2e": (1,)}[name])  # e2e: no stored run

    def test_without_a_marker_and_without_git_every_entry_point_is_refused(self):
        base, root = make_tree(self, marker=None)
        for name in ENTRY:
            with self.subTest(entry=name):
                status, text = self.call(base, root, name)
                self.assertEqual(status, 1)
                self.assertIn("refused: not a git repository", text)

    def test_a_marker_that_root_does_not_own_is_refused_in_every_entry_point(self):
        base, root = make_tree(self)
        for name in ENTRY:
            with self.subTest(entry=name):
                status, text = self.call(base, root, name, uid=os.getuid() + 1)
                self.assertEqual(status, 1)
                self.assertIn("refused: the installation is not root-owned", text)
                self.assertNotIn(str(root), text)


class MarkerRules(unittest.TestCase):
    """check_release_commit on a tree with a RELEASE file: fixed reasons, and nothing of the tree or its content printed."""

    def check(self, marker, adjust=None, uid=None):
        base, root = make_tree(self, marker)
        if adjust:
            adjust(base, root)
        with mock.patch.object(checkout_release, "TRUSTED_UIDS", (os.getuid() if uid is None else uid,)), \
                mock.patch.object(checkout_release, "CHAIN_TOP", str(base)):
            return checkout_release.check_release_commit(root)

    def test_a_valid_marker_gives_the_commit_and_the_tag(self):
        result = self.check(MARKER.format(name=NAME, commit=COMMIT))
        self.assertEqual((result.ok, result.commit, result.tag), (True, COMMIT, "v1.2.3"))

    def test_a_marker_that_does_not_say_what_the_configuration_writes_is_refused(self):
        good = MARKER.format(name=NAME, commit=COMMIT)
        for label, text in (("another project", good.replace(f"project={NAME}", "project=other")),
                            ("no tag", good.replace("release_tag=v1.2.3\n", "")),
                            ("not a tag", good.replace("v1.2.3", "main")),
                            ("no commit", good.replace(f"release_commit={COMMIT}\n", "")),
                            ("a short commit", good.replace(COMMIT, "abc123")),
                            ("not contained", good.replace("contained_in_origin_main=yes", "contained_in_origin_main=no")),
                            ("empty", "")):
            with self.subTest(label=label):
                result = self.check(text)
                self.assertFalse(result.ok)
                self.assertEqual(result.reason, checkout_release.BAD_MARKER)

    def test_a_marker_or_a_directory_that_others_can_write_or_a_link_is_refused(self):
        good = MARKER.format(name=NAME, commit=COMMIT)
        for label, adjust in (("a writable marker", lambda base, root: os.chmod(root / "RELEASE", 0o664)),
                              ("a writable installation", lambda base, root: os.chmod(root, 0o775)),
                              ("a writable parent", lambda base, root: os.chmod(base, 0o777)),
                              ("a link", lambda base, root: (os.rename(root / "RELEASE", base / "real"),
                                                             os.symlink(base / "real", root / "RELEASE")))):
            with self.subTest(label=label):
                result = self.check(good, adjust)
                self.assertFalse(result.ok)
                self.assertEqual(result.reason, checkout_release.NOT_ROOT_OWNED)

    def test_an_owner_that_is_not_trusted_is_refused_and_reasons_name_nothing_of_the_tree(self):
        result = self.check(MARKER.format(name=NAME, commit=COMMIT), uid=os.getuid() + 1)
        self.assertEqual((result.ok, result.reason), (False, checkout_release.NOT_ROOT_OWNED))
        for reason in (checkout_release.NOT_ROOT_OWNED, checkout_release.BAD_MARKER):
            self.assertNotIn("/", reason)

    def test_the_marker_decides_before_git_and_a_tree_without_one_still_gets_the_git_check(self):
        base, root = make_tree(self, marker=None)
        with mock.patch.object(checkout_release, "_git") as git:
            git.return_value = mock.Mock(returncode=128, stdout="", truncated=False)
            result = checkout_release.check_release_commit(root)
        self.assertEqual(result.reason, checkout_release.NOT_A_REPO)
        git.assert_called()
        base, root = make_tree(self)
        with mock.patch.object(checkout_release, "_git") as git:
            checkout_release.check_release_commit(root)
        git.assert_not_called()


if __name__ == "__main__":
    unittest.main()
