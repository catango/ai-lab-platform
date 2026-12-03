# CR-88 Impact analysis

Facts about the repository are read in `main` at `27b93b9`; facts about WSL and Claude Desktop are from the sources of design section 2 (fetched 2026-11-29), with **Not verified** marked there. Nothing was run, and no Windows machine, WSL, or AI lab was reached.

## 1. What changes

In this design PR, under `docs/` only (PC-4): the CR directory (README, this file, design, acceptance criteria, implementation plan, the manual procedure) and one row in `docs/README.md`. No ADR, baseline, runbook, script, Ansible file, test, workflow, setting, deny entry, label, tag, or release is touched.

Later, in the implementation PRs of the [plan](implementation-plan.md): the lab check and the token step learn a host type and the items LW-1 to LW-10 (W1); a second playbook with the role `wsl_host`, the WSL deny supplement, the container fixtures, and two `operator_paths` entries (W2); corrections found by the real check (W3); the runbook and the host document (W4). The VM lab, its playbook, and its tests are not edited.

## 2. Affected components and records

| Item | Effect |
|---|---|
| ADR-012 | Amended by proposal (follow-up PR W0): host-type column in the lab contract, the series LW-1 to LW-12, the WSL zone note (Z8 is the owner's Windows machine), lab setup in two phases, the token step's isolation gate, risks RW-1 to RW-8 |
| ADR-001 | Decision 2 gains the WSL connection; section 5 notes that the managed file is not a trust anchor on WSL; AC1-5 evidence on WSL rests on LC-16 and the probe |
| Baseline v0.2 | A second exception to "no developer tools on Windows" (WSL is an OS feature), decided by the approver |
| ADR-005 | Decision 6: the `lab` profile has two playbooks, no new profile |
| `ansible/`, `tests/ansible/`, `.github/workflows/ci.yml` | New playbook and role, new fixtures, PA-28 job steps and a summary line (plan W2); `lab.yml` unchanged |
| `ansible/roles/lab_tools/files/` | `lab-check`, `token-step` extended (plan W1); behaviour with `host_type=vm` unchanged |
| `workspace/claude-user/` | One new file, the WSL deny supplement (W2); the core list is not touched (PA-A10) |
| `config/project.yaml` | `operator_paths` gains two entries (W2) |
| `docs/operations/` | `wsl-lab.md` new; `ai-host.md`, `lab.md`, `new-project.md` get pointers (W4) |
| `docs/PLATFORM.md`, the preset | The sentence about a VM reached over SSH is seeded into projects; changes in a later preset PR, not in this CR |
| Operator machine, OC-1 to OC-12, `scripts/operator/` | Not affected |
| CR-39, CR-43, CR-45, CR-57 | Not edited; CR-57's PA-A38 and PA-A33 procedures are reused by reference. The end-to-end template CR gets one compatibility point |

## 3. Security impact

**What the Windows owner can do** (WT-1, RW-1). Everything: become root in the distribution at any time, edit or remove `wsl.conf`, read or copy the virtual disk, read T1 and the inference credential, change the managed files and the deny layers, and start or stop the lab. The lab check cannot detect an owner who does this, and no setting of the platform prevents it. On the VM the lab host has the same power (RR-P5), but it is a machine outside the platform; on WSL it is the account that also holds the approver's other work. Any process running as the Windows user has the same power (WT-2).

**What is new compared with the VM** (design section 3): interop, the Windows PATH, automounted drives, Windows credential helpers, a network that reaches the Windows host, a lifecycle controlled from Windows, a VM and kernel shared with the account's other distributions, and a managed file that is not a trust anchor. Each has an answer in the contract (LW-1 to LW-12) or is accepted as a residual risk (RW-1 to RW-8). The central one is that **the isolation of the AI user from Windows rests on `wsl.conf` settings** (interop off, automount off, a non-root default user) that root of the distribution and the Windows owner control, and whose airtightness against a non-root process was read from documentation and not run (RW-3). The user-only check WA-U3 is the gate: if any route to Windows succeeds, WSL labs stop.

**What shrinks:** no sshd and no inbound port, no key to steal or share, no SSH hardening to get wrong, no onward hop through a lab host (WT-12); with isolation holding, the AI user cannot read the Windows SSH keys that RR-P6 worried about on the VM.

**What is unchanged:** the GitHub trust model, T1 and its scopes and reach (RR-9), the deny rules and their limits (RR-P12 to RR-P14, RR-P16), the AI user having no sudo, the token step never running inside a Claude session, no production or infrastructure credential on the lab, and data being able to leave through any repository T1 can write to (RR-P7).

**Privacy and the public repository:** no address, user, email, key, or OCID is written; placeholders only. Public service names are not identifiers. The former platform name is not used. The research subagents fetched public documentation only and nothing of the project was sent to them beyond the question.

**What this does not cover:** the hardening of Windows beyond what the lab needs (section 4.1 of the design makes those needs declared, not checked); any firewall or egress filter (G-9); remote WSL access; Docker Desktop and similar integrations (refused by LW-10 where they open a socket).

## 4. Operational impact on the approver

- Created the CR issue (#88) and confirmed class 3 on 2026-11-30.
- Posted the decisions WD-1 to WD-15 as a review on the design PR (2026-11-30; design section 9.1). The most consequential: WD-1 (interop and automount off, plus the handler-disable unit), WD-7 (one Windows account for both a VM-lab client and a WSL lab; a dedicated account is not possible, so the exposures are named), WD-8 (the eight residual risks, on conditions).
- WSL is approved by the corporate-policy check (statement of 2026-11-30); `openssh-server` was installed manually and is not part of the image; a hardened `.wslconfig` is deployed in the Windows user folder (its content is recorded in design P-4). A fresh Microsoft image ships `wsl.conf` with `[boot] systemd` only (statement of 2026-11-30). Still to do: run the root test of the handler disable before W2.
- Confirms that Desktop allows WSL sessions on the device and which setting does (WD-13).
- After W2, cuts a release tag; runs or has the user run the real check U-W on a Windows 11 host; decides what follows a failed WA-U3 or a Desktop that needs interop.
- Reviews and merges W0 to W4; closes the CR.

## 5. Cost

None for the platform: WSL, Debian, Ansible, and the CI container jobs are free, and nothing paid is added to GitHub or to a cloud (ADR-009 decision 12). The cost is time: one extra playbook, about ten checks, and a real check on a Windows host. A Windows machine with Windows 11 and virtualization is the owner's.

## 6. Rollback

Before W2 merges: close this PR; nothing changed. After: the revert order of the plan (section 5). A WSL lab that exists keeps standing and is torn down with part 8 of the procedure (`wsl --unregister`); an unregistered distribution cannot be recovered. T1 is revoked only if a copy of the virtual disk existed (the procedure says how); revoking it cuts off every lab. The VM lab needs no rollback.

## 7. Dependencies and assumptions

- CR-57 is merged and implemented (PRs 0 to 10 and 4a, #77 and #78 follow-ups): the lab contract, lab setup, the token step, the lab check, and the user-level deny layer exist as ADR-012 describes them.
- The preset and the template (CR-39) are merged; the end-to-end test of the template is a separate CR.
- The approver reviews and merges; Claude Code never merges, approves, tags, or changes settings.
- Assumed and **Not verified**: Debian 13 is what Microsoft's online image installs (the approver's choice, WD-4; WF-30); the distribution's file system takes `chattr +i`; the effective signs of disabled interop and automount; Desktop's WSL session login, installation, and need of interop (WF-8 to WF-10), and that it runs as the non-root default user (the approver's statement, WF-7); that distributions are per Windows user and that all of an account's WSL 2 distributions share one VM (WF-29, WT-13).

## 8. What is still open, and who decides

The list is in design section 10: the issue number and class (approver), the root test of the handler disable (approver), the facts only a real Windows host can give (the user, through U-W), the setting that allows WSL sessions on a managed device (approver or Windows administrator), the Desktop-side leftovers after teardown (user reports, approver decides), and a Windows runner for CI (a separate decision, not in this CR).
