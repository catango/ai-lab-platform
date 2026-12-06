"""The policy table of the end-to-end run (CR-39 design 15.4 G-7 and 15.6, plan row 11): data, no code path of its own.

A request is built only for a (role, method, path template) triple of this table (e2e_policy). Each line is `role METHOD template tags`.
A template starts with `/`; `{owner}` is the test owner, `{run}` and `{tpl}` are the two repositories of the run (or, for the janitor, any
repository that matches the run-name pattern), `{prod}` a production login (G-9, unauthenticated), and the other names are checked segments
(`{n}` and `{id}` numbers, `{sha}` 40 hexadecimal characters, `{ref}` a branch, tag, or tree name, `{login}`). The `tags` name the
permission that the call needs (PERMISSIONS); the dry run prints, per token, the union of the tags of its calls and git operations, so the
table and the permissions cannot drift. The GitHub permission names are what the design expects: the first account setup confirms them.

The calls of the template scripts (through the credential broker of plan row 12) are the forms of the template's `gh` grammar
(`template-dev/e2e/gh-grammar.toml`): `rest-get` (a GET of `repos/...`), `rest-write-input` (POST or PATCH with a body), `rest-write-field`
(a REST path with `-f`), and `graphql`. The machine lines below that carry the tag `broker` are those calls, as the scripts of the template
at `v0.1.0` make them (`scripts/lib/cr_tools/client.py`, `scripts/lib/template_sync/publish.py`).
"""
from dataclasses import dataclass

# Tag -> (classic token scopes, fine-grained permissions as name -> level).
PERMISSIONS = {
    "none": ((), {}),
    "meta": ((), {"Metadata": "read"}),
    "repo": (("public_repo",), {"Administration": "write"}),
    "contents": (("public_repo",), {"Contents": "write"}),
    "workflow": (("workflow",), {"Workflows": "write"}),
    "actions": (("public_repo",), {"Actions": "write"}),
    "actions-read": ((), {"Actions": "read"}),
    "delete": (("delete_repo",), {"Administration": "write"}),
    "pulls": (("public_repo",), {}),
    "gitpush": (("public_repo", "workflow"), {}),
}
ROLES = ("owner", "approver", "machine")
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
# A fine-grained token has no scope header: a role whose token type is fine-grained records its scopes as unknown (S0).
TOKEN_TYPE = {"owner": "fine-grained", "approver": "classic", "machine": "classic"}

