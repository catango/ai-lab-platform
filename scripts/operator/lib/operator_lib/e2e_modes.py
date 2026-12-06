"""The read-and-janitor modes of the end-to-end run (CR-39 design 15.3, T-32, T-33, T-49; plan row 12): `--facts`, `--cleanup`, and `--record`.

`--facts <run-id>` re-collects the facts of the run's repositories that still exist with a client that refuses every write; a missing repository is
`absent`, not an error. `--facts --last` and `--record` read the stored report and call nothing. `--cleanup <prefix>` is the janitor: it lists, and with
`--apply` and the typed prefix it deletes, only repositories that match `e2e-[a-z0-9]{8}(-tpl)?`, are owned by the test owner, and carry the topic
`e2e-throwaway` (the policy client checks all three again, G-6). Every function returns the lines to print and an exit code; none prints a login,
an id, or a token.
"""
import hashlib
import re

from pr_contract.errors import ApiError, NotFound

from . import credentials, exitcodes, github
from . import e2e_confirm as confirm
from . import e2e_guards as guards
from . import e2e_policy as pol
from . import e2e_pseudo as pseudo
from . import e2e_record as record_lib
from . import e2e_report as report_lib
from . import e2e_store as store

PREFIX = re.compile(r"e2e-[a-z0-9]{0,8}")
LIST = "/user/repos?affiliation=owner&sort=created&direction=desc&per_page=100"
MAX_PAGES = 5


class Refusal(Exception):
    """The mode stops before it calls anything that changes state. The message is fixed text."""


def owner_client(make_scope, *, production, input_fn, getpass_fn, opener, read_only):
    """Ask for the owner login and token, check them (G-1 to G-3, and G-4 for the type), and return (client, login, token)."""
    login = confirm.typed("Login of the test owner (not a production account): ", input_fn)
    if not github.valid_login(login) or login.lower() in production.logins:
        raise Refusal("the login is not a valid test login, or it is a production account (G-1)")
    try:
        token = credentials.prompt_token("TE-O owner", getpass_fn=getpass_fn)
    except credentials.TokenError as error:
        raise Refusal(str(error)) from None
    client = pol.PolicyClient(make_scope(login), {"owner": token}, production_logins=[production.approver_login, production.machine_login],
                              read_only=read_only, opener=opener)
    try:
        reply = client.request("owner", "GET", "/user")
        if reply.status != 200 or not isinstance(reply.body, dict):
            raise guards.Refused("G-3", "the token's user could not be read")
        guards.g2_user_ids({"owner": reply.body}, production)
        guards.g3_tokens_agree({"owner": login}, {"owner": reply.body})
        guards.g4_owner(reply.body, login, login)
    except guards.Refused as refused:
        raise Refusal(str(refused)) from None
    return client, login, token


# -- facts
def _yes(value):
    return "yes" if value else "no"


def _facts_of(client, label, name, owner):
    reply = client.request("owner", "GET", f"/repos/{owner}/{name}")
    if reply.status == 404:
        return [f"{label}: absent"]
    body = reply.body
    if reply.status != 200 or not isinstance(body, dict):
        return [f"{label}: unreadable ({pol.status_class(reply.status)})"]
    topics = client.request("owner", "GET", f"/repos/{owner}/{name}/topics")
    names = topics.body.get("names", []) if topics.status == 200 and isinstance(topics.body, dict) else []
    commits = client.request("owner", "GET", f"/repos/{owner}/{name}/commits?per_page=2")
    default = body.get("default_branch")
    files = None
    if isinstance(default, str) and re.fullmatch(r"[A-Za-z0-9._-]{1,100}", default):
        tree = client.request("owner", "GET", f"/repos/{owner}/{name}/git/trees/{default}?recursive=1")
        if tree.status == 200 and isinstance(tree.body, dict):
            files = sum(1 for e in tree.body.get("tree", []) if isinstance(e, dict) and e.get("type") == "blob")
    count = len(commits.body) if commits.status == 200 and isinstance(commits.body, list) else "unknown"
    return [f"{label}: present, public {_yes(body.get('private') is False)}, template {_yes(body.get('is_template') is True)}, "
            f"topic {_yes(pol.TOPIC in names)}, commits (up to 2) {count}, files {files if files is not None else 'unknown'}"]


def run_facts(run_id, *, production, input_fn, getpass_fn, opener):
    """(lines, exit code) of `--facts <run-id>`: GET calls only (the client refuses every other method)."""
    if not pol.RUN_ID.fullmatch(run_id or ""):
        return ["usage: --facts takes a run ID of the form e2e-<8 characters>, or --last"], exitcodes.USAGE
    holder = {}

    def scope(login):
        holder["scope"] = pol.RunScope(login, run_id)
        return holder["scope"]
    try:
        client, login, _ = owner_client(scope, production=production, input_fn=input_fn, getpass_fn=getpass_fn, opener=opener, read_only=True)
        lines = [f"== facts of {run_id} (read-only) =="]
        for label, name in (("<run-repo>", holder["scope"].run), ("<tpl>", holder["scope"].tpl)):
            lines += _facts_of(client, label, name, login)
        mine = client.request("owner", "GET", LIST).body
        left = sum(1 for r in mine if isinstance(r, dict) and str(r.get("name", "")).startswith("e2e-")) if isinstance(mine, list) else None
        lines.append(f"e2e- repositories of the owner: {left if left is not None else 'unknown'}")
    except Refusal as refusal:
        return [f"refused: {refusal}"], exitcodes.FAILED
    except (ApiError, NotFound, pol.PolicyViolation, pol.RateLimited) as error:
        return [f"failed: {error if isinstance(error, pol.PolicyViolation) else type(error).__name__}"], exitcodes.FAILED
    lines.append("facts mode: nothing was changed.")
    return lines, exitcodes.OK


