# CR-39 Implementation plan

Starts only after the design PR is merged (ADR-003 section 4) **and** the entry criteria of baseline Stage 5 are met: ADR-009 and ADR-010 are approved too. Each PR runs in its own session. The PRs are in `ai-software-template`, branch `impl/CR-39-<slug>`, and declare `Implements: catango/ai-lab-infrastructure#39` and `Design: catango/ai-lab-infrastructure#40` (qualified references, ADR-003 PC-3 as amended). Until the template has its own `pr-contract` (PR 3) its PRs carry the references in the body by hand. The slugs and the order are proposals; the approver confirms them when the design merges.

**Outside CR-39:** this platform's preset is a change PR in `ai-lab-infrastructure` (identities, `deny.platform.txt`, `docs/PLATFORM.md`, architectures and runner labels, post-init actions, the RR-10 note), together with the check that the core deny list plus the platform list equals ADR-001 section 5, and the follow-through of this repository to ADR-003 as amended (`approver_id`, `design_repos`, `operator_paths`, qualified PC-3 references, the new PR types). Claude Code proposes it; the approver decides the form. It is a prerequisite of the real run in PR 9.

**Amendment of 2026-11-29 (Q21, Q22).** Section 5 adds PRs 10 to 14 for the automated end-to-end run with test accounts (design section 15). They start when the amending design PR is merged and Q23 to Q27 are decided as recommended (2026-11-30), so the manual real run in the row "After PR 9" of section 3 is superseded by section 5 once T-36 and the three manual checks are done; until then it stands.

**Amendment of 2026-11-30 (Q29 to Q31).** Section 5 adds PRs 15 to 19 for the machine side of the automation: acceptance suites, provisioning and reset, admin-run facts, validation of the GitHub test accounts, and WSL (design section 16). Q32 to Q39 are decided as recommended (2026-11-30); PRs 15 to 18 start when the amending design PR is merged; PR 19 waits for CR-88. No ADR is amended by these rows; where the requirement meets an accepted record (ADR-011 decision 12, ADR-012 OC-1 and OC-9), the rows apply only to marked test instances.

**Amendment of 2026-12-06 (Q41, design section 17).** Section 5 adds PR 20, `e2e-budget`: the e2e run fits the test owner account's limit of 60 API calls per hour by a per-role call budget, and S0.6 checks each role against its own limit. It starts when the amending design PR `design/CR-39-e2e-rate-limit` is merged; Q42 to Q47 are decided by that review (Q47 from the user's reading of the three accounts' limits before the PR starts). It changes code under `operator_paths`, so it carries the PC-8 section "Operator script review". No ADR is amended.

## 1. The PRs

| # | PR (branch slug) | Content | Needs | Acceptance criteria |
|---|---|---|---|---|
| 1 | `skeleton` | Layout, `.template/manifest.toml` with the three classes, the neutral configuration schema, `scripts/initialize-project --config`, `template-dev/` with its own records, the `manifest` and `leak` tests | Design merged; ADR-009 and ADR-010 approved | T-1, T-2 (generation part), T-15, T-21 (scan part) |
| 2 | `gate` | `scripts/quality-gate.sh`, generic checks seeded from `ai-lab-infrastructure` at a commit recorded in the template-only file `template-dev/provenance.toml` (history only), the install engine and the template's CI manifest, checks `forbidden-api` and `size-budget`, `ci.yml` as a matrix | PR 1; ADR-009 assumptions D9-1, D9-2, D9-8 still valid | T-3, T-14 (gate part), T-19 |
| 3 | `pr-contract` | `scripts/pr_contract/` and `scripts/pr-body`, data-driven by the configuration; PC-1 to PC-8, TC-1, TC-2; the five PR templates; `pr-contract.yml` | PR 2; ADR-003 amendment merged (this design PR) | T-8, T-20 (rule part) |
| 4 | `instructions` | `CLAUDE.md`, `docs/PLATFORM.md` and `docs/PROJECT.md` seeds, `settings.json`, `required-deny.txt`, the rules, `operator.md`, `operator_guard.py`, checks `claude-md`, `deny-list`, `operator-contract` | PR 3; ADR-010 budgets; import behaviour verified | T-4, T-5, T-6, T-22 |
| 5 | `cr-templates` | `docs/cr/_template/`, `docs/adr/_template.md`, `scripts/new-cr`, `cr-layout`, the `docs/README.md` seed | PR 4 | T-7 |
| 6 | `skills-core` | `prepare-cr-context`, `implement-approved-cr`, `review-implementation`, `resume-work`, `initialize-project`, `start-cr`, and the scripts `cr-context`, `cr-criteria`, `pr-checkpoint` | PR 5 | T-12, T-13 |
| 7 | `review-feedback` | `address-review-feedback` and `scripts/review-threads` | PR 6; GitHub semantics for edited comments verified | T-11 |
| 8 | `template-sync` | `scripts/template-sync`, `sync-template`, `overrides.toml` and `state.toml` handling, check `owned-drift`, the `sync` test; `.claude/settings.json` regenerated on overwrite from the core list plus the seeded `deny.platform.txt` (design section 4, step 3) | PR 7; the `owned-drift` reading for `uses:` changes confirmed | T-9, T-10, T-17 |
| 9 | `dry-run` | `template-dev/dry-run.sh`, the `generate`, `sync`, `skills` jobs on both architectures with two configurations, the dry-run report, the design section 11 check, the release checklist | PR 8 | T-2, T-3, T-14, T-16 (a), T-21 |

