"""The git-data and repository-settings routes of the fake GitHub of the end-to-end tests (CR-39 design 15.9, plan row 11): blobs, trees (kept
flat: path to entry), commits, refs, tags, generate, the settings, security and Actions endpoints, collaborators. A mixin of `fake_e2e_github.Fake`.
The shapes are written by hand from GitHub's documented shapes and carry no identity; they are not verified against the real API."""
import base64
import hashlib

_R = r"/repos/(?P<owner>[^/]+)/(?P<repo>[^/]+)"
ACTION_DEFAULTS = {
    "": {"enabled": True, "allowed_actions": "all", "sha_pinning_required": False},
    "selected-actions": {"github_owned_allowed": False, "verified_allowed": False, "patterns_allowed": []},
    "workflow": {"default_workflow_permissions": "write", "can_approve_pull_request_reviews": True},
    "fork-pr-contributor-approval": {"approval_policy": "first_time_contributors"},
    "artifact-and-log-retention": {"days": 90},
}


def blob_sha(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()  # noqa: S324 (a git object name, not a security hash)


def fake_sha(*parts):
    return hashlib.sha1("\0".join(str(p) for p in parts).encode()).hexdigest()  # noqa: S324


def git_tree_sha(flat):
    """The id that git gives the tree of `flat` ({path: {mode, sha}}): nested trees, entries sorted as git sorts them (a directory as its name and
    a slash), so the fake answers the id that GitHub answers for the same files (design 17.4, C-5)."""
    root = {}
    for path, entry in flat.items():
        *folders, name = path.split("/")
        node = root
        for folder in folders:
            node = node.setdefault(folder, {})
        node[name] = (entry["mode"], entry["sha"])

    def build(node):
        rows = []
        for name, value in node.items():
            rows.append((name + "/", b"40000", name, bytes.fromhex(build(value))) if isinstance(value, dict)
                        else (name, value[0].encode(), name, bytes.fromhex(value[1])))
        body = b"".join(mode + b" " + name.encode() + b"\0" + raw for _, mode, name, raw in sorted(rows, key=lambda row: row[0].encode()))
        return hashlib.sha1(b"tree %d\0" % len(body) + body).hexdigest()  # noqa: S324
    return build(root)


def merge(into, extra):
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(into.get(key), dict):
            merge(into[key], value)
        else:
            into[key] = value


GIT_ROUTES = [
    ("POST", _R + r"/git/blobs", "r_blob"), ("POST", _R + r"/git/trees", "r_tree"), ("POST", _R + r"/git/commits", "r_commit"),
    ("POST", _R + r"/git/refs", "r_new_ref"), ("PATCH", _R + r"/git/refs/heads/(?P<ref>.+)", "r_move_ref"),
    ("GET", _R + r"/git/ref/tags/(?P<ref>.+)", "r_get_tag"), ("GET", _R + r"/git/trees/(?P<ref>.+)", "r_get_tree"),
    ("GET", _R + r"/commits", "r_list_commits"), ("POST", _R + r"/generate", "r_generate"), ("PATCH", _R, "r_patch_repo"),
    ("GET", _R + r"/vulnerability-alerts", "r_get_alerts"), ("PUT", _R + r"/vulnerability-alerts", "r_put_alerts"),
    ("GET", _R + r"/automated-security-fixes", "r_get_fixes"), ("PUT", _R + r"/automated-security-fixes", "r_put_fixes"),
    ("GET", _R + r"/private-vulnerability-reporting", "r_get_pvr"), ("PUT", _R + r"/private-vulnerability-reporting", "r_put_pvr"),
    ("GET", _R + r"/actions/permissions(?:/(?P<group>[a-z-]+))?", "r_get_actions"),
    ("PUT", _R + r"/actions/permissions(?:/(?P<group>[a-z-]+))?", "r_put_actions"),
    ("PUT", _R + r"/collaborators/(?P<login>[^/]+)", "r_invite"), ("GET", _R + r"/invitations", "r_repo_invitations"),
    ("GET", _R + r"/collaborators/(?P<login>[^/]+)/permission", "r_permission"),
]


class GitRoutes:
    # -- objects
    def put_blob(self, repo, data):
        sha = blob_sha(data)
        repo["blobs"][sha] = data
        return sha

    def make_tree(self, repo, flat):
        """Store a flat tree {path: {mode, type, sha}}; the tree's name is a function of its content."""
        tree = git_tree_sha(flat)
        repo["trees"][tree] = {p: dict(e) for p, e in flat.items()}
        return tree

    def make_commit(self, repo, tree, parents, message, author="fake"):
        sha = fake_sha("commit", tree, parents, message, len(repo["commits"]), author)
        repo["commits"][sha] = {"tree": tree, "parents": list(parents), "message": message, "author": author}
        return sha

    def files_of(self, repo, sha):
        """The files of a commit as {path: bytes}."""
        return {p: repo["blobs"][e["sha"]] for p, e in repo["trees"][repo["commits"][sha]["tree"]].items()}

    def modes_of(self, repo, sha):
        return {p: e["mode"] for p, e in repo["trees"][repo["commits"][sha]["tree"]].items()}

    def history(self, repo, sha):
        """The first-parent chain from `sha`, newest first."""
        chain = []
        while sha:
            chain.append(sha)
            parents = repo["commits"][sha]["parents"]
            sha = parents[0] if parents else None
        return chain

    def head(self, repo, branch=None):
        return repo["refs"].get(f"refs/heads/{branch or repo['default_branch']}")

    def push(self, repo, branch, files, message, parent, modes=None, author="machine"):
        """What a `git push` of one commit does: store the objects, move the branch, and return the commit name."""
        flat = {p: {"mode": (modes or {}).get(p, "100644"), "type": "blob", "sha": self.put_blob(repo, data)} for p, data in files.items()}
        sha = self.make_commit(repo, self.make_tree(repo, flat), [parent] if parent else [], message, author)
        repo["refs"][f"refs/heads/{branch}"] = sha
        if author == "machine":
            self.pushes.append((repo["name"], branch, sha))
        return sha

    def resolve(self, repo, ref):
        """A branch, a tag, or a tree name -> a flat tree."""
        for name in (f"refs/heads/{ref}", f"refs/tags/{ref}"):
            if name in repo["refs"]:
                return repo["trees"][repo["commits"][repo["refs"][name]]["tree"]]
        return repo["trees"].get(ref)

    # -- git data
    def r_blob(self, login, g, body, q):
        repo = self.repo(g)
        if not repo:
            return 404, {"message": "Not Found"}
        data = base64.b64decode(body["content"]) if body.get("encoding") == "base64" else body["content"].encode()
        return 201, {"sha": self.put_blob(repo, data)}

    def r_tree(self, login, g, body, q):
        repo = self.repo(g)
        if not repo:
            return 404, {"message": "Not Found"}
        base = body.get("base_tree")
        if base is not None and base not in repo["trees"]:
            return 422, {"message": "base tree not found"}
        flat = {p: dict(e) for p, e in (repo["trees"][base] if base else {}).items()}
        for entry in body["tree"]:
            if "content" in entry:
                altered = entry["content"] + " " if self.b.get("alter_blob") and entry["path"] == "README.md" else entry["content"]   # a server that changes a file
                sha = self.put_blob(repo, altered.encode())
            elif entry.get("sha") in repo["blobs"]:
                sha = entry["sha"]
            else:
                return 422, {"message": "tree entry without content or a known blob"}
            flat[entry["path"]] = {"mode": entry["mode"], "type": "blob", "sha": sha}
        return 201, {"sha": self.make_tree(repo, flat)}

    def r_commit(self, login, g, body, q):
        repo = self.repo(g)
        if not repo:
            return 404, {"message": "Not Found"}
        if body["tree"] not in repo["trees"] or any(p not in repo["commits"] for p in body.get("parents", [])):
            return 422, {"message": "unknown tree or parent"}
        sha = self.make_commit(repo, body["tree"], body.get("parents", []), body["message"], login)
        return 201, {"sha": sha, "tree": {"sha": body["tree"]}, "parents": [{"sha": p} for p in body.get("parents", [])]}

    def r_new_ref(self, login, g, body, q):
        repo = self.repo(g)
        if not repo:
            return 404, {"message": "Not Found"}
        if body["sha"] not in repo["commits"] or not body["ref"].startswith(("refs/heads/", "refs/tags/")):
            return 422, {"message": "Reference update failed"}
        if body["ref"] in repo["refs"]:
            return 422, {"message": "Reference already exists"}
        denied = self.ref_denied(repo, login, body["ref"])  # the ruleset of the pull-request mixin
        if denied:
            return denied
        repo["refs"][body["ref"]] = body["sha"]
        return 201, {"ref": body["ref"], "object": {"sha": body["sha"], "type": "commit"}}

    def r_move_ref(self, login, g, body, q):
        repo = self.repo(g)
        name = f"refs/heads/{g['ref']}"
        if not repo or name not in repo["refs"]:
            return 404, {"message": "Not Found"}
        if body["sha"] not in repo["commits"]:
            return 422, {"message": "Object does not exist"}
        if not body.get("force") and repo["refs"][name] not in self.history(repo, body["sha"]):
            return 422, {"message": "Update is not a fast forward"}
        repo["refs"][name] = body["sha"]
        return 200, {"ref": name, "object": {"sha": body["sha"], "type": "commit"}}

    def r_get_tag(self, login, g, body, q):
        repo = self.repo(g)
        sha = repo["refs"].get(f"refs/tags/{g['ref']}") if repo else None
        return (200, {"ref": f"refs/tags/{g['ref']}", "object": {"sha": sha, "type": "commit"}}) if sha else (404, {"message": "Not Found"})

    def r_get_tree(self, login, g, body, q):
        repo = self.repo(g)
        flat = self.resolve(repo, g["ref"]) if repo else None
        if flat is None:
            return 404, {"message": "Not Found"}
        return 200, {"sha": g["ref"], "truncated": False, "tree": [{"path": p, **e} for p, e in sorted(flat.items())]}

    def r_list_commits(self, login, g, body, q):
        repo = self.repo(g)
        if not repo:
            return 404, {"message": "Not Found"}
        if repo["ready_polls"] > 0:
            repo["ready_polls"] -= 1
            return 409, {"message": "Git Repository is empty."}
        head = self.head(repo)
        if not head:
            return 409, {"message": "Git Repository is empty."}
        count = int((q.get("per_page") or ["30"])[0])
        return 200, [{"sha": s, "commit": {"message": repo["commits"][s]["message"], "tree": {"sha": repo["commits"][s]["tree"]}},
                      "parents": [{"sha": p} for p in repo["commits"][s]["parents"]]} for s in self.history(repo, head)[:count]]

    def r_generate(self, login, g, body, q):
        template = self.repo(g)
        if not template or not template["is_template"]:
            return 404, {"message": "Not Found"}
        if f"{login}/{body['name']}" in self.repos:
            return 422, {"message": "name already exists on this account"}
        repo = self.new_repo(login, body["name"], private=bool(body.get("private", False)), ready_polls=int(self.b.get("generate_polls", 1)))
        source = self.head(template)
        files = self.files_of(template, source)
        if self.b.get("generate_differs"):
            files["extra.txt"] = b"not in the copy\n"
        self.push(repo, repo["default_branch"], files, "Initial commit", None, self.modes_of(template, source), author="github")
        return 201, self.repo_json(repo)

    # -- settings
    def r_patch_repo(self, login, g, body, q):
        repo = self.repo(g)
        if not repo:
            return 404, {"message": "Not Found"}
        if repo["owner"] != login:
            return 403, {"message": "Must have admin rights to Repository."}
        for key, value in body.items():
            if key == "is_template":
                repo["is_template"] = bool(value)
            elif isinstance(value, dict):
                merge(repo["settings"].setdefault(key, {}), value)
            else:
                repo["settings"][key] = value
        return 200, self.repo_json(repo)

    def r_get_alerts(self, login, g, body, q):
        repo = self.repo(g)
        return (204, None) if repo and repo["flags"].get("alerts") else (404, {"message": "Vulnerability alerts are disabled."})

    def r_get_fixes(self, login, g, body, q):
        repo = self.repo(g)
        return (200, {"enabled": bool(repo["flags"].get("fixes")), "paused": False}) if repo else (404, {"message": "Not Found"})

    def r_get_pvr(self, login, g, body, q):
        repo = self.repo(g)
        return (200, {"enabled": bool(repo["flags"].get("pvr"))}) if repo else (404, {"message": "Not Found"})

    def _put_flag(self, g, flag):
        repo = self.repo(g)
        if not repo:
            return 404, {"message": "Not Found"}
        repo["flags"][flag] = True
        return 204, None

    def r_put_alerts(self, login, g, body, q):
        return self._put_flag(g, "alerts")

    def r_put_fixes(self, login, g, body, q):
        return self._put_flag(g, "fixes")

    def r_put_pvr(self, login, g, body, q):
        return self._put_flag(g, "pvr")

    def r_get_actions(self, login, g, body, q):
        repo = self.repo(g)
        group = g.get("group") or ""
        if not repo or group not in ACTION_DEFAULTS:
            return 404, {"message": "Not Found"}
        return 200, {**ACTION_DEFAULTS[group], **repo["actions"].get(group, {})}

    def r_put_actions(self, login, g, body, q):
        repo = self.repo(g)
        group = g.get("group") or ""
        if not repo or group not in ACTION_DEFAULTS:
            return 404, {"message": "Not Found"}
        repo["actions"].setdefault(group, {}).update(body or {})
        return 204, None

    # -- collaborators
    def r_invite(self, login, g, body, q):
        repo = self.repo(g)
        if not repo:
            return 404, {"message": "Not Found"}
        if g["login"] not in self.accounts:
            return 404, {"message": "Not Found"}
        invitation = {"id": self.new_id(), "repo": f"{repo['owner']}/{repo['name']}", "invitee": g["login"], "state": "pending",
                      "permissions": (body or {}).get("permission", "push")}
        self.invitations.append(invitation)
        return 201, {"id": invitation["id"], "invitee": {"login": g["login"]}, "permissions": "write"}

    def r_repo_invitations(self, login, g, body, q):
        repo = self.repo(g)
        if not repo:
            return 404, {"message": "Not Found"}
        name = f"{repo['owner']}/{repo['name']}"
        return 200, [{"id": i["id"], "invitee": {"login": i["invitee"]}} for i in self.invitations if i["repo"] == name and i["state"] == "pending"]

    def r_permission(self, login, g, body, q):
        repo = self.repo(g)
        if not repo:
            return 404, {"message": "Not Found"}
        return 200, {"permission": "write" if g["login"] in repo["collaborators"] else "none"}
