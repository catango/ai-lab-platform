# CR-39 Impact analysis

## 1. What changes

In this design PR:

- [ADR-008](../../adr/ADR-008-software-template.md) (Proposed) and the CR-39 files are added.
- [ADR-003](../../adr/ADR-003-pr-centric-workflow.md) is amended (Q8): header row, init PR type, approver account ID, application-repository contract, PC-2, PC-3, PC-8 from configuration, review identity, PR template selection, AC3-4.
- [ADR-005](../../adr/ADR-005-toolchain.md) is amended in scope (Q7): the template's CI manifest is not a host profile.
- `docs/README.md` gets rows for ADR-008 and CR-39, and the stale CR-21 and ADR-003 rows are corrected.

Later, in implementation PRs in `ai-software-template`: the template content of design section 3.

**Amendment of 2026-11-29 (the automated end-to-end run, Q21 and Q22), in the design PR `design/CR-39-e2e-automation`:**

- `design.md` gets section 15, the decisions ST-16 to ST-19, Q21 to Q27 in section 13, and rows in section 14; `acceptance-criteria.md` gets T-23 to T-36; `implementation-plan.md` gets PRs 10 to 14 and the user-only actions; the new file [e2e-manual-procedure.md](e2e-manual-procedure.md) holds the manual steps; `README.md` is brought up to date (Q range, status); ADR-008's "Amended by" row names the amendment. No ADR decision text changes.
- Later, in implementation PRs: in `ai-software-template`, `template-dev/e2e/` (scenario data, grammar, offline test, notes) and one CI job; in this repository, `scripts/operator/e2e`, `scripts/operator/lib/operator_lib/e2e_*.py`, `scripts/operator/e2e-pins.toml`, `docs/operations/e2e.md`, and two additions to `config/project.yaml` (`github.com` in `operator_endpoints`, and the programs the script starts in the operator command allowlist).
- Nothing in this amendment PR changes code, a workflow, a setting, a token, an account, or a tag.

**Amendment of 2026-11-30 (the machine side of the automation, Q29 to Q31), in the same design PR:**

- `design.md` gets section 16 (acceptance suites, test instances and the controller, provisioning and reset, admin-run facts, validation of the GitHub test accounts, WSL), the guards G-10 to G-15, the decisions Q29 to Q31 and Q32 to Q39 (the recommendations, adopted) in section 13, and rows in section 14; `acceptance-criteria.md` gets T-37 to T-48; `implementation-plan.md` gets PRs 15 to 19 and user-only actions; `e2e-manual-procedure.md` gets section 6.
- Later, in implementation PRs of this repository: `scripts/operator/e2e_accept/`, `scripts/operator/lib/operator_lib/e2e_target_*.py`, the installed facts scripts, `docs/operations/e2e.md`, and notes in `docs/operations/operator.md` and `docs/operations/ai-host.md`.
- **No accepted record is amended.** ADR-011 decision 12 and ADR-012 OC-1, OC-8, and OC-9 stay as they are; the places where the requirement meets them are the questions Q32 to Q34, decided as recommended: each applies only to marked test instances. CR-88 (PR 89) is not changed and not decided here.
- Nothing in this amendment changes code, a workflow, a setting, a token, an account, a machine, or a tag.

**Amendment of 2026-12-06 (the API budget per role, Q41), in the design PR `design/CR-39-e2e-rate-limit`:**

- `design.md` gets section 17, the decision ST-20, Q41 (decided) and Q42 to Q47 (proposed in 17.9), rows in section 14, and two pointers (15.3 and 15.7); `acceptance-criteria.md` gets T-50 to T-55; `implementation-plan.md` gets PR 20 and user-only actions; `e2e-manual-procedure.md` gets a pointer in 5.4; `README.md` and `docs/README.md` are brought up to date.
- Later, in implementation PR 20 of this repository: the phase table, the policy table, the plan printer, S0, the engine, the policy client, the report, `docs/operations/e2e.md`, the fake GitHub, and their tests (design 17.8).
- **No accepted record is amended.** No ADR text changes. The guards, the operator contract, and OC-4 hold.
- Nothing in this amendment changes code, a workflow, a setting, a token, an account, or a tag.

Nothing in this design PR changes code, a workflow, a PR template, a label, a setting, or a tag, and the `ai-software-template` repository is not touched.

## 2. Affected components and records