## 2. Checklist (each PR keeps its own)

- [ ] Draft PR opened with the implementation template, `Implements:` and `Design:` filled in
- [ ] Fixtures and tests written first for the PR's criteria
- [ ] Implementation done
- [ ] `./scripts/quality-gate.sh` passes in the template; any skipped check is reported
- [ ] CI green
- [ ] Marked ready for review

## 3. User-only actions

| When | Action |
|---|---|
| Before PR 1 | Approve ADR-009 and ADR-010 (Stage 5 entry). Check that the ruleset on `ai-software-template` does not require a status check that does not exist yet |
| Before the first template tag | Apply the **tag ruleset** on `ai-software-template` (only the approver creates `v*` tags) |
| After PR 3 | Make `pr-contract` and the gate jobs (`quality-gate-<arch>` for each configured architecture) required checks on `ai-software-template`, if ADR-009 says so |
| Preset | Review and merge the preset change PR in `ai-lab-infrastructure` |
| After PR 9 | Create the first template tag, and a second tag for the sync test. Then the real run of design section 12 (b): create a throwaway public repository with "Use this template", add the machine account as collaborator and update the AC1-1 allowlist for the run, apply the printed branch and tag rulesets before the init PR merges, and drive the five steps of T-16 (b). Afterwards delete the repository, remove the collaborator, restore the allowlist, and record the PR links in the last implementation PR |
| After PR 9 | Review the dry-run report; with the real run (section 5; design Q24, option 3) this closes the Stage 5 exit criterion |

## 4. What this plan does not do

- No change to ADR-009 or ADR-010, and no decision that belongs to them.
- No change to repository settings, rulesets, labels, secrets, collaborators, or tags by Claude Code.
- No change to this repository's code in CR-39 PRs 1 to 9. The ADR-003 and ADR-005 amendments are docs changes in the design PR; the preset and the follow-through to ADR-003 as amended are a separate change PR. PRs 11 to 14 of section 5 are the first CR-39 code in this repository: operator scripts, under the operator contract.
- No lab VM or OCI work, and no run of an operator script by Claude Code. The lab VM checks (T-12 on the lab VM, ARM64 on the real host) move to Stage 6.
- No adoption of the template's generic code by `ai-lab-infrastructure` (a later CR, after Stage 5).
- WSL work only as far as section 5 row 19 says, after CR-88 is merged: WSL as a second AI lab host is a separate design (CR-88, PR 89; design section 14). Design 15.11 and 16.7 list the compatibility points and the interface.
- No release tag, ruleset, repository, collaborator, or token created by Claude Code, in the e2e or elsewhere. The e2e script does these on throwaway repositories of the test accounts, run by the operator user. No connection to, provisioning of, or fact collection on any machine by Claude Code: the controller does it, run by the approver (design 16.2).

## 5. The automated end-to-end run (PRs 10 to 19; Q21, Q22, Q29 to Q31)

Starts when the amending design PR is merged; the terms check (Q26) found no problem; Q23 to Q27 are decided as recommended (Q23 option C). Branches `impl/CR-39-e2e-<slug>`. Each PR declares `Implements: <owner>/ai-lab-platform#39` and `Design: <owner>/ai-lab-platform#<the amending design PR>` (qualified references; `<owner>` is the owner of the platform repository), and each is mergeable on its own. PRs in this repository change paths under `operator_paths`, so each carries the PC-8 section "Operator script review". The order is a proposal.

