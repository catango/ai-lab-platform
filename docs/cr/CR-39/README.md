# CR-39: Software template design (ADR-008)

| Field | Value |
|---|---|
| Issue | #39 |
| Class | 3 |
| Status | Design with the approver's decisions Q1 to Q14 applied (architecture discussion, 2026-11-19), amended by Q15 and Q16 (2026-11-27), by Q17 to Q20 (2026-11-28), by Q21 and Q22 (2026-11-29: the automated end-to-end run), by Q41 (2026-12-06: the API budget of the e2e run per role, section 17; Q42 to Q47 proposed), and by Q29 to Q31 and Q40 (2026-11-30: its machine side, meaning acceptance suites, provisioning and reset, admin-run facts, GitHub validation, and WSL; and a sanitised record that the approver posts). Q23 to Q27 and Q32 to Q39 are decided as their recommendations (2026-11-30); the terms check (Q26) found no problem, Q35 is R1 only (no reset tools, the scripts roll back), and the WSL leg is started on the AI workstation (Q37). The template is implemented and merged in `ai-software-template`. The e2e amendments are merged except the one of 2026-12-06 (section 17), which is in review; the e2e engine (plan rows 11 to 14) is implemented and the machine side (rows 15 to 19) is not |
| ADR | [ADR-008](../../adr/ADR-008-software-template.md) (Accepted, 2026-11-19). This PR also amends [ADR-003](../../adr/ADR-003-pr-centric-workflow.md) (Q8) and [ADR-005](../../adr/ADR-005-toolchain.md) (Q7) |
| Origin | Baseline v0.1 Stage 5 (software template), which runs first since Stages 2 to 4 are postponed (baseline section 6, 2026-11-19) |

## Summary

Designs the software template: the structure of `ai-software-template` (owned, seeded, and template-only files), template-sync and the init PR, `CLAUDE.md` (fully owned, platform-neutral, importing two seeded files), rules and guardrails, Skills including `address-review-feedback`, the CR and ADR templates, the template's own quality gate and CI, the architecture matrix, public and private repositories, the generic operator contract, and the Stage 5 exit (a scripted dry run and one real run by the approver, which the amendment of 2026-11-29 automates with dedicated test accounts). The template is decoupled from this platform and takes every platform value from one configuration (Q14). Design only: no change to the template repository or to any code, workflow, or setting.

Stage 5 entry needs ADR-008, ADR-009, and ADR-010 approved. This CR delivers ADR-008 only. ADR-009 and ADR-010 are separate CRs; design section 11 lists the dependencies and assumptions and decides neither.

## Files

| File | Purpose |
|---|---|
| [impact-analysis.md](impact-analysis.md) | What changes, security impact, rollback, alternatives |
| [design.md](design.md) | Decisions ST-1 to ST-19, the structure, template-sync and init, Skills, gate and CI, architectures, the Stage 5 exit, the automated end-to-end run (sections 15 and 16), section 17 (the API budget per role), the approver's decisions Q1 to Q22, Q29 to Q31, Q40, and Q41, the proposed Q42 to Q47, the questions Q23 to Q27 and Q32 to Q39, and what is still open |
| [acceptance-criteria.md](acceptance-criteria.md) | Criteria T-1 to T-55 (T-18 unused) with evidence; T-50 to T-55 cover the API budget per role (section 17); T-16 is the Stage 5 exit criterion, T-23 to T-36 cover the automated end-to-end run, T-37 to T-48 its machine side, T-49 the post-ready record |
| [implementation-plan.md](implementation-plan.md) | Nine proposed implementation PRs in `ai-software-template` (merged), eleven more PRs for the end-to-end run (five for the GitHub run in both repositories, five for the machine side in this repository, and PR 20 for the API budget), the preset outside CR-39, preconditions, and user-only actions |
| [e2e-manual-procedure.md](e2e-manual-procedure.md) | The manual steps of the end-to-end run in full: accounts, tokens, a run, periodic work, recovery, and the machine side (test instances, controller, markers, keys). It becomes `docs/operations/e2e.md` in an implementation PR |

## Notes

The design is drafted from the baseline (sections 3, 6, 7, 8), ADR-001, ADR-003 (sections 3 to 8), ADR-005, and ADR-011 only, and revised from the approver's decisions on PR #40. I did not read the `ai-software-template` repository then. The amendment of 2026-11-29 (section 15) is drafted after reading the template at tag `v0.1.0` (`template-dev/dry-run.sh`, `template-dev/docs/`, and the scripts it names) and this repository's operator scripts. Design section 14 lists what stays open, including that this repository does not yet implement ADR-003 as amended.
