# CR-88 validation of the open items

Two scripts the Windows owner and the lab admin run to settle the open items of [design.md](../design.md) section 10 that need a real Windows host. **Draft and unrun**: Claude Code wrote them without a Windows host or WSL, never ran the handler test, and could not lint the PowerShell script (no PowerShell was available). The Linux script passed ShellCheck and its read-only report ran once on an ordinary Debian machine (no WSL there). Read them before running them.

They print names, counts, and yes or no only: no distribution name, folder, user, address, key, or token. Paste the printed lines (or only the counts) into a comment on the design PR. The evidence rule of the design applies: run them in a plain terminal, not in a Claude session, and record exact output.

| Item | Settles | Script | Changes anything? |
|---|---|---|---|
| OI-1 | Root test of the handler disable: the handler reads `disabled` after a write and a Windows program copied into the distribution still fails to run (the condition of WD-1 change 1 for plan PR W2) | `open-items-linux.sh --handler-test` | Yes, but only the kernel's handler state, restored before the script ends; needs root; `--dry-run` shows the plan |
| OI-2 | Whether `[automount] ldconfig` is a default of the Microsoft image; the key names of the shipped `wsl.conf` (WA-U1) | `open-items-linux.sh` (the distribution under test) and `open-items-windows.ps1 -FreshImage` (a fresh image) | `-FreshImage` creates and removes one temporary distribution |
| OI-3 | `openssh-server` state; with `-FreshImage` that a fresh image does not ship it | both | as OI-2 |
| OI-4 | What the Desktop session left under `.claude`, `.claude/remote`, `.local/bin` (WF-8, WF-10), names only; login and browser are yes or no by hand | `open-items-linux.sh` as the AI user after a Desktop session | No |
| OI-5 | Number of registered and running distributions (P-7) | `open-items-windows.ps1` | No |
| OI-6 | Whether `C:\Program Files\ClaudeCode\managed-settings.json` exists (WF-13). The registry policy is not checked: its key is not verified | `open-items-windows.ps1` | No |
| OI-7 | Key names in the owner's `.wslconfig`, the value only for `networkingMode` (WA-U1) | `open-items-windows.ps1` | No |

## Order

1. Windows owner, PowerShell: `.\open-items-windows.ps1` (read-only: OI-5, OI-6, OI-7).
2. Windows owner, administrator PowerShell, once: `.\open-items-windows.ps1 -FreshImage -TempDir <new empty folder outside any backup or sync folder> -WhatIf`, then without `-WhatIf` (OI-2 and OI-3 on a fresh image).
3. In the distribution under test, as the AI user in a plain terminal, after a Claude Desktop session: `./open-items-linux.sh` (OI-2, OI-3, OI-4).
4. For OI-1, the owner copies a harmless Windows console program (for example `whoami.exe`) into the distribution under `/tmp` from Windows, then as root in the distribution: `./open-items-linux.sh --handler-test --ai-user <ai-user> --windows-program /tmp/<copy> --dry-run`, then without `--dry-run`. Delete the copy afterwards. The last line says `CONDITION MET` or `CONDITION NOT MET`; the approver decides what follows (met: W2 adds the boot unit; not met: W3 returns to the approver).

The scripts are not part of the platform: they are aids of this design PR and are not installed or run by lab setup. Whether they move into the implementation PRs (as fixtures or as part of the runbook) is decided with plan W3 and W4.
