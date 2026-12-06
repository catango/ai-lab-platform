"""The policy client of the end-to-end run (CR-39 design 15.4 guards G-5 to G-7 and G-9, plan row 11).

A request is built only for a (role, method, path template) triple of the policy table (e2e_table) and a repository of this run; anything else
raises `PolicyViolation` before a request exists. The client talks to `api.github.com` over https through `operator_lib.httpclient` (no
redirect, a timeout, a size cap, the token in one header). `read_only` makes the client refuse every method but GET (modes `--preflight`,
`--facts`, and the dry runs). A deletion needs the name pattern, the test owner, and the topic `e2e-throwaway` (G-6). Tokens are kept in the
per-role clients and never printed. The git host `github.com` is checked here (`git_remote`) and used by the git operations of row 12.
"""
import re
import time
import urllib.parse
from dataclasses import dataclass

from pr_contract.errors import ApiError, NotFound

from . import e2e_graphql as graphql
from . import e2e_table as table
from . import github
from .httpclient import Reply

ALLOWED_HOSTS = ("api.github.com", "github.com")
API_HOST = "api.github.com"
GIT_HOST = "github.com"
TOPIC = "e2e-throwaway"
RESEND_DELAY = 2                    # RL-3: seconds before the one resend of a GET
RESEND_STATUS = (502, 503, 504)     # RL-3: the answers that are resent, with a transport error
RUN_ID = re.compile(r"e2e-[a-z0-9]{8}")
RUN_NAME = re.compile(r"e2e-[a-z0-9]{8}(?:-tpl)?")
_SEG = r"(?![.]{1,2}(?:/|$))[A-Za-z0-9._-]+"
_KINDS = {"n": r"[1-9][0-9]{0,11}", "id": r"[1-9][0-9]{0,11}", "sha": r"[0-9a-f]{40}", "ref": rf"{_SEG}(?:/{_SEG})*", "path": rf"{_SEG}(?:/{_SEG})*",
          "login": r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})", "prod": r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})"}
_QUERY = re.compile(r"[A-Za-z0-9_.=&%,\[\]-]{0,200}")
_BRACE = re.compile(r"\{([a-z]+)\}")


class PolicyViolation(Exception):
    """A request outside the policy. `guard` is G-5, G-6, G-7, or G-9; the message is fixed text and holds no request value. Nothing was sent."""

    def __init__(self, guard, message):
        super().__init__(f"{guard}: {message}")
        self.guard = guard


class HttpStatus(ApiError):
    """An HTTP refusal (4xx but 404, or 5xx) read through a `RoleView`; `status` lets a caller tell a refused feature from a server failure."""

    def __init__(self, status):
        super().__init__(f"HTTP {status}")
        self.status = status


class RateLimited(Exception):
    """GitHub answered with a rate limit (429, or 403 with no budget left). The run stops; cleanup still tries."""


@dataclass(frozen=True)
class RunScope:
    """The repositories that a client may name: `<owner>/<run-id>` and `<owner>/<run-id>-tpl`, for the run ID of this run."""
    owner: str
    run_id: str

    def __post_init__(self):
        if not github.valid_login(self.owner) or not RUN_ID.fullmatch(self.run_id):
            raise ValueError("invalid owner or run ID")

    @property
    def run(self):
        return self.run_id

    @property
    def tpl(self):
        return f"{self.run_id}-tpl"

    def patterns(self):
        return re.escape(self.run), re.escape(self.tpl)


@dataclass(frozen=True)
class JanitorScope:
    """The janitor (`--cleanup`): any repository of the owner that matches the run-name pattern."""
    owner: str

    def __post_init__(self):
        if not github.valid_login(self.owner):
            raise ValueError("invalid owner")

    def patterns(self):
        return r"e2e-[a-z0-9]{8}", r"e2e-[a-z0-9]{8}-tpl"


@dataclass(frozen=True)
class CallRecord:
    role: str
    method: str
    template: str
    status: int


def _compile(rule, scope):
    run, tpl = scope.patterns()
    parts = {"owner": re.escape(scope.owner), "run": run, "tpl": tpl}

    def one(match):
        name = match.group(1)
        return f"(?P<{name}>{parts[name]})" if name in parts else f"(?P<{name}>{_KINDS[name]})"

    return re.compile(_BRACE.sub(one, re.escape(rule.template).replace(r"\{", "{").replace(r"\}", "}")))


def _transport(error):
    """True for the ApiError of a dropped connection (`HttpClient.exchange` words it `network error (...)`), not for a redirect or a bad body."""
    return str(error).startswith("network error")