| Item | Effect |
|---|---|
| Baseline v0.1 | The decision index and component map still say ADR-008 "Pending design". They are updated when ADR-008 is accepted, not in this PR |
| ADR-003 | Amended as above. PC-1 to PC-7 keep their meaning; PC-2, PC-3, and PC-8 are generalised; the init PR and the application-repository contract are added |
| ADR-005 | Scope amendment on decision 1 |
| ADR-001 | The Section 5 deny rules and the instruction-trust rule are carried into every application repository (the generic part in the template, the platform part in the preset). No change to the ADR |
| ADR-011 | Decision 17 is answered by the generic operator contract (design section 12); the ADR-011 specifics go to the preset's `docs/PLATFORM.md` |
| ADR-009, ADR-010 | Dependencies and assumptions listed (design section 11); neither decided |
| `ai-software-template` | Receives the implementation (nine proposed PRs) |
| `ai-lab-infrastructure` code | **Not changed by CR-39.** `scripts/pr_contract/` and `config/project.yaml` do not yet implement ADR-003 as amended (`approver_id`, `design_repos`, `operator_paths`, qualified PC-3, new PR types). The preset or adoption change PR does (design section 14) |
| Seeded generic code | Copied once into the template at a recorded commit; no later link |
| ADR-008 decision 12 (b) | Affected, text unchanged: the real run is automated (Q21, Q22). A green automated run satisfies it for what it proves, with three manual checks that stay (Q24, decided as option 3 on 2026-11-30). The "Amended by" row says so |
| ADR-012 (operator contract, OC-1 to OC-12) | Applied, not changed: dry run default, release tags only, prompted credentials kept in the script process, sanitised output, read-only fact collection enforced in code, run by the operator user with `operator-run`. The operator machine now holds three more token types in a script process during a run (below). If Q25 is decided as option B, OC-4 has a documented deviation for a test token |
| ADR-011 decision 12, ADR-012 OC-1, OC-8, OC-9 | Applied, not changed. The admin-run scripts and the one automation that reaches the operator machine and the AI lab meet these rules; the design runs them only on marked **test instances** from a separate controller and asks the approver (Q32, Q33). A production machine keeps the rules |
| ADR-012 decision 6, LC-14 (token step) | Applied, not changed. Whether a controller may drive the token step of a test lab with the test machine token is Q34; the production token step stays a human step |
| ADR-012 section 7, approver checks of CR-57 | Not changed. A green machine report supplements them; replacing them is Q39 |
| CR-88 (PR 89, WSL as a second AI lab host) | Not changed and not decided. This design reserves a `wsl` target kind and writes no WSL assertion before CR-88 is merged (Q37) |
| ADR-001 | The credential matrix and AC1-1 are not changed (Q27 option A). The test machine account is not the production machine account, so the AC1-1 allowlist and T1 are untouched. B1 and B3 hold: the operator machine acts only when the approver runs a reviewed script from a release tag |
| `docs/operations/operator.md` | Gets rows for the three test tokens and a pointer to the runbook (plan row 13) |
| `config/project.yaml` of this repository | `operator_endpoints` gets `github.com`; the operator command allowlist gets the programs the script starts (plan row 12) |
| The template's release checklist | Its section "The real run" is replaced by a pointer to the automated run once Q24 is decided (an owned-file change in the template through a normal PR, not part of this amendment) |
| WSL as a second AI lab host | Not touched. A separate design later (ADR-012, lab setup, LC-1 to LC-16) |

## 3. Security and privacy

- The template raises the baseline of every application repository: the deny rules, the instruction-trust rule with a precedence sentence, `pr-contract`, and the static checks `forbidden-api`, `operator-contract`, and `owned-drift` are generated. The risk is the opposite: a wrong file in the template reaches every repository. Approver-only tags (enforced by a tag ruleset), review of each sync PR, and the repository's own reviewed copy of `template-sync` are the controls.
- **Overwrite by default** (Q3) means a sync PR can change a security-relevant file the project edited. The edit is visible in the PR and only a declared override survives; `owned-drift` makes undeclared edits fail the project's own gate.
- Template-sync runs as the machine account in a human-started session, clones a public repository with credential helpers disabled, and opens a PR. It adds no secret and no workflow with write rights. It cannot merge, and the `forbidden-api` check rejects scripts that would.
- `review-threads` is where untrusted review text could become an instruction. It matches the approver by immutable account ID, drops items edited by other accounts, refuses PRs from forks and PRs not authored by the machine account, and reports the counts excluded.
- Deny rules match only Claude's own commands. A script's subprocesses, a person's command, and a compromised host are not covered; on a private repository without rulesets, branch protection is procedural (ADR-001 RR-10). Design section 10 says so.
- `CLAUDE.md` imports two seeded files. A failed import loses project context, not guardrails. A host-local `CLAUDE.local.md` is invisible to the gate and is a residual risk.
- The template and its generated repositories are public by this platform's preset. The leak check and the public-repository rules apply to the template itself.
- The ADR-003 amendment puts an immutable account ID in a public configuration file. An account ID is not secret.

