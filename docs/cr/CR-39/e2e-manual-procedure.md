# CR-39 End-to-end run: manual procedure

| Field | Value |
|---|---|
| Status | Proposed with design section 15. It becomes the runbook `docs/operations/e2e.md` in the implementation PR (plan row 13) and is then corrected against what GitHub's pages and the first real run show |
| Implements | [design.md](design.md) section 15 (Q21, Q22) |
| Performed by | The approver in a browser and on the operator machine as the **operator user** (the operator admin installs the scripts, [operator.md](../../operations/operator.md) section 4). Claude Code writes the scripts and this procedure and never performs any step |

**I could not check GitHub's pages while writing this.** Field names, permission names, and expiry choices below are what I expect them to be. Where a page differs, stop, change nothing else, and tell Claude Code the difference in words (no screenshot with a token or an account name), so the procedure and the policy table are corrected in a PR.

**Reporting.** Report yes or no, counts, and sizes. Never paste an address, an account name, a token, or a raw response. The script's summary is safe to paste; read it before pasting.

## Placeholders

| Placeholder | Meaning |
|---|---|
| `<test-owner>`, `<test-approver>`, `<test-machine>` | The logins of the three test accounts. Typed at prompts, never in a file of the repository |
| `<run-id>` | The run ID `e2e-<id>` that the dry run prints |
| `<platform-project>` | The name this repository's scripts are installed under on the operator machine ([operator.md](../../operations/operator.md) section 4) |
| `<release-tag>` | The release tag of this repository that contains the e2e script |
| `<output-dir>` | The project's operator output directory (mode 0700); the script runs in it |

## 0. Precondition: GitHub's terms (approver, once)

Read GitHub's current terms of service on additional accounts and on machine accounts. Three more free accounts for one person may be disallowed (design Q26).

- **Result if allowed:** go on to section 1. Record "terms checked: yes" with the date in the PR that records the first run.
- **Result if not allowed:** stop. Do not create the accounts. Tell Claude Code. The manual run of design section 12 (b) stays, or the approver asks for a design with fewer accounts or an organisation. Nothing else in this procedure applies.

## 1. One-time setup

### 1.1 Create the three accounts (approver, browser)

Do this once per account, in a browser profile used for nothing else.

1. Open GitHub's sign-up page. Use an email address that you control and that is used for no other GitHub account, one per account. The address goes only into the sign-up form.
2. Choose a login that does not look like a production account and does not contain the production logins. For the machine account, put "automated test account, no human" in the profile text.
3. Verify the email address (the link GitHub sends).
4. Settings, Password and authentication: **enable two-factor authentication** with an authenticator app or a passkey. Store the recovery codes in your password manager, not in a file of any repository.
5. Settings, Emails: tick "Keep my email addresses private" and "Block command line pushes that expose my email". Commits then use the noreply address.
6. Settings, Notifications: turn email notifications off for all three accounts, so test PRs do not mail you.
7. Settings, SSH and GPG keys: add none. Settings, Developer settings: no OAuth app, no GitHub App, no token yet.

**Result:** three accounts, each with a verified email, two-factor authentication, and nothing else. Write down yes or no for each of steps 3 to 7.

### 1.2 Install the script at a release tag (operator admin)

After this design is implemented and the approver has created `<release-tag>`: the operator admin installs the project's scripts at that tag as [operator.md](../../operations/operator.md) section 4 describes (the whole project list as `-e @file`, dry run first, then apply). Then the operator user checks `operator-check` as usual.

**Result:** `operator-run <platform-project> scripts/operator/e2e` prints the dry run. The operator machine holds no token and no test-account identity: the script reads none from a file.

### 1.3 Check that the operator machine keeps nothing (operator user, once and after each run)

```bash
ls -la <output-dir>/e2e
grep -rIl -E 'gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,}' <output-dir>/e2e || echo "no token pattern"
```

**Result:** the directory holds a `<run-id>` directory per run with `report.json` and `summary.txt` only, and the second command prints `no token pattern`. Anything else: stop and tell Claude Code.