def last_summary(out_root):
    """(lines, exit code) of `--facts --last`: the summary of the newest stored report, no network and no token."""
    run_id = store.last_run_id(out_root)
    if run_id is None:
        return ["no stored run"], exitcodes.FAILED
    try:
        report, _ = store.load_report(out_root, run_id)
    except store.StoreError as error:
        return [f"refused: {error}"], exitcodes.FAILED
    return [f"run: {run_id}", *report_lib.summary_lines(report)], exitcodes.OK


# -- record
def render_record(out_root, run_id, production):
    """(lines, exit code) of `--record <run-id>` and `--record --last`: renders `record.md` again from the stored report and prints it."""
    if run_id is None:
        run_id = store.last_run_id(out_root)
    if run_id is None:
        return ["no stored run"], exitcodes.FAILED
    try:
        report, data = store.load_report(out_root, run_id)
    except store.StoreError as error:
        return [f"refused: {error}"], exitcodes.FAILED
    ids = pseudo.Identities(production_logins=[production.approver_login, production.machine_login], production_ids=sorted(production.ids))
    record = record_lib.render(report, hashlib.sha256(data).hexdigest(), ids)
    if record.status != "written":
        return [record_lib.summary_note(record)], exitcodes.FAILED
    store.write_record(out_root, run_id, record.text)
    return [*record.text.splitlines(), record_lib.summary_note(record)], exitcodes.OK


# -- janitor
def _candidates(client, owner, prefix):
    """(matches, skipped): the repositories of the owner that the janitor may delete, and the counts of those it skips by reason."""
    seen, skipped = [], {"unrelated name": 0, "another owner": 0, "no topic": 0}
    for page in range(1, MAX_PAGES + 1):
        body = client.request("owner", "GET", LIST + (f"&page={page}" if page > 1 else "")).body
        if not isinstance(body, list) or not body:
            break
        seen += [r for r in body if isinstance(r, dict)]
        if len(body) < 100:
            break
    matches = []
    for repo in seen:
        name = str(repo.get("name", ""))
        if not name.startswith(prefix):
            continue
        if not pol.RUN_NAME.fullmatch(name):
            skipped["unrelated name"] += 1
        elif str((repo.get("owner") or {}).get("login", "")).lower() != owner.lower():   # logins are case-insensitive (G-3 compares the same way)
            skipped["another owner"] += 1
        else:
            topics = client.request("owner", "GET", f"/repos/{owner}/{name}/topics")
            names = topics.body.get("names", []) if topics.status == 200 and isinstance(topics.body, dict) else []
            if pol.TOPIC in names:
                matches.append(name)
            else:
                skipped["no topic"] += 1
    return sorted(matches), skipped


def run_cleanup(prefix, apply, *, production, input_fn, getpass_fn, opener):
    """(lines, exit code) of the janitor. A dry run lists; `--apply` asks for the prefix and the owner login again and then deletes."""
    if not isinstance(prefix, str) or not PREFIX.fullmatch(prefix):
        return ["usage: the prefix must start with e2e- (and hold at most 8 more lower-case letters or digits)"], exitcodes.USAGE
    try:
        client, login, _ = owner_client(lambda owner: pol.JanitorScope(owner), production=production, input_fn=input_fn, getpass_fn=getpass_fn,
                                        opener=opener, read_only=not apply)
    except Refusal as refusal:
        return [f"refused: {refusal}"], exitcodes.FAILED
    try:
        matches, skipped = _candidates(client, login, prefix)
        lines = [f"== janitor for the prefix {prefix} ({'apply' if apply else 'dry run'}) =="]
        lines += [f"{'would delete' if not apply else 'candidate'}: {name}" for name in matches]
        lines.append("skipped: " + ", ".join(f"{count} {why}" for why, count in skipped.items()))
        if not apply:
            lines.append("dry run: nothing was deleted. Run again with --apply to delete the repositories listed.")
            return lines, exitcodes.OK
        if not matches:
            lines.append("nothing to delete")
            return lines, exitcodes.OK
        if confirm.typed("Type the prefix again to delete the repositories listed: ", input_fn) != prefix \
                or confirm.typed("Retype the owner login: ", input_fn) != login:
            return [*lines, "declined: nothing was deleted"], exitcodes.FAILED
        failed = 0
        client.forget_topics()   # the reads of the listing are not the read before a deletion: each one reads its topic again (G-6)
        for name in matches:
            reply = client.request("owner", "DELETE", f"/repos/{login}/{name}")
            gone = reply.status == 204
            failed += not gone
            lines.append(f"{'deleted' if gone else 'not deleted'}: {name}")
        lines.append(f"deleted {len(matches) - failed} of {len(matches)}")
        return lines, exitcodes.FAILED if failed else exitcodes.OK
    except (ApiError, NotFound, pol.PolicyViolation, pol.RateLimited) as error:
        return [f"failed: {error if isinstance(error, pol.PolicyViolation) else type(error).__name__}"], exitcodes.FAILED
