"""The guards G-1 to G-4, G-8, and G-9 of the end-to-end run (CR-39 design 15.4, plan row 11). G-5 to G-7 are in e2e_policy.

The production logins and ids are read at run time from this repository's own `config/project.yaml` and `preset.toml`: no login or id is
written into the engine, its tests, or the report, and the tests read the same files. A guard raises `Refused` with its code and a fixed
message that holds no login, id, or token; the run that is refused has made no write.
"""
import pathlib
import re
import tomllib
from dataclasses import dataclass

from . import github

ROOT = pathlib.Path(__file__).resolve().parents[4]
_LINE = re.compile(r"  ([a-z_]+): (\"[^\"]*\"|'[^']*'|[^\s#]+)\s*(?:#.*)?")


class Refused(Exception):
    def __init__(self, code, message):
        super().__init__(f"refused ({code}): {message}")
        self.code = code


@dataclass(frozen=True)
class Production:
    logins: frozenset       # lower case: approver_login, machine_login, owner of both files
    ids: frozenset          # approver_id of preset.toml, machine_user_id of config/project.yaml
    approver_login: str
    machine_login: str
    approver_id: int
    machine_id: int

    def __repr__(self):
        return "Production(<values of the repository's own files>)"


def _github_block(text):
    block, inside = {}, False
    for line in text.splitlines():
        if line == "github:":
            inside = True
        elif inside and line.startswith("  "):
            found = _LINE.fullmatch(line.rstrip())
            if found:
                value = found.group(2)
                block[found.group(1)] = value[1:-1] if value[:1] in "\"'" else value
        elif inside and line.strip() and not line.startswith("#"):
            break
    return block


def load_production(root=ROOT):
    """The production accounts from `config/project.yaml` and `preset.toml` below `root`; unreadable or incomplete files raise Refused."""
    root = pathlib.Path(root)
    try:
        config = _github_block((root / "config" / "project.yaml").read_text(encoding="utf-8"))
        with open(root / "preset.toml", "rb") as handle:
            preset = tomllib.load(handle).get("github", {})
        approver_id, machine_id = int(preset["approver_id"]), int(config["machine_user_id"])
        logins = {config["owner"], config["approver_login"], config["machine_login"], preset["owner"], preset["approver_login"],
                  preset["machine_login"]}
        if approver_id < 1 or machine_id < 1 or not all(github.valid_login(login) for login in logins):
            raise ValueError("shape")
    except (OSError, KeyError, ValueError, tomllib.TOMLDecodeError, UnicodeDecodeError):
        raise Refused("G-1", "the production accounts of the repository's own files cannot be read") from None
    return Production(frozenset(login.lower() for login in logins), frozenset({approver_id, machine_id}), preset["approver_login"],
                      preset["machine_login"], approver_id, machine_id)


def g1_typed_logins(typed, production):
    """G-1: no typed login equals a production login, ignoring case; every login is a login; the roles are typed once each."""
    if sorted(typed) != ["approver", "machine", "owner"] or not all(github.valid_login(v) for v in typed.values()):
        raise Refused("G-1", "a login is missing or is not a GitHub login")
    if any(login.lower() in production.logins for login in typed.values()):
        raise Refused("G-1", "a login is a production account")
    if len({login.lower() for login in typed.values()}) != 3:
        raise Refused("G-3", "two roles were typed with one login")


def _user(user):
    if not isinstance(user, dict) or not isinstance(user.get("login"), str) or not isinstance(user.get("id"), int) \
            or isinstance(user.get("id"), bool) or not isinstance(user.get("type"), str):
        raise Refused("G-3", "a token's user could not be read")
    return user


def g2_user_ids(users, production):
    """G-2: no token's user has a production id. Does not depend on what the operator typed."""
    if any(_user(user)["id"] in production.ids for user in users.values()):
        raise Refused("G-2", "a token belongs to a production account")


def g3_tokens_agree(typed, users):
    """G-3: `GET /user` of each token returns the typed login, and no two roles resolve to one user."""
    for role, login in typed.items():
        if _user(users[role])["login"].lower() != login.lower():
            raise Refused("G-3", "a token's user is not the typed login")
    if len({users[role]["id"] for role in typed}) != len(typed):
        raise Refused("G-3", "two roles resolve to one user")


def g4_owner(user, typed_owner, retyped_owner):
    """G-4: the owner token's user is of type User, and the operator retyped the owner login at the confirmation."""
    if _user(user)["type"] != "User":
        raise Refused("G-4", "the owner is not a user account")
    if retyped_owner != typed_owner:
        raise Refused("G-4", "the owner login was not retyped as typed")


def g8_single_run(owner_repos, invitations):
    """G-8: no `e2e-` repository of the owner and no pending invitation of the approver or the machine account exists."""
    names = [r.get("name") for r in owner_repos if isinstance(r, dict)]
    if any(isinstance(name, str) and name.startswith("e2e-") for name in names):
        raise Refused("G-8", "an e2e- repository exists (run the janitor first)")
    if any(invitations.get(role) for role in invitations):
        raise Refused("G-8", "an invitation is pending")


def public_ids_match(profiles, production):
    """S0.8: the public ids of the two production accounts equal the ids of the preset and the config (G-9 reads only these profiles)."""
    try:
        return (profiles[production.approver_login.lower()]["id"] == production.approver_id
                and profiles[production.machine_login.lower()]["id"] == production.machine_id)
    except (KeyError, TypeError):
        return False
