"""A fake GitHub for the end-to-end engine tests (CR-39 design 15.9, plan row 11): a small HTTP server on loopback, standard library only.

`Fake` holds the state that the phases read (accounts, repositories, git objects, rulesets, invitations, pull requests, checks, review comments
with their editors) and answers the REST and GraphQL calls of the policy table with shapes written by hand from GitHub's documented shapes. They
carry no identity and are not verified against the real API. `behaviours` switches come from `fixtures/e2e/fake-behaviours.toml`. Every request
is logged with the role of its token, so a test can compare what a run did with the plan. `Fake.opener()` returns the opener that the policy
client uses: it sends `https://api.github.com/...` to the loopback server and follows no redirect.
"""
import http.server
import json
import pathlib
import re
import threading
import tomllib
import urllib.error
import urllib.parse
import urllib.request

import helpers  # noqa: F401
from fake_e2e_git import GIT_ROUTES, GitRoutes, blob_sha, fake_sha  # noqa: F401
from fake_e2e_pulls import PULL_ROUTES, PullRoutes
from pr_contract.api import _NoRedirect

BEHAVIOURS = pathlib.Path(__file__).parent / "fixtures" / "e2e" / "fake-behaviours.toml"


def load_behaviour(name):
    with open(BEHAVIOURS, "rb") as handle:
        return dict(tomllib.load(handle)[name])