## 2. Per run

Each run takes about an hour, most of it waiting for the checks of the generated repositories. Tokens are created for the run and revoked after it.

### 2.1 Create the three tokens (approver, browser, one per account)

Create each token while logged in as the account it belongs to. (If the approver keeps the tokens in a secret store, design Q28, put each one there instead of pasting it at the prompt, and keep the shortest expiry that covers the runs it serves; the store itself is outside this procedure.) Names carry the date, for example `e2e-owner-<date>`. Do not copy a token anywhere except the prompt of the script. Close the page after copying.

| Token | Page | Fields |
|---|---|---|
| `TE-O` (owner) | Settings, Developer settings, Personal access tokens, Fine-grained tokens, Generate new token | Resource owner: the test owner. Expiration: custom, the day after today (or the shortest the page allows). Repository access: **All repositories**. Repository permissions: Administration read and write, Contents read and write, Workflows read and write, Actions read and write, Metadata read-only. No other permission |
| `TE-O` if GitHub does not offer an endpoint to a fine-grained token (the preflight says which call failed) | Settings, Developer settings, Personal access tokens, Tokens (classic), Generate new token (classic) | Expiration: the shortest offered. Scopes: `public_repo`, `delete_repo`, `workflow`. No other scope |
| `TE-A` (approver stand-in) | The same classic page, logged in as the stand-in | Expiration: the shortest offered. Scope: `public_repo`. No other scope |
| `TE-M` (machine) | The same classic page, logged in as the machine account | Expiration: the shortest offered. Scopes: `public_repo`, `workflow`. No other scope |

A fine-grained token cannot be used on a repository where the account is only a collaborator, which is why `TE-A` and `TE-M` are classic. The dry run prints the permission union per token; if it differs from this table, the printed union wins and Claude Code corrects the table.

**Result:** three tokens that exist only in your clipboard and the three pages. Expect each page to show the token once.

### 2.2 Dry run, and how to read it (operator user)

```bash
operator-run <platform-project> scripts/operator/e2e
```

It needs no token and calls nothing. Read, in order:

1. The commit line names the release tag you expect, and the pin names the template commit of the last merged pin PR.
2. The run ID. Note it.
3. Every `would:` line names a repository `<owner>/<run-id>` or `<owner>/<run-id>-tpl` (placeholders in the print). A line naming any other repository, a production account, or a host other than the GitHub API and `github.com` is a defect: stop and tell Claude Code.
4. The totals: the number of calls, the git operations, the scripts, the assertions. A dry run that changes between two runs of the same tag is a defect.
5. The permission union per token equals section 2.1.
6. It ends with `dry run: nothing was called and nothing was written.`

**Result:** you understand every phase, and no line surprises you.

### 2.3 Preflight (operator user)

```bash
operator-run <platform-project> scripts/operator/e2e --preflight
```

It asks for the three logins and then the three tokens, in this order: owner, approver, machine. Type each login exactly; paste each token at the hidden prompt. The client is read-only in code: it can only read.

**Result:** phase S0 prints `pass` for every guard and assertion (token users match, no production id, scopes cover the policy table, API budget enough, no `e2e-` repository, no pending invitation). On a failure, use the table in section 2.5.

### 2.4 Apply (operator user)

```bash
operator-run <platform-project> scripts/operator/e2e --apply
```

Enter the logins and tokens again at the prompts. The script prints the run ID and asks you to **type it**; type it only if it equals the one you noted in 2.2. Then do not touch the terminal.

- **Press Ctrl-C once** to stop: the script then runs the cleanup. Press it twice only if the cleanup hangs: you then need section 5.1.
- If the SSH session drops, the run is stopped without cleanup: reconnect and do section 5.5.

**Result:** the last lines are `result=pass` and `cleanup: verified yes`, and the exit status is 0 (`echo $?` right after).

### 2.5 Read the report and act on a failure

