# CR-9002 Impact analysis

Facts about this repository are read in `main` at `27b93b9`; facts about GitHub are from the sources of [design.md](design.md) section 2 (fetched 2026-11-30), with **Not verified** marked there. Facts about PR 85, PR 86, and PR 89 are read from their heads as fetched on 2026-11-30; they are open and may change. Nothing was run, and no GitHub repository, token, AI lab, or operator machine was reached.

## 1. What changes

In this design PR, under `docs/` only (PC-4): the CR directory (README, this file, design, acceptance criteria, implementation plan, the manual procedure) and one row in `docs/README.md`. No ADR, baseline, runbook, script, Ansible file, test, workflow, setting, label, tag, or release is touched, and no pull request of another number is edited.

Later, in the implementation PRs of the [plan](implementation-plan.md): the engine of PR 86 is generalised to scenarios and gains a state file, resume, and gates; a `new-project` scenario, a wrapper, and two host adapters are added under `scripts/operator/`; the operator configuration (`config/project.yaml`) lists the programs and endpoints the wrapper uses; the runbooks are updated; the records of design section 10 are amended by a follow-up design PR.

## 2. Affected components and records

| Item | Effect |
|---|---|
| `scripts/operator/`, `operator_lib` | New wrapper `new-project`, scenario file, `host_*.py` adapters, state and gate modules; the engine of PR 86 generalised (section 5). All under `operator_paths`, so PC-8 and the `operator-contract` check apply |
| `config/project.yaml` | `operator_endpoints` gains `github.com` (PR 86 adds it too); the operator command allowlist gains `ssh` and `ssh-keygen` if the SSH adapter is accepted. Read from the base commit by the checks (ADR-009 decision 14) |
| ADR-011 decision 4 | A row for T4 (the creation token) and the use of T2 for a project's **new** repository, **by proposal** in a follow-up design PR |
| ADR-012 decisions 2, 3, 12 and OC-1 | The reading of "no key or route" for an outbound admin SSH route (ND-4); the sentence "in v1 projects get no `github-setup`" re-read; **by proposal** |
| ADR-001 section 4 | Rows for T4 and T2n; the place of the lab admin's key (ND-4); **by proposal** |
| ADR-009 decision 13 | Not edited. The ordered list is still the approver's procedure; the operator machine is the approver's. The settings are the same |
| `docs/operations/` | `new-project.md` gets an automated path, a new runbook `new-project-automation.md`, small notes in `operator.md`, `github-setup.md`, `lab.md`, `ai-host.md` (design section 10) |
| `docs/PLATFORM.md`, `preset.toml` | Not changed by this CR. The script reads `preset.toml` as it is; `project.name` is set in the copy, as today |
| The AC1-1 allowlist | A record is added (ND-3); today no file records it (PR 85 finding F5) |
| Template repository | Not changed. The script runs only its `initialize-project --dry-run` and reads its tag |
| Operator machine | One more script and, with the SSH adapter, one passphrase-protected key per lab and an outbound SSH route |
| AI lab | Lab setup is run through an adapter; three read-only root-owned preset files are added under a run directory; no lab contract item changes |
| CR-39, CR-43, CR-57, CR-88 | Not edited (section 5 lists what each would have to take) |

## 3. Security impact

**The new token T4 (ND-1 option A).** A classic token with `public_repo` can administer every public repository of the approver's account for the minutes it exists: read and write code and change settings and rulesets of the platform repository, the template, and every project. The existing protections hold it at the edge: the rulesets of the platform repositories have no bypass actor, so a push to `main` is refused even for the owner, but a token with admin rights could change a ruleset first. Exposure is bounded by: entry at a prompt in a process that exists for one phase; a one-day expiry that the script checks; revocation at the gate right after the creation call and **proof** that it is dead (401); a custom-scope check (`public_repo` only). The residual risk is a compromise of the operator machine or the process during those minutes (RR-OP-1 of CR-18: AI-written code runs with credentials, which is why script review matters). **Option D** (the user creates the repository by hand) removes T4 at the cost of one manual step. This is plainly broader than the per-repository rule of ADR-011 decision 4, and it is put to the approver (ND-1), not decided.

**T2n.** The same contract as T2 (ADR-011 decision 4): fine-grained, one repository, one day, Administration write and Metadata read, no Contents, Pull requests, Workflows, Secrets, or Environments write. Its use widens from "`github-setup` apply runs" to "a project's new repository". The guard NG-11 refuses a token that reaches another repository, so a wrongly scoped token fails at N2 before anything is written with it.

