# CR-9001: WSL as a second AI lab host

| Field | Value |
|---|---|
| Issue | **Placeholder `#9001`.** No GitHub issue exists yet for this change request. The approver creates it, supplies its number, and the directory, the branch, and the PR reference are renamed to it (see "Placeholder number" below) |
| Class | 3 (proposed; the approver confirms) |
| Status | Design, draft. Nothing is implemented; no ADR text, script, Ansible role, test, or runbook is changed |
| ADR | Amends [ADR-012](../../adr/ADR-012-host-model.md) (host model, lab contract, lab setup, token step) and [ADR-001](../../adr/ADR-001-trust-model-and-execution.md) (decision 2, Claude Code only through Claude Desktop SSH sessions) **by proposal only**: the decision texts are not edited here; the "Amended by" rows are added when the approver accepts this design |
| Origin | Requirement of the approver, 2026-11-29: WSL (Windows Subsystem for Linux), connected from Claude Code, becomes a second AI lab host in addition to the SSH-connected Debian VM, with the same protections adapted to WSL, designed separately (a design PR of its own, no code in it) |

## Summary

An AI lab today is a disposable Debian 13 x86-64 VM that Claude Desktop reaches over SSH. This CR designs a second host type: a Debian 13 distribution in WSL on a Windows machine, reached from Claude through its WSL connection instead of SSH. The lab contract, lab setup, the token step, the lab check, and the deny layers are adapted so that the protections of the VM hold as far as WSL allows. Where WSL cannot give the same guarantee (the Windows owner is always able to become root in the distribution, Windows programs and files are reachable from inside, no sshd separates the accounts), the design says so, adds new contract items that shrink the surface, and puts the residual risk to the approver as an explicit decision. Design only: no code, no Ansible, no script, no test.

## Files

| File | Purpose |
|---|---|
| [impact-analysis.md](impact-analysis.md) | What changes, security impact, what the Windows owner can do, cost, rollback, what is still open and who decides |
| [design.md](design.md) | Goal and scope, verified WSL facts with sources, threat model, the lab contract on WSL (LC-1 to LC-16 and new items LW-1 to LW-12), lab setup and checks, what CI can cover, decisions for the approver |
| [wsl-manual-procedure.md](wsl-manual-procedure.md) | The manual procedure in full, to become a runbook in `docs/operations/` in the implementation PR |
| [acceptance-criteria.md](acceptance-criteria.md) | Criteria WA-1 and following, with command or fixture and the PR that verifies each |
| [implementation-plan.md](implementation-plan.md) | PRs, each mergeable on its own, and the user-only steps |

## Placeholder number

The repository's convention is that the CR ID is the number of its GitHub issue (`.github/ISSUE_TEMPLATE/cr.md`), and `scripts/new-cr` and the `cr-layout` check belong to the template repository, not to this one, so the skeleton follows the layout of CR-57 by hand: five files (README, impact analysis, design, acceptance criteria, implementation plan) plus the manual procedure. The session that wrote this design was told not to create an issue. Everything therefore carries the placeholder number **9001**: the directory `docs/cr/CR-9001/`, the branch `design/CR-9001-wsl-lab-host`, and the reference `#9001` in the pull request body. When the approver creates the issue, the number `<n>` it gets replaces `9001` in the directory name, in the links of this file, and in the branch and PR reference (a head branch cannot be renamed while its pull request is open, so the rename is a new branch and a new draft PR carrying the same commits). Criteria and decision labels (WA-n, WD-n, LW-n, WT-n) do not contain the number.
