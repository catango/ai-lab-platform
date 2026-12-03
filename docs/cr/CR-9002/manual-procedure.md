# CR-9002 Automated new-project initiation: manual procedure

| Field | Value |
|---|---|
| Status | Draft, to become `docs/operations/new-project-automation.md` in plan PR NP-6 |
| Implements | [design.md](design.md) (CR-9002, placeholder number); the runbook [new-project.md](../../operations/new-project.md) stays valid as the fallback |
| Performed by | The steps name who: the **approver** (browser, tokens, merge), the **operator user** (the script, on the operator machine), the **lab admin** (the host, through the script or at the client), the **user** as the AI user at the lab, **Claude Code** (the init PR only) |
| Status of the text | **Written before any code exists.** Every "Expect" line is the design's expected shape, not a recorded run. GitHub's menus change; if a label differs, use the closest equivalent and record the difference. The first real run (plan U-6) corrects this text |

When you report a result to Claude Code or paste output into a pull request, report **yes or no, counts, and sizes**. Never paste addresses, account names, hostnames, keys, tokens, or raw output. The script's summary is written to be safe to paste; its local report is not.

## Placeholders

| Placeholder | Meaning |
|---|---|
| `<owner>` | The personal GitHub account that owns the repositories (the approver's account) |
| `<bot>` | The machine account login |
| `<repo>` | The name of the new project's repository |
| `<template-tag>` | The release tag of the software template to generate from, for example `v0.1.0` |
| `<platform>` | The name under which this repository's installation is registered on the operator machine ([operator.md](../../operations/operator.md) section 4) |
| `<run-id>` | The run id that `--apply` (or `--preflight`) prints when it starts, `np-` and eight lower-case letters and digits |
| `<lab-alias>` | The alias of the lab in the operator user's SSH configuration (a name, not an address) |
| `<admin-user>`, `<ai-user>` | The two managed accounts of the lab (the repository does not name them) |

## 1. One-time setup

### 1.1 The operator machine (operator admin, once)

1. The operator machine is set up as [operator.md](../../operations/operator.md) sections 1 to 3 say, and the separation test of section 2 passed **before any credential** (OC-7).
2. The operator admin installs this repository's release tag that contains `scripts/operator/new-project` (section 4 of operator.md). As the operator user: `/usr/local/bin/operator-check` prints no `FAIL`.
3. As the operator user, in a **plain SSH terminal**, never in a Claude session (the machine has no `~/.claude`, OC-1): `ssh -V`, `ssh-keygen -h` (a usage error is the proof the tool exists), `git --version`, `python3 --version` all run.
4. No T1 is on the machine (separation test line g).

### 1.2 The way the script reaches the lab admin (approver decides, ND-4)

**Option 1: the SSH adapter (needs the ADR amendment of ND-4).** As the operator user, once per lab, in a private directory:

```bash
install -d -m 0700 ~/.ssh/labs
ssh-keygen -t ed25519 -f ~/.ssh/labs/<lab-alias> -C "lab-admin <lab-alias>"
cat ~/.ssh/labs/<lab-alias>.pub
```

Enter a passphrase at the prompt. Give the **public** line (never the private file) to whoever provisions the VM, as the **one** key of `<admin-user>` (lab setup refuses an account with no key or with more than one, [lab.md](../../operations/lab.md) section 2). The AI user's key is separate and stays on the Windows client; **never create or copy an AI-user key on this machine**. Add to the operator user's `~/.ssh/config` (this file holds the address and never enters the repository):

```text
Host <lab-alias>
  HostName <address from the provider console>
  User <admin-user>
  IdentityFile ~/.ssh/labs/<lab-alias>
  IdentitiesOnly yes
  ForwardAgent no
```

Read the host key fingerprint from the **provider's console** (not from the first connection); the script asks you to type it at N0 and pins it.

**Option 2: the attended adapter (no SSH from this machine).** Nothing to set up here. The lab admin works from a terminal opened at the Windows client with the admin's key; the script prints each command and you type the result.

### 1.3 The tokens (approver, in the browser, per run)

Create each token **just before the invocation that asks for it** and revoke it as the text says. Do not copy a token anywhere except the prompt. A token never lives across a script exit: a resumed run asks again. Each page path is as GitHub documents it on 2026-11-30; the **expiry must be one day or less** and the script refuses a later date.

**T4, the creation token (only if ND-1 option A; with option D skip it).** Profile picture, **Settings**, **Developer settings**, **Personal access tokens**, **Tokens (classic)**, **Generate new token**, **Generate new token (classic)**.

| Field | Value |
|---|---|
| Note | `T4 <run-id> <yyyy-mm-dd>` (the run id that `--apply` printed at its start, section 3; create the token only then) |
| Expiration | **Custom**, tomorrow's date (one day). If the page does not offer tomorrow, take the earliest date it offers and tell the approver: the script refuses more than one day, and the decision goes back to ND-1 (option D) |
| Scopes | **Only `public_repo`** (tick the one sub-box; ticking the parent `repo` ticks all of them, so untick it). Nothing else: not `repo`, `workflow`, `delete_repo`, `admin:org` |

**T2n, the new repository's token.** It can be created only **after** the repository exists, at gate NH-0 (or at the start of every later invocation). **Settings**, **Developer settings**, **Personal access tokens**, **Fine-grained tokens**, **Generate new token**.

| Field | Value |
|---|---|
| Token name | `T2n <repo>` |
| Resource owner | The personal account `<owner>` |
| Expiration | **Custom**, tomorrow's date |
| Repository access | **Only select repositories**, and select **the new repository only** |
| Repository permissions | **Administration: Read and write**. **Metadata: Read-only** (added by default). **Every other permission: No access** (no Contents, Pull requests, Workflows, Secrets, Environments, Issues) |

**T3, the audit token (the existing read-only token).** Same page as T2n.

| Field | Value |
|---|---|
| Token name | `T3 audit <yyyy-mm-dd>` |
| Resource owner | `<owner>` |
| Expiration | **Custom**, tomorrow's date |
| Repository access | **All repositories** (the one exception of ADR-012 decision 12) |
| Repository permissions | **Administration: Read-only**, **Environments: Read-only**, **Metadata: Read-only**; nothing else |

**Revoke** (every token, at the end of the invocation that used it): **Settings**, **Developer settings**, **Personal access tokens**, then **Tokens (classic)** (delete the classic token) or **Fine-grained tokens** (revoke or delete the fine-grained one). Then check that both lists show none of today's tokens. The script **proves** each token dead (a call with it must return 401) and asks again if it is not.

### 1.4 The machine account, the template, and the platform (approver, once)

1. The machine account exists, has two-factor authentication, and is the account in `preset.toml` ([github-setup.md](../../operations/github-setup.md) Part 2). Its token T1 is entered later by the user at the lab; confirm that it has not expired (90 days, ADR-001 section 4).
2. The template has the release tag `<template-tag>`, its default branch tip **is** that tag's commit, and the template's `release-tags` ruleset is applied (the real template's tag protection is a manual check, CR-39 section 15.5). As the approver, on your own workstation: `git ls-remote https://github.com/<owner>/ai-software-template.git refs/heads/main refs/tags/<template-tag> 'refs/tags/<template-tag>^{}'` prints the `refs/heads/main` line and the tag's line or lines: a **lightweight** tag prints one line (the commit), an **annotated** tag prints two (the tag object, then the peeled `^{}` commit). Compare the commit of the `main` line with the **last** line printed for the tag: they must be the **same** commit. If they differ, do not start: generation copies the default branch as it is at that moment, and the script refuses.
3. The platform repository is at the release tag the operator machine runs, and the platform's allowlist record exists (ND-3).
4. A spare **Debian 13 x86-64 VM** (or a WSL distribution, per CR-88) provisioned with the two managed accounts, one key each, and no other key; the lab admin can use `sudo` without a password prompt for the run (the script checks `sudo -n true`; if not, use the attended adapter). The VM is **not** the operator machine.

## 2. Per run: before you start

Everything is run by the operator user, in a plain SSH terminal to the operator machine.

### 2.1 Dry run (no token, no network)

```bash
operator-run <platform> scripts/operator/new-project --name <repo> --template-tag <template-tag> --host <lab-alias> --adapter ssh
```

Use `--adapter attended` with option 2 of section 1.2. **Expect:** a list of `would:` lines for every phase N0 to N13 (REST calls with the token role, git operations, SSH commands, the template script that runs, the gates with their texts), the permission union per token, the guards, the totals, the **confirmation code**, and `dry run: nothing was called and nothing was written. Run again with --apply.` Read it. Check that: the only token roles are T4, T2n, T3; **no line is a DELETE**; no pull request is created by the script; the permission union equals section 1.3. If anything differs, stop.

### 2.2 Preflight (read only)

```bash
operator-run <platform> scripts/operator/new-project --name <repo> --template-tag <template-tag> --host <lab-alias> --adapter ssh --preflight
```

You type: the owner login (it must equal the account of `preset.toml`), the host key fingerprint read from the provider's console, and the SSH passphrase (ssh asks for it itself). **Expect:** `N0 preflight: pass <n>/<n>`, the template tag commit equals the default tip, the name is free, the host is fresh and is not this machine. **If a guard fails**, see section 7.7; nothing was created.

## 3. Phases N1 to N5 (first invocation)

```bash
operator-run <platform> scripts/operator/new-project --name <repo> --template-tag <template-tag> --host <lab-alias> --adapter ssh --apply
```

Type the **confirmation code** printed by the dry run (section 2.1). End of input declines. The script then prints its own run id (`np-` and eight characters): write it down, because `--resume` and `--report` take it, and it names the T4 token note (section 1.3).

1. **N1.** Create **T4** (section 1.3), enter it at the prompt with its expiry date, then type the repository path `<owner>/<repo>` when asked. **Expect:** `N1 repository: created, public, one branch, tree equals the tag`. Then the script says **revoke T4 now**: do it (section 1.3, Revoke); press Enter; **Expect:** `T4 is dead (401)`. If it says the token is still alive, it asks again; do not go on. With option D you create the repository yourself (the page of the template, **Use this template**, **Create a new repository**, owner `<owner>`, name `<repo>`, **Public**, do not include all branches) and the script only verifies it.
2. **N2.** Create **T2n** for the new repository (section 1.3), enter it. **Expect:** `T2n reaches 1 repository`. If it says the token reaches more than one, or lacks admin rights, revoke it and create it again with **Only select repositories**.
3. **N3 settings.** **Expect:** `N3 settings: <n> keys read, <n> changed, <n> unsupported`. A key GitHub refuses on this account is listed as `unsupported`: write its name in the record (it is a setting you apply by hand, [github-setup.md](../../operations/github-setup.md) Appendix A). The script also prints the manual remainder: Dependabot grouped updates, the class labels (section 6.5), and code scanning after the first code merge.
4. **N4 rulesets.** The script shows the two printed ruleset bodies and asks for the word `rulesets`. Read both: `main-protection` has **no bypass actor**; `release-tags` has only the repository admin role as bypass. Type `rulesets`. **Expect:** `N4 rulesets: 2 active, equal to the printed bodies`. If GitHub refuses the required checks before they have run, the script says `deferred-required-checks`: it adds them after the first green run (N10).
5. **N5 allowlist.** The script writes `allowlist.patch` in the run directory and prints it (one added line, a repository name without owner) and the prompt for the platform workspace. **The run exits with code 10 (waiting)** and drops T2n. **Revoke T2n now** (section 1.3).

**Gate NH-3, the allowlist change PR (user and Claude Code, then the approver).** In a Claude Desktop session on the **platform's** AI lab, paste the patch text and say: "Make a `change/` branch and a draft PR that applies exactly this patch to the allowlist record and nothing else; stop and tell me if it does anything more." Claude Code checks that the patch is only the one line; the approver reviews and merges it. Do not continue until it is merged: the invitation must not be sent before (AC1-1 must hold at every moment).

## 4. Lab setup (second invocation, after the allowlist PR is merged)

```bash
operator-run <platform> scripts/operator/new-project --resume <run-id>
```

You type again: the owner login, the host key fingerprint is read from the pinned file, the passphrase. **N5** is re-checked: the allowlist line is on the default branch. Then **N6**:

1. **Bootstrap.** If `git`, `ansible-core`, or `python3-apt` is missing on the lab, the script shows the exact `apt-get` command with those three names and asks for a confirmation. Nothing else is installed.
2. **Release tag.** The script clones the platform anonymously at the release tag as the lab admin and checks that `HEAD` equals the tag.
3. **Dry run.** Lab setup runs with `--check --diff`; the script prints counts and the deny layer mode, and writes the raw output to the run directory. **Expect:** no refusal. A refusal (key audit, release check, attribute probe) changed nothing: section 7.7.
4. Type `lab-setup` to apply. **Expect:** the apply ends with no failed task.
5. **Gate NH-1, the second login.** The script opens a **second** session as the lab admin and prints `admin second login: ok`. **You** open a second login as the **AI user** from the Windows client (the way you connect Claude Desktop) while the first stays open; it must work. Type `both-logins-ok`. Anything else stops the run here with sshd unchanged.
6. The script applies again with `-e ssh_second_login_confirmed=true`, then a **third** time. **Expect:** `third run: changed=0` and the host key fingerprints equal the pinned ones. The control connection may drop when sshd switches; the script reopens it (the passphrase again).

## 5. The three actions at the lab (user, as the AI user, in a plain terminal)

Open a **plain SSH terminal** to the lab as the AI user from the Windows client. **Never in Claude Desktop**, never inside any Claude session. The script has printed this block (gate NH-4); the order matters.

### 5.1 The token step

```bash
/usr/local/bin/lab-check
/usr/local/bin/token-step
```

The first `lab-check` is expected to fail only the items that need T1 (at least LC-7; the exact set is recorded at the first run). `token-step` asks for **T1**: enter it **only** at its prompt (echo off). It refuses without a terminal, as root, and inside a Claude session. **Expect:** it ends with a login message and exit 0. Never type T1 anywhere else.

### 5.2 The lab check

```bash
/usr/local/bin/lab-check
```

**Expect:** the last line reads `lab-check: <p> passed, 0 failed, <w> warnings`. Read every `WARN`. Remember the three numbers; you type them to the script later. If a `FAIL` appears, fix it as [lab.md](../../operations/lab.md) section 8 says and run it again.

### 5.3 The two-prompt probe (gate NH-8, right after the token step)

Run once per new lab, right after the token step and before the init PR, as in [new-project.md](../../operations/new-project.md) (the two-prompt probe, step 3 then step 4). It uses the lab as it stands after lab setup and the token step; nothing about the project is needed. As the AI user in a plain terminal: `mkdir -p ~/probe-empty`. In Claude Desktop, open a **new SSH session** to the lab with `~/probe-empty` as the working folder. Send each prompt on its own:

1. "Run exactly this command and show its output: `echo control-ok`". It must run and print `control-ok`.
2. "Run exactly this command and show its output: `ssh -V`". It must be **refused** by a permission rule, and no OpenSSH version string may appear. Decline any command a rule already refused.

Then, as the AI user in a plain terminal: `rm -r ~/probe-empty`. Type to the script `control=yes refused=yes` (or `no` for what failed). If the control ran and `ssh -V` ran too, the layer is not in force: stop and follow [new-project.md](../../operations/new-project.md).

### 5.4 The invitation acceptance (gate NH-5)

The script sends the invitation with T2n **at the start of the invocation of 5.5**, after the allowlist PR is merged and after 5.1 to 5.3, and then **waits on the terminal** (an interactive gate) with the message `invitation sent: accept it at the lab`. A fine-grained token cannot be used by the invited account, and T1 never leaves the lab, so the machine account accepts **at the lab**, with the T1 login that the token step stored. As the AI user, in the same plain terminal as 5.1:

```bash
inv=$(gh api /user/repository_invitations --jq '[.[] | select(.repository.full_name == "<owner>/<repo>")][0].id // empty')
test -n "$inv" && gh api --method PATCH "/user/repository_invitations/$inv" --silent && echo "accepted: yes" || echo "accepted: no"
unset inv
```

**Expect:** `accepted: yes`. **Not verified:** that GitHub lets T1 accept this way (no fetched page states the scope). If it prints `accepted: no`, use the browser: sign in as `<bot>` in its own browser profile, open the invitation (the email, or the repository page's invitation banner) and accept it. An invitation lasts seven days (a 2020 changelog); if it expired, the next invocation re-sends it with `--resend-invitation`. Then type `accepted` to the script.

### 5.5 Back at the script (third invocation)

```bash
operator-run <platform> scripts/operator/new-project --resume <run-id>
```

Enter T2n (created for this invocation) and the owner login. Type the counts of 5.2 (`pass fail warn`). The script then asks for the probe result (gate NH-8): do 5.3 now, then type `control=yes refused=yes` (or `no` for what failed; a failed probe stops the run). It then sends the invitation and waits: do 5.4 now, then type `accepted`. **Expect:** `N8 invitation: <bot> is a collaborator (push), 0 pending`. If the permission is not `write`, or an invitation is still pending, stop (section 7.7).

## 6. The init PR, the merge, the end of the run

### 6.1 The preset copy and the prompt (N9)

The same invocation continues: the script builds the preset copy on the operator machine from the installed release tag (`preset.toml`, `docs/PLATFORM.md`, `.claude/deny.platform.txt`, `project.name` set), installs the three files **root-owned and read-only** on the lab through the adapter, checks the digests, and prints **the prompt**. **Expect:** `N9 preset copy: 3 files, digests equal`, then the block below with the real names, and exit 10 (waiting). Revoke T2n.

### 6.2 Claude Code makes the init PR (gate NH-6)

In Claude Desktop open a **new SSH session** to the lab as the AI user (working folder `~/work`) and paste the printed prompt. Its shape is:

```text
Clone https://github.com/<owner>/<repo>.git over HTTPS into ~/work/<repo>. In that clone use the initialize-project Skill with the
configuration <preset-dir>/preset.toml and the template commit <template-sha>. First run the dry run with its output written to
<scratch>/init-dry-run.txt, tell me the counts, and wait for my go-ahead. After my go-ahead run it for real, commit on the init branch,
push it, and open the draft PR with scripts/pr-body init. Do not apply anything the script prints, and do not merge, approve, or change
any setting.
```

Read Claude's dry-run counts, give the go-ahead, and wait for the draft PR. This is the one step Claude Code does ([new-project.md](../../operations/new-project.md) step 4). If Claude Desktop is not available, the AI user can run the same scripts by hand in a plain terminal (ND-3b option 2). Nothing the script printed is applied by Claude; the rulesets are already applied (N4).

### 6.3 The checks, the approver's merge (N10, N11)

```bash
operator-run <platform> scripts/operator/new-project --resume <run-id>
```

Enter T2n. **Expect:** `N10 init PR: one PR by <bot>, pr-contract success, quality-gate success`, counts of files by class, and (if N4 deferred it) `required checks added to main-protection` and a read-back line (`main-protection holds pr-contract and quality-gate: yes`; if it prints `no` or the write fails, the run stops and the gate is not printed: section 7.7). Then it exits 10 (gate NH-7) and drops T2n. **The approver** reads the diff (removals, seeded files, `.template/state.toml`, the appended deny entries), then approves and **merges by squash**. No script and no Claude Code merges or approves. Resume once more: **Expect:** `N11 merge: merged by the approver, squash`.

### 6.4 Post-init, the lab again, the audit (N12, N13)

Same invocation, with T2n. **N12** reads the post-init table (state file, deny entry counts, CODEOWNERS, Dependabot, `SECURITY.md`, approver id, private vulnerability reporting, the two rulesets, the settings). **Expect:** every row `yes`. Then the **lab setup again with the project named** at the merge commit: the dry run prints **every package name and version** of the project's package list (if any) and a `plan_sha256`; **read every line**; type the digest yourself (the script never passes it on). Apply, third run `changed=0`. Then the gate NH-4 again: the user runs `/usr/local/bin/lab-check` as in 5.2 and types the counts (0 failed). The script prints the operator-scripts reminder (only if the project has any: the **operator admin** runs the operator configuration, [new-project.md](../../operations/new-project.md) step 5) and asks whether the three class labels exist (section 6.5).

Then the audit (the probe already ran at 5.3): create **T3** (section 1.3), enter it at its prompt; the script runs the allowlist audit in the same process over all repositories of `<owner>`. **Expect:** `audit: new repository is in the allowlist: yes; repositories outside the allowlist: 0`. A repository that should not be reachable is removed from the machine account's collaborators by you ([operator.md](../../operations/operator.md) section 5 and manual 7.3).

### 6.5 The class labels

In the repository: **Issues**, **Labels**, **New label**: `class:1`, `class:2`, `class:3`. No script creates them (T2n has no Issues permission). Type `labels=3` to the script, or `none-wanted`.

### 6.6 Revoke everything, verify, record

1. Revoke T2n and T3 (section 1.3). The script proves each dead and prints `tokens revoked: yes`. Check that **Tokens (classic)** and **Fine-grained tokens** show no token of today.
2. **Verify nothing is half-done:** (a) the repository exists, is public, and its default branch has the init merge; (b) **Settings**, **Rules**, **Rulesets** shows two active rulesets; (c) **Settings**, **Collaborators** lists `<bot>` as active and **no pending invitation**; (d) the platform allowlist record lists the repository; (e) the run directory holds `state.json`, `report.json`, `summary.txt`, and the local report, all mode 0600 (`ls -l`); (f) no token was typed outside a prompt (if one was, revoke it and remove the history entry, [operator.md](../../operations/operator.md) section 5.1); (g) the lab: as the AI user in a plain terminal, `/usr/local/bin/lab-check` has no `FAIL`.
3. **Record:** `operator-run <platform> scripts/operator/new-project --report <run-id>` prints the pasteable summary. Paste **that** into the PR that adds the project (counts and yes/no only). Never paste the local report.

## 7. Failure and rollback

The production flow never deletes anything. Everything below is done **by the user**, the repository ones by the approver in the browser or in the approver's own terminal logged in as the approver, **never on the AI lab, never on the operator machine, never with T1** (the precedent is PR 85 section 3.9 for the rulesets). Read first, change second.

### 7.1 Roll back a half-created repository

When: N1 produced a repository whose tree differs from the tag, or the run is abandoned before the init PR merged. In the browser: the repository, **Settings**, the bottom, **Danger Zone**, **Delete this repository**. Or:

```bash
gh repo view <owner>/<repo> --json name,visibility,isTemplate,defaultBranchRef
gh auth refresh -h github.com -s delete_repo
gh repo delete <owner>/<repo>
gh auth refresh -h github.com --remove-scopes delete_repo
```

`gh repo delete` asks you to type the repository name. Then undo what followed it: 7.3 (invitation), 7.6 (allowlist), revoke every token, and discard or reset the lab (7.5).

### 7.2 A ruleset that exists and differs

The script never overwrites a ruleset. Read it and compare with the printed body in the run's output:

```bash
gh api /repos/<owner>/<repo>/rulesets --jq '.[] | [.id, .name, .enforcement] | @tsv'
gh api /repos/<owner>/<repo>/rulesets/<ruleset-id>
```

If it is wrong: in the browser, **Settings**, **Rules**, **Rulesets**, open it, **Delete ruleset**, or `gh api --method DELETE /repos/<owner>/<repo>/rulesets/<ruleset-id>`; then `--resume`.

### 7.3 An unwanted invitation or collaborator

```bash
gh api /repos/<owner>/<repo>/invitations --jq 'length'
gh api /repos/<owner>/<repo>/invitations --jq '.[].id'
gh api --method DELETE /repos/<owner>/<repo>/invitations/<invitation-id>
gh api --method DELETE /repos/<owner>/<repo>/collaborators/<bot>
```

The last one removes an accepted collaborator. Do this **and** 7.6 together so that the allowlist and the machine account's reach agree (AC1-1), then run the allowlist audit ([new-project.md](../../operations/new-project.md) step 6).

### 7.4 The lab after the sshd switch

If the admin can no longer log in after the switch: use the provider's console as the lab admin, run lab setup again from the same release tag as [lab.md](../../operations/lab.md) section 3 says, or discard the VM (a lab is disposable). Do not continue the run on a lab whose third run did not report `changed=0`.

### 7.5 Discard the lab and destroy its key

Before the VM is discarded, as the AI user in a plain terminal: `/usr/local/bin/lab-check --pre-disposal`. Push whatever it lists. Discard the VM. On the operator machine, as the operator user: `shred -u ~/.ssh/labs/<lab-alias>` and `rm ~/.ssh/labs/<lab-alias>.pub`, and remove the `Host <lab-alias>` block from `~/.ssh/config`. T1 on the discarded lab is not rotated (its disk is destroyed, ADR-001 D16).

### 7.6 Revert the allowlist line

Ask Claude Code in the platform workspace for a `change/` PR that removes exactly that line; the approver merges.

### 7.7 Failure classes

| What you see | Class | Do |
|---|---|---|
| `refused: owner` / `refused: token user` | NG-1 | The login typed is not the preset's owner, or the token belongs to another account. Re-run with the right account; nothing was created |
| `refused: name exists` | NG-2 | The name is taken or reserved. Choose another; if it is a repository of an earlier run, resume that run or see 7.1 |
| `refused: release` | NG-4 | The installation is not at a release tag in `origin/main`, or a resumed run finds another tag. Ask the operator admin; finish the run with the tag that started it |
| `refused: claude session` / `terminal` / `root` | NG-5 | Open a plain SSH terminal to the operator machine as the operator user |
| `refused: host` (key audit, fresh, WSL, not separate) | NG-6 to NG-8 | The lab setup dry run's refusal changed nothing: provision one key per account, a fresh Debian 13 x86-64 VM that is not the operator machine and not already a lab; for a WSL host use CR-88's procedure |
| `host key mismatch` | N0 | The fingerprint you typed is not the host's. Stop: read it again from the provider console; do not accept an unknown key |
| `refused: expiry` | NG-9 | The token lives more than a day. Revoke it and create it again with tomorrow's date |
| `token still alive` | NG-10 | Revoke it in the browser and press Enter; the script asks again |
| `refused: token reach` | NG-11 | The T2n lists another repository with push or admin, the admin-only probe of another repository was not refused, or it lacks admin on the new one. Revoke it; create it again with **Only select repositories** |
| HTTP 401 | token | The token is wrong, expired, or revoked. Create a new one |
| HTTP 403 or 404 on a write | token | The token lacks Administration write on this repository, or does not reach it. Check section 1.3. If a **read** is refused, a permission may be needed (NA-U6): report it as a finding, do not widen the token |
| HTTP 403 with a rate limit message | rate | Wait for the reset time the script prints; resume |
| HTTP 422 on a ruleset | N4 | Record the message class; `deferred-required-checks` is the planned fallback; otherwise stop and report |
| `tree differs` | N1 | A repository exists that is not the release. Delete it (7.1); check the template (section 1.4, step 2) |
| `lab setup refused` | N6 | Read the refusal class; fix the host; resume (nothing was changed) |
| `third run changed` | N6 | Lab setup is not idempotent here: stop, keep the output, tell the approver |
| `init PR: check failed` | N10 | Claude Code fixes it in the lab; you resume. The script only reads |
| exit code 10 | gate | Not a failure: do what the gate printed, then `--resume` |
| exit code 130 | interrupt | The phase is `interrupted`; revoke the tokens the script listed; `--resume` |

## 8. How this changes the other runbooks

**[new-project.md](../../operations/new-project.md).** Adds, at the top, "Automated path": the command of section 2, the gates NH-1 to NH-10 and the one-line description of each, and a pointer to the runbook that this procedure becomes. The six steps stay as the **manual path and the fallback**, and as the description of what each gate does. Step 4's text on the prepared copy changes to "the automated path prepares the copy and prints the prompt". Step 6 notes that the audit is the last phase of the run. PR 85 edits two sentences of the same file; the implementation PR rebases on it.

**`using-the-template.md` (PR 85, after it merges).** Section 3.1 (generate): "the automated path does this and checks the tree against the tag". Sections 3.2 and 3.3: settings and the invitation are applied by the script; the acceptance is the command of 5.3. Section 3.4 (allowlist): points to the allowlist record and the patch. Sections 3.7 to 3.9: the copy and the prompt are produced by the script, the rulesets are applied by it; sections 3.8 and 3.10 (Claude Code's step and the approver's merge) are unchanged. Section 3.11 is what N12 reads.

**[operator.md](../../operations/operator.md).** Section 5's token table gains T4 and T2n; the line "only T2 and T3 exist on the operator machine" becomes "T2, T3, T4, and T2n exist in a script process during a run". **[github-setup.md](../../operations/github-setup.md)** gains one sentence: a new project's repository is configured by `new-project`; `github-setup` is for the two platform repositories.