**T3** is unchanged (the allowlist audit exception of ADR-012 decision 12).

**T1** stays off the operator machine. Its one use here, the acceptance of the invitation, is at the lab by the user (ND-2). AC1-8 holds: T1 never reaches a Claude session; the acceptance command is run in a plain terminal.

**The SSH route (ND-4 option 1).** The operator machine holds a key that logs in as the lab admin, who has sudo on the lab; the lab holds T1 and the inference credential after the token step. A compromise of the operator machine therefore reaches **root on every lab whose key it holds**, which today it cannot (the admin key is on the client, Z0). This is the largest change of this CR and conflicts with the wording of OC-1 and ADR-001 section 4 as written (design section 5.1). Mitigations in the design: one key per lab, passphrase-protected, destroyed with the lab; the host key pinned by the operator's typed fingerprint; no agent forwarding; a closed remote command table; the AI user never reached; the operator machine refused as a host. **Option 2** (the attended adapter) has none of this exposure and is built first, so the flow is useful without the decision.

**The preset copy on the lab** is root-owned and read-only, three files, hashed and compared; the AI user can read but not alter what the template reads.

**Template code on the operator machine.** The script runs the template's `initialize-project --dry-run` in a child with a clean environment and no token (as PR 86 runs template scripts under a broker, here with nothing to broker). A compromised template would run as the operator user; its output is parsed against a closed schema and never executed. This is the same trust as a release tag (ADR-008).

**Prompt injection.** The init PR text, issues, and the template's output are data (CLAUDE.md "Instruction trust"). The script takes no instruction from any of them: the only inputs are the operator's typed answers and the installed files.

**No leak.** The state, report, summary, and terminal output are scrubbed and checked for token, key, and address patterns (NG-15); the real names are only in the 0600 local report.

## 4. Blast radius and rollback

| Failure | Blast radius | Rollback |
|---|---|---|
| T4 leaked in its minutes | Every public repository of the account | Revoke it in the browser at once (it is revoked at the gate anyway); read the audit log of the account |
| T2n leaked | The new repository's settings and rulesets | Revoke it; the repository is new and has no history |
| A wrong repository created or a tree that differs | One repository, empty of work | Delete it by hand (manual 7.1); nothing else references it yet |
| A ruleset that differs | One repository | The user reads it and decides (manual 7.2) |
| An unwanted collaborator invitation | One pending invitation | Revoke it in **Settings, Collaborators** or by the command of manual 7.3 |
| A lab half set up | One disposable VM | Run again (idempotent); or discard the VM |
| The admin key lost or leaked | One lab | Replace the key by provisioning; discard the lab |
| The whole feature | The new scripts and docs | Revert the implementation PRs in the reverse order (plan section 5); the manual runbook never stopped being valid |

The production flow **never deletes** a repository (design section 4). A half-created project is rolled back by the user with the commands of manual 7, as the platform's other rollbacks are (operator.md section 6).

## 5. Dependencies and conflicts with PR 86 and PR 89

These are **not edited** here. Each row names where the other design would have to change or be coordinated.

**PR 86 (CR-39 section 15), the engine this CR builds on.**

