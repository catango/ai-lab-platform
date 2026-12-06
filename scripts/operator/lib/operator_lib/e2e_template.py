"""The clone of the template that the end-to-end run reads (CR-39 design 15.2, plan row 12): checked against the pin, then read as data.

The operator makes the clone (`git clone` of the template repository, `git checkout <commit>`) and names it with `--template-dir`; the wrapper makes no
network call for it. `verify` checks, with local `git` commands only, that the clone is the pinned repository (its `origin`), is at the pinned commit
with no local change, and that the commit is contained in the template's default branch (`refs/remotes/origin/HEAD`). `load` returns the validated
scenario, the tree of the commit (`{path: (mode, bytes)}`, each blob checked against its git object name), and refuses a link or a submodule. The
template's own copy of the `gh` grammar must equal the stand-in's (design 15.2: a pin move compares them; the run compares them every time).
"""
import hashlib
import os
import re
import tempfile
import tomllib

from . import e2e_grammar
from . import e2e_scenario as scenario_lib
from . import process

SCENARIO = "template-dev/e2e/scenario.toml"
GRAMMAR = "template-dev/e2e/gh-grammar.toml"
_SHA = re.compile(r"[0-9a-f]{40}")
_ENTRY = re.compile(r"([0-9]{6}) ([0-9a-f]{40}) 0\t(.+)", re.S)


class TemplateError(Exception):
    """The clone is not the pinned template, or its data cannot be read. The message is fixed text."""


def _git(directory, *args):
    try:
        return process.run(["git", "-C", str(directory), *args], allow=frozenset({"git"}), timeout=60, extra_env={"GIT_TERMINAL_PROMPT": "0"})
    except (process.CommandMissing, process.CommandTimeout, process.PolicyViolation):
        raise TemplateError("git could not run on the template clone") from None


def verify(directory, pins):
    """Raise TemplateError unless `directory` is a clean clone of the pinned repository at the pinned commit, contained in its default branch."""
    if not directory or not os.path.isdir(directory):
        raise TemplateError("the template directory does not exist")
    if _git(directory, "rev-parse", "--git-dir").returncode != 0:
        raise TemplateError("the template directory is not a git clone")
    head = _git(directory, "rev-parse", "HEAD").stdout.strip()
    if head != pins.template_commit:
        raise TemplateError("the clone is not at the pinned commit (check it out)")
    origin = _git(directory, "remote", "get-url", "origin").stdout.strip()
    if origin not in ("https://github.com/" + pins.template_repo, "https://github.com/" + pins.template_repo + ".git"):
        raise TemplateError("the origin of the clone is not the pinned template repository")
    status = _git(directory, "status", "--porcelain", "--untracked-files=all")
    if status.returncode != 0 or status.stdout.strip():
        raise TemplateError("the clone has local changes")
    if _git(directory, "merge-base", "--is-ancestor", "HEAD", "refs/remotes/origin/HEAD").returncode != 0:
        raise TemplateError("the pinned commit is not contained in the default branch of the template (fetch first, and set origin/HEAD)")


def _read(directory, rel):
    try:
        with open(os.path.join(directory, rel), "rb") as handle:
            return handle.read()
    except OSError:
        raise TemplateError(f"{rel} cannot be read in the clone") from None


def tree(directory):
    """{path: (mode, bytes)} of the commit that the clone is at (a clean clone: the files on disk are the commit's, and each is checked)."""
    listing = _git(directory, "ls-files", "-s", "-z")
    if listing.returncode != 0:
        raise TemplateError("the tree of the clone cannot be listed")
    files = {}
    for entry in listing.stdout.split("\0"):
        if not entry:
            continue
        found = _ENTRY.fullmatch(entry)
        if not found or found.group(1) not in ("100644", "100755"):
            raise TemplateError("the clone holds a link, a submodule, or an entry that the copy cannot hold")
        mode, sha, path = found.groups()
        data = _read(directory, path)
        if os.path.islink(os.path.join(directory, path)) or hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() != sha:  # noqa: S324 (a git object name)
            raise TemplateError("a file of the clone is not the committed blob")
        files[path] = (mode, data)
    if not files:
        raise TemplateError("the clone is empty")
    return files


def check_grammar(directory, grammar_path=e2e_grammar.DEFAULT_PATH):
    """The template's `gh` grammar and the stand-in's, as parsed TOML, must be equal (every form, kind, and the method list)."""
    try:
        theirs = tomllib.loads(_read(directory, GRAMMAR).decode("utf-8"))
        with open(grammar_path, "rb") as handle:
            ours = tomllib.load(handle)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        raise TemplateError("a grammar file cannot be read") from None
    if theirs != ours:
        raise TemplateError("the template's gh grammar differs from the stand-in's: the pin PR compares them (design 15.2)")


def load(directory):
    """(scenario, read_tree): the validated scenario of the clone and a function that reads its tree (only an `--apply` needs the tree). The clone is
    verified by the caller."""
    try:
        scenario = scenario_lib.load(os.path.join(directory, SCENARIO))
    except scenario_lib.ScenarioError as error:
        raise TemplateError(f"the scenario is refused: {error}") from None
    return scenario, (lambda: tree(directory))


def as_text(data):
    """The text of a file that the copy writes inline in its tree, or None for a file that is not text (it needs a blob call: S1.blob)."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return None if "\0" in text else text


def non_text_files(files):
    """How many files of `{path: (mode, bytes)}` are not text: S1.blob makes one call for each (design 17.4, C-7). The dry run counts them
    from the clone and adds them to the owner's S1."""
    return sum(1 for _, data in files.values() if as_text(data) is None)


def blob_id(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()  # noqa: S324 (a git object name, not a security hash)


def tree_id(entries):
    """The id of the git tree that holds `entries` ({path: (mode, blob id)}), computed with `git` in a scratch repository (design 17.4, C-5): a
    tree id is the hash of its content, modes included, so it equals the id that GitHub answers for `POST .../git/trees` when the tree is the
    same. Only the index is written; no object is stored, and nothing leaves the machine."""
    stdin = "".join(f"{mode} {sha} 0\t{path}\0" for path, (mode, sha) in sorted(entries.items()))
    with tempfile.TemporaryDirectory(prefix="e2e-tree-") as scratch:
        env = {"GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_NOSYSTEM": "1"}
        for args, text in ((("init", "--quiet"), None), (("update-index", "-z", "--index-info"), stdin), (("write-tree", "--missing-ok"), None)):
            try:
                result = process.run(["git", "-C", scratch, *args], allow=frozenset({"git"}), timeout=60, extra_env=env, input_text=text)
            except (process.CommandMissing, process.CommandTimeout, process.PolicyViolation):
                raise TemplateError("git could not compute a tree id") from None
            if result.returncode != 0:
                raise TemplateError("git could not compute a tree id")
    return result.stdout.strip()
