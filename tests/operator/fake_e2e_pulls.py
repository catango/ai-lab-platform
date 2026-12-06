"""The ruleset, pull-request, review, check, and GraphQL routes of the fake GitHub of the end-to-end tests (CR-39 design 15.9, plan row 11).
A mixin of `fake_e2e_github.Fake`. The shapes are written by hand from GitHub's documented shapes and carry no identity; they are not verified
against the real API.

The checks are computed from the tree of the head commit, so that a test can see the gate act on content: `pr-contract` always succeeds (a switch
turns it red); `quality-gate` fails with the owned-drift finding when a file under `.claude/` differs from every version that the template
repository of the run ever held and `.template/overrides.toml` does not name it. The `red_check` switch makes the first pushed branch fail.
A merge needs a ready pull request, an approval by someone but the author, and green checks (else 405). A ruleset named `release-tags`
makes a tag creation by anyone but the owner a 422.
"""
import base64
import difflib

_R = r"/repos/(?P<owner>[^/]+)/(?P<repo>[^/]+)"
OWNED = ".claude/"
OVERRIDES = ".template/overrides.toml"

PULL_ROUTES = [
    ("POST", _R + r"/rulesets", "r_ruleset_create"), ("GET", _R + r"/rulesets", "r_ruleset_list"), ("GET", _R + r"/rulesets/(?P<id>[0-9]+)", "r_ruleset_get"),
    ("POST", _R + r"/pulls", "r_pull_open"), ("GET", _R + r"/pulls/(?P<n>[0-9]+)", "r_pull_get"), ("PATCH", _R + r"/pulls/(?P<n>[0-9]+)", "r_pull_patch"),
    ("GET", _R + r"/pulls/(?P<n>[0-9]+)/commits", "r_pull_commits"), ("PUT", _R + r"/pulls/(?P<n>[0-9]+)/merge", "r_pull_merge"),
    ("POST", _R + r"/pulls/(?P<n>[0-9]+)/reviews", "r_review"),
    ("PATCH", _R + r"/pulls/comments/(?P<id>[0-9]+)", "r_comment_edit"), ("GET", _R + r"/pulls/comments/(?P<id>[0-9]+)", "r_comment_get"),
    ("GET", _R + r"/commits/(?P<sha>[0-9a-f]{40})/check-runs", "r_checks"),
    ("GET", _R + r"/check-runs/(?P<id>[0-9]+)/annotations", "r_annotations"), ("GET", _R + r"/contents/(?P<path>.+)", "r_contents"),
    ("POST", r"/graphql", "r_graphql"),
]