| # | Where in PR 86 | What this design needs | Kind |
|---|---|---|---|
| D-1 | Section 15.2, option C (engine in `operator_lib/e2e_*.py`, wrapper `scripts/operator/e2e`) and the plan rows 11 and 12 | The engine modules named and structured as **scenario-neutral** (`run_*`), the e2e scenario one data file among two. If the engine is built e2e-specific first, this CR's first implementation PR refactors it | Dependency |
| D-2 | Section 15.3, the modes (`--preflight`, `--apply`, `--facts`, `--cleanup`), the **typed confirmation code** (PR 86 head 055823b; `--apply` generates its own run id) | New modes `--resume`, `--report`, a scenario-specific mode set, **no `--cleanup`**; the typed confirmations beyond the code; the same code mechanism | Extension |
| D-3 | Section 15.4, guards **G-1 and G-2** (refuse the production logins and ids), **G-5** (repository names `e2e-<id>`), **G-6** (delete only `e2e-`), **G-8** (refuse while an `e2e-` repository exists) | These guards are the **opposite** of what a production run needs (NG-1 requires the production owner; NG-2 requires a free name; no delete at all). The guards must be a **per-scenario set**, selected by the scenario, so that the e2e test accounts can never run the production set and the reverse | **Conflict** unless made per-scenario |
| D-4 | Section 15.6, the roles `owner`, `approver`, `machine` and tokens `TE-O`, `TE-A`, `TE-M` | Roles `owner(T4)`, `owner(T2n)`, `auditor(T3)`, `anon`, `admin`; the policy table per scenario | Extension |
| D-5 | Section 15.7, "a failed assertion is recorded, the run continues", "S11 always runs" | A production run **stops** at a failed assertion and has **no cleanup phase**; the scenario sets `on_failure=stop`, `cleanup=none` | Extension |
| D-6 | Section 15.8, the report `e2e-report/1`, one pseudonymised report | The schema name from the scenario; `gates[]`, `tokens[]`; **two** reports (a local one with real names, a pseudonymised one); a state file, which PR 86 does not have | Extension |
| D-7 | Section 15.9, the fake GitHub | The endpoints of design section 9 added; a stub `ssh` for the adapter tests | Extension |
| D-8 | Sections 15.2 and 15.12, `operator_endpoints` gets `github.com`; the command allowlist gets `git`, `python3`, `bash` | Also `ssh` and `ssh-keygen` (ND-4 option 1); one shared PR 86 change | Coordination |
| D-9 | Section 15.3, the credential broker (Q25) | **Not needed**: the only template script run has no credential. The `gh` stand-in is not used | None |
| D-10 | Section 13, Q27 (the test tokens are recorded in the design and the runbook, not in the ADR-001 matrix) | T4 and T2n are production credentials of the approver's account; ND-7 recommends rows in the matrix. The two decisions differ on purpose; the approver sees both | Decision |
| D-11 | Section 15.11 (portability, WSL) | Consistent: the wrapper is for the operator machine; the lab step is the adapter | None |

**PR 89 (CR-88, WSL).**

| # | Where in PR 89 | What this design needs | Kind |
|---|---|---|---|
| W-1 | Design section 4.2 and LW-7 (no sshd on a WSL lab, no key, no listener) | The SSH adapter **cannot** serve a WSL host; the lab step on WSL is the attended adapter or a WSL adapter that CR-88 specifies. NG-7 refuses a WSL kernel on the SSH adapter | Dependency |
| W-2 | Section 5.2, lab setup in **two phases** around a restart from Windows (`wsl --terminate`), and the playbook `ansible/lab-wsl.yml` | The adapter interface has a gate kind `host-restart` and the lab-setup operation returns "phase 1 done, restart needed"; the dry run, the confirmation, and the third run map onto the two phases | Coordination |
| W-3 | Section 5.1 and the plan, the token step's isolation gate (WA-U3 attempts before any T1) and the probe with `id -un` and `id -u` (section 5.6) | The gates NH-4 and NH-8 for a WSL host print CR-88's text, not the VM's; the adapter's `gate(name)` supplies it | Coordination |
| W-4 | Section 5 and `lab.conf` `host_type` (`vm` or `wsl`); the deny supplement `required-deny.wsl.txt` | `describe()` reads `host_type`; N12's deny-count assertion reads the lab-wide list, which differs on WSL | Coordination |
| W-5 | Implementation plan rows W0 to W4 | There is **no row** for an adapter of `new-project`. CR-88's plan needs a row (for example W5, after W2's tag), or a follow-up CR | **Missing** |
| W-6 | Section 7 and plan W0 (the "Amended by" rows for ADR-012 and ADR-001) | This CR amends the same records (OC-1, decisions 3 and 12; ADR-001 section 4) in its own follow-up design PR; the two amendments touch the same ADR rows, so their order and text must be agreed to avoid a conflict | Coordination |
| W-7 | WD-12 (one lab distribution per Windows account) | NG-7's "one lab one project" holds; the attended adapter asks the user to confirm it | None |

**PR 85 (the manual).** It edits two sentences and one index row of `docs/operations/new-project.md` and `docs/README.md`; this PR adds one row to the same index, which may conflict textually (a one-line rebase). Its finding F5 (the allowlist record), F3 (the printed rulesets differ from the table of CR-43 section 8), F4 (labels), and F6 (`allow_update_branch`) are used here and listed in design sections 3, 6, and 12.

## 6. Cost

No new service, no paid feature, no payment method (ADR-009 decision 12). Operator time per project falls from the manual steps to: the browser steps for tokens, the lab user steps, the Claude prompt, and the approver's review. The implementation is five to seven PRs (plan).

## 7. What is still open and who decides

See design section 12.