```bash
cat <output-dir>/e2e/<run-id>/summary.txt
operator-run <platform-project> scripts/operator/e2e --facts --last
```

A phase line says `pass` with `n/n`, or names the failed assertion (`S7.2`). The facts are pseudonymised (`owner`, `approver`, `machine`).

| Symptom | Likely cause | Do |
|---|---|---|
| `refused: a login is a production account` or `an id is a production account` | You typed or created a token for a production account | Stop. Revoke the token. Use a test account. Nothing was called. Never edit the script or the config to pass this |
| `refused: token user does not match` | A login typed wrongly, or a token created in the wrong account | Revoke the token, create it again in the right account, run the dry run again |
| S0: scopes missing | Token created with fewer permissions than section 2.1 | Revoke it and create it again with the printed union |
| S0: an `e2e-` repository exists | An earlier run did not clean up | Section 5.1 (the janitor), then run again |
| S0: API budget too low | Rate limit used up | Wait until the reset time that S0 prints, then run again. Do not loop |
| S1 or S2: `Resource not accessible by personal access token` or HTTP 403 or 404 on a create or generate call | The token type or permission does not cover that call | Cleanup runs. Create `TE-O` as classic (section 2.1, second row) and run again. Tell Claude Code which call, so the policy table is corrected |
| S3: a key is `unsupported` | GitHub does not offer the setting to this account | Not a failure. Tell Claude Code the key names |
| S4: an invitation does not appear or is not accepted | Slow delivery, or the account lacks the permission to accept | Section 5.2 |
| S5: a ruleset is refused (HTTP 422) | The printed JSON does not match what GitHub accepts | Section 5.3. Never apply a ruleset by hand to make it pass |
| S6 to S9: a check is red that should be green | A defect in the template or the scenario | The repositories are already deleted. Tell Claude Code the failed assertion ID and the message text from the summary |
| S8: the machine's edit of the approver's comment is refused | GitHub does not allow it for this role | Not a failure by itself; it is a recorded fact. Tell Claude Code, and the design is updated |
| `cleanup: verified no` or `leftover` | A delete failed | Section 5.1 at once |
| `report refused: leak check` | A value that must not be in the report was found | The script wrote counts only. Do not paste anything. Tell Claude Code that it happened |

### 2.6 Revoke the tokens (approver, browser)

Immediately after the run, in each account: Settings, Developer settings, Personal access tokens, Fine-grained tokens or Tokens (classic), **Delete** the token you made. Then check that the list is empty.

**Result:** three empty token lists.

### 2.7 Confirm that no `e2e-` repository remains (approver)

This command needs no token: all run repositories are public. Run it on any machine, with the owner's login.

```bash
curl -fsS "https://api.github.com/users/<test-owner>/repos?per_page=100" | python3 -c 'import json,sys; print(sum(1 for r in json.load(sys.stdin) if r["name"].startswith("e2e-")))'
```

**Result:** `0`. A different number: section 5.1. You can also open the owner's repository list in the browser: it must be empty of `e2e-` names.

### 2.8 Record the result (approver, with Claude Code)

Give Claude Code the lines of the summary that carry counts and yes or no, for the PR that records the run (design 15.8): phases passed of total, assertions passed of total, `cleanup: verified yes`, the platform release tag, the template commit, the date, and the duration. Nothing else.

**Result:** the record PR has those lines and no login, id, token, or raw output.

## 3. Periodic

