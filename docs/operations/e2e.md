# End-to-end run: runbook

| Field | Value |
|---|---|
| Status | Active for the GitHub side (CR-39 plan row 13). Nothing here has been performed against real GitHub yet: section 7 lists what only the first real run can confirm. The machine side is added later |
| Implements | CR-39 design section 15 (Q21 to Q27, Q40) |
| Performed by | The approver, in a browser and as the **operator user** in a plain SSH terminal; the operator admin installs the scripts ([operator.md](operator.md) section 4). Claude Code never runs `scripts/operator/e2e`, never creates an account or a token, and never opens a settings page |

The run drives the software template end to end with three **test accounts** against two throwaway repositories (`<run-id>` and
`<run-id>-tpl`) that it deletes at the end. The design-time record is [e2e-manual-procedure.md](../cr/CR-39/e2e-manual-procedure.md); where it
and this runbook differ, this runbook follows the code.

**The names of GitHub's pages, fields, and permissions in sections 1 and 3 are those the design expects. They were not checked against the pages.**
Where a page differs, stop, change nothing else, and tell Claude Code the difference in words (no screenshot with a token or an account name), so
this runbook and the policy table are corrected in a pull request.

**Reporting.** Report yes or no, counts, and sizes. Never paste an address, an account name, a token, or a raw response. The summary and the
record are built not to hold them; still read them before pasting.

## Placeholders

| Placeholder | Meaning |
|---|---|
| `<test-owner>`, `<test-approver>`, `<test-machine>` | The logins of the three test accounts. Typed at prompts, never in a file of the repository |
| `<run-id>` | The run ID `e2e-<8 characters>` that `--apply` generates and prints first; the report, the summary, and the record carry it |
| `<code>` | The confirmation code (8 hexadecimal characters) that the dry run prints and that `--apply` asks you to type |
| `<platform-project>` | The name this repository's scripts are installed under on the operator machine ([operator.md](operator.md) section 4) |
| `<release-tag>` | The release tag of this repository that contains the e2e script |
| `<template-repo>`, `<pinned-commit>` | `template_repo` and `template_commit` of `scripts/operator/e2e-pins.toml` in the installed tag |
| `<template-dir>` | A clone of the template made by the operator user (section 1.3) |
| `<output-dir>` | The project's operator output directory (mode 0700); the script runs in it and its `HOME` is this directory |
| `<state-dir>` | `<output-dir>/.local/state/operator`; each run keeps `<state-dir>/e2e/<run-id>/` |
| `<date>` | The day of a run, in a token name |
| `<owner>`, `<repo>` | The owner and name of this repository, where the record is posted |

## Modes and exit status

Every mode first checks the **release tag** (as `github-setup`): HEAD must be a release tag contained in `origin/main`, with no local change.
Otherwise it prints `refused: ...` and exits 1. `operator-run` starts the script from the root-owned installation of a tag.

| Mode | Command (after `operator-run <platform-project> scripts/operator/e2e`) | Asks for | Calls |
|---|---|---|---|
| Dry run (default) | `--template-dir <template-dir>` | Nothing | None: no network, no token |
| Preflight | `--preflight --template-dir <template-dir>` | Three logins, the owner again, three tokens | Phase S0 only; the client refuses every write |
| Apply | `--apply --template-dir <template-dir>` | The code, three logins, the owner again, three tokens | The whole run, then cleanup |
| Facts of a run | `--facts <run-id>` | The owner login, `TE-O` | GET only |
| Last stored summary | `--facts --last` | Nothing | None |
| Record again | `--record <run-id>` or `--record --last` | Nothing | None |
| Janitor, list | `--cleanup e2e-` | The owner login, `TE-O` | Lists; deletes nothing |
| Janitor, delete | `--cleanup e2e- --apply` | The same, then the prefix and the owner login again | Deletes the repositories listed |

Dry run, preflight, and apply need `--template-dir`: without it they print a usage line and exit 2. The other modes do not read the pin file or the
template. Preflight and apply are **refused (exit 1)** while `template_commit` in the pin file is empty (the shipped pin is set, to the commit of the template tag `v0.1.1`, since plan row 14) or while
`gate_arches` is empty or names anything but `amd64`. `gate_arches` is the list of architectures written into the **generated** project's
configuration, one gate leg `quality-gate-<arch>` each; the generated project is amd64 only (design 15.1). The dry run works with an unset pin.