| # | Repository | PR (branch slug) | Content | Needs | Acceptance criteria |
|---|---|---|---|---|---|
| 10 | `ai-software-template` | `e2e-scenario` | `template-dev/e2e/scenario.toml` and its closed schema (declared edits of the copy, known violation and expected message, second-release edits, argument forms of the scripts), the `gh` argument grammar and the static scan of `scripts/` against it, `template-dev/docs/e2e.md` (what the e2e relies on), the job `e2e-offline` in the aggregate `template-ci` | Design merged; Q23 decided; the template at `v0.1.0` or later | T-31, T-27 (grammar part), T-30 (edits part) |
| 11 | this repository | `e2e-core` | `scripts/operator/lib/operator_lib/e2e_*.py` without an entry point: scenario loader and validator, the phase table and the plan printer, the policy client and its table, the guards G-1 to G-9, the pseudonymiser, the report schema and writer with the leak check, the fake GitHub; tests and fixtures | Design merged; Q23, Q26 decided | T-23, T-25, T-26 (client and guards), T-29 |
| 12 | this repository | `e2e-run` | `scripts/operator/e2e` with the modes (dry run, `--preflight`, `--apply`, `--facts`, `--cleanup`), the typed confirmation, the release check, the credential broker (`gh` stand-in and `GIT_ASKPASS` helper) or the option decided in Q25, the phases S0 to S11, cleanup and janitor, the unset pin file; `operator_endpoints` gets `github.com` and the command allowlist the programs it starts | PR 11 | T-24, T-27, T-28, T-32, T-33, T-34, T-35 |
| 13 | this repository | `e2e-runbook` | `docs/operations/e2e.md` from [e2e-manual-procedure.md](e2e-manual-procedure.md) corrected against the code, the rows for the three test tokens in `docs/operations/operator.md` (not the ADR-001 matrix: Q27 option A), the index row in `docs/README.md`, the consistency test of the permission union against the runbook | PR 12 | T-26 (permission part) |
| 14 | this repository | `e2e-pin` | `scripts/operator/e2e-pins.toml` with the first pinned template commit (the default branch after PR 10), a local run of the engine's tests against the scenario at that commit and the comparison of the `gh` grammars, both recorded in the PR. Repeated, as a change PR, at every pin move | PRs 10 and 12 | T-28 (integration part) |
| 15 | this repository | `e2e-targets` | `scripts/operator/lib/operator_lib/e2e_target_*.py` without an entry point: the `Runner` interface with the `ssh` runner and the fake target, the command catalogue (data) and its loader, the targets-file reader (G-11), the marker protocol (G-10), the ledger, baseline, reset, and verify (G-14, G-15), the extended pseudonymiser and the schema of `e2e-report/2`; tests and fixtures; the static scan that no test starts `ssh`, `scp`, or `sftp` | PR 11; design merged; Q32 and Q33 decided | T-39, T-40, T-43 (scan), T-46, T-47 |
| 16 | this repository | `e2e-facts` | The installed facts scripts of the `lab` and `operator` suites (privileged ones only on a marked instance, schema `e2e-facts/1`, no file content, key, fingerprint, address, or user name), their fixture trees, and the driver of the lab's token step through a pseudo-terminal (Q34 A) and the machine-role steps on the lab (Q38 B) | PR 15; Q32, Q34, Q38 decided | T-42, T-43, T-45 |
| 17 | this repository | `e2e-accept` | `scripts/operator/e2e_accept/` with the modes (dry run, `--apply`, `--facts`, `--reset <run-id>`, `--validate-github`), the typed confirmation, the release check, the `lab` and `operator` suites with the traceability table and its test, the call of the engine of PR 12 as a library, the phase S12 and the expected-state profile of 16.6; `operator_endpoints` and the command allowlist get what it starts (PC-8 section "Operator script review") | PRs 12, 15, 16; Q35, Q36, Q39 decided | T-37, T-38, T-41, T-44, T-47 |
| 18 | this repository | `e2e-machine-runbook` | Section 6 of [e2e-manual-procedure.md](e2e-manual-procedure.md) corrected against the code and merged into `docs/operations/e2e.md`; the controller, the markers, and the test instances in `docs/operations/operator.md` and `docs/operations/ai-host.md`; the index row in `docs/README.md` | PR 17 | The procedure of T-48 |
| 19 | this repository | `e2e-wsl` | The `wsl` suite, written after CR-88 is merged: its marker, catalogue entries, and assertions replace the `skip` of PR 15; started on the AI workstation with `wsl.exe` (Q37), the rest as CR-88 decides | CR-88 merged; Q37 decided | T-46 (suite), and the WSL items of CR-88 |
| 20 | this repository | `e2e-budget` | The per-role budget of design 17.3 and the decisions of 17.4: the phase table (moved and dropped calls, the `/rate_limit` read per role, poll sites with `planned` and `cap`), the five new policy rows (tag `meta` only; the permission union and the runbook's token table unchanged), the plan printer's totals per role (poll reserve, resend reserve, `needed`, GraphQL points, the owner's blob count from the clone), S0.6 per role and resource (17.6), the evidence of 17.4 in the engine (echoes, the local tree id, reads by the approver and the machine, S3 without a "before" state), the poll caps and schedules and the resend of a `GET` (17.5), the cleanup reserve RL-5, a GraphQL error body as a stop, the calls per role against `needed` in the report; `docs/operations/e2e.md` (3.2 to 3.5, 6.4, 7) with the window rule of 17.7; the fake GitHub with a limit and a counter per account, and the tests of T-50 to T-54. The list of files is design 17.8 | The design PR merged; PRs 11 to 14 (merged); Q42 to Q47 decided, Q47 from the user's reading of the three accounts' limits (the user-only row "Before PR 20") | T-50, T-51, T-52, T-53, T-54 |

The post-ready record (Q40, T-49) is part of PR 11 (renderer, closed vocabulary, and the leak check over it), PR 12 (`--record` and the write at the end of `--apply`), and PR 17 (the machine line). The approver posts it by hand (manual procedure 2.8); no row adds a post.

Checklist of every PR above: the checklist of section 2.

### User-only actions of the end-to-end run

| When | Action |
|---|---|
| Before PR 10 | Nothing open: the terms check (Q26) found no problem on 2026-11-30, and Q23 to Q27 are decided as recommended |
| After PR 13 | Create and secure the three test accounts (manual procedure, sections 0 and 1.1) |
| After PR 14 | Create a release tag of this repository that contains the e2e script. The operator admin installs it (manual procedure, section 1.2) and the operator user checks `operator-check` |
| First real run | Per run: create the three tokens, read the dry run, run `--preflight` and `--apply`, read the report, revoke the tokens, confirm that no `e2e-` repository remains, and post the record (manual procedure, section 2 and 2.8). This is T-36 |
| Before PR 20 | Read the limits of the three test accounts once, `core` and `graphql`, in a plain terminal of your own with each account's token at a hidden prompt (the command is in design 17.9; it does not count against the limit, and no token goes into a Claude session or a file). Report the numbers only. They decide Q47 and confirm the limit of 60 that 17.3 assumes for the approver and the machine |
| Before the first `--apply` | After PR 20: read the dry run's budget per role, run `--preflight`, and start `--apply` only when S0.6 passed in it (design 17.7). If a role is short, wait for its printed `reset`. The preflight prints all three accounts' limits again, so S0.6 can be read against the reading of "Before PR 20" |
| After the first run | Compare the report's calls per role with the `Needed` column of design 17.3 and record the poll durations in the record comment (T-55). Set the delays of 17.5 in a small PR if they need it |
| After the first green run | Q24 is option 3: do the three manual checks of the procedure (section 4), then T-16 (b) is closed together with T-36. Close the held `0.1.1` release PR of the template unmerged unless a real `0.1.1` is wanted on its own merits |
| Before PR 15 | Nothing open: Q32 to Q39 are decided (Q35 is R1 only, as there are no reset tools; the WSL leg is started on the AI workstation, Q37) |
| Before the first machine run | Provide the test instances and the controller (a test lab, a test operator machine, a test WSL); build the instances with the current profiles; create the markers, the test-only keys (never valid on a production machine), and the sudoers entries for the installed privileged scripts; write the targets file outside any repository (manual procedure, section 6). The operator admin and the lab admin do the root steps; Claude Code does none of them |
| After PR 17 | Create a release tag that contains the controller's scripts; install it on the controller and the test instances |
| First machine run | Dry run, `--apply` with the typed confirmation, read the report, confirm that the reset left no difference, and record the counts and yes or no. This is T-48. If Q39 is option A, tick the CR-57 approver checks from the report |
| Periodic | The checks of manual procedure section 3: account audit before each run, moving the pin, the terms check once a year |
