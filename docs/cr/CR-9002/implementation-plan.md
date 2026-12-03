# CR-9002 Implementation plan

Starts only after the approver has decided the questions of [design.md](design.md) section 11 and the follow-up design PR (NP-0) has merged (ADR-003 section 4: implementation starts only after the design is merged; no approved `design.md`, `acceptance-criteria.md`, or ADR is edited in an implementation PR). It also **needs the engine of PR 86 to exist**: PR 86's implementation PRs 11 and 12 (`e2e-core`, `e2e-run`) merged, or the first row below absorbs what is missing. Each PR runs in its own session, in this repository, on a branch `impl/CR-<n>-<slug>`, declares `Implements: #<n>` and `Design: #<design PR>` (qualified references; `<n>` is the CR's issue number once the approver supplies it, the placeholder is 9002), and is mergeable on its own. Slugs and file lists are proposals; each PR starts with an inventory that corrects them. Claude Code writes and reviews the scripts and **never runs** them, never creates a repository, never runs lab setup (ADR-011, CR-18, ADR-012).

## 1. Order and rules

Order: NP-0, NP-5 (if ND-3 record 1; numbered by arrival, ordered here because N0 reads the allowlist record, N5 builds its patch, and N13 audits against it, so NP-2 and NP-4 need it and the first real run needs it on `main`), NP-1, NP-2, NP-3, NP-4, tag, U-6 (the first real run), NP-6, NP-7 (optional). The aggregate `quality-gate` is green after every PR; required check names do not change. A PR that changes a path of `operator_paths` carries the PC-8 section "Operator script review"; a PR that touches a workflow carries PC-6. The approver cuts a release tag after NP-4 (and after any later code PR); an operator script runs only from the installation of a release tag (OC-2).

## 2. The PRs

| # | Branch slug | Content and files | Needs | Body sections |
|---|---|---|---|---|
| NP-0 | `design/CR-<n>-new-project-decisions` (a design PR) | Docs only. Applies the approver's decisions ND-1 to ND-7 (read from a review of the approver account on this design PR) to the design, the criteria, and this plan; adds the "Amended by" rows and text to ADR-011 decision 4 (T4, T2n), ADR-012 (OC-1, decisions 3 and 12), ADR-001 section 4; coordinates the text with CR-88's W0 (impact analysis W-6). Names the allowlist record and its format (ND-3) | This design merged and the review posted; PR 89's decisions known | per the design template |
| NP-5 | `np-allowlist-record` | The allowlist record file of ND-3 (names without owner), the comparison function `facts` uses for the audit (N13), and the patch builder of N5 as a pure function with its test (NP-2 wires them into N0, N5, and N13); test NA-25. If ND-3 chose record 2, this PR is skipped and NP-2 carries the builder and the comparison against the list the operator holds | NP-0 | PC-8 |
| NP-1 | `engine-scenarios` | Generalises the engine of PR 86 to scenarios: the per-scenario guard set, policy table, mode set, report name; the state file (`np-state/1`), `--resume`, `--report`, gates (kinds `interactive`, `exit`, `host-restart`), typed confirmations, the idempotence helper (the `needed()` pattern of `operator_lib.steps`), exit codes 10 and 130. The e2e scenario is not changed in behaviour (its tests pass unedited). `operator_lib` is a PC-8 path | PR 86's PRs 11 and 12 merged (D-1, D-3) | PC-8 |
| NP-2 | `np-github` | The `new-project` scenario file (data) for phases N0 to N5, N8 (REST part), N10 to N12 (reads and the one N10 write), N13 (the audit with the `facts` library); the policy table (no `DELETE`); guards NG-1, NG-2, NG-3, NG-4, NG-9 to NG-14; the fake GitHub extensions of design section 9; the closed schema for the printed rulesets and the template dry-run child; tests NA-7 (part), NA-8, NA-9 (part), NA-13 (part), NA-14 to NA-18 | NP-1, NP-5 (the record format and the patch builder) | PC-8 |
| NP-3 | `np-hosts` | The host adapter interface and its conformance test; the **attended adapter**; the **SSH adapter** (only if ND-4 option 1: the closed command table, the key and known-hosts handling, the fake `ssh`); phases N6, N7 (gate text), N9; guards NG-5 to NG-8; tests NA-7 (part), NA-9 (part), NA-13 (part), NA-19, NA-20. If ND-4 is option 2, the SSH adapter is omitted and `ssh`, `ssh-keygen` are not added to the command allowlist | NP-1 (NP-2 for the state of phases) | PC-8 |
| NP-4 | `np-wrapper` | `scripts/operator/new-project` (the entry point: modes, the dry run listing, the gate texts as data with golden files, the report and the pseudonymised summary, the prompt for Claude Desktop), the `config/project.yaml` changes (`operator_endpoints`, command allowlist), tests NA-5, NA-6, NA-10, NA-11, NA-12, NA-21, NA-22. After it a **release tag** is cut | NP-2, NP-3 (and NP-5, through NP-2) | PC-8 |
| U-6 | (user-only real check, no PR) | The first real run on a spare VM with a throwaway project name (ND-6), from the tag after NP-4: NA-U1 to NA-U8. Results recorded as yes or no and counts in the body of NP-6. N5 and the N13 audit run in U-6 on the record and the builder of NP-5, which are in the tag. A refusal by GitHub or a needed permission goes to a design PR, not to a code PR | NP-4 and its tag; tokens; a spare VM | n/a |
| NP-6 | `np-runbook` | `docs/operations/new-project-automation.md` from [manual-procedure.md](manual-procedure.md), corrected against U-6 (every "Expect" line now run); the automated path in `new-project.md`; the notes in `operator.md`, `github-setup.md`, `lab.md`, `ai-host.md`; `docs/README.md` rows; after PR 85 merges, the notes in `using-the-template.md`; the permission-union test NA-23. No code | U-6, PR 85 merged | none |
| NP-7 | `lab-check-pending-invitation` (optional, ND-2 option 3) | A read-only `WARN` in `lab-check` when the machine account has a pending invitation. `lab_tools` is a PC-8 path; the lab fixtures gain a case | NP-0 | PC-8 |

