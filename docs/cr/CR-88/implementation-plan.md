# CR-88 Implementation plan

Starts only after the approver has decided the questions of [design.md](design.md) section 9 and the follow-up design PR (step W0) has merged (ADR-003 section 4: implementation starts only after the design is merged; no approved `design.md`, `acceptance-criteria.md`, or ADR is edited in an implementation PR). Each PR runs in its own session, in this repository, on a branch `impl/CR-<n>-<slug>`; it declares `Implements: #<n>` and `Design:` with the design PR number, where `<n>` is the issue number of this CR, 88. Slugs and file lists are proposals; each PR starts with an inventory that corrects them. Every PR is mergeable on its own and leaves the VM lab unchanged: the VM code path, its playbook, and its tests are not edited by any PR below.

## 1. Order and rules

Order: W0, W1, U-10 (the root test; user-only), W2, tag, U-W, W3 (only if U-W finds corrections; otherwise empty and skipped), W4. The aggregate `quality-gate` is green after every PR; required check names do not change. A PR that touches a workflow carries the PC-6 section; a PR that touches a PC-8 path carries the PC-8 section. The approver cuts the release tag after W2 (and again after W3 if it exists); lab setup runs only from a tag.

## 2. The PRs

| # | Branch slug | Content and files | Needs | Body sections |
|---|---|---|---|---|
| W0 | `design/CR-<n>-wsl-decisions` (a design PR) | Docs only. The corporate-policy check is done (the approver states that WSL is approved, 2026-11-30), so W0 is not blocked by it. Writes the LW-2 and LW-3 signs observed in the approver's test (handler state, `/mnt/wsl`) and the fact that a fresh Microsoft image ships `wsl.conf` with `[boot] systemd` only (no excepted keys) into the records it amends. Applies the approver's decisions WD-1 to WD-15 (from a review of the approver account on this design PR) to the design, the criteria, and this plan; adds the "Amended by" rows and the proposed text to ADR-012, ADR-001 decision 2 and section 5, baseline v0.2, ADR-005 decision 6, and the `docs/README.md` status cells (design section 7). If the approver chooses the second playbook differently (WD-9) or another Windows version rule (WD-5), the later rows change here | This design merged and the review posted | per the design template |
| W1 | `wsl-lab-check` | `ansible/roles/lab_tools/files/lab-check`: `host_type` read from `lab.conf`, items LW-1 to LW-10 (LW-2 reads the handler state of `WSLInterop`, not its registration; LW-3 allows `/mnt/wsl` of type `tmpfs`), the "does not apply" notes for LC-11 to LC-13, the LC-15 rule for WSL, the declared `WARN` lines for LW-11 and LW-12; `ansible/roles/lab_tools/files/token-step`: the isolation gate. New `tests/lab/test_lab_check_wsl.py`, `tests/lab/test_token_step_wsl.py` and their fake-machine helpers. No Ansible task, no playbook, no deny file, no workflow change; with `host_type` unset the behaviour is the VM's (default `vm`), so the PR is mergeable alone and changes nothing on a VM lab. `lab_tools` is a PC-8 path | W0 | PC-8 (operator script review) |
| W2 | `wsl-lab-playbook` | New `ansible/lab-wsl.yml` and role `ansible/roles/wsl_host/` (canonical `wsl.conf`, the two phases, the root-owned unit that disables every interop entry, enabled and started by phase 2 (the design, section 5.3; **W2 does not start unless U-10 reported `CONDITION MET`**, and returns to the approver otherwise), the no-sshd audit, the effective-state asserts with their test seam); `lab.conf` gains `host_type`; the WSL deny supplement file (`workspace/claude-user/required-deny.wsl.txt`, new) and its merge into the lab-wide list for `host_type=wsl`; `tests/ansible/pa28-wsl.sh`, `test_lab_wsl_profile.py`; the PA-28 job gains the WSL steps and the `not run: real WSL` summary line; `config/project.yaml` `operator_paths` gains `ansible/lab-wsl.yml` and `ansible/roles/wsl_host/`. `ansible/lab.yml` and the VM fixtures are not edited. A release tag is cut after this PR | W1 and U-10 (`CONDITION MET`) | PC-6 (workflow), PC-8 |
| U-W | (user-only real check, no PR) | The approver or the user runs WA-U1 to WA-U6 on a real Windows 11 host with WSL 2, from the tag after W2, with the draft procedure of the CR directory, and records yes or no and counts in the body of the next PR to merge. WA-U3 is a gate: a success of any isolation attempt stops the work and goes to the approver (RW-3) | W2 and its tag | n/a |
| W3 | `wsl-lab-corrections` | **Code only (PC-5):** what U-W found that needs a change of `lab-check` or `wsl_host` (effective signs, mount allowlist, a boot unit that did not work: if an interop entry reads `enabled` after the restart of procedure 3.5a, W3 returns to the approver; the root test itself is U-10, before W2). A correction of a criterion or of the procedure goes to a design PR, not to W3. If WA-U4 shows that Desktop needs something the design switches off, **no** weakening: the PR then stops and returns to the approver (WD-1). Skipped when U-W finds nothing. Records the U-W results in its body | U-W | PC-8 if `lab-check` or `wsl_host` change |
| W4 | `wsl-lab-runbook` | `docs/operations/wsl-lab.md` from the procedure with the corrections of U-W (every "Expect" line now run); `ai-host.md`: a WSL answer for LC-1 to LC-16 and LW-1 to LW-12; `lab.md` and `new-project.md`: a pointer to the WSL runbook at the steps that differ (lab VM and lab setup; the two-prompt probe); `docs/README.md` rows. No code. `docs/PLATFORM.md` and the preset are a later change PR (design section 7) | U-W (and W3 if it exists) | none |

