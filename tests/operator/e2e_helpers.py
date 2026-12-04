"""Shared setup for the end-to-end engine tests: the loopback-only socket guard, the production values of this repository, and a world of
fake accounts around the fake GitHub. No login, id, or token of a real account is written here: the production values are read from the
repository's own files, and the test accounts are invented."""
import ipaddress
import socket

import helpers  # noqa: F401
from operator_lib import e2e_guards, e2e_policy

import fake_e2e_github as fakes

OWNER, APPROVER, MACHINE = "exampleowner", "exampleapprover", "examplemachine"
IDS = {"owner": 9101, "approver": 9102, "machine": 9103}
RUN_ID = "e2e-abcd1234"
TOKENS = {role: f"fake-token-{role}-" + "x" * 20 for role in IDS}


class ForbiddenSocket(BaseException):
    """The suite tried to open a socket to an address that is not loopback. A BaseException, so no `except Exception` hides it."""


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

    def client(self, *, read_only=False, scope=None, opener=None):
        return e2e_policy.PolicyClient(scope or e2e_policy.RunScope(self.typed["owner"], RUN_ID), self.tokens,
                                       production_logins=[self.prod.approver_login, self.prod.machine_login], read_only=read_only,
                                       opener=opener or self.fake.opener())