A separate row belongs in **CR-88's plan** (impact analysis W-5): the WSL adapter of the interface of design section 8, after CR-88's W2 tag, with the conformance test of NA-20.

## 3. Criteria by PR (the reverse of the PR column in the acceptance table)

| PR | Criteria |
|---|---|
| design (this PR) | NA-1, NA-2, NA-3, NA-4 |
| NP-0 | NA-27; NA-1 to NA-4 re-run on the changed text |
| NP-5 | NA-25, NA-26 |
| NP-1 | NA-9 (engine part), NA-22, NA-26 |
| NP-2 | NA-7 (part), NA-8, NA-9 (part), NA-13 (part), NA-14, NA-15, NA-16, NA-17, NA-18, NA-22, NA-26 |
| NP-3 | NA-7 (part), NA-9 (part), NA-13 (part), NA-19, NA-20, NA-22, NA-26 |
| NP-4 | NA-5, NA-6, NA-10, NA-11, NA-12, NA-21, NA-22, NA-26 |
| U-6 | NA-U1 to NA-U8 |
| NP-6 | NA-23, NA-24, NA-26 |
| NP-7 | the lab fixtures it adds; NA-26 |

Every criterion NA-1 to NA-27 and NA-U1 to NA-U8 appears in at least one row.

## 4. User-only steps and preconditions

| Step | Who | When | What |
|---|---|---|---|
| U-1 | Approver | Now | Create the CR issue and supply its number `<n>` (the README says how); confirm class 3 |
| U-2 | Approver | After reading the design | Post the decisions ND-1 to ND-7 as a review on the design PR (an approver review is the only channel for decisions) |
| U-3 | Approver | Before NP-1 | Decide the order with PR 86 and PR 89: the engine's scenario-neutral naming (D-1, D-3), the CR-88 row for the WSL adapter (W-5), and the amendment order of the shared ADR rows (W-6) |
| U-4 | Approver | After NP-4 | Cut a release tag that contains the script; the operator admin installs it (operator.md section 4) and the operator user runs `operator-check` |
| U-5 | Approver | Before U-6 | Provide the one-time items of the manual procedure part 1: the operator machine prerequisites, the admin key arrangement of ND-4, the machine account (it already exists), and a spare VM provisioned with the two accounts and one key each |
| U-6 | Approver and user | After U-4, U-5 | The first real run on a spare VM (part 2 to 6 of the manual procedure): NA-U1 to NA-U8; then the rollback of the throwaway project (part 7) |
| U-7 | Approver | After U-6 | Decide whether the new runbook becomes the primary path (ND-6); close the CR (README status and the `docs/README.md` row) |

## 5. Revert order

NP-6 first (docs only), then NP-4, NP-3, NP-2, NP-1, and NP-5 last (NP-2 and NP-4 use it): the scenario, adapters, wrapper, and their tests are removed together, and `config/project.yaml` loses the entries NP-4 added in the same revert. The e2e scenario of PR 86 keeps working after NP-1 is reverted only if NP-1 left its behaviour unchanged (its tests pass unedited, so that is checked at NP-1). A project already initiated keeps standing: nothing removes a repository, ruleset, or lab. The manual runbook never stopped being valid.

## 6. Interim status

Until NP-4 merges and a tag exists, the automated path does not exist and the manual runbook ([new-project.md](../../operations/new-project.md)) is the only way to start a project. Until U-6 is green, the automated path is a test path: a throwaway project name and a spare VM only.