class Fake(GitRoutes, PullRoutes):
    def __init__(self, behaviour="default"):
        self.b = load_behaviour(behaviour)
        self.lock = threading.RLock()
        self.accounts = {}   # login -> {"id", "type", "token", "role", "scopes"}
        self.repos = {}      # "owner/name" -> repo state
        self.invitations = []
        self.log = []        # (role, method, path)
        self.pushes = []     # (repository, branch, commit) of the machine account's git pushes
        self.requests = 0
        self.next_id = 1000
        self.counter = {}
        self.server = None

    # -- accounts
    def add_account(self, role, login, uid, token, account_type="User", scopes=None):
        self.accounts[login] = {"id": uid, "type": account_type, "token": token, "role": role, "scopes": scopes}

    def by_token(self, token):
        return next((login for login, a in self.accounts.items() if a["token"] == token), None)

    def new_id(self):
        with self.lock:
            self.next_id += 1
            return self.next_id

    # -- server
    def __enter__(self):
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, *args):
                pass

            def _serve(self):
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                try:
                    body = json.loads(raw) if raw else None
                except ValueError:
                    body = None
                auth = self.headers.get("Authorization", "")
                token = auth[7:] if auth.startswith("Bearer ") else None
                status, payload, headers = fake.handle(self.command, self.path, body, token)
                if status == 0:  # a dropped connection: no answer at all
                    self.close_connection = True
                    return
                data = b"" if payload is None else json.dumps(payload).encode()
                self.send_response(status)
                for key, value in headers.items():
                    self.send_header(key, str(value))
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _serve

        self.server = http.server.ThreadingHTTPServer(("localhost", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
        return False

    @property
    def port(self):
        return self.server.server_address[1]

    def opener(self):
        return LoopbackOpener(self.port)

    # -- request handling
    def handle(self, method, target, body, token):
        path, _, query = target.partition("?")
        login = self.by_token(token) if token else None
        role = self.accounts[login]["role"] if login else ("anon" if not token else "unknown")
        with self.lock:
            self.requests += 1
            self.log.append((role, method, path))
            limit = self.b.get("rate_limit_after")
            if limit is not None and self.requests > limit:
                return 429, {"message": "rate limited"}, {"x-ratelimit-remaining": "0", "retry-after": "60"}
            if self.b.get("redirect"):
                return 302, None, {"Location": "https://redirect.invalid/elsewhere"}
            if token and login is None:
                return 401, {"message": "Bad credentials"}, {}
            for item in self.b.get("fail_requests", ()):
                failing, fragment, status = item[:3]
                if failing == method and fragment in path:
                    return status, ({"message": "injected failure"} if len(item) < 4 else item[3]), {}
            for verb, regex, name in ROUTES:
                found = verb == method and regex.fullmatch(path)
                if found:
                    status, payload = getattr(self, name)(login, found.groupdict(), body, urllib.parse.parse_qs(query))
                    headers = {"x-ratelimit-remaining": "4000", "x-ratelimit-reset": "1700000000"}
                    if name == "r_user" and login:
                        scopes = self.accounts[login]["scopes"]
                        if scopes is not None:
                            headers["x-oauth-scopes"] = ", ".join(scopes)
                    return status, payload, headers
            return 404, {"message": "Not Found"}, {}

    def calls(self, include_anon=True):
        return [(r, m, p) for r, m, p in self.log if include_anon or r != "anon"]

    def writes(self):
        return [c for c in self.log if c[1] != "GET"]

    # -- accounts and users
    def r_user(self, login, g, body, q):
        if not login:
            return 401, {"message": "Requires authentication"}
        a = self.accounts[login]
        return 200, {"login": login, "id": a["id"], "type": a["type"]}

    def r_public_user(self, login, g, body, q):
        a = self.accounts.get(g["login"])
        return (200, {"login": g["login"], "id": a["id"], "type": a["type"]}) if a else (404, {"message": "Not Found"})

    def r_rate_limit(self, login, g, body, q):
        core = {"limit": self.b.get("limit", 5000), "remaining": self.b.get("remaining", 4000), "reset": 1700000000}
        if self.b.get("no_limit"):
            del core["limit"]
        return 200, {"resources": {"core": core}}

    def r_user_repos(self, login, g, body, q):
        mine = [r for r in self.repos.values() if r["owner"] == login or login in r["collaborators"]]
        if q.get("affiliation") == ["collaborator"]:
            mine = [r for r in mine if r["owner"] != login]
        return 200, [{"name": r["name"], "full_name": f"{r['owner']}/{r['name']}", "owner": {"login": r["owner"]}} for r in mine]

    def r_invitations(self, login, g, body, q):
        return 200, [{"id": i["id"], "repository": {"name": i["repo"].split("/")[1], "full_name": i["repo"]}}
                     for i in self.invitations if i["invitee"] == login and i["state"] == "pending" and not self._hidden(i)]

    def _hidden(self, invitation):
        return self.b.get("invitation_never") == self.accounts[invitation["invitee"]]["role"]

    def r_accept(self, login, g, body, q):
        found = next((i for i in self.invitations if i["id"] == int(g["id"]) and i["invitee"] == login and i["state"] == "pending"), None)
        if not found or self._hidden(found):
            return 404, {"message": "Not Found"}
        found["state"] = "accepted"
        self.repos[found["repo"]]["collaborators"].add(login)
        return 204, None

    # -- repositories
    def new_repo(self, owner, name, **extra):
        repo = {"owner": owner, "name": name, "private": False, "is_template": False, "topics": [], "default_branch": "main", "collaborators": set(),
                "blobs": {}, "trees": {}, "commits": {}, "refs": {}, "ready_polls": 0, "settings": {}, "flags": {}, "actions": {},
                "rulesets": [], "pulls": {}, "comments": {}, "checks": {}}
        repo.update(extra)
        self.repos[f"{owner}/{name}"] = repo
        return repo

    def repo_json(self, repo):
        return {**repo["settings"], "name": repo["name"], "full_name": f"{repo['owner']}/{repo['name']}", "private": repo["private"],
                "is_template": repo["is_template"], "topics": list(repo["topics"]), "default_branch": repo["default_branch"],
                "owner": {"login": repo["owner"]}}

    def repo(self, g):
        key = f"{g['owner']}/{g.get('repo') or g.get('run') or g.get('tpl')}"
        # GitHub treats the owner and the repository name case-insensitively in a path; the fake does too (the keys keep the stored case)
        return self.repos.get(key) or next((r for k, r in self.repos.items() if k.lower() == key.lower()), None)

    def r_create_repo(self, login, g, body, q):
        if f"{login}/{body['name']}" in self.repos:
            return 422, {"message": "name already exists on this account"}
        repo = self.new_repo(login, body["name"], private=bool(body.get("private", False)))
        if body.get("auto_init"):
            self.push(repo, repo["default_branch"], {"README.md": b"# initial\n"}, "Initial commit", None, author="github")
        return 201, self.repo_json(repo)

    def r_get_repo(self, login, g, body, q):
        repo = self.repo(g)
        return (200, self.repo_json(repo)) if repo else (404, {"message": "Not Found"})

    def r_delete_repo(self, login, g, body, q):
        repo = self.repo(g)
        if not repo:
            return 404, {"message": "Not Found"}
        if repo["owner"] != login:
            return 403, {"message": "Must have admin rights to Repository."}
        del self.repos[f"{repo['owner']}/{repo['name']}"]
        self.invitations = [i for i in self.invitations if i["repo"] != f"{repo['owner']}/{repo['name']}"]
        return 204, None

    def r_get_topics(self, login, g, body, q):
        repo = self.repo(g)
        return (200, {"names": list(repo["topics"])}) if repo else (404, {"message": "Not Found"})

    def r_put_topics(self, login, g, body, q):
        repo = self.repo(g)
        if not repo:
            return 404, {"message": "Not Found"}
        repo["topics"] = list(body["names"])
        return 200, {"names": repo["topics"]}


ROUTES = []


def route(verb, pattern, name):
    ROUTES.append((verb, re.compile(pattern), name))


_R = r"/repos/(?P<owner>[^/]+)/(?P<repo>[^/]+)"
route("GET", r"/user", "r_user")
route("GET", r"/users/(?P<login>[^/]+)", "r_public_user")
route("GET", r"/rate_limit", "r_rate_limit")
route("GET", r"/user/repos", "r_user_repos")
route("GET", r"/user/repository_invitations", "r_invitations")
route("PATCH", r"/user/repository_invitations/(?P<id>[0-9]+)", "r_accept")
route("POST", r"/user/repos", "r_create_repo")
route("GET", _R, "r_get_repo")
route("DELETE", _R, "r_delete_repo")
route("GET", _R + r"/topics", "r_get_topics")
route("PUT", _R + r"/topics", "r_put_topics")
for verb, pattern, name in (*GIT_ROUTES, *PULL_ROUTES):
    route(verb, pattern, name)


class LoopbackOpener:
    """The opener of the policy client in tests: `https://api.github.com/...` goes to the loopback server. No redirect is followed."""

    def __init__(self, port):
        self.port = port
        self._inner = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)
        self.seen_hosts = []

    def open(self, request, timeout=None):
        parts = urllib.parse.urlsplit(request.full_url)
        self.seen_hosts.append((parts.scheme, parts.hostname))
        if (parts.scheme, parts.hostname) != ("https", "api.github.com"):
            raise urllib.error.URLError("the test opener only serves the GitHub API host")
        url = f"http://localhost:{self.port}{parts.path}" + (f"?{parts.query}" if parts.query else "")
        forwarded = urllib.request.Request(url, data=request.data, headers=dict(request.header_items()), method=request.get_method())
        return self._inner.open(forwarded, timeout=timeout)