**The automated end-to-end run (Q21, Q22).**

- **New credentials.** Three tokens of three dedicated test accounts: `TE-O` (owner; fine-grained, or classic `public_repo`, `delete_repo`, `workflow` if GitHub does not offer the needed endpoints to a fine-grained token), `TE-A` (classic `public_repo`), and `TE-M` (classic `public_repo`, `workflow`). Created per run, shortest expiry, entered only at prompts, kept in the script process, revoked after the run. No production token, no T1, T2, or T3 is used: guards G-1 and G-2 refuse a production login or a production account id in code.
- **Blast radius.** A leaked `TE-O` can create and delete repositories of the test owner and nothing else; `TE-A` and `TE-M` can write to the repositories the test accounts collaborate on, which are throwaway repositories for the hour of a run. The test accounts own nothing else and are collaborators nowhere else. The script can only touch `e2e-<id>` repositories of the test owner (G-5, G-6) and deletes only those that carry its topic. A leak cannot reach production unless a test account is added as a collaborator of a production repository, which the account audit (manual procedure, section 3) checks.
- **Code in the credentialed process.** No template code runs in the process that holds the tokens (Q23 option C): the template contributes the scenario as data, parsed against a closed schema. The template's scripts run as child processes as the machine account, which is the point of the test. They receive the machine token through the broker (Q25), or through the environment of those children if the approver chooses option B.
- **The `gh` stand-in** is new code that handles a token. It accepts a closed grammar of `gh api` forms and answers only over a socket of mode 0600 in the run's private directory. It is small, covered by tests, and used for a test token only. Its gap (it is not the real `gh`) is stated in design 15.1.
- **Public exposure.** The throwaway repositories are public and live about an hour. They hold template content, the test accounts' public logins, and no production identity: the identity files of the copy are retargeted and scanned (design 15.5). Commits use the noreply form. This repository gets no login, id, or token: they are typed at prompts and pseudonymised in the report.
- **GitHub side.** Creating and deleting repositories and merging in quick succession can hit rate limits; a run needs an API budget that S0 checks. Three more accounts need the terms check (Q26). The test accounts have two-factor authentication. **Amendment of 2026-12-06:** the limit is per account, and the test owner's is 60 per hour. The run is budgeted per role (design 17), S0.6 reads each account's own limit, and the extra reads that moved to the approver and the machine are public reads of public run repositories. The new rows of the policy table need no new permission. A resend of a `GET` and a poll cap add no token path.
- **The post-ready record (Q40).** `record.md` is text meant to leave the machine and to be posted publicly by the approver. It is built from typed fields and closed vocabularies only, never from the free text of a failure; the leak check runs over it before it is written; it is limited to 6 KiB of ASCII. The script never posts it: a post from the credentialed process would need a write credential for this repository, which Q22 keeps out of the test. The first real records are read by the approver before posting, which is also the check that the pseudonymisation covers every identifier of a real instance (design section 14).
- **Residual risks.** A test-account takeover gives an attacker three throwaway identities and no production reach (mitigation: two-factor authentication, an audit before each run, no collaboration elsewhere). A defect in the guards could point a delete at a wrong repository: the delete needs name, owner, and topic, each tested, and the token is a test token that reaches only the test owner's repositories. The scenario can drift from the template; the offline test in the template and the local run at each pin move catch it before a real run. What only the real run shows is listed in design 15.9.

**The machine-side automation (Q29 to Q31).**