## 3. Criteria by PR (the reverse of the PR column in the acceptance criteria)

| PR | Criteria |
|---|---|
| design (this PR) | WA-1, WA-2, WA-3 |
| W0 | WA-1 and WA-2 re-run on the changed text; WA-3 |
| W1 | WA-4, WA-5, WA-6, WA-7, WA-8, WA-9, WA-10, WA-11 |
| W2 | WA-12, WA-13, WA-14, WA-15, WA-16 |
| U-W | WA-U1, WA-U2, WA-U3, WA-U4, WA-U5, WA-U6 |
| W3 | the code it corrects (WA-5, WA-6 fixtures as needed); the U-W results recorded; a needed change of a criterion goes to a design PR |
| W4 | WA-17, WA-3 |

Every criterion WA-1 to WA-17 and WA-U1 to WA-U6 appears in at least one row, and every row's criteria appear in the PR column of the acceptance table.

## 4. User-only steps and preconditions

| Step | Who | When | What |
|---|---|---|---|
| U-1 | Approver | Done, 2026-11-30 | The CR issue is #88 (class 3 label), created on the approver's instruction; the directory, branch, and PR carry its number. Class 3 confirmed |
| U-2 | Approver | After reading the design | Post the decisions WD-1 to WD-15 as a review on the design PR (an approver review is the only channel for decisions); say which residual risks RW-1 to RW-8 are accepted (WD-8) |
| U-3 | Approver | Before the first lab | Confirm that Claude Desktop allows WSL sessions on the Windows device and name the setting if a Windows managed settings file exists (WD-13); confirm the Windows version rule (WD-5) |
| U-4 | Approver | After W2 | Cut a release tag that contains W1 and W2; the tag is the first one lab setup on WSL can run from |
| U-5 | Windows owner and lab admin (one person under WD-3) | After U-4 | Do procedure parts 1 to 3 on a Windows 11 host, answer P-1 to P-7; this is WA-U1 and WA-U2 |
| U-6 | User | After U-7 has passed (no T1 before WA-U3) | Parts 4 and 5 of the procedure: token step, lab check, the Desktop connection, the probe; this is WA-U4 and WA-U5. Enter T1 only at the token step's prompt |
| U-7 | Approver or user | After U-5, before U-6 (procedure 3.6) | The isolation attempts of WA-U3; a success stops the work |
| U-8 | User | At the end of the test lab | Part 8 of the procedure (teardown): WA-U6 |
| U-9 | Approver | After W4 | Close the CR (the README status and the `docs/README.md` row) and decide whether to start the later items: a prepared tarball (WD-4 option B), the preset change for `docs/PLATFORM.md`, the end-to-end template test from a WSL-connected environment |
| U-10 | Approver or user (the owner of a test distribution) | After W1 merged, **before W2 starts** | The root test of the handler disable: in a test distribution (a fresh Microsoft image or the approver's test distribution), copy a harmless Windows console program into it and run `validation/open-items-linux.sh --handler-test` as root with `--dry-run` first (design `validation/README.md`); record the last line (`CONDITION MET`, `CONDITION NOT MET`, `INCOMPLETE`, or a STOP) and the entry list in a comment on the PR of W1 or on the design PR. W2 starts only on `CONDITION MET`; any other result goes to the approver (WD-1). Numbered last so the other steps keep their numbers; it runs before W2 |

## 5. Revert order

W4 first (docs only), then W3, then W2: `ansible/lab-wsl.yml`, `wsl_host`, the supplement, and the CI steps are removed together with their fixtures, and `operator_paths` loses the two entries in the same revert. W1 can stay: with `host_type` unset the lab check and token step behave as before. A WSL lab already set up keeps standing (nothing removes it); the user tears it down with part 8 of the procedure. The VM lab is untouched by any revert.

## 6. Interim status

Until W2 merges and a tag exists, WSL is not an approved lab host and no WSL lab holds T1. Until U-W passes, a WSL lab is a test lab only: no project work, no real T1 beyond the token step of WA-U5 (use the machine account's T1 as for any lab, and tear the test lab down with part 8).
