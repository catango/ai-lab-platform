"""Shared setup for the end-to-end engine tests: the loopback-only socket guard, the production values of this repository, and a world of
fake accounts around the fake GitHub. No login, id, or token of a real account is written here: the production values are read from the
repository's own files, and the test accounts are invented."""
import ipaddress
import os
import socket

import helpers  # noqa: F401
from operator_lib import e2e_guards, e2e_policy

import fake_e2e_github as fakes

OWNER, APPROVER, MACHINE = "exampleowner", "exampleapprover", "examplemachine"
IDS = {"owner": 9101, "approver": 9102, "machine": 9103}
RUN_ID = "e2e-abcd1234"
TOKENS = {role: f"fake-token-{role}-" + "x" * 20 for role in IDS}


class ForbiddenSocket(BaseException):
    """The suite tried to open a socket to an address that is not loopback (a Unix socket is not an address on a network). A BaseException, so no `except Exception` hides it."""


def is_loopback(host):
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


_original_connect = socket.socket.connect
_original_connect_ex = socket.socket.connect_ex


def _checked(original):
    def connect(self, address, *args):
        if isinstance(address, (str, bytes, os.PathLike)) and self.family == socket.AF_UNIX:   # the broker's socket in a private directory: no network
            return original(self, address, *args)
        if not (isinstance(address, tuple) and is_loopback(address[0])):
            raise ForbiddenSocket("the suite must not open a socket to anything but loopback")
        return original(self, address, *args)
    return connect


socket.socket.connect = _checked(_original_connect)
socket.socket.connect_ex = _checked(_original_connect_ex)


def production():
    return e2e_guards.load_production()


class World:
    """A fake GitHub with the three test accounts, the two production profiles (public data), and a policy client over it."""

    def __init__(self, behaviour="default", *, typed=None, owner_type="User", scopes=None, ids=None, tokens=None):
        self.prod = production()
        self.fake = fakes.Fake(behaviour)
        self.ids = dict(IDS if ids is None else ids)
        self.typed = dict(typed or {"owner": OWNER, "approver": APPROVER, "machine": MACHINE})
        self.tokens = dict(TOKENS if tokens is None else tokens)
        scopes = scopes or {"owner": None, "approver": ["public_repo"], "machine": ["public_repo", "workflow"]}
        for role, login in self.typed.items():
            self.fake.add_account(role, login, self.ids[role], self.tokens.get(role), owner_type if role == "owner" else "User", scopes[role])
        self.fake.add_account("prod", self.prod.approver_login, self.prod.approver_id, None)
        self.fake.add_account("prod", self.prod.machine_login, self.prod.machine_id, None)

    def __enter__(self):
        self.fake.__enter__()
        return self

    def __exit__(self, *exc):
        return self.fake.__exit__(*exc)

    def client(self, *, read_only=False, scope=None, opener=None, sleep=lambda seconds: None):
        return e2e_policy.PolicyClient(scope or e2e_policy.RunScope(self.typed["owner"], RUN_ID), self.tokens,
                                       production_logins=[self.prod.approver_login, self.prod.machine_login], read_only=read_only,
                                       opener=opener or self.fake.opener(), sleep=sleep)


# -- a fake report, for the report and record tests
from operator_lib import e2e_phases, e2e_pseudo, e2e_report  # noqa: E402

TOKEN_SHAPED = "gh" + "p_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"  # assembled at run time


def identities(**kw):
    prod = production()
    defaults = dict(logins={"owner": OWNER, "approver": APPROVER, "machine": MACHINE}, ids=IDS, run_repo=RUN_ID, tokens=list(TOKENS.values()),
                    production_logins=[prod.approver_login, prod.machine_login], production_ids=sorted(prod.ids))
    defaults.update(kw)
    return e2e_pseudo.Identities(**defaults)


def fake_report(ids=None, overrides=None, free_text=True):
    """A complete report in which every assertion passed and the free-text fields hold logins, ids, an address, and a token-shaped string."""
    ids = ids or identities()
    clock = iter(range(1_700_000_000, 1_700_100_000, 3))
    rec = e2e_report.Recorder(ids, RUN_ID, clock=lambda: next(clock))
    prod = production()
    leaky = (f"{OWNER} {APPROVER.upper()} {MACHINE} {IDS['owner']} {RUN_ID}-tpl {RUN_ID} {prod.approver_login} {TOKEN_SHAPED} " + "x@y." + "example "
             + ".".join(["192", "0", "2", "7"])) if free_text else "plain"
    for phase in e2e_phases.PHASES:
        rec.begin(phase.id)
        for check in phase.checks:
            result = (overrides or {}).get(check.id, "pass")
            rec.record(check.id, result, {"note": leaky, "count": 3}, error=leaky if result == "fail" else None)
        rec.end(phase.id)
        rec.note(phase.id, "text", leaky)
    tool = {"platform_tag": "v1.2.3", "platform_commit": "a" * 40, "template_commit": "b" * 40, "python": "3.13.5", "git": "2.47.3", "os": "debian",
            "arch": "x86_64", "template_tags": ["v0.0.1", "v0.0.2"], "calls_by_role": {"owner": 70}, "calls_by_outcome": {"2xx": 100},
            "calls_vs_needed": {"owner": {"calls": 44, "needed": 51}, "approver": {"calls": 31, "needed": 49}, "machine": {"calls": 42, "needed": 51}},
            "rate_limit_start": 4000, "rate_limit_end": 3800}
    actors = {role: {"pseudonym": role, "token_type": "classic", "scopes": ["public_repo"]} for role in ("owner", "approver", "machine")}
    report = rec.build(mode="apply", exit_code=0, tool=tool, actors=actors)
    return report
