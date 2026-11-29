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
| ADR-008 decision 12 (b) | Affected, text unchanged: the real run is automated (Q21, Q22). Whether a green automated run satisfies it is Q24 (open). The "Amended by" row says so |
| ADR-011 | **Amended** (Q28, decided 2026-11-29): decision 4 allows a credential other than T1 to be held in a secret store the approver provides. The other decisions are applied unchanged. The "Amended by" row of ADR-011 says so |
| ADR-012 (operator contract, OC-1 to OC-12) | Applied, not changed (OC-4 still reads "prompted"; see design section 14, follow-through of Q28): dry run default, release tags only, prompted credentials kept in the script process, sanitised output, read-only fact collection enforced in code, run by the operator user with `operator-run`. The operator machine now holds three more token types in a script process during a run (below). If Q25 is decided as option B, OC-4 has a documented deviation for a test token |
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
- **GitHub side.** Creating and deleting repositories and merging in quick succession can hit rate limits; a run needs an API budget that S0 checks. Three more accounts need the terms check (Q26). The test accounts have two-factor authentication.
- **Residual risks.** A test-account takeover gives an attacker three throwaway identities and no production reach (mitigation: two-factor authentication, an audit before each run, no collaboration elsewhere). A defect in the guards could point a delete at a wrong repository: the delete needs name, owner, and topic, each tested, and the token is a test token that reaches only the test owner's repositories. The scenario can drift from the template; the offline test in the template and the local run at each pin move catch it before a real run. What only the real run shows is listed in design 15.9.

## 4. Operational impact on the approver

- Reviews and merges the design PR, which also accepts the ADR-003 and ADR-005 amendments.
- Creates template release tags and applies the tag ruleset on the template; reviews each sync PR.
- Approves ADR-009 and ADR-010 before Stage 5 starts.
- Reviews the preset change PR in `ai-lab-infrastructure`, and runs the real throwaway-repository run (design section 12 (b)), including adding and removing the machine account as collaborator for it.
- **E2e amendment:** decides Q23 to Q27 and checks GitHub's terms (Q26); creates and secures three test accounts; creates a release tag of this repository for the script; as operator user, runs the script per run (about an hour) with three short-lived tokens that the approver creates and revokes; reviews the pin moves; does the periodic account audit. The steps are in [e2e-manual-procedure.md](e2e-manual-procedure.md). The manual run with the production accounts, and the collaborator and allowlist changes it needed, are dropped if Q24 is decided as recommended.

## 5. Dependencies and assumptions

- ADR-009 and ADR-010 are decided in separate CRs. Design section 11 records what this design assumes of them. If they differ, the template changes by a release and a sync.
- The GitHub template-repository flag on `ai-software-template` is on (Stage 0, `docs/operations/github-setup.md`). I have not read the template repository.
- The platform workspace can run the whole scripted dry run: no OCI, no lab VM, no operator machine.
- `gh pr edit` and `gh pr ready` fail in the workspace (Projects classic error); the design avoids them (T-12).
- Hosted ARM64 runners are free for public repositories (ADR-005); whether they exist for private repositories is a verification item.
- The preset exists before the real run.
- **E2e amendment:** the operator machine, `operator-run`, and the release-tag installation exist (CR-57); the machine has `python3` and `git`; `gh` is not needed on it (Q25 option A). GitHub's API and `github.com` are reachable from it. Three test accounts exist (Q26). The pinned template commit is contained in the template's default branch. ADR-009 and ADR-010 are assumed as in design sections 11 and 15.12; nothing of theirs is decided here. The WSL requirement does not delay or change this work.

## 6. Cost and capacity

No OCI cost. The e2e uses free accounts and public repositories: hosted-runner minutes are free, and one run makes a few hundred API calls (the dry run prints the count), well inside the hourly limit of a token. A run takes about an hour of the approver's attention at the terminal, mostly waiting for checks. GitHub Actions minutes on public repositories are free; the template's CI runs a few jobs per PR on two architectures, with two configurations in the dry run. Token cost of Skills is ADR-010's.

## 7. Rollback

Before the template is released, revert the implementation PRs. After release, an application repository reverts its sync PR (a normal PR revert), and a faulty version is superseded by a corrected tag; a tag that a repository has synced is never moved or deleted (moved tags are refused by sync). The design PR, including the two amendments, is reverted by a new PR if the ADR is not accepted. **The e2e amendment:** revert the implementation PRs (the script and its configuration changes) through normal PRs; revoke any test token that still exists; delete any `e2e-` repository with the janitor or in the browser; and delete or abandon the three test accounts. The manual run of section 12 (b) stays valid throughout as the fallback, so no capability is lost. Nothing in production depends on the e2e.

## 8. Alternatives considered

See ADR-008 section 3. The ones the approver decided against in the discussion: a `template/` subdirectory with a generator, a zoned `CLAUDE.md`, skipping locally changed files, running the fetched sync script, a live link for shared code, and a scripted dry run as the only exit. The ones for the e2e amendment are in design 15.2 (the placement options A, B, and D, and why C), 15.10 (the relation to the manual run), and Q25 (token delivery to the scripts). Also considered and not chosen: running the e2e with the production accounts (Q22 rules it out), a hosted workflow that runs the e2e (it would need the test-account tokens as secrets, which ADR-001 and ADR-003 exclude), and a long-lived fixture repository that is reset between runs (leftover state hides the creation and cleanup paths that the run exists to test).
