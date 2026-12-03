# CR-9002: Automated new-project initiation

| Field | Value |
|---|---|
| Issue | **Placeholder 9002.** No GitHub issue exists for this change request: opening the CR issue is the approver's step (ADR-003, the `cr.md` issue template), so this design uses a placeholder number. The approver supplies the real number `<n>` (see "Numbering") |
| Class | 3 (it adds a credentialed operator script, a new token use on the operator machine, and an SSH route from the operator machine to a lab; it touches ADR-001, ADR-011, ADR-012) |
| Status | Design, draft. Nothing is implemented; no ADR text, script, Ansible role, test, workflow, or runbook is changed. Nothing was run, and no GitHub repository, token, AI lab, or operator machine was reached |
| ADR | Builds on [ADR-001](../../adr/ADR-001-trust-model-and-execution.md), [ADR-003](../../adr/ADR-003-pr-centric-workflow.md), [ADR-009](../../adr/ADR-009-security-and-ci-baseline.md), [ADR-011](../../adr/ADR-011-operator-tier.md), [ADR-012](../../adr/ADR-012-host-model.md). It would **amend** ADR-012 (OC-1 reading, decision 3 key placement) and ADR-001 (credential matrix) **by proposal only**, if the approver chooses the SSH adapter (decision ND-4) |
| Origin | Requirement of the approver, 2026-11-30: fully automated initiation of a new project, incorporating the setup of the GitHub repository including the initialisation of the AI lab |

## Summary

Starting a project is manual today ([new-project.md](../../operations/new-project.md)): repository from the template, settings and rulesets by hand, the machine account as collaborator, a fresh AI lab with lab setup, the token step, the init pull request made by Claude Code with the `initialize-project` Skill and this platform's preset, operator scripts, the allowlist audit. This CR designs **one operator-run command**, `new-project`, that takes the operator from the name of the project to "repository ready, lab set up, init PR open or waiting, facts collected", and stops at every step that must stay human. It is a **scenario** of the engine that PR 86 (CR-39 section 15) designs, not a second driver, and its lab step is a host adapter so that an SSH-connected Debian 13 VM works now and a WSL host (PR 89, CR-88) plugs in later.

The design derives the human gates from the records instead of assuming them (design section 3), defines a resumable, idempotent run whose state file holds no secret (section 4), the tokens per phase from verified GitHub documentation (section 2, section 5), the phases and their assertions (section 6), fact collection (section 7), tests with a fake GitHub and a fake SSH host (section 9), and a full manual procedure that becomes a runbook update.

## Decisions recorded (approver, 2026-11-30)

| # | Decision |
|---|---|
| S-1 | "Initialising the AI lab" means **running lab setup on a given host** (a fresh Debian 13 VM, or a WSL distribution per PR 89) that the operator provides and that the lab admin account can reach. Creating the VM itself stays outside |
| S-2 | The high-privilege GitHub token is **per run, short-lived, entered at a prompt on the operator machine**, held only inside the script, with the one-day expiry rule of ADR-011, **revoked after the run**. A secret store was considered and withdrawn; a GitHub App was not chosen |
| S-3 | The approver **merges the init pull request by hand**. No script merges anything |

## Files

| File | Purpose |
|---|---|
| [impact-analysis.md](impact-analysis.md) | What changes, security impact of the new token use and the SSH route, blast radius, rollback, dependencies on PR 86 and PR 89 |
| [design.md](design.md) | Goal and scope, verified GitHub facts, the human gates, the resumable run, credentials and guards, the phases, fact collection, where the code lives, tests, decisions for the approver |
| [manual-procedure.md](manual-procedure.md) | The manual procedure in full (one-time setup, per run, the three actions at the lab, failure classes, rollback), to become a runbook update in the implementation PR |
| [acceptance-criteria.md](acceptance-criteria.md) | Criteria NA-1 and following, with command or fixture and the PR that verifies each |
| [implementation-plan.md](implementation-plan.md) | PRs in the order they depend on PR 86 and PR 89, each mergeable alone, and the user-only actions |

## Numbering

The repository's convention is that the CR ID is the number of its GitHub issue ([cr.md](../../../.github/ISSUE_TEMPLATE/cr.md)). No issue exists for this CR and none was created, so the directory `docs/cr/CR-9002/`, the branch `design/CR-9002-new-project-automation`, and every reference carry the placeholder **9002**. **The approver creates the issue and supplies its number `<n>`**; the rename is a new branch and a new draft PR with the same commits, as PR 87 became PR 89 for CR-88. `scripts/new-cr` and the `cr-layout` check are in the template repository, not here, so the CR follows the layout of CR-57 by hand: five files plus the manual procedure. Labels used below (NG, NF, NP, NA, ND, NR, N0 to N13) do not contain the number.

## Related designs (open, unmerged)

| PR | What | How this CR relates |
|---|---|---|
| PR 86 | CR-39 section 15: automated end-to-end run with test accounts | The engine this CR reuses. The dependencies and conflicts are listed in [impact-analysis.md](impact-analysis.md) section 5 |
| PR 89 | CR-88: WSL as a second AI lab host | The second host adapter. Referenced, not designed here |
| PR 85 | `using-the-template.md`, a manual | Changed by this CR's implementation as design section 10 lists |