These are usage errors (exit 2): `--dry-run` with `--apply`; more than one of `--preflight`, `--facts`, `--record`, `--cleanup`; `--apply` with
`--preflight`, `--facts`, or `--record` (it goes with `--cleanup` only); `--last` without `--facts` or `--record`; `--facts` or `--record` with
both or neither of a run ID and `--last`; a `--facts` run ID that is not `e2e-` and 8 lower-case letters or digits; and a janitor prefix that does not start
with `e2e-`.

| Exit | Meaning |
|---|---|
| 0 | Pass, or a read-only mode that found nothing wrong |
| 1 | A check failed, a guard refused, the typed confirmation was wrong or missing, no stored run exists, or the report was withheld by the leak check |
| 2 | Usage error |
| 130 | Interrupted (SIGINT or SIGTERM); the cleanup S11 has run |

## 0. Precondition: GitHub's terms (approver, once)

Read GitHub's current terms of service on additional accounts and on machine accounts. Three more free accounts for one person may be disallowed
(design Q26). Checked on 2026-11-30: no problem.

- **Allowed:** go on to section 1. Record "terms checked: yes" with the date in the comment on issue #39 that records the first run.
- **Not allowed:** stop and do not create the accounts. Tell Claude Code. The manual run of design section 12 (b) stays, or the approver asks for a
  design with fewer accounts or an organisation. Nothing else here applies.

## 1. One-time setup

### 1.1 Create the three accounts (approver, browser)

Do this once per account, in a browser profile used for nothing else.

1. Open GitHub's sign-up page. Use an email address that you control and that is used for no other GitHub account, one per account. The address
   goes only into the sign-up form.
2. Choose a login that does not look like a production account and does not contain the production logins. For the machine account put
   "automated test account, no human" in the profile text.
3. Verify the email address (the link GitHub sends).
4. Settings, Password and authentication: **enable two-factor authentication** with an authenticator app or a passkey. Store the recovery codes
   in your password manager, not in a file of any repository.
5. Settings, Emails: tick "Keep my email addresses private" and "Block command line pushes that expose my email".
6. Settings, Notifications: turn email notifications off, so test pull requests do not mail you.
7. Settings, SSH and GPG keys: add none. Settings, Developer settings: no OAuth app, no GitHub App, no token yet.

**Result:** three accounts, each with a verified email, two-factor authentication, and nothing else. Write down yes or no for each of steps 3 to 7.

### 1.2 Install the script at a release tag (operator admin)

After the approver has created `<release-tag>`, the operator admin installs the project's scripts at that tag as [operator.md](operator.md)
section 4 describes (the whole project list as `-e @file`, dry run first, then apply). The operator user then runs `operator-check` as usual.

**Result:** run as the **operator user**, not as the operator admin, `operator-run <platform-project> scripts/operator/e2e --template-dir <template-dir>`
prints the dry run (section 3.2). Any other account, the operator admin included, is refused, because the run lock belongs to the operator user. The operator
machine holds no token and no test-account identity: the script reads none from a file.

### 1.3 Clone the template at the pinned commit (operator user, per pin)

The script makes no network call for the template: it reads a clone that you name. Read `<template-repo>` and `<pinned-commit>` from the installed
copy of `scripts/operator/e2e-pins.toml` below `/opt/ai-lab/operator`, then, in a directory of your own (not in `<output-dir>`):

```bash
git clone https://github.com/<template-repo>.git <template-dir>
git -C <template-dir> checkout --detach <pinned-commit>
```

The script then checks, with local `git` only, that `origin` is `https://github.com/<template-repo>` (with or without `.git`), HEAD is
`<pinned-commit>`, the tree is clean (no untracked file either), the commit is contained in `refs/remotes/origin/HEAD`, and the template's `gh`
grammar file equals the one of this repository. Any difference prints `refused: ...` and exits 1; nothing was called. A difference in the grammar
is a pin pull request's to fix, not yours. With an unset pin (not the shipped state) the dry run reads the scenario from the clone and skips these checks.