def _graphql_limited(reply):
    """GitHub answers a GraphQL call over its limit with 200 and an `errors` body of type RATE_LIMITED (the status does not say it)."""
    errors = reply.body.get("errors") if isinstance(reply.body, dict) else None
    return isinstance(errors, list) and any(isinstance(e, dict) and (e.get("type") == "RATE_LIMITED" or "rate_limit" in str(e.get("code", "")).lower())
                                             for e in errors)


def status_class(status):
    return f"{status // 100}xx"


class PolicyClient:
    def __init__(self, scope, tokens, *, production_logins=(), read_only=False, opener=None, base=github.BASE, rules=table.RULES, sleep=time.sleep):
        parsed = urllib.parse.urlsplit(base)
        if parsed.scheme != "https" or parsed.hostname not in (API_HOST,) or parsed.port is not None or parsed.path not in ("", "/"):
            raise PolicyViolation("G-7", "the API base must be https on the GitHub API host")
        self.scope = scope
        self.sleep = sleep    # the wait of RL-3; tests pass a recorder and never wait
        self.read_only = bool(read_only)
        self._production = frozenset(login.lower() for login in production_logins)
        self._rules = tuple((rule, _compile(rule, scope)) for rule in rules)
        self._clients = {}
        self._git_token = (tokens or {}).get("machine")   # the one credential that leaves the client: the answer of the broker to git (row 12)
        for role in (*table.ROLES, "anon"):
            token = None if role == "anon" else (tokens or {}).get(role)
            if role != "anon" and not token:
                continue
            self._clients[role] = github.make_client(token, read_only=self.read_only, opener=opener)
        self.calls = []
        self.rate = {}        # role -> (remaining, reset) of the primary `core` limit, from the headers of the last response
        self._topics_ok = set()

    def __repr__(self):
        return f"PolicyClient(scope={self.scope!r}, roles={sorted(self._clients)}, read_only={self.read_only})"

    # -- the policy
    def authorize(self, role, method, path):
        """The (rule, groups) that allow this request, or PolicyViolation. Builds nothing and sends nothing."""
        if not isinstance(path, str) or not path.startswith("/") or "//" in path or "\\" in path or any(ord(c) < 33 or ord(c) == 127 for c in path):
            raise PolicyViolation("G-7", "the request path is not a plain path of the GitHub API")
        if method not in table.METHODS:
            raise PolicyViolation("G-7", "the method is not one the table knows")
        if self.read_only and method != "GET":
            raise PolicyViolation("G-7", "a write on a read-only client")
        bare, _, query = path.partition("?")
        if not _QUERY.fullmatch(query) or "%2e" in bare.lower() or "%2f" in bare.lower() or {".", ".."} & set(bare.split("/")):
            raise PolicyViolation("G-7", "the request path is not a plain path of the GitHub API")
        if role not in self._clients:
            raise PolicyViolation("G-7", "no token for this role")
        for rule, regex in self._rules:
            if rule.role != role or rule.method != method:
                continue
            found = regex.fullmatch(bare)
            if not found:
                continue
            if "prod" in found.groupdict() and found["prod"].lower() not in self._production:
                raise PolicyViolation("G-9", "the unauthenticated lookup is only for a production account named in the repository's own files")
            return rule, found.groupdict()
        if bare.startswith("/repos/"):
            raise PolicyViolation("G-5", "the request names a repository, a role, or a method outside this run's policy")
        raise PolicyViolation("G-7", "no entry of the policy table allows this request")

    def git_remote(self, repo):
        """The path of the https remote of a repository of this run on the git host, `/<owner>/<repo>.git`; a repository of another owner
        or run raises. The host is GIT_HOST; the caller (row 12) builds the URL from a literal listed in `operator_endpoints`."""
        if not (isinstance(repo, str) and RUN_NAME.fullmatch(repo) and (repo in (self.scope.run, self.scope.tpl) if isinstance(self.scope, RunScope)
                                                                       else True)):
            raise PolicyViolation("G-5", "the repository is not one of this run")
        return f"/{self.scope.owner}/{repo}.git"

    def git_credential(self, role):
        """The secret that the broker gives the `GIT_ASKPASS` helper for the git host: the machine token, for the machine role only (git pushes
        of the template scripts run as the machine account). None for any other role or without a token. The caller checks the host."""
        return self._git_token if role == "machine" and self._git_token else None

    # -- requests
    def request(self, role, method, path, body=None):
        """Send one request and return the Reply (any HTTP status; a rate limit raises RateLimited, a redirect raises ApiError)."""
        rule, groups = self.authorize(role, method, path)
        if rule.template == "/graphql":
            self._check_graphql(body)
        if method == "DELETE":
            self._check_delete(role, groups)
        reply = self._send(role, method, rule.template, path, body)
        if role == "owner" and method == "GET" and rule.template.endswith("/topics") and reply.status == 200 and isinstance(reply.body, dict) \
                and TOPIC in (reply.body.get("names") or []):
            self._topics_ok.add((groups.get("owner"), groups.get("run") or groups.get("tpl")))   # the read that G-6 asks for, made by the caller
        remaining = reply.headers.get("x-ratelimit-remaining")
        if remaining is not None and remaining.isdigit():
            seen = (int(remaining), reply.headers.get("x-ratelimit-reset", ""))
            resource = reply.headers.get("x-ratelimit-resource", "core")
            if resource != "graphql":   # a GraphQL answer carries the points left, which is not the `core` budget of the role
                self.rate[role] = seen
        if reply.status == 429 or (reply.status == 403 and (remaining == "0" or "retry-after" in reply.headers)):
            raise RateLimited("rate limited")
        if rule.template == "/graphql" and _graphql_limited(reply):
            raise RateLimited("rate limited (GraphQL error body)")
        return reply

    def _send(self, role, method, template, path, body):
        """One exchange, and the one resend of RL-3: only a GET (never a write, never GraphQL), once, after RESEND_DELAY seconds, after a transport
        error or an answer of RESEND_STATUS. A 403 with no budget and a 429 are not in the list: they come back and stop the run. Every attempt is
        a call of the account and is recorded, the first one too: an answer with its status, a transport error with status 0 (GitHub may have
        counted a request that never came back; `Engine.remaining` leaves status 0 out of what it subtracts)."""
        resend = method == "GET" and template != "/graphql"
        try:
            reply = self._once(role, method, template, path, body)
        except ApiError as error:
            if not (resend and _transport(error)):
                raise
            self.sleep(RESEND_DELAY)
            return self._once(role, method, template, path, body)
        if resend and reply.status in RESEND_STATUS:
            self.sleep(RESEND_DELAY)
            reply = self._once(role, method, template, path, body)
        return reply

    def _once(self, role, method, template, path, body):
        try:
            reply = self._clients[role].exchange(method, path, body)
        except ApiError as error:
            if _transport(error):
                self.calls.append(CallRecord(role, method, template, 0))
            raise
        self.calls.append(CallRecord(role, method, template, reply.status))
        return reply

    def _check_graphql(self, body):
        if not isinstance(self.scope, RunScope):
            raise PolicyViolation("G-5", "the janitor sends no GraphQL")
        found = graphql.violation(body, self.scope.owner, self.scope.run)
        if found:
            raise PolicyViolation(*found)

    def _check_delete(self, role, groups):
        name, owner = groups.get("run") or groups.get("tpl"), groups.get("owner")
        if not RUN_NAME.fullmatch(name or "") or owner != self.scope.owner:
            raise PolicyViolation("G-6", "a deletion needs the run-name pattern and the test owner")
        if (owner, name) not in self._topics_ok:   # no read of the topic since the last deletion: read it now (the janitor, a caller that did not)
            self.request(role, "GET", f"/repos/{owner}/{name}/topics")
        if (owner, name) not in self._topics_ok:
            raise PolicyViolation("G-6", f"a deletion needs the topic {TOPIC}")
        self._topics_ok.discard((owner, name))   # one deletion for one read: the next deletion of the name needs a read of its own

    def forget_topics(self):
        """Drop the topic reads that a deletion could use, so that each deletion reads the topic again (the janitor: a typed confirmation lies between)."""
        self._topics_ok.clear()

    # -- conveniences for the libraries that expect a client with get and request (githubstate)
    def view(self, role):
        return RoleView(self, role)


class RoleView:
    """`get` and `request` of one role, with the exceptions that `githubstate` expects: 404 raises NotFound, any other 4xx or 5xx ApiError."""

    def __init__(self, client, role):
        self._client, self._role = client, role
        self.read_only = client.read_only

    def get(self, path):
        return self.request("GET", path)

    def request(self, method, path, body=None):
        reply: Reply = self._client.request(self._role, method, path, body)
        if reply.status == 404:
            raise NotFound("not found")
        if reply.status >= 400:
            raise HttpStatus(reply.status)
        return reply.body