_TABLE = """
anon     GET     /users/{prod}                                                none
owner    GET     /user                                                        meta
approver GET     /user                                                        meta
machine  GET     /user                                                        meta
owner    GET     /rate_limit                                                  meta
approver GET     /rate_limit                                                  meta
machine  GET     /rate_limit                                                  meta
approver GET     /users/{owner}/repos                                         meta
owner    GET     /user/repos                                                  meta
approver GET     /user/repos                                                  meta
machine  GET     /user/repos                                                  meta
approver GET     /user/repository_invitations                                 meta
machine  GET     /user/repository_invitations                                 meta
approver PATCH   /user/repository_invitations/{id}                            meta
machine  PATCH   /user/repository_invitations/{id}                            meta
owner    POST    /user/repos                                                  repo
owner    PUT     /repos/{owner}/{tpl}/topics                                  repo
owner    PUT     /repos/{owner}/{tpl}/actions/permissions                     actions
owner    POST    /repos/{owner}/{tpl}/git/blobs                               contents
owner    POST    /repos/{owner}/{tpl}/git/trees                               contents,workflow
owner    POST    /repos/{owner}/{tpl}/git/commits                             contents
owner    PATCH   /repos/{owner}/{tpl}/git/refs/heads/{ref}                    contents,workflow
owner    POST    /repos/{owner}/{tpl}/git/refs                                contents
owner    PATCH   /repos/{owner}/{tpl}                                         repo
owner    GET     /repos/{owner}/{tpl}                                         meta
owner    GET     /repos/{owner}/{tpl}/commits                                 meta
owner    GET     /repos/{owner}/{tpl}/git/trees/{ref}                         meta
owner    POST    /repos/{owner}/{tpl}/generate                                repo
owner    PUT     /repos/{owner}/{run}/topics                                  repo
owner    GET     /repos/{owner}/{run}                                         meta
owner    GET     /repos/{owner}/{run}/commits                                 meta
owner    GET     /repos/{owner}/{run}/git/trees/{ref}                         meta
owner    PATCH   /repos/{owner}/{run}                                         repo
owner    GET     /repos/{owner}/{run}/vulnerability-alerts                    repo
owner    GET     /repos/{owner}/{run}/automated-security-fixes                repo
owner    GET     /repos/{owner}/{run}/private-vulnerability-reporting         repo
owner    PUT     /repos/{owner}/{run}/vulnerability-alerts                    repo
owner    PUT     /repos/{owner}/{run}/automated-security-fixes                repo
owner    PUT     /repos/{owner}/{run}/private-vulnerability-reporting         repo
owner    GET     /repos/{owner}/{run}/actions/permissions                     actions-read
owner    GET     /repos/{owner}/{run}/actions/permissions/selected-actions    actions-read
owner    GET     /repos/{owner}/{run}/actions/permissions/workflow            actions-read
owner    GET     /repos/{owner}/{run}/actions/permissions/fork-pr-contributor-approval  actions-read
owner    GET     /repos/{owner}/{run}/actions/permissions/artifact-and-log-retention    actions-read
owner    PUT     /repos/{owner}/{run}/actions/permissions                     actions
owner    PUT     /repos/{owner}/{run}/actions/permissions/selected-actions    actions
owner    PUT     /repos/{owner}/{run}/actions/permissions/workflow            actions
owner    PUT     /repos/{owner}/{run}/actions/permissions/fork-pr-contributor-approval  actions
owner    PUT     /repos/{owner}/{run}/actions/permissions/artifact-and-log-retention    actions
owner    PUT     /repos/{owner}/{run}/collaborators/{login}                   repo
owner    POST    /repos/{owner}/{run}/rulesets                                repo
owner    GET     /repos/{owner}/{run}/rulesets/{id}                           repo
machine  POST    /repos/{owner}/{run}/rulesets                                none
machine  POST    /repos/{owner}/{run}/git/refs                                none
machine  GET     /repos/{owner}/{run}                                         meta
approver GET     /repos/{owner}/{run}                                         meta
approver GET     /repos/{owner}/{run}/commits                                 meta
machine  GET     /repos/{owner}/{tpl}                                         meta
machine  GET     /repos/{owner}/{run}/commits/{sha}/check-runs                meta
machine  GET     /repos/{owner}/{run}/check-runs/{id}/annotations             meta
machine  PUT     /repos/{owner}/{run}/pulls/{n}/merge                         pulls
machine  POST    /repos/{owner}/{run}/pulls/{n}/reviews                       pulls
machine  PATCH   /repos/{owner}/{run}/pulls/comments/{id}                     pulls
machine  GET     /repos/{owner}/{run}/pulls/comments/{id}                     meta
machine  POST    /graphql                                                     pulls
machine  POST    /repos/{owner}/{run}/pulls                                   broker,pulls
machine  GET     /repos/{owner}/{run}/pulls/{n}                               broker
machine  PATCH   /repos/{owner}/{run}/pulls/{n}                               broker,pulls
machine  GET     /repos/{owner}/{run}/pulls/{n}/commits                       broker
machine  GET     /repos/{owner}/{run}/contents/{path}                         broker
approver GET     /repos/{owner}/{run}/commits/{sha}/check-runs                meta
approver POST    /repos/{owner}/{run}/pulls/{n}/reviews                       pulls
approver PUT     /repos/{owner}/{run}/pulls/{n}/merge                         pulls
approver PATCH   /repos/{owner}/{run}/pulls/comments/{id}                     pulls
approver GET     /repos/{owner}/{run}/git/trees/{ref}                         meta
owner    DELETE  /repos/{owner}/{run}                                         delete
owner    DELETE  /repos/{owner}/{tpl}                                         delete
owner    GET     /repos/{owner}/{run}/topics                                  meta
owner    GET     /repos/{owner}/{tpl}/topics                                  meta
"""


@dataclass(frozen=True)
class Rule:
    role: str
    method: str
    template: str
    tags: tuple

    @property
    def key(self):
        return (self.role, self.method, self.template)


def parse(text):
    rules = []
    for line in text.strip().splitlines():
        role, method, template, tags = line.split()
        if role not in (*ROLES, "anon") or method not in METHODS or not template.startswith("/"):
            raise ValueError("bad policy line")
        tag_list = tuple(tags.split(","))
        if not all(t in PERMISSIONS or t == "broker" for t in tag_list):
            raise ValueError("unknown permission tag")
        rules.append(Rule(role, method, template, tag_list))
    if len({r.key for r in rules}) != len(rules):
        raise ValueError("duplicate policy line")
    return tuple(rules)


RULES = parse(_TABLE)
BY_KEY = {rule.key: rule for rule in RULES}


def union(role, keys, git_tags=()):
    """(classic scopes, fine-grained permissions) that the calls `keys` (rule keys of `role`) and the git tags need."""
    tags = {t for key in keys if key[0] == role for t in BY_KEY[key].tags if t != "broker"} | set(git_tags)
    classic, fine = set(), {}
    for tag in tags:
        scopes, perms = PERMISSIONS[tag]
        classic.update(scopes)
        for name, level in perms.items():
            if level == "write" or fine.get(name) != "write":
                fine[name] = level
    return sorted(classic), dict(sorted(fine.items()))