### 1.4 Check that the operator machine keeps nothing (operator user, once and after each run)

```bash
ls -laR <state-dir>/e2e
grep -rIl -E 'gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,}' <output-dir> || echo "no token pattern"
```

**Result:** `<state-dir>/e2e` holds one `<run-id>` directory (mode 0700) per run with `report.json`, `summary.txt`, and `record.md` (mode 0600), and
the second command prints `no token pattern`. Anything else: stop and tell Claude Code.

## 2. The tokens

One token per test account, created for the run and revoked after it. They are test credentials: the accounts own nothing but throwaway
repositories. They are listed here and in [operator.md](operator.md) section 5, not in the credential matrix of ADR-001 (design Q27).

The permission cells have a **fixed form** that `tests/operator/test_e2e_runbook.py` reads: a scope is a code span of lower-case letters and
underscores (`` `public_repo` ``); a fine-grained permission is a code span `` `Name: level` `` with the level `read` or `write` (`write` is "Read
and write" on the page, `read` is "Read-only"). The cell names exactly the union of the calls that the plan makes with that token, which the dry
run prints (`permissions per token`). If the printed union and this table differ, the printed union wins and Claude Code corrects the table.

| Token | Account | Type | Scopes or permissions |
|---|---|---|---|
| `TE-O` | Test owner | Fine-grained | `Actions: write`, `Administration: write`, `Contents: write`, `Metadata: read`, `Workflows: write` |
| `TE-O` | Test owner | Classic (fallback) | `delete_repo`, `public_repo`, `workflow` |
| `TE-A` | Test approver | Classic | `public_repo` |
| `TE-M` | Test machine | Classic | `public_repo`, `workflow` |

`TE-O` is fine-grained by default (the script records its scopes as unknown, as a fine-grained token sends no scope header). Use the classic
fallback only if a call of the owner is refused with the fine-grained token (section 3.5); the script accepts either type, and for a classic
`TE-O` phase S0 checks that it holds exactly the table's scopes, none missing and none beyond. `TE-A` and `TE-M` are classic because a fine-grained
token cannot act on a repository where the account is only a collaborator; S0.5 refuses a fine-grained one (no scope header). They hold no administration scope: the approver and the machine can neither create, change, nor delete a repository.

**What the script does with a token.** Each token is read at a hidden prompt (`getpass`), kept in the memory of the script process, and never put
in an environment variable, in `argv`, in a file, or in the report, the summary, or the record ([operator.md](operator.md) section 5, OC-4). Every
call to GitHub is built by the script's client, only for a role, method, and path of the policy table, and only about the test owner's two run
repositories. The template's own scripts and `git` run as the machine account, in child processes that get no token. No `gh` binary is installed or
needed: the `gh` on their `PATH` is a stand-in of this repository that accepts only the argument forms of the template's `gh` grammar and forwards
them over a Unix socket (mode 0600, in a private directory that exists during `--apply` only) to the script, which makes the call if the table
allows it; a `GIT_ASKPASS` helper answers git's credential prompt for the run's two repositories the same way (design Q25, option A: no deviation
from ADR-012 OC-4).

## 3. Per run

A run takes about an hour, most of it waiting for the checks of the generated repositories.

### 3.1 Create the three tokens (approver, browser, one per account)

Create each token while logged in as the account it belongs to, with the type and the permissions of the section 2 table and no other permission:
tick only those scopes. `--preflight` refuses a classic token with a scope beyond the table, and `repo` is not `public_repo`.
For a classic token, open its link from the dry run (section 3.2) while signed in as that account: the link only pre-ticks the scopes and fills
the name. The table decides: check the ticked scopes against it, set the shortest expiry, generate. Add the date to the name if you wish (`e2e-TE-A-<date>`). Do not copy a token anywhere except the prompt of the script; close the page after copying.

| Token | Page | Settings |
|---|---|---|
| `TE-O` | Settings, Developer settings, Personal access tokens, Fine-grained tokens, Generate new token | Resource owner: the test owner. Expiration: custom, the day after today, or the shortest the page allows. Repository access: **All repositories**. Repository permissions: those of the table |
| `TE-O` fallback | The classic link of the dry run, or Settings, Developer settings, Personal access tokens, Tokens (classic), Generate new token (classic) | Expiration: the shortest offered. Scopes: those of the table, no other |
| `TE-A`, `TE-M` | The classic link of the dry run, signed in as the stand-in or the machine account | Expiration: the shortest offered. Scopes: those of the table, no other |

**Result:** three tokens that exist only in your clipboard and on the three pages. Each page shows its token once.

### 3.2 Dry run, and how to read it (operator user)

```bash
operator-run <platform-project> scripts/operator/e2e --template-dir <template-dir>
```

It needs no token and calls nothing. Read, in order:

1. The first line, `commit <12 characters> at release tag <release-tag>`, names the tag you expect.
2. The plan: for each phase S0 to S11 its guards, `would:` lines, and `assert` lines. Every `would:` line names a repository `<owner>/<run-repo>` or
   `<owner>/<tpl>` (placeholders in the print), a user endpoint for the three accounts, or a git operation on the run repository. A line that names
   a production account, another repository, or a host other than the GitHub API and `github.com` is a defect: stop and tell Claude Code.
   The one exception is the two anonymous read-only lookups of the production accounts (S0.8, G-9), which name them as placeholders.
3. The totals: calls per role, git operations, template scripts, assertions, and the block `api budget per role`: for each role the planned
   calls per phase, the `poll reserve`, the `resend reserve`, `needed`, `one preflight`, and the `spare` against the `limit assumed` (60 for each
   account; the machine's GraphQL is counted in points against 5000). The block ends with the GraphQL documents with their points and the
   `poll sites` with their caps and delays. Two dry runs of the same tag, pin, and UTC day print the same totals and the same code. **The dry run
   uses no call and costs nothing**: repeat it as often as you like.
4. The permission union per token equals the section 2 table. For `TE-O` it prints the fine-grained and the classic line.
5. The token links: one for `TE-A`, `TE-M`, and the classic `TE-O` fallback, each `https://github.com/settings/tokens/new?scopes=<scopes>&description=e2e-<token>`
   with exactly the scopes of the union above, the same on every dry run. The fine-grained `TE-O` has no link: set its permissions by hand.
   The script opens nothing and creates no token (GitHub has no call for it); you open a link in the browser, signed in as that account (section 3.1).
6. The last three lines: `dry run: nothing was called and nothing was written. Run again with --apply.`, then
   `pin: set, the template clone is at the pinned commit` (or `unset`, with the reason `--apply` is refused), then the confirmation code line.

The code is the first 8 hexadecimal characters of a hash of the release commit, the digest of the pin file, and today's UTC date. It changes
with the tag, with any pin change, and **every day at 00:00 UTC**: run the dry run on the day of the `--apply`. The dry run does not print the
pinned commit; compare it with the pin file yourself. Note the code.

**Result:** you understand every phase, and no line surprises you.

### 3.3 Preflight (operator user)

```bash
operator-run <platform-project> scripts/operator/e2e --preflight --template-dir <template-dir>
```

It asks, in this order: the logins of the test owner, approver, and machine (typed, before any token is asked for); the owner login again; then
`TE-O`, `TE-A`, `TE-M` at hidden prompts. A login that is a production account, missing, or typed twice ends the run before a token is asked for.
The client refuses every write.

**Result:** phase S0 prints `S0.1 pass` to `S0.8 pass` (no production login or id, users match, three different users, the owner is a user
account, scopes of each classic token are exactly the table's, none missing and none beyond; `TE-A` and `TE-M` must be classic; a fine-grained `TE-O`'s scopes are unknown and not judged), S0.6: each account's own
`GET /rate_limit` shows `remaining` at least `needed` of the budget block of the dry run (one line per role and resource with `role`, `limit`,
`remaining`, `needed`, `reset`), no `e2e-` repository and no pending invitation, the production ids match the repository's files) and `preflight: nothing was
changed.`, exit 0. On a failure see section 3.5; a guard that refuses prints `refused: <reason>`, exit 1.

**The window.** Each account has its own primary limit, assumed to be 60 calls per hour, and `reset` is the Unix time at which it renews; nothing
assumes that the window began with your first call.

- **Cost of one preflight: owner 1, approver 3, machine 2 calls** (the three `GET /rate_limit` reads are free). Keep room for one.
- **Start `--apply` only when S0.6 passed in the preflight**, that is when every role's printed `remaining` is at least its `needed`. `--apply`
  repeats S0 and S0.6 and refuses, changing nothing, otherwise.
- If a role is short, **wait until the printed `reset`**, then run the preflight again or go straight to `--apply`. Do not try `--apply` in a loop.

### 3.4 Apply (operator user)

```bash
operator-run <platform-project> scripts/operator/e2e --apply --template-dir <template-dir>
```

The script prints `run id: <run-id>` and the release tag and commit, then asks, in this order:

1. **The confirmation code** of the dry run (`<code>`). End of input, an empty line, or a wrong code prints `declined: ...`, changes nothing, and
   exits 1 before any login or token is asked for. After a new day, tag, or pin, run the dry run again.
2. The three logins, then the owner login again, then the three tokens, as in section 3.3.

Note `<run-id>`. Then do not touch the terminal.

**One run per window.** A complete run leaves the owner about 17 calls (the limit assumed minus the owner's planned calls); a second run in the
same window is refused by S0.6, so the next one starts after the printed `reset`.

- **Ctrl-C once**, or SIGTERM: the script stops the phases, runs the cleanup S11, writes the report, and exits **130**. Further signals are ignored
  while the cleanup runs, so a cleanup that hangs can only be stopped from another session (section 6.5). A signal before anything was created
  prints `interrupted before anything was created`, exit 130.
- If the SSH session drops (SIGHUP) or the process is killed, no cleanup runs: section 6.5.

**Result:** the summary shows `cleanup: verified yes` and `result=pass`, and the exit status is 0 (`echo $?` right after). It is followed by the
record, a `files:` line, and the reminder to revoke the three tokens.

### 3.5 Read the report and act on a failure

```bash
cat <state-dir>/e2e/<run-id>/summary.txt
operator-run <platform-project> scripts/operator/e2e --facts --last
```

A phase line is `<phase> <name>: pass <n>/<n>, <seconds> s`, or names the failed assertions in `(failed: S7.2)`. `report.json` holds each
assertion's counts and, for a failure, a short pseudonymised message; the pseudonyms are `owner`, `approver`, `machine`. A phase that needs a
failed phase is skipped. S11 always runs.

| Symptom | Likely cause | Do |
|---|---|---|
| `refused: a login is a production account`, `two roles were typed with one login`, `a login is missing or is not a GitHub login` | A login typed wrongly, or a production account | Nothing was called. Type the three test logins. Never edit the script or the configuration to pass this |
| `refused: the value is not a plausible token` or `no token was entered` | An empty or mistyped paste | Run again |
| `refused: a token belongs to a production account`, `a token's user is not the typed login`, `two roles resolve to one user`, or `the owner login was not retyped as typed`, from `--preflight`; in `--apply` the failed assertion S0.2, S0.3, or S0.4 | A token created in the wrong account, a login typed wrongly, or a wrong retype | Only reads were made. Revoke the token, create it again in the right account, run the dry run again. A production account: revoke at once |
| S0.5 fails | A classic token with fewer scopes than section 2, or with a scope beyond it, or a fine-grained `TE-A` or `TE-M` (the facts name the missing and the extra scopes per role, and in `not_classic` the roles whose token is not classic) | Revoke the token and create it again as a classic token with exactly the table's scopes (the link of the dry run, section 3.1) |
| S0.6 fails | A role has fewer calls than its `needed` (the facts: one line per role and resource with `role`, `limit`, `remaining`, `needed`, `reset` as a Unix time). The refusal names which: `limit below the budget: waiting does not help` (the account's own limit is below `needed`: do not run, check the account in the browser), `wait for the reset: until <reset>` (the latest `reset` of the roles named; a `remaining` of 0 is this case too), or `no judgement possible` (a `limit` or a `remaining` is missing or not a number, or the `limit` is 0, which means the reply carried no limit) | Section 6.4 |
| A phase fails with `not ready within <n> polls`, `RateLimited`, or `cleanup reserve` | A check or an invitation did not appear within the cap of its poll site, GitHub refused for a limit, or an account has fewer calls left than S11 and the next phase need. The remaining phases are skipped and S11 ran | Check `cleanup: verified yes`, then section 6.4 |
| S0.7 fails, `an e2e- repository exists` or `an invitation is pending` | An earlier run did not clean up | Section 6.1, then run again |
| S0.8 fails | The production ids in the repository's files differ from GitHub's | Stop and tell Claude Code; do not edit the files |
| S1 or S2 fails with status 403 or 404 on a create or generate call, or `Resource not accessible by personal access token` | A fine-grained `TE-O` that does not cover the call | Cleanup has run. Create the classic `TE-O` (section 3.1, second row), run again, and tell Claude Code which call, so the table is corrected |
| S3: a key is `unsupported` | GitHub does not offer the setting to this account | Not a failure. Tell Claude Code the key names |
| S4: an invitation does not appear or is not accepted | Slow delivery, or the account cannot accept | Section 6.2 |
| S5: a ruleset is refused (HTTP 422) | The printed JSON does not match what GitHub accepts | Section 6.3 |
| S6 to S10: an assertion fails that should pass | A defect in the template or the scenario, or a different `gh` or API behaviour | The repositories are already deleted. Tell Claude Code the assertion ID and the message from `report.json` |
| S8.2 fails | See "S8.2" below | Tell Claude Code; S9 and S10 are then skipped |
| S8.4 records a refusal, S8.5 is `skip` | GitHub does not let the machine edit the approver's comment | Not a failure: a recorded fact, and the run can still pass. Tell Claude Code |
| `cleanup: verified no`, or S11 fails with `leftover: run --cleanup e2e-` | A delete failed | Section 6.1 at once |
| `report refused by the leak check`, summary `report refused: leak check`, exit 1 although every phase passed | A value that must not be in the report was found; counts only were written, and no record | Do not paste anything and do not look for the value. Tell Claude Code that it happened |

**S8.2.** The assertion says the first listing of review threads excludes exactly one item by the machine account. The design expects 1; the real
script may also count the machine's review summary, giving 2. A failure shows as `S8 Review round: ... (failed: S8.2)`, with `excluded_machine`
and the counted number in `report.json`, and S9 and S10 skipped. Read the number and tell Claude Code: it is expected to be looked at on the first
real run (section 7), and the fix is in the assertion or the scenario, not in your run.

### 3.6 Revoke the tokens (approver, browser)

Immediately after the run, in each account: Settings, Developer settings, Personal access tokens, Fine-grained tokens or Tokens (classic),
**Delete** the token you made. Then check that the list is empty.

**Result:** three empty token lists.

### 3.7 Confirm that no `e2e-` repository remains (approver)

This command needs no token, as all run repositories are public. Run it on any machine, with the owner's login:

```bash
curl -fsS "https://api.github.com/users/<test-owner>/repos?per_page=100" | python3 -c 'import json,sys; print(sum(1 for r in json.load(sys.stdin) if r["name"].startswith("e2e-")))'
```

**Result:** `0`. A different number: section 6.1. Or open the owner's repository list in the browser: it must hold no `e2e-` name.

### 3.8 Post the record (approver)

The script has written the **record** (`record.md` in the run's directory) and printed it at the end. To print it again, with no token and no
network call (it also rewrites `record.md`):

```bash
operator-run <platform-project> scripts/operator/e2e --record <run-id>
operator-run <platform-project> scripts/operator/e2e --record --last
```

It holds counts, yes or no, the platform release tag, two commit SHAs, the date, the duration, phase names, assertion IDs, and the hash of
`report.json`. It holds no login, id, token, address, or free text.

1. Read it. If the summary says `record withheld`, the script found something that must not leave the machine: post nothing, and tell Claude Code
   in words (no value).
2. **Nothing posts it.** Post it yourself, from your own workstation and account, as a comment on the CR issue (#39): paste it in the browser as a
   code block, or save it as a file there and run the command below. The operator machine holds no credential for this repository.
3. Keep `report.json` on the machine: the record's last line is its hash.

```bash
gh issue comment 39 --repo <owner>/<repo> --body-file <record-file>
```

**Result:** issue #39 has the record, and it holds no login, id, token, or raw output.

## 4. Periodic

| When | Who | Step | Result |
|---|---|---|---|
| Before every run | Approver | Audit each of the three accounts: Settings, Developer settings shows no token left, no OAuth app or GitHub App; SSH and GPG keys is empty; two-factor authentication is on; the sessions page shows no session you do not know; the security log shows nothing unexpected | yes or no per line. A no: stop, change the password, revoke sessions, and tell Claude Code |
| A template change that the run should cover | Claude Code proposes, approver reviews, operator admin installs | **Move the pinned template commit:** a pull request of this repository changes `template_commit` in `scripts/operator/e2e-pins.toml` (the tests read the pin by properties, so no test edit is needed). Claude Code records these checks in the pull request body (T-28, plan row 14), all local and on a clean detached checkout of the new commit: the pin file loads (`e2e_pins`); `e2e_template.verify`, `tree`, and `load` pass; the `gh` grammar of the template equals `scripts/operator/e2e-gh-grammar.toml` (`check_grammar`, and form by form); the five GraphQL documents of the template's `scripts/lib/cr_tools/client.py` equal those of `e2e_graphql.py` and none is missing; the template's CI manifest declares each architecture of `gate_arches`; and the engine (`e2e_engine`, fake GitHub) runs the new scenario to `result=pass`. Before the approver merges it they check that the commit is on the template's default branch: `git -C <template-dir> merge-base --is-ancestor <commit> refs/remotes/origin/HEAD && echo yes`. The approver then creates a release tag, the operator admin installs it (section 1.2), and the operator user moves the clone (section 1.3) | The dry run prints the new pin state and another code |
| After any platform release tag that changes the script | Operator admin | Install the tag (section 1.2) | `operator-check` passes |
| Once a year, and when GitHub announces a terms change | Approver | Repeat section 0 | yes or no, with the date |
| Once a year | Approver | Check each account's recovery codes and authenticator, and that the accounts still exist | yes or no |
| Tokens | Nobody | Tokens are per run and revoked after it, so there is nothing to rotate. A token older than a day is a defect: delete it | The token lists stay empty |

## 5. What stays manual about the real template (design Q24, option 3)

The run uses a throwaway copy of the template, so it does not cover these. They stay in the template's release checklist, before every real tag,
and are done by the approver:

1. The tag ruleset of the real template is applied and only the approver creates `v*` tags.
2. The required checks of the real template name jobs that exist.
3. The first real tag is created after the manifest `version` is set.
4. Claude Code with the Skills in a lab (Stage 6): the Skills' instructions, the real `gh`, and T-12 on the lab.

## 6. Recovery

### 6.1 The janitor: delete leftover `e2e-` repositories (operator user, with `TE-O`)

Create `TE-O` (section 3.1), then:

```bash
operator-run <platform-project> scripts/operator/e2e --cleanup e2e-
```

It asks for the owner login and `TE-O`, then lists `would delete: <name>` for each repository whose name is `e2e-` and 8 lower-case letters or
digits, optionally followed by `-tpl`, that the test owner owns and that carries the topic `e2e-throwaway`, and `skipped:` with the counts of the
others by reason (unrelated name, another owner, no topic). It deletes nothing. Read the list: it must hold only repositories you expect. Then:

```bash
operator-run <platform-project> scripts/operator/e2e --cleanup e2e- --apply
```

It lists the candidates, asks you to type the prefix again, then the owner login again, and deletes them (`deleted: <name>`, `deleted n of n`).
A wrong answer prints `declined: nothing was deleted`, exit 1. A repository with the prefix but no topic or another name is **not** deleted: if it
is a run leftover, delete it in the browser (Settings, Danger Zone, Delete this repository). Then revoke `TE-O` (section 3.6) and repeat section 3.7.

**Result:** a second dry run of the janitor lists nothing, and section 3.7 prints `0`. A second cleanup after a finished one is harmless: it finds
nothing to delete.

### 6.2 A stuck invitation

The invitation of S4 did not appear or was not accepted. The cleanup deletes the repository and with it the invitation. If an account still shows
one, open it as that account (`https://github.com/<test-owner>/<run-repo>/invitations`, while the repository exists) and decline it. An invitation
expires by itself after seven days. Run section 6.1, then run again. If it recurs, tell Claude Code: the invitation timing is a fact the design wants.

### 6.3 A ruleset that GitHub rejects

S5 failed with an HTTP 422 message class. The cleanup has deleted the repositories. Do **not** change a ruleset by hand or edit the script. Tell
Claude Code the assertion ID and the message class: it proposes a change of the printed JSON in the template, because the template prints what a
user would apply (design D9-7).

### 6.4 A rate limit

The window is the one that `reset` names (a Unix time); the budget is per account (section 3.3, "The window").

- **Short on `remaining`** (a `remaining` of 0 too): S0.6 says `wait for the reset`. Wait until the printed `reset` (the latest, if several roles are short), then run the
  preflight again or go straight to `--apply`. Do not try `--apply` in a loop.
- **A `limit` below `needed`:** S0.6 says `limit below the budget: waiting does not help`. The limit is the account's, so do not run again; check the
  account in the browser (`no judgement possible`, or a `limit` of 0, means the reply carried no usable limit).
- **One run per window**, and `--facts <run-id>`, `--cleanup`, and the recovery of a failed run draw from the same window: the owner's reserve covers
  one janitor listing and two leftover repositories, no more.
- **A run that stops on a limit** (a phase fails with `RateLimited` or `cleanup reserve`, the remaining phases are skipped) has run S11. Check
  `cleanup: verified yes`, run section 6.1 if anything is left, wait for the printed `reset`, and start again from the preflight. Do not start
  another run meanwhile.

### 6.5 The session dropped, or the script was killed

The script handles SIGINT and SIGTERM only. After a dropped session or a kill no cleanup ran, and no report was written (the report is written at
the end), so `--facts --last` still shows an older run. Reconnect, then:

```bash
operator-run <platform-project> scripts/operator/e2e --facts <run-id>
```

It asks for the owner login and `TE-O` and prints, for the two repositories of the run, `absent` or `present, public ..., topic ...`, and the
number of `e2e-` repositories of the owner (GET only). If you no longer have the `<run-id>`, the janitor's list shows it in the names. Then run
section 6.1. A cleanup that hangs while signals are ignored is stopped from a second SSH session by ending the script's process, then section 6.1.
Revoke the tokens if you are done for the day.

### 6.6 A token was typed outside a prompt, or may have leaked

Delete it in the browser at once (section 3.6) and remove the shell history entry. The tokens belong to test accounts that own nothing but
throwaway repositories, so there is no production impact. Tell Claude Code only that it happened.

### 6.7 A test account is locked, suspended, or lost

Stop. Do not create a replacement without repeating section 0. Tell Claude Code. The manual run of design section 12 (b) is the fallback.

## 7. Confirmed by the first real run (row 14 onward)

Nothing in this runbook was performed against real GitHub. These statements are expectations until a real run shows them; the first run's
outcome is recorded in the pull request or the issue that runs it, and this section is then corrected and shortened.

- The names and labels of GitHub's pages, fields, permissions, and expiry choices in sections 1 and 3.
- That a fine-grained `TE-O` with the five permissions of section 2 can create a repository for the user and generate one from a template, and
  that the classic fallback is then not needed.
- That `TE-A` with `public_repo` alone can approve and merge the pull requests of S6, S8, and S9, including one that changes a workflow file (the
  scope `workflow` may be needed; S6.6 would fail), and that `TE-M` can push such a branch with `public_repo` and `workflow`.
- The real answers of the API: the rate-limit headers, the polling counts, and the `x-oauth-scopes` header that S0.5 reads.
- The budget (design 17): that GitHub honours these counts, the `core` and `graphql` limits of the three accounts (the plan assumes 60 and 5000),
  that `GET /rate_limit` is free, each role's calls against `needed` (`calls_vs_needed` in the `tool` of `report.json`), the real durations of the
  poll sites (the delays are proposals), the point cost of the template's GraphQL documents, and that the `permissions` flags of an invitation
  identify the write role (S4.4).
- The count of S8.2 (1 or 2), and whether GitHub lets the machine edit the approver's comment (S8.4, S8.5).
- The formats that the wrapper reads from the template's scripts (`initialize-project`, `review-threads`, `template-sync`) at the pinned commit:
  a changed format shows as a failed assertion, not a wrong pass.
- The git credential exchange with `github.com` through the helper, the time of an invitation, and the secondary rate limit.