| When | Who | Step | Result |
|---|---|---|---|
| Before every run | Approver | Account audit for each of the three accounts: Settings, Developer settings shows no token left, no OAuth or GitHub App; Settings, SSH and GPG keys is empty; Settings, Security shows two-factor authentication on; the sessions page shows no session you do not know; the sign-in and security log shows nothing unexpected | yes or no per line. A no: stop, change the password, revoke sessions, and tell Claude Code |
| A template change that the e2e should cover | Claude Code proposes, approver reviews, operator admin installs | **Move the pinned template commit.** A PR of this repository changes the commit in `scripts/operator/e2e-pins.toml`. Before the approver merges it, they check that it is on the template's default branch: `git -C <clone of the template> merge-base --is-ancestor <commit> origin/main && echo yes`. The approver then creates a release tag, the operator admin installs it (section 1.2), and the next run uses it | The dry run names the new pin |
| After any platform release tag with a change to the script | Operator admin | Install the tag (section 1.2) | `operator-check` passes |
| Once a year, and when GitHub announces a terms change | Approver | Repeat section 0 | yes or no, with the date |
| Once a year | Approver | Check each account's recovery codes and authenticator, and that the accounts still exist | yes or no |
| Tokens | Nobody | Tokens are per run and revoked after it, so there is nothing to rotate. A token older than a day is a defect: delete it | The token lists stay empty |

## 4. What stays manual about the real template (design Q24, option 3)

These are not covered by the e2e, because it uses a throwaway copy (design 15.5). They stay in the template's release checklist, before every real tag, and are done by the approver:

1. The tag ruleset of the real template is applied and only the approver creates `v*` tags.
2. The required checks of the real template name jobs that exist.
3. The first real tag is created after the manifest `version` is set.
4. Claude Code with the Skills in a lab (Stage 6): the Skills' instructions, the real `gh`, and T-12 on the lab VM.

## 5. Recovery

### 5.1 The janitor: delete leftover `e2e-` repositories (operator user, with `TE-O`)

Create `TE-O` (section 2.1), then:

```bash
operator-run <platform-project> scripts/operator/e2e --cleanup e2e-
```

It asks for the owner login and `TE-O`, lists what it would delete (repositories whose name starts with `e2e-`, owned by the test owner, carrying the topic `e2e-throwaway`), and deletes nothing. Read the list; it must hold only repositories you expect. Then delete, typing the prefix when asked:

```bash
operator-run <platform-project> scripts/operator/e2e --cleanup e2e- --apply
```

A repository that has the prefix but not the topic is **not** deleted: delete it in the browser yourself if it is a run leftover (Settings, Danger Zone, Delete this repository). Then revoke `TE-O` (section 2.6) and repeat section 2.7.

**Result:** a second dry run of the janitor lists nothing; section 2.7 prints `0`.

### 5.2 A stuck invitation

The invitation of S4 did not appear or was not accepted. Cleanup normally deletes the repository and with it the invitation. If the account still shows one, open the invitation as that account (the link in the repository's invitations page, `https://github.com/<test-owner>/<run-repo>/invitations`, while the repository exists) and decline it. An invitation expires by itself after seven days. Run section 5.1, then run again. If it recurs, tell Claude Code: the invitation timing is a fact the design wants.

### 5.3 A ruleset that GitHub rejects

S5 printed HTTP 422 with a message class. The repositories are deleted by the cleanup. Do **not** change a ruleset by hand or edit the script. Tell Claude Code the assertion ID and the message class. It proposes a change of the printed JSON in the template (a PR), because the template prints what a user would apply (design D9-7).

### 5.4 A rate limit

The primary limit: S0 refuses to start and prints the reset time. The secondary limit: a phase fails with `rate limited`, cleanup tries to run. Wait for the time printed (at least an hour for the primary limit), run section 5.1 if anything is left, and run again later. Do not start another run meanwhile.

### 5.5 The session dropped, or the script was killed

Cleanup did not run. Reconnect to the operator machine, then:

```bash
operator-run <platform-project> scripts/operator/e2e --facts <run-id>
```

It lists which repositories of the run still exist (read-only). Then run section 5.1. Revoke the tokens if you are done for the day.

### 5.6 A token was typed outside a prompt, or may have leaked

Delete it in the browser at once (section 2.6) and remove the shell history entry. The tokens belong to test accounts that own nothing but throwaway repositories, so there is no production impact. Tell Claude Code only that it happened.

### 5.7 A test account is locked, suspended, or lost

Stop. Do not create a replacement without repeating section 0. Tell Claude Code. The manual run of design section 12 (b) is the fallback.