- **New credentials and keys.** The controller holds the three test tokens in the process of a run and **test-only SSH keys** for the admin and user accounts of the test instances. It holds no production token and no key that is valid on a production machine (G-13).
- **Blast radius.** A compromised controller reaches the test instances and the three test accounts and nothing else, provided the approver kept production keys off it. That provision rests on the approver's setup and no check on the controller can verify it. The marker (G-10) refuses a wrong target entry; it does not stop an attacker who is root on a production machine.
- **Root code on the test instances.** The privileged facts scripts run as root through `sudo` on the test instances only, are reviewed code at a release tag, are read-only, and print no file, key, fingerprint, address, or user name (design 16.5). On the test operator machine this is a script that a production operator machine never has (Q32).
- **A new machine class.** The controller is outside ADR-011 and ADR-012. It is bound by design to the rules of the operator contract (dry run default, release tag, prompted credentials, sanitised output), and its code sits in `scripts/operator/` under the `operator-contract` check and PC-8 review. Whether that is enough, or the class belongs in ADR-012, is for the approver (Q33).
- **Reset is not erasure.** R1 removes what the run created and proves it by comparison with the baseline; it leaves log entries and history. There is no reset tool (Q35): after a failed reset the approver rebuilds the instance by hand from the profile.
- **GitHub accounts.** The policy table has no call that changes an account-level setting, so the automation cannot alter a profile, key, token, plan, or security setting. The production accounts are not read by the run (Q36).
- **Public exposure.** Reports carry aliases and counts. The targets file holds host names, users, addresses, and key paths and stays outside every repository; the leak check searches for each of its values (design 16.8).
- **Claude Code's rules are unchanged.** The scripts are written here and run by the approver. Claude Code does not run `ssh`, reach a machine, or use the access that the approver provides; no test or CI job of this repository starts `ssh`, `scp`, or `sftp` (T-43).
- **Residual risks.** A forged or copied marker on a machine that the controller has a key for; a targets file entry pointing at the wrong instance of the right kind; a test instance that differs from production (hardware, network, the admin's steps), so a green suite is evidence for the machine type only; the reset's reliance on the ledger being complete; logs on the instances.

## 4. Operational impact on the approver

- Reviews and merges the design PR, which also accepts the ADR-003 and ADR-005 amendments.
- Creates template release tags and applies the tag ruleset on the template; reviews each sync PR.
- Approves ADR-009 and ADR-010 before Stage 5 starts.
- Reviews the preset change PR in `ai-lab-infrastructure`, and runs the real throwaway-repository run (design section 12 (b)), including adding and removing the machine account as collaborator for it.
- **E2e amendment:** checks GitHub's terms (Q26; Q23 to Q27 are decided as recommended); creates and secures three test accounts; creates a release tag of this repository for the script; as operator user, runs the script per run (about an hour) with three short-lived tokens that the approver creates and revokes; reviews the pin moves; does the periodic account audit. The steps are in [e2e-manual-procedure.md](e2e-manual-procedure.md). The manual run with the production accounts, and the collaborator and allowlist changes it needed, are dropped (Q24 option 3).
- **Rate-limit amendment (2026-12-06):** decides Q42 to Q47 in the review; before a run reads the dry run's budget per role, runs the preflight, and starts `--apply` only when S0.6 passed in it, waiting for the printed reset when a role is short (design 17.7). One run per window.

## 5. Dependencies and assumptions

- ADR-009 and ADR-010 are decided in separate CRs. Design section 11 records what this design assumes of them. If they differ, the template changes by a release and a sync.
- The GitHub template-repository flag on `ai-software-template` is on (Stage 0, `docs/operations/github-setup.md`). I have not read the template repository.
- The platform workspace can run the whole scripted dry run: no OCI, no lab VM, no operator machine.
- `gh pr edit` and `gh pr ready` fail in the workspace (Projects classic error); the design avoids them (T-12).
- Hosted ARM64 runners are free for public repositories (ADR-005); whether they exist for private repositories is a verification item.
- The preset exists before the real run.
- **E2e amendment:** the operator machine, `operator-run`, and the release-tag installation exist (CR-57); the machine has `python3` and `git`; `gh` is not needed on it (Q25 option A). GitHub's API and `github.com` are reachable from it. Three test accounts exist (Q26). The pinned template commit is contained in the template's default branch. ADR-009 and ADR-010 are assumed as in design sections 11 and 15.12; nothing of theirs is decided here. The WSL requirement does not delay or change this work.
- **Machine-side amendment (Q29 to Q31):** the approver provides the test instances (a lab, an operator machine, a WSL) and a controller; builds them with the current profiles; creates the markers, the test-only keys, the sudoers entries, and the targets file; runs the controller and reads its report; and decides Q32 to Q39. The lab admin and the operator admin do the root steps. Claude Code does none of it (design 16.2, manual procedure section 6).
- **Rate-limit amendment (2026-12-06):** the approver and machine accounts have a limit of 60 per hour or more (S0.6 reads each; below the budget it refuses); the machine's `graphql` limit covers about 92 points (Q47; the user reads it before PR 20, design 17.9); GitHub counts git operations over https and the anonymous `git ls-remote` outside the REST limit (not documented on the pages read). CR-9002's preflight reads the same kind of account and may meet the same limit; this amendment does not change it.

## 6. Cost and capacity

No OCI cost. The e2e uses free accounts and public repositories: hosted-runner minutes are free, and one run makes a few hundred API calls (the dry run prints the count), well inside the hourly limit of a token. A run takes about an hour of the approver's attention at the terminal, mostly waiting for checks. GitHub Actions minutes on public repositories are free; the template's CI runs a few jobs per PR on two architectures, with two configurations in the dry run. Token cost of Skills is ADR-010's.

**Machine-side amendment (Q29 to Q31).** The test instances and the controller are the approver's machines, so the cost is theirs: three small machines and a fourth for the controller, only while testing (Q35 asks which reset tools exist). The runs are slower than the GitHub-only run by the provisioning and the reset. No cloud cost is added by this design.

**Rate-limit amendment (2026-12-06).** A run makes about 112 authenticated REST calls (owner 43, approver 32, machine 37) and 7 GraphQL queries, not a few hundred. The cost is in the budget table of design 17.3: no money, and a run a window.

## 7. Rollback

Before the template is released, revert the implementation PRs. After release, an application repository reverts its sync PR (a normal PR revert), and a faulty version is superseded by a corrected tag; a tag that a repository has synced is never moved or deleted (moved tags are refused by sync). The design PR, including the two amendments, is reverted by a new PR if the ADR is not accepted. **The e2e amendment:** revert the implementation PRs (the script and its configuration changes) through normal PRs; revoke any test token that still exists; delete any `e2e-` repository with the janitor or in the browser; and delete or abandon the three test accounts. The manual run of section 12 (b) stays valid throughout as the fallback, so no capability is lost. Nothing in production depends on the e2e.

**Machine-side amendment.** Nothing is implemented, so reverting the design PR removes it. Once implemented: delete the controller's scripts and tag, destroy the controller and the test instances' keys and markers (the instances are disposable by purpose), and remove the sudoers entries of the privileged scripts. A failed reset of one run is repaired by `--reset <run-id>` or by a rebuild of the instance by hand.

**Rate-limit amendment.** Revert the design PR (nothing is implemented), or after PR 20 revert that PR: the run then returns to 72 owner calls and cannot pass S0.6 on an owner account with a limit of 60. The earlier phase table is in history.

## 8. Alternatives considered

See ADR-008 section 3. The ones the approver decided against in the discussion: a `template/` subdirectory with a generator, a zoned `CLAUDE.md`, skipping locally changed files, running the fetched sync script, a live link for shared code, and a scripted dry run as the only exit. The ones for the e2e amendment are in design 15.2 (the placement options A, B, and D, and why C), 15.10 (the relation to the manual run), and Q25 (token delivery to the scripts). Also considered and not chosen: running the e2e with the production accounts (Q22 rules it out), a hosted workflow that runs the e2e (it would need the test-account tokens as secrets, which ADR-001 and ADR-003 exclude), and a long-lived fixture repository that is reset between runs (leftover state hides the creation and cleanup paths that the run exists to test).

**Machine-side amendment.** For where the automation runs (Q33): the operator machine as conductor (rejected: it would hold the route OC-1 forbids on the machine whose separation the suite checks), the approver's workstation (rejected: keys on the machine that holds the Windows client files), and a separate controller (recommended). For the admin-run facts (Q32): amend OC-9 for every operator machine, or keep OC-9 and leave root-only facts of the operator machine manual. For reset (Q35): R1 only, or a rebuild after every run. Each has its row in design section 13.

**Rate-limit amendment (Q41).** Not chosen, by the user's decision: pacing the run across windows or waiting for a reset inside it, a resumable run (the tokens live in memory only, OC-4), and asking for the limit to be lifted (not possible). Considered and kept as options in design 17.9: dropping more read-backs of S3, setting `is_template` at creation, and reading the rulesets by another account. Rejected: taking the topic for G-6 from the run's own echo (it weakens G-6), and keeping the multiplier of 1.5 (65 owner calls against 60 can never pass).