class PullRoutes:
    # -- rulesets
    def r_ruleset_create(self, login, g, body, q):
        repo = self.repo(g)
        if not repo:
            return 404, {"message": "Not Found"}
        if repo["owner"] != login:
            return 403, {"message": "Must have admin rights to Repository."}
        if body.get("name") == self.b.get("ruleset_422") or any(r["name"] == body.get("name") for r in repo["rulesets"]):
            return 422, {"message": "Validation Failed"}
        stored = {**body, "id": self.new_id(), "source_type": "Repository", "source": f"{repo['owner']}/{repo['name']}"}
        repo["rulesets"].append(stored)
        return 201, stored

    def r_ruleset_list(self, login, g, body, q):
        repo = self.repo(g)
        return (200, [{"id": r["id"], "name": r["name"], "target": r["target"]} for r in repo["rulesets"]]) if repo else (404, {"message": "Not Found"})

    def r_ruleset_get(self, login, g, body, q):
        repo = self.repo(g)
        found = next((r for r in repo["rulesets"] if r["id"] == int(g["id"])), None) if repo else None
        return (200, found) if found else (404, {"message": "Not Found"})

    def ref_denied(self, repo, login, ref):
        if ref.startswith("refs/tags/") and login != repo["owner"] and any(r["name"] == "release-tags" for r in repo["rulesets"]):
            return 422, {"message": "Cannot create ref due to creations being restricted."}
        return None

    # -- checks
    def owned_drift(self, repo, sha):
        """The owned paths of the commit that differ from every version of the template and are not named by the overrides file."""
        files = self.files_of(repo, sha)
        template = self.repos.get(f"{repo['owner']}/{repo['name']}-tpl")
        known = {}
        if template:
            for commit in template["commits"]:
                for path, entry in template["trees"][template["commits"][commit]["tree"]].items():
                    known.setdefault(path, set()).add(entry["sha"])
        overrides = files.get(OVERRIDES, b"").decode("utf-8", "replace")
        sha_of = {p: e["sha"] for p, e in repo["trees"][repo["commits"][sha]["tree"]].items()}
        return sorted(p for p in files if p.startswith(OWNED) and sha_of[p] not in known.get(p, set()) and f'"{p}"' not in overrides)

    def check_runs(self, repo, sha):
        """The runs of ci.yml and pr-contract.yml as at v0.1.0 of the template: `pr-contract` (a workflow of its own), `plan`, the leg
        `quality-gate-amd64` that runs the gate script, and the aggregate `quality-gate` that only needs the others. The gate writes its findings to
        stdout and the step summary, so by default the leg's annotation is only the exit line (`real_gate_shape`); the fixture default assumes the
        template change that makes the gate write an annotation per finding (a decision of the approver, point of the review)."""
        if sha not in repo["checks"]:
            drift = self.owned_drift(repo, sha) if sha in repo["commits"] else []
            first = [s for (name, b, s) in self.pushes if name == repo["name"]][:1] == [sha]
            red = self.b.get("red_check") == "init" and first
            failing = bool(drift or red)
            exit_line = [{"path": ".github", "message": "Process completed with exit code 1."}]
            findings = [{"path": p, "message": f"{p}:1: owned file changed without an entry in .template/overrides.toml"} for p in drift]
            leg_notes = exit_line if self.b.get("real_gate_shape") else (findings or exit_line)
            ok = lambda name, notes=(): {"id": self.new_id(), "name": name, "conclusion": "success", "annotations": list(notes)}  # noqa: E731
            runs = [{**ok("pr-contract"), "conclusion": "failure" if self.b.get("red_pr_contract") else "success"}, ok("plan"),
                    {**ok("quality-gate-amd64"), "conclusion": "failure" if failing else "success", "annotations": leg_notes if failing else []},
                    {**ok("quality-gate"), "conclusion": "failure" if failing else "success", "annotations": exit_line if failing else []}]
            repo["checks"][sha] = {"polls": 0, "runs": runs}
        return repo["checks"][sha]

    def r_checks(self, login, g, body, q):
        repo = self.repo(g)
        if not repo:
            return 404, {"message": "Not Found"}
        entry = self.check_runs(repo, g["sha"])
        role = self.accounts[login]["role"]
        # The approver sees the workflows start one after the other (3 polls: only pr-contract, then the leg still running, then everything); the
        # machine's two polls of a head see pr-contract first and everything the second time (RL-2 plans 3 and 2 rounds)
        entry["polls"] = entry.get("seen", {}).get(role, 0) + 1
        entry.setdefault("seen", {})[role] = entry["polls"]
        if role == "machine" and entry["polls"] > 1:
            entry["polls"] = 3
        if self.b.get("checks_never") and role == "approver":
            entry["polls"] = min(entry["polls"], 2)   # the leg never completes
        # One workflow at a time, as they start: the first poll shows pr-contract only, the second adds ci.yml's first jobs (the leg still running),
        # the third has everything.
        shown = entry["runs"][:1] if entry["polls"] == 1 else entry["runs"][:3] if entry["polls"] == 2 else entry["runs"]
        listed = [{"id": r["id"], "name": r["name"], "status": "in_progress" if entry["polls"] == 2 and r["name"].startswith("quality-gate") else "completed",
                   "conclusion": None if entry["polls"] == 2 and r["name"].startswith("quality-gate") else r["conclusion"]} for r in shown]
        return 200, {"total_count": len(listed), "check_runs": listed}

    def r_annotations(self, login, g, body, q):
        repo = self.repo(g)
        runs = [r for e in repo["checks"].values() for r in e["runs"]] if repo else []
        found = next((r for r in runs if r["id"] == int(g["id"])), None)
        return (200, [{"path": a["path"], "message": a["message"], "annotation_level": "failure"} for a in found["annotations"]]) if found else (404, {"message": "Not Found"})

    def r_contents(self, login, g, body, q):
        repo = self.repo(g)
        data = self.files_of(repo, self.head(repo)).get(g["path"]) if repo and self.head(repo) else None
        if data is None:
            return 404, {"message": "Not Found"}
        return 200, {"type": "file", "path": g["path"], "encoding": "base64", "content": base64.b64encode(data).decode("ascii")}

    # -- pull requests
    def pull_json(self, repo, pr):
        return {"number": pr["number"], "node_id": f"PR_{repo['name']}_{pr['number']}", "state": pr["state"], "draft": pr["draft"], "merged": pr["merged"], "title": pr["title"], "body": pr["body"],
                "user": {"login": pr["author"]}, "head": {"ref": pr["head"], "sha": repo["refs"].get(f"refs/heads/{pr['head']}")},
                "base": {"ref": pr["base"]}}

    def pull(self, g):
        repo = self.repo(g)
        return repo, (repo["pulls"].get(int(g["n"])) if repo else None)

    def r_pull_open(self, login, g, body, q):
        repo = self.repo(g)
        if not repo:
            return 404, {"message": "Not Found"}
        if f"refs/heads/{body['head']}" not in repo["refs"] or f"refs/heads/{body['base']}" not in repo["refs"]:
            return 422, {"message": "Validation Failed: head or base is not a branch"}
        number = len(repo["pulls"]) + 1
        repo["pulls"][number] = {"number": number, "state": "open", "draft": bool(body.get("draft")), "merged": False, "title": body["title"],
                                 "body": body.get("body", ""), "author": login, "head": body["head"], "base": body["base"], "reviews": [], "approved": False}
        return 201, self.pull_json(repo, repo["pulls"][number])

    def r_pull_get(self, login, g, body, q):
        repo, pr = self.pull(g)
        return (200, self.pull_json(repo, pr)) if pr else (404, {"message": "Not Found"})

    def r_pull_patch(self, login, g, body, q):
        repo, pr = self.pull(g)
        if not pr:
            return 404, {"message": "Not Found"}
        for key in ("title", "body"):
            if key in body:
                pr[key] = body[key]
        return 200, self.pull_json(repo, pr)

    def r_pull_commits(self, login, g, body, q):
        repo, pr = self.pull(g)
        if not pr:
            return 404, {"message": "Not Found"}
        chain = self.history(repo, repo["refs"][f"refs/heads/{pr['head']}"])
        base = self.head(repo, pr["base"])
        return 200, [{"sha": s} for s in reversed(chain[:chain.index(base)] if base in chain else chain[:1])]

    def r_pull_merge(self, login, g, body, q):
        repo, pr = self.pull(g)
        if not pr:
            return 404, {"message": "Not Found"}
        head = repo["refs"][f"refs/heads/{pr['head']}"]
        green = all(r["conclusion"] == "success" for r in self.check_runs(repo, head)["runs"])
        if pr["state"] != "open" or pr["draft"] or not pr["approved"] or not green:
            return 405, {"message": "Pull Request is not mergeable"}
        base = self.head(repo, pr["base"])
        merged = self.make_commit(repo, repo["commits"][head]["tree"], [base], f"{pr['title']} (#{pr['number']})", login)
        repo["refs"][f"refs/heads/{pr['base']}"] = merged
        pr["state"], pr["merged"] = "closed", True
        return 200, {"merged": True, "sha": merged, "message": "Pull Request successfully merged"}

    # -- reviews and comments
    def r_review(self, login, g, body, q):
        repo, pr = self.pull(g)
        if not pr:
            return 404, {"message": "Not Found"}
        if body.get("event") == "APPROVE":
            if login == pr["author"]:
                return 422, {"message": "Can not approve your own pull request"}
            pr["approved"] = True
        for item in body.get("comments", []):
            if item.get("line") not in self.diff_lines(repo, pr, item.get("path")):
                return 422, {"message": "Validation Failed: pull_request_review_thread.line must be part of the diff"}
        for item in body.get("comments", []):
            cid = self.new_id()
            comment = {"id": cid, "thread": f"PRRT_{cid}", "pr": pr["number"], "author": login, "body": item["body"], "path": item["path"],
                       "created": self.tick(), "updated": None, "editor": None, "edits": 0, "replies": []}
            repo["comments"][cid] = comment
        return 200, {"id": self.new_id(), "state": "APPROVED" if body.get("event") == "APPROVE" else "COMMENTED"}

    def diff_lines(self, repo, pr, path):
        """The new-file lines of `path` that the PR's diff shows: the added or changed lines and three lines of context around them."""
        head, base = repo["refs"][f"refs/heads/{pr['head']}"], self.head(repo, pr["base"])
        after = self.files_of(repo, head).get(path)
        if after is None:
            return set()
        before = self.files_of(repo, base).get(path, b"").decode().splitlines()
        after = after.decode().splitlines()
        shown = set()
        for tag, _, _, j1, j2 in difflib.SequenceMatcher(None, before, after).get_opcodes():
            if tag != "equal":
                shown.update(range(max(1, j1 + 1 - 3), min(len(after), j2 + 3) + 1))
        return shown

    def tick(self):
        self.clock = getattr(self, "clock", 0) + 1
        return f"2024-01-01T00:00:{self.clock:02d}Z"

    def r_comment_edit(self, login, g, body, q):
        repo = self.repo(g)
        comment = repo["comments"].get(int(g["id"])) if repo else None
        if not comment:
            return 404, {"message": "Not Found"}
        if login != comment["author"] and self.b.get("edit_refused"):
            return 403, {"message": "Forbidden"}
        comment.update(body=body["body"], updated=self.tick(), editor=login, edits=comment["edits"] + 1)
        return 200, {"id": comment["id"], "body": comment["body"], "updated_at": comment["updated"], "user": {"login": comment["author"]}}

    def r_comment_get(self, login, g, body, q):
        repo = self.repo(g)
        comment = repo["comments"].get(int(g["id"])) if repo else None
        if not comment:
            return 404, {"message": "Not Found"}
        return 200, {"id": comment["id"], "body": comment["body"], "updated_at": comment["updated"] or comment["created"], "user": {"login": comment["author"]}}

    # -- GraphQL: the three documents of the template's scripts and of the engine, told apart by their first field
    def r_graphql(self, login, g, body, q):
        query, variables = (body or {}).get("query", ""), (body or {}).get("variables") or {}
        repo = self.repos.get(f"{variables.get('owner', '')}/{variables.get('name', '')}") or next(iter(self.repos_of_login(login)), None)
        node = str(variables.get("id", ""))
        if "reviewThreads" in query:
            return 200, {"data": {"repository": {"pullRequest": {"reviewThreads": {"pageInfo": {"hasNextPage": False, "endCursor": None},
                                                                                                          "nodes": self.thread_nodes(repo, int(variables.get("number", 0)))}}}}}
        if "markPullRequestReadyForReview" in query:
            pr = next((p for r in self.repos.values() for p in r["pulls"].values() if f"PR_{r['name']}_{p['number']}" == node), None)
            if not pr:
                return 200, {"errors": [{"message": "not found"}]}
            pr["draft"] = False
            return 200, {"data": {"markPullRequestReadyForReview": {"pullRequest": {"isDraft": False}}}}
        if "addPullRequestReviewThreadReply" in query:
            comment = next((c for r in self.repos.values() for c in r["comments"].values() if c["thread"] == variables.get("thread")), None)
            if not comment:
                return 200, {"errors": [{"message": "not found"}]}
            comment["replies"].append({"id": self.new_id(), "author": login, "body": variables.get("body", "")})
            return 200, {"data": {"addPullRequestReviewThreadReply": {"comment": {"id": "x"}}}}
        return 200, {"errors": [{"message": "unsupported document"}]}

    def repos_of_login(self, login):
        return [r for r in self.repos.values() if r["owner"] == login or login in r["collaborators"]]

    def thread_nodes(self, repo, number):
        nodes = []
        for c in (repo["comments"].values() if repo else []):
            if c["pr"] != number:
                continue
            first = {"databaseId": c["id"], "body": c["body"], "lastEditedAt": c["updated"], "author": {"login": c["author"]},
                     "editor": {"login": c["editor"]} if c["editor"] else None, "userContentEdits": {"totalCount": c["edits"]}}
            replies = [{"databaseId": r["id"], "body": r["body"], "lastEditedAt": None, "author": {"login": r["author"]}, "editor": None,
                        "userContentEdits": {"totalCount": 0}} for r in c["replies"]]
            nodes.append({"id": c["thread"], "isResolved": False, "comments": {"nodes": [first, *replies]}})
        return nodes

