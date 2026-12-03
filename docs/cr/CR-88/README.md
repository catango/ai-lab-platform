# CR-88: WSL as a second AI lab host

| Field | Value |
|---|---|
| Issue | [#88](https://github.com/catango/ai-lab-platform/issues/88) (created on the approver's instruction, 2026-11-30; label `class:3`) |
| Class | 3 (confirmed by the approver, 2026-11-30) |
| Status | Design, draft; decisions WD-1 to WD-15 decided in the approver's review of 2026-11-30 and applied (design section 9.1); WSL is approved by the corporate-policy check (the approver's statement of 2026-11-30). Nothing is implemented; no ADR text, script, Ansible role, test, or runbook is changed |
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
| [validation/](validation/README.md) | Two draft, unrun scripts that settle the open items that need a real Windows host (handler-disable root test, image defaults, distribution counts, managed settings file, `.wslconfig` keys) |

## Numbering

The repository's convention is that the CR ID is the number of its GitHub issue (`.github/ISSUE_TEMPLATE/cr.md`), and `scripts/new-cr` and the `cr-layout` check belong to the template repository, not to this one, so the skeleton follows the layout of CR-57 by hand: five files (README, impact analysis, design, acceptance criteria, implementation plan) plus the manual procedure. The first draft carried the placeholder number 9001 because no issue existed; on the approver's instruction of 2026-11-30 the issue was created (#88) and the directory and branch were renamed to it. Criteria and decision labels (WA-n, WD-n, LW-n, WT-n) do not contain the number.
