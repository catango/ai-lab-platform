"""The pin file of the end-to-end run (CR-39 design 15.2, plan row 12): `scripts/operator/e2e-pins.toml`, a closed schema.

The file names the public template repository, one commit of it, and the architectures that the run configures in the generated project, one gate leg
`quality-gate-<arch>` each (decision A of plan row 12: read here, not parsed from the template's `ci.yml` at run time; design 15.1: amd64 only, so
`RUNNERS` has one entry). `template_commit = ""` means unset: the dry run still works, `--apply` is refused.
The digest of the file bytes is part of the confirmation code (T-24). Standard library only; nothing here reads the network.
"""
import hashlib
import re
import tomllib
from dataclasses import dataclass

SCHEMA_VERSION = 1
KEYS = ("schema_version", "template_repo", "template_commit", "gate_arches")
_REPO = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/(?!\.{1,2}$)[A-Za-z0-9._-]{1,100}")
_COMMIT = re.compile(r"[0-9a-f]{40}")
_ARCH = re.compile(r"[a-z0-9][a-z0-9_-]{0,19}")
MAX_BYTES = 8192
# The hosted runner label of each architecture that the run supports (design 15.1: the generated project is amd64 only).
RUNNERS = {"amd64": "ubuntu-24.04"}


class PinError(ValueError):
    """The pin file does not follow the schema. The message names the key, never a value."""


@dataclass(frozen=True)
class Pins:
    template_repo: str
    template_commit: str
    gate_arches: tuple
    digest: str

    @property
    def unset(self):
        return not self.template_commit

    def refusal(self):
        """Why `--apply` cannot start with these pins, or None."""
        if self.unset:
            return "the pin of scripts/operator/e2e-pins.toml is unset (template_commit is empty); plan row 14 sets it"
        if not self.gate_arches:
            return "gate_arches of scripts/operator/e2e-pins.toml is empty; S7.2 reads the annotations of the leg quality-gate-<arch>"
        if any(arch not in RUNNERS for arch in self.gate_arches):
            return "gate_arches of scripts/operator/e2e-pins.toml names an architecture that this release has no runner label for (amd64 only, design 15.1)"
        return None


def _fail(key, message):
    raise PinError(f"{key}: {message}")


def parse(data):
    """The `Pins` of the file bytes `data`."""
    if not isinstance(data, bytes) or len(data) > MAX_BYTES:
        _fail("file", f"must be at most {MAX_BYTES} bytes")
    try:
        table = tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError):
        _fail("file", "is not valid TOML")
    for key in table:
        if key not in KEYS:
            _fail(key, "unknown key")
    for key in KEYS:
        if key not in table:
            _fail(key, "missing key")
    if table["schema_version"] != SCHEMA_VERSION or isinstance(table["schema_version"], bool):
        _fail("schema_version", f"must be {SCHEMA_VERSION}")
    repo, commit, arches = table["template_repo"], table["template_commit"], table["gate_arches"]
    if not isinstance(repo, str) or not isinstance(commit, str):
        _fail("template_repo", "must be strings")
    if not isinstance(arches, list) or not all(isinstance(a, str) and _ARCH.fullmatch(a) for a in arches) or len(set(arches)) != len(arches) \
            or len(arches) > 8:
        _fail("gate_arches", "must be a list of at most 8 distinct architecture names")
    if commit and not _COMMIT.fullmatch(commit):
        _fail("template_commit", "must be 40 lowercase hexadecimal characters, or empty (unset)")
    if commit and not _REPO.fullmatch(repo):
        _fail("template_repo", "must be <owner>/<name> once a commit is pinned")
    if not commit and repo and not _REPO.fullmatch(repo):
        _fail("template_repo", "must be <owner>/<name> or empty")
    return Pins(repo, commit, tuple(arches), hashlib.sha256(data).hexdigest())


def load(path):
    try:
        with open(path, "rb") as handle:
            data = handle.read(MAX_BYTES + 1)
    except OSError:
        _fail("file", "cannot be read")
    return parse(data)
