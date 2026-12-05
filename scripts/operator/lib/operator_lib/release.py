"""Release-tag commit check (ADR-011 decision 3, design section 4 rule 4).

HEAD must equal the commit of a release tag (v<number>...) and be contained in origin/main, with no local changes.
On the operator machine a project's scripts run from the root-owned installation of its release tag (ADR-011 decision 3 as amended by
CR-57, ADR-012 decisions 7 and 12, OC-2), which has no `.git`: when `<root>/RELEASE` exists, the root-owned marker that the operator
configuration wrote last is the evidence, and the git check is not used (a clone has no such file). A marker is trusted only in a root-owned
tree: the directories from the installation up to the root of the file system and the marker itself are owned by a trusted uid (root) and
are not writable by group or others, and no link is followed, so a marker in a tree that the operator user or the AI user can write is
refused. That is the trust `operator-check` (OC-2) and `operator-run` already place in the root-owned installation: whoever can forge the
marker can change the scripts, and only root can.
Reasons are fixed text: no path, output, or name from the repository is printed.
"""
import os
import re
import stat
import sys
from dataclasses import dataclass

from . import exitcodes, process

NOT_A_REPO = "not a git repository"
LOCAL_CHANGES = "local changes in the clone"
NO_TAG = "HEAD is not a release tag"
NOT_IN_MAIN = "the release tag is not contained in origin/main (fetch first)"
FAILED = "the commit check could not run"
NOT_ROOT_OWNED = "the installation is not root-owned"
BAD_MARKER = "the RELEASE marker of the installation is not valid"
TRUSTED_UIDS = (0,)  # test seams: the uids that own a trusted installation, and where the walk up from it stops
CHAIN_TOP = "/"
_PROJECT = re.compile(r"[a-z][a-z0-9-]{0,40}")
_MARKER_LINE = re.compile(r"([a-z_]+)=([A-Za-z0-9._+-]*)")
_TAG = re.compile(r"v[0-9]+(?:\.[0-9]+)*(?:[-+][0-9A-Za-z.]+)?")
_SHA = re.compile(r"[0-9a-f]{40}")


@dataclass(frozen=True)
class ReleaseCheck:
    ok: bool
    commit: str = ""
    tag: str = ""
    reason: str = ""


def _git(repo, *args):
    return process.run(["git", "-C", str(repo), *args], allow=frozenset({"git"}), timeout=30,
                       extra_env={"GIT_TERMINAL_PROMPT": "0"})


def _root_owned(path, directory):
    """True when path is a directory (or regular file) that is not a link, is owned by a trusted uid, and is not writable by others."""
    try:
        info = os.lstat(path)
    except OSError:
        return False
    return (not stat.S_ISLNK(info.st_mode) and stat.S_ISDIR(info.st_mode) == directory and info.st_uid in TRUSTED_UIDS
            and not stat.S_IMODE(info.st_mode) & 0o022)


def _marker_values(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, encoding="utf-8") as handle:
            text = handle.read(4096)
    except (OSError, UnicodeDecodeError):
        return {}
    values = {}
    for line in text.splitlines():
        found = _MARKER_LINE.fullmatch(line.strip())
        if found:
            values[found.group(1)] = found.group(2)
    return values


def check_installation(root):
    """The release of a root-owned installation, from its RELEASE marker (written by the operator configuration, read by operator-check)."""
    root = os.path.realpath(str(root))
    top = os.path.realpath(CHAIN_TOP)
    current = root
    while True:
        if not _root_owned(current, True):
            return ReleaseCheck(False, reason=NOT_ROOT_OWNED)
        if current in (top, "/"):
            break
        current = os.path.dirname(current)
    marker = os.path.join(root, "RELEASE")
    if not _root_owned(marker, False):
        return ReleaseCheck(False, reason=NOT_ROOT_OWNED)
    values = _marker_values(marker)
    name, tag, commit = os.path.basename(root), values.get("release_tag", ""), values.get("release_commit", "")
    if (values.get("project") != name or not _PROJECT.fullmatch(name) or not _TAG.fullmatch(tag) or not _SHA.fullmatch(commit)
            or values.get("contained_in_origin_main") != "yes"):
        return ReleaseCheck(False, reason=BAD_MARKER)
    return ReleaseCheck(True, commit, tag)


def check_release_commit(repo):
    if os.path.lexists(os.path.join(str(repo), "RELEASE")):
        return check_installation(repo)
    try:
        if _git(repo, "rev-parse", "--git-dir").returncode != 0:
            return ReleaseCheck(False, reason=NOT_A_REPO)
        status = _git(repo, "status", "--porcelain", "--untracked-files=all")
        if status.returncode != 0 or status.truncated:
            return ReleaseCheck(False, reason=FAILED)
        if status.stdout.strip():
            return ReleaseCheck(False, reason=LOCAL_CHANGES)
        head = _git(repo, "rev-parse", "HEAD")
        commit = head.stdout.strip()
        if head.returncode != 0 or not _SHA.fullmatch(commit):
            return ReleaseCheck(False, reason=FAILED)
        tags = _git(repo, "tag", "--points-at", "HEAD", "--list", "v*")
        names = sorted(t for t in tags.stdout.split() if _TAG.fullmatch(t)) if tags.returncode == 0 else []
        if not names:
            return ReleaseCheck(False, commit, reason=NO_TAG)
        contained = _git(repo, "merge-base", "--is-ancestor", "HEAD", "refs/remotes/origin/main").returncode == 0
        if not contained:
            return ReleaseCheck(False, commit, names[-1], NOT_IN_MAIN)
        return ReleaseCheck(True, commit, names[-1])
    except (process.CommandMissing, process.CommandTimeout, process.PolicyViolation):
        return ReleaseCheck(False, reason=FAILED)


def require_release_commit(repo, out=print):
    """Print the commit and tag and return the check, or print the reason and exit with status 1."""
    result = check_release_commit(repo)
    if not result.ok:
        out(f"refused: {result.reason}")
        sys.exit(exitcodes.FAILED)
    out(f"commit {result.commit[:12]} at release tag {result.tag}")
    return result
