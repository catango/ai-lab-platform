# CR-88 Design: WSL as a second AI lab host

Status: draft design, proposed to the approver. **Nothing in this file is decided until the approver decides it** (section 9). It changes no ADR text, script, Ansible role, test, or runbook, and nothing in it was run: no Windows machine, no WSL, and no AI lab was reached. Labels: facts WF-n, threats WT-n, new lab items LW-n, risks RW-n, decisions for the approver WD-n; criteria WA-n are in [acceptance-criteria.md](acceptance-criteria.md). Labels LC-n, OC-n, PA-n, RR-Pn, Z-n are those of [ADR-012](../../adr/ADR-012-host-model.md) and the [CR-57 design](../CR-57/design.md). The number 9001 is a placeholder (see the [README](README.md)).

## 1. Goal and scope

**Requirement (approver, 2026-11-29).** WSL, connected from Claude Code, becomes a **second AI lab host** in addition to the SSH-connected Debian VM, with the same protections adapted to WSL. It is designed separately: a design PR of its own, no code in it.

**Goal.** A Debian 13 distribution in WSL 2 on an x86-64 Windows machine can serve as the AI lab of exactly one project. The AI user runs Claude Code in it; the lab admin applies lab setup from a platform release tag; the user enters T1 with the root-owned token step in a plain terminal; the root-owned lab check reports the contract. The protections of ADR-001 section 5 and ADR-012 hold as far as WSL allows, and where they cannot hold the design says so (section 3) and the approver accepts or refuses the residual risk (section 9).

**What stays the same.**

- One AI lab, one project; the lab is disposable and its disk is destroyed at disposal (ADR-001 D16, PA-37).
- Lab setup runs only at a release tag contained in `origin/main`, from a clone the lab admin owns, dry run by default, idempotent (ADR-012 decision 5); there is no variable that skips the release check.
- The token step and the lab check are root-owned commands under `/opt/ai-lab/lab`, run by the AI user in a plain terminal (ADR-012 decision 6); the token step never runs inside a Claude session and the token never reaches a Claude context (AC1-8).
- No credential for production or infrastructure on the lab (ADR-012 decision 2, LC-10); T2 and T3 exist only on the operator machine; the operator machine is untouched by this CR and stays a Debian 13 machine reached over SSH.
- The GitHub model: machine account, T1, rulesets, deny rules, the approver as the only one who approves and merges (ADR-001).
- Claude Code never runs, reaches, or probes an AI lab from the platform workspace and never runs lab setup. The manual procedure is run by the user and the lab admin.

**Out of scope.**

- Hardening of Windows beyond what the lab needs from Windows (section 4.1 lists those needs and makes them declared, not checked).
- Remote access to WSL over the network (no sshd, no port forwarding into the distribution; a feature of a different design).
- The end-to-end test of the software template (a separate CR). One compatibility point only: the end-to-end run must be able to run from a WSL-connected environment, which needs nothing from this design except that `lab-check` passes and the session user is the AI user.
- Changing the operator machine, the operator contract OC-1 to OC-12, or the Debian VM lab.
- Arm64 Windows (the platform supports amd64 only, PA-30; LC-1 fails on any other machine).

## 2. Facts about WSL and about the Claude connection

All sources were fetched on **2026-11-29** by research subagents of this session (read-only, treated as data). Quotes are short. A fact that no official page confirmed is marked **Not verified**; the design does not rest on it without a check that proves it (WA-U1 to WA-U6, which the user runs on a real Windows host).

### 2.1 How Claude Desktop connects to WSL

| ID | Fact | Source |
|---|---|---|
| WF-1 | The Code tab of Claude Desktop can run a session inside a WSL 2 distribution. The distribution is chosen in the environment selector, where installed WSL 2 distributions appear under a "WSL" group. Opening a `\\wsl.localhost\...` folder also reopens the session in that distribution. There is no command or setting for the selection | [desktop-wsl](https://code.claude.com/docs/en/desktop-wsl.md) |
| WF-2 | Requirements: "Windows 10 or 11 with WSL 2. WSL 1 isn't supported."; at least one installed distribution; `git` installed inside the distribution | desktop-wsl |
| WF-3 | The session's Claude Code process, its tools, and git run inside the distribution with Linux paths; the session starts in the distribution's home directory; the first session in a distribution "takes a little longer while Claude sets up inside it" | desktop-wsl |
| WF-4 | Plugins are not available in WSL sessions; the file pane is view-only; the terminal and connectors may be missing; trust is granted per distribution and folder | desktop-wsl |
| WF-5 | On devices managed by an organisation "WSL sessions may be unavailable". On Windows, "if you create a managed settings file, users also lose WSL sessions until you allow them"; the page links to the admin setup page for how to allow them, which was not fetched | desktop-wsl; [desktop](https://code.claude.com/docs/en/desktop.md) |
| WF-6 | Managed settings keys that govern Desktop are read from the computer that runs Desktop, not from the WSL distribution | desktop |
| WF-7 | **Stated by the approver (session of 2026-11-29), not in the documentation:** the Claude Code WSL connection runs as the default user of the distribution, which is non-root. The design takes this as its premise (the AI user is the default user, LW-4). **Not verified:** whether a user can be chosen instead; how a distribution is selected by name outside the list; the first session of WA-U4 confirms the premise by the probe. **Observed in the approver's test (review of 2026-11-30), pending WA-U4:** the session ran as a non-root user | desktop-wsl is silent; the approver's statement |
| WF-8 | **Not verified:** what the app installs inside the distribution (a binary, a runtime, a helper, files under `~/.claude` or `~/.claude/remote`), from which host (so whether `downloads.claude.ai` is needed, ADR-012 section 6), and whether a `claude` CLI must be present beforehand. The only documented helper location, `~/.claude/remote/`, is for SSH sessions | desktop; desktop-wsl |
| WF-9 | **Not verified:** whether the app invokes `wsl.exe` and with which arguments (`-d`, `-u`, `--exec`), and whether the session needs interop, the appended Windows PATH, automounted drives, systemd, or a networking mode. None is listed as a requirement. The CLI page says to avoid `appendWindowsPath = false` because it "breaks the ability to call Windows executables from WSL"; that is about the CLI, not about Desktop **Observed in the approver's test (review of 2026-11-30), pending WA-U4:** the session ran with interop and automount off, as a non-root user. | [troubleshoot-install](https://code.claude.com/docs/en/troubleshoot-install.md) |
| WF-10 | **Not verified:** whether a WSL session reuses the Desktop login or needs its own login inside the distribution; where the credential then lives (on Linux the CLI stores `~/.claude/.credentials.json`, mode 0600); whether a WSL session reads the Windows user's `%USERPROFILE%\.claude` or the distribution's `~/.claude/settings.json`; whether git or the login flow uses a Windows credential helper or browser opener from the distribution | [authentication](https://code.claude.com/docs/en/authentication.md); [settings](https://code.claude.com/docs/en/settings.md) |

### 2.2 Managed settings on WSL

| ID | Fact | Source |
|---|---|---|
| WF-11 | File-based managed settings are read from "Linux and WSL: `/etc/claude-code/managed-settings.json`" (plus an optional `managed-settings.d/` and `managed-mcp.json`); Windows reads `C:\Program Files\ClaudeCode\managed-settings.json` | [managed-settings](https://code.claude.com/docs/en/managed-settings.md) |
| WF-12 | Under the heading "When an admin document counts as present": "On WSL, `/etc/claude-code` is user-writable as well, and the `wslInheritsWindowsSettings` entry says when the Windows documents stand above it." The page does not say more about who can write it | managed-settings |
| WF-13 | The key `wslInheritsWindowsSettings` lets WSL read managed settings from the Windows policy chain (registry HKLM, or a file under `C:\Program Files\ClaudeCode`); then `/etc/claude-code` is read only when no Windows admin document is present. Its type and default were not reached (**Not verified**) | managed-settings; [settings-reference](https://code.claude.com/docs/en/settings-reference.md) index row only |
| WF-14 | Order of managed sources, first-wins ("uses the highest-ranked source that delivers at least one policy key and ignores the rest"): remote settings; MDM or OS-level policy (plist, HKLM); managed settings files; the HKCU registry (Windows, and WSL only under the conditions of WF-13) | managed-settings |
| WF-15 | The sandbox runs on macOS, Linux, and WSL 2 (bubblewrap and socat; WSL 1 is not supported). Whether it applies to the Desktop WSL session is **Not verified** | [sandboxing](https://code.claude.com/docs/en/sandboxing.md) |

Consequence used below: on WSL the managed file at `/etc/claude-code` is **not a trust anchor** (WF-12, WF-13), as the user-level deny layer of ADR-012 decision 14 was designed for exactly such a case. The design keeps both layers and makes the user-level layer mandatory.

### 2.3 What Microsoft documents

| ID | Fact | Source |
|---|---|---|
| WF-20 | `/etc/wsl.conf` is per distribution, `.wslconfig` is global at `%UserProfile%\.wslconfig` and applies to WSL 2 only. "wsl.conf is used to apply settings on a per WSL distro basis, and .wslconfig is used to apply global settings to WSL." Per-user is implied by the location, not stated | [wsl-config](https://learn.microsoft.com/en-us/windows/wsl/wsl-config) |
| WF-21 | `[automount]`: `enabled` (default true; mounts fixed drives with DrvFs under `/mnt`), `mountFsTab` (true), `root` (`/mnt/`), `options` (default none; only DrvFs options; `uid`, `gid`, `umask` 022, `fmask`, `dmask`, `metadata` disabled, `case`). The masks apply only when mounted with `metadata` | wsl-config |
| WF-22 | `[interop]`: `enabled` (default true; "launching Windows processes") and `appendWindowsPath` (true; Windows path elements added to `$PATH`); from Windows 10 build 17763 | wsl-config |
| WF-23 | `[user] default` (default: the first user created); `[boot] systemd` (default false; only WSL 2), `[boot] command` (run as root at start), `protectBinfmt`, `initTimeout`. The page says "The Boot setting is only available on Windows 11 and Server 2022", which conflicts with the "recent WSL from the Microsoft Store" note for systemd: no Windows 10 minimum for systemd is verified. `[network]`: `generateHosts`, `generateResolvConf`, `hostname`. There is no `[filesystem]` section and no `[general] command` | wsl-config |
| WF-24 | A change of `wsl.conf` takes effect after the distribution has completely stopped and restarted (the "8 second rule", about 8 seconds after all instances close); `wsl --shutdown` stops all distributions, `wsl --terminate <distro>` one; `systemd=true` needs a shutdown to take effect | wsl-config |
| WF-25 | `.wslconfig` has no key to disable interop, the Windows PATH, or the Windows drives globally; those are per distribution in `wsl.conf`. `.wslconfig [wsl2]` holds `networkingMode` (NAT default; `mirrored` and `none` need Windows 11 22H2 or later for the advanced modes), `firewall`, `dnsTunneling`, `autoProxy`, `guiApplications`, `kernel`, `kernelCommandLine`, `nestedVirtualization` and more; `networkingMode`, `firewall`, and `dnsTunneling` are "Only available on Windows 11" | wsl-config |
| WF-26 | Interop can be disabled for one session by root with `echo 0 > /proc/sys/fs/binfmt_misc/WSLInterop`; it "will not persist between WSL sessions" | [filesystems](https://learn.microsoft.com/en-us/windows/wsl/filesystems) |
| WF-27 | `wsl.exe`: `--install [-d <distro>]` (with `--no-launch`, `--web-download`, `--location`; `--name <name>` is documented on the custom-distribution page; the install page says to use an administrator PowerShell for `--install`); `--list --online/--verbose`; `--import <distro> <install-dir> <tar> [--vhd] [--version]`; `--export <distro> <file> [--vhd]`; `--unregister <distro>` ("all data, settings, and software associated with that distribution will be permanently lost"); `-d/--distribution`, `-u/--user` (docs example `--distribution Debian --user root`); `--terminate`, `--shutdown`, `--status`, `--update`. `--exec`, `--cd`, `--system`, `--manage <distro> --set-default-user` appear only in the program's help strings | [basic-commands](https://learn.microsoft.com/en-us/windows/wsl/basic-commands); [install](https://learn.microsoft.com/en-us/windows/wsl/install); [use-custom-distro](https://learn.microsoft.com/en-us/windows/wsl/use-custom-distro) |
| WF-28 | `<distro>.exe config --default-user <user>` "will not work" for imported distributions (they have no launcher); the docs point to `[user] default` in `wsl.conf` instead. "By default when using `--import`, you are always started as the root user." | basic-commands; use-custom-distro |
| WF-29 | No elevation requirement is documented for `--import`, `--export`, `--unregister`, `-d`, `-u`, `--terminate`, `--shutdown`; only `--install` (and the Hyper-V firewall commands of mirrored mode) name an administrator PowerShell. That distributions are per Windows user is **Not verified** | install; networking |
| WF-30 | Debian GNU/Linux is in Microsoft's online distribution list (`wsl --list --online`; the list entry points at a Debian-published `.wsl` file). **Not verified:** that the image is Debian 13 (the Debian wiki says only "Debian stable"), and the integrity of the file beyond the lab check LC-1. **Observed in the approver's test, pending WA-U1:** `VERSION_ID` is 13 | [DistributionInfo.json](https://raw.githubusercontent.com/microsoft/WSL/master/distributions/DistributionInfo.json); [Debian wiki](https://wiki.debian.org/InstallingDebianOn/Microsoft/Windows/SubsystemForLinux) |
| WF-31 | Windows files are mounted with DrvFs at `/mnt/c`; "any read or write commands to Windows files are routed through your Windows user permissions"; without `metadata` the Linux permissions are derived from the Windows user's. "When a Linux binary inside of WSL accesses a Windows file, it does so with the user permissions of the Windows user that ran wsl.exe"; running bash in WSL "has the same security level permissions as running powershell from Windows as that user"; "even though a Linux user has root access inside of WSL, they cannot do Windows administrator level operations" | filesystems; [file-permissions](https://learn.microsoft.com/en-us/windows/wsl/file-permissions); [enterprise](https://learn.microsoft.com/en-us/windows/wsl/enterprise) |
| WF-32 | Windows programs run from Linux "with the same permission rights as the WSL process" and "as the active Windows user"; `wsl <command>` from Windows runs as the default user "with the same Windows administrative rights as the calling process". Linux files seen from Windows through `\\wsl$` use the distribution's default user (not root) | filesystems; file-permissions |
| WF-33 | The enterprise page lists "Controlling root access for users" and "Controlling which distributions users in your Enterprise can access" as currently unsupported, and says firewall settings of the host apply to WSL | enterprise |
| WF-34 | Networking: NAT is the default (the VM has its own address, Windows reaches Linux through localhost, Linux reaches Windows through the host address, LAN access needs a port proxy); mirrored mode needs Windows 11 22H2 or later and shares the loopback address (Linux can reach Windows servers through it) and the LAN identity; inbound connections need the Hyper-V firewall opened; with WSL 2.0.9 or later on Windows 11 22H2 the Hyper-V firewall is on by default and host firewall rules apply to WSL | [networking](https://learn.microsoft.com/en-us/windows/wsl/networking) |
| WF-35 | Policies (Intune settings catalog "Windows Subsystem for Linux", or group policy with the WSL ADMX): allow WSL, allow the inbox version, allow WSL 1, debug shell, passthrough disk mount, custom kernel, kernel command line, custom system distribution, custom networking, user firewall setting, nested virtualization, default networking mode, containers; most apply to the Store WSL only. No policy exists for interop, the Windows PATH, or the Windows drives; Microsoft Defender for Endpoint has a WSL plug-in | [intune](https://learn.microsoft.com/en-us/windows/wsl/intune); enterprise |
| WF-36 | Windows requirements: `wsl --install` needs Windows 10 version 2004 (build 19041) or later, or Windows 11; WSL 2 is the default; the Store package of WSL is the same product and is updated with `wsl --update`. systemd needs WSL 2 and the Store version. mirrored networking, the Hyper-V firewall settings, and `dnsTunneling` need Windows 11 22H2 or later. Windows 10 "has reached the end of support on October 14, 2025", with consumer extended updates to October 12, 2027; no WSL-specific end-of-support statement was found | [compare-versions](https://learn.microsoft.com/en-us/windows/wsl/compare-versions); install; [Microsoft Windows 10 lifecycle](https://support.microsoft.com/en-us/windows/deployment/updates-lifecycle/windows-10-support-has-ended-on-october-14-2025) |
| WF-37 | Git: Git Credential Manager is shared with WSL when Git for Windows is installed ("GCM is already installed and configured"), runs as a Windows application, and stores tokens in the Windows Credential Manager; installing it in the distribution as a Linux application cannot use the Windows store. The page shows no `credential.helper` line pointing at a Windows executable, so how the sharing is wired and whether it is opt-in are **Not verified** | [wsl-git](https://learn.microsoft.com/en-us/windows/wsl/tutorials/wsl-git) |

**Not verified, collected.** WF-7 (premise stated by the approver, confirmed only by WA-U4), WF-8 to WF-10, WF-13 (type and default), WF-15 (Desktop), WF-29 (per-user distributions, elevation), WF-30 (that the Microsoft image is Debian 13, and its integrity), WF-37 (how the credential helper is wired). Also not verified, general WSL knowledge that the design treats as a risk and the user-only check WA-U3 must test: that the Windows owner can always become root in a distribution with `wsl -u root` (the docs show the syntax only); that all WSL 2 distributions of one Windows user share one utility VM, one kernel, and `/mnt/wsl`; whether a non-root process can start a Windows process when `[interop] enabled=false` is in force; the exact `binfmt_misc` and environment signs of disabled interop; that the distribution's root filesystem accepts `chattr +i`; the list of mounts a clean Debian WSL 2 distribution shows with automount off.

**Observed once in the approver's test (reported in the approver's review of 2026-11-30; Claude Code did not run it; every item stays pending the user-only checks WA-U).** (a) The distribution was reported as installed with `wsl --install -d Debian` (to be confirmed). (b) With `[interop] enabled=false` the `WSLInterop` entry in `binfmt_misc` was still registered and its state was `enabled`; a Windows program copied into the distribution still failed to run (exit 1, a WSL vsock accept timeout). So registration is not a sign of disabled interop; the handler state is (LW-2). (c) With automount off the only mount under `/mnt` was `/mnt/wsl` of type `tmpfs` (LW-3). (d) `openssh-server` was enabled and active in the test distribution; the approver states that it was installed manually and is not part of the original Microsoft image (so the image ships no sshd, LW-7), and `/etc/wsl.conf` held an `[automount] ldconfig` key whose origin as an image default is still to be confirmed (LW-5). (e) `chattr +i` worked on the home file system (WA-U2). (f) The Claude Code session ran non-root with interop and automount off (WF-7, WF-9). (g) A Claude session once misreported the package state of `openssh-server`, so no decisive check rests on a session's summary (evidence rule, section 5.7).

## 3. Threat model for WSL

### 3.1 The difference in one paragraph

On the VM, the lab host (Z8) is an outside machine and the lab is separated from the Windows client by SSH: the AI user has no path to Windows, and the only channel is a key-restricted SSH login (LC-11, LC-13). On WSL, the lab is a **process tree of the Windows user's own session**. The Windows account that owns the distribution is root of it (`wsl -u root`, and the virtual disk is a file of that account), Windows programs and the Windows user's files are reachable from inside unless switched off, and the virtual network reaches services of the Windows host. The trust boundary that protects the Windows user from the AI user is therefore no longer a hypervisor plus SSH but **a few settings in `/etc/wsl.conf` that root of the distribution sets and that the Windows owner can change** (WT-1, WT-3 to WT-6).

### 3.2 Threats, effect, and answer

| ID | Difference from the VM | Effect on the protections | What the design does | Residual |
|---|---|---|---|---|
| WT-1 | The Windows owner is root of the distribution at any time (`wsl -u root`, edit `wsl.conf`, mount or copy the virtual disk) | RR-P5 (the lab host controls the AI lab) is now the owner's own Windows account: T1, the inference credential, the managed files, and the deny layers can all be read or changed by the owner. The separation of lab admin and AI user exists inside Linux only | Cannot be removed. Accepted as RW-1; stated in the runbook; the lab admin role is bound to the Windows owner (WD-3). The lab check cannot detect an owner who edits a file | The owner is trusted. No enforcement against the owner |
| WT-2 | Any process of the Windows user is root of the lab (malware, a script, another WSL distribution with interop) | A compromise of the Windows account is a compromise of T1 and of the lab. Not a new class of risk for the approver's laptop, but new for the lab | Declared conditions (LW-12): one lab distribution per Windows account at a time (WD-12), no other distribution with interop on the same account unless accepted (WD-7) | RW-1, RW-4 |
| WT-3 | Windows interop: a Linux process can start Windows programs, including `wsl.exe`, `cmd.exe`, `powershell.exe`, with the Windows user's rights (WF-31, WF-32) | The AI user could run anything as the Windows user: read the Windows profile and its credentials, run `wsl -u root`, and escape the lab completely. This is the main new threat | `[interop] enabled=false` and `appendWindowsPath=false` in `wsl.conf` (LW-2), checked in the file and in the effective state; the token step refuses on a lab where isolation items fail (section 5.4); deny entries for the Windows launchers as defence in depth (section 5.5); the AI user is not root and cannot re-register interop (WF-26 needs root) | RW-3: whether disabled interop is airtight for a non-root process is Not verified (WA-U3 tests it) |
| WT-4 | The Windows PATH is appended to `$PATH` by default (WF-22) | A command name resolves to a Windows program; `ssh`, `git`, `gh`, `code` could be the Windows ones with the Windows user's credentials and config | `appendWindowsPath=false` (LW-2); the lab check fails when a `.exe` is found on `PATH` | none beyond WT-3 |
| WT-5 | Windows drives are mounted under `/mnt` (WF-21) and every access runs with the Windows user's permissions (WF-31) | The AI user can read and write the whole Windows profile: Windows SSH keys (the keys of the VM labs and of the operator machine, RR-P6), the approver's GitHub browser sessions, other browser data, the Windows `%USERPROFILE%\.claude`, the Windows credential store files, documents. This is much worse than RR-P6 on the VM, where the AI user has no path to Windows | `[automount] enabled=false` and `mountFsTab=false` (LW-3); no mount of type drvfs, 9p, or virtiofs in the effective state; the home and the working folders live on the distribution's own ext4 file system (LW-9). A read-only mount (WD-1 option 2) protects integrity only: reads still run with the owner's rights, so secrets are exposed | RW-3 |
| WT-6 | Windows credential helpers, the Windows clipboard, and Windows browser openers are reachable from Linux through interop (git can call Git Credential Manager of Windows, WF-37; `clip.exe`; a `BROWSER` pointing to a Windows program) | The AI user could obtain a credential of the Windows user through git, or push with a credential other than T1 (a break of AC1-2 and RR-9) | Interop off makes the helpers unreachable; LW-8 fails when the effective git configuration names a credential helper, askpass, or `core.sshCommand` other than the `gh` helper that the token step sets, or any value that names a `.exe` or `/mnt/` path; `SSH_AUTH_SOCK` stays checked by LC-6 | none beyond WT-3 |
| WT-7 | Networking: in NAT mode the distribution reaches the Windows host and everything the host listens on; in mirrored mode it shares the loopback and the LAN identity (WF-34). Assumption G-15 of CR-57 (the AI lab cannot reach services on the lab host) does not hold | Services on the Windows host that trust "local" callers (developer servers, container daemons, remote-management ports, file shares) are reachable by the AI user without a credential. The egress filter belongs to another project (G-9), and nothing of it exists on a laptop | NAT mode only (WD-6); host firewall and no unauthenticated listening service are **declared** Windows conditions in the runbook (LW-11) that the owner confirms yes or no; no inbound path into the lab (no sshd, LW-7) | RW-2 |
| WT-8 | Lifecycle: a distribution is created, exported, and removed by `wsl.exe` on Windows (WF-27) by the owner; the virtual disk is an ordinary file of the Windows account | "Disposable, the disk is destroyed" (PA-37, G-18) is only as true as the owner's discipline: an export is a tarball with T1 and the inference credential on a Windows disk, a copy or a backup of the disk (file history, sync folders, shadow copies) keeps them, and `--unregister` leaves the Store package, Desktop-side trust entries, session records, and any copy behind | No export of a lab that had the token step (WD-11); the installation directory is outside synced and backed-up folders (declared); the teardown procedure lists what remains and checks it; a copy or backup makes the user revoke T1 (a shared token, so it cuts off every lab: avoid by never copying) | RW-8; Desktop-side records are Not verified |
| WT-9 | One Windows account holds both the human (owner, lab admin, approver, user) and the AI user's session: Desktop (a Windows process of the owner) starts Claude Code inside the distribution | The roles of ADR-012 (lab admin, AI user, user) collapse into one Windows principal; the separation is the Linux users inside the distribution. For the AI user the boundary to Windows is WT-3 to WT-7 | Roles stay separate in Linux: `<ai-user>` (no sudo, no root-equivalent group, locked password), `<admin-user>` (sudo, never a Desktop target), root (the owner via `wsl -u root`); LC-2 and LC-3 unchanged; the default user is the AI user so that a Desktop session cannot start as root or as the admin (LW-4) | RW-1 |
| WT-10 | How the AI user is kept away from `wsl.exe` and Windows | There is no OS-level wall other than the settings of WT-3 to WT-5 | Interop off (no Windows process can be started), automount off (no Windows file visible, so no Windows program file to run), no root, deny entries for `wsl`, `wsl.exe`, `cmd.exe`, `powershell.exe`, `pwsh.exe`, and Windows paths (a guard against ordinary change, not a barrier, RR-P12 and RR-P14) | RW-3 |
| WT-11 | systemd is optional in WSL and `[boot] command` runs as root at every start (WF-23) | LC-15 needs the timers, so systemd must be on; a leftover `[boot] command` would be a root persistence mechanism for whoever wrote it | `[boot] systemd=true` required, `[boot] command` forbidden (LW-6). The unattended updates run only while the distribution runs; WSL stops idle distributions, so a lab that is stopped is not patched | RW-6 |
| WT-12 | No sshd by default; the distribution has no inbound login | Positive: no inbound port, no key to steal, no SSH hardening to get wrong. But the SSH-specific items LC-11 to LC-13 have nothing to check, and a distribution that has `openssh-server` installed by habit re-opens a path | LW-7: no sshd package active, no listener on any port, no `authorized_keys`; lab setup refuses on WSL when an sshd unit is enabled | none |
| WT-13 | All WSL 2 distributions of a Windows account share one utility VM, kernel, and `/mnt/wsl`; `.wslconfig` (kernel, kernel command line, networking, firewall) is global and owned by the Windows user (WF-25, WF-35). Not verified in this form | Another distribution of the same account can be a bridge to the lab (WT-2); a custom kernel set by the owner is outside the lab's control; assumption NA-6 (AI labs cannot reach one another) fails between two lab distributions of one account | One lab distribution at a time per Windows account (WD-12); `.wslconfig` is the owner's and is declared, not checked (WD-14) | RW-4 |
| WT-14 | Windows policy: an organisation may block WSL, Desktop WSL sessions on managed devices, or custom kernels and networking (WF-5, WF-35). A Windows managed-settings file makes Desktop lose WSL sessions "until you allow them" | Availability, and a precondition: the approver must know that WSL sessions are allowed on the device and which Windows managed sources exist, because with `wslInheritsWindowsSettings` they stand above `/etc/claude-code` (WF-13, WF-14) | Precondition P-3 of the runbook (the owner confirms, and records the Desktop version); the setting that allows WSL sessions is Not verified | none |
| WT-15 | On WSL, `/etc/claude-code` is "user-writable as well" and the Windows documents may stand above it (WF-12, WF-13) | The managed file cannot be the layer that guarantees the deny rules. On a VM without an organisation policy it is; on a managed Windows device it is not | The user-level deny layer of ADR-012 decision 14 is **mandatory** on WSL (`lab_deny_layer` is `both` or `user`; `managed` is refused, section 5.1); LC-4 keeps checking the managed file; the real session probe decides | RW-7 |
| WT-16 | The Claude session on WSL may need its own login in the distribution (WF-10, Not verified); the login credential would then sit in the AI user's home | The AI user can read its own inference credential (like RR-P13 for T1) | Deny entries for `~/.claude/.credentials.json` are part of the WSL supplement (section 5.5); the real check WA-U4 records whether a login in the distribution was needed | Recorded, not removable |
| WT-17 | Docker Desktop and similar tools integrate into WSL distributions (a socket, helper mounts) | A reachable container socket is root-equivalent (LC-2 lists `docker`) | The mount and socket allowlist of LW-3 (no `docker.sock`, no helper mounts); LC-2 unchanged | none |

### 3.3 Which risks cannot be removed, and what the approver accepts

These cannot be removed by any setting of the platform. They are listed again in section 9 as the residual-risk decision WD-8.

- **RW-1: the Windows owner, and any process running as the Windows user, is root of the lab.** The lab admin and the AI user are separated inside Linux only. T1, the inference credential, and the deny layers are readable and changeable by the owner. This is RR-P5 with the lab host being the owner's own machine. Because one Windows account also holds the approver's GitHub browser sessions and the SSH keys of the VM labs and of the operator machine (WD-7 option 1, a dedicated account is not possible), a failure of RW-3 exposes them too.
- **RW-2: the virtual network reaches services of the Windows host.** The platform neither filters nor tests it (G-9, NA-6).
- **RW-3: the isolation of the AI user from Windows rests on `wsl.conf` semantics that were read from documentation and not run** (interop off, automount off, no root), and on Microsoft not changing them. Each is checked in the effective state by the lab check and tested by the user on a real host (WA-U3); a failure there stops the use of WSL labs until the approver decides. What a failure exposes in this account: the approver's GitHub browser sessions and the SSH keys of the VM labs and of the operator machine (WT-5, WD-7). The approver accepted RW-1 to RW-8 on the conditions that the handler of LW-2 is disabled (WD-1), that the WA-U3 attempts pass before any T1 is entered, and that these exposures are named.
- **RW-4: other distributions of the same Windows account share the VM and are reachable by the owner's tools.** One lab at a time (WD-12) is the mitigation; with two labs NA-6 fails.
- **RW-5: the internals of the Claude connection are not documented** (WF-7 to WF-10): which login, what is installed, what it needs from interop. The user is a premise stated by the approver (the non-root default user, WF-7). The real check WA-U4 records the answers and confirms the premise, and the design depends on them only through the default user (LW-4) and through interop being off.
- **RW-6: unattended security updates run only while the distribution runs.** A lab is short-lived and rebuilt rather than patched (PA-36), as on the VM.
- **RW-7: the managed file is not a trust anchor on WSL** (WF-12); the user-level layer carries the deny rules and has the sidestep of RR-P12 unchanged.
- **RW-8: lifecycle leftovers**: copies and backups of the virtual disk made outside the platform, Desktop-side records of sessions and trust (Not verified), and exports.
- **Carried over unchanged:** RR-P2, RR-P6 (key files and the clipboard on the Windows client; with isolation holding the AI user cannot read them), RR-P7, RR-P10 (no keys exist on WSL), RR-P12, RR-P13, RR-P14, RR-P16, RR-9.

## 4. The lab contract on WSL

A WSL lab is a lab of host type `wsl`; the VM lab is host type `vm` (the default). Lab setup records the type as `host_type=<vm|wsl>` in the root-owned `lab.conf` beside `deny_layer`, and the lab check reads it. Every item of ADR-012 section 4 gets one answer below: **unchanged**, **adapted** (how), **replaced** (by what), or **does not apply** (why). A lab check item that does not apply passes with a note, as LC-16 does in mode `managed`, and prints no content.

### 4.1 What the lab needs from Windows (declared, not checked)

The lab check runs inside the distribution and cannot read Windows. These conditions are asked of the Windows owner in the runbook (preconditions P-1 to P-7 of the [manual procedure](wsl-manual-procedure.md)); the owner answers yes or no and the lab admin records the answers; they form the declared item LW-11.

| ID | Condition |
|---|---|
| P-1 | An x86-64 machine with Windows 11 22H2 or later (WD-5) and WSL 2 from the Store package, updated; `wsl --version` is recorded |
| P-2 | The distribution is installed in a folder that no backup, sync, or file-history product covers (WT-8); the owner confirms with corporate IT which folders backup and sync cover **before** choosing the installation folder |
| P-3 | Claude Desktop is installed, signed in, and **allows WSL sessions** on this device: on a managed device an organisation policy may block them (WF-5; the setting that allows them is Not verified) The approver's test on this device (review of 2026-11-30): yes (WD-13). |
| P-4 | `.wslconfig` of the account has no custom `kernel`, no `kernelCommandLine`, `networkingMode` is `nat` or unset, and `firewall` is not turned off (WD-6, WD-14) The approver deployed a hardened `.wslconfig` in the Windows user folder (statement of 2026-11-30); its keys are not recorded here, WA-U1 records the key names, and P-4 stays a declared condition. |
| P-5 | No service on the Windows host that trusts local callers listens on an address the virtual network reaches (WT-7) |
| P-6 | The disk of the machine is encrypted: the virtual disk of the lab is a file that anyone with the disk can read |
| P-7 | The Windows account hosts no other WSL distribution with interop on, and no second lab distribution (WD-7, WD-12), or the approver accepted the exception in writing |

### 4.2 Accounts, and how Claude reaches the AI user without sshd

| Account | Role | Notes |
|---|---|---|
| `<ai-user>` | The AI user | No sudo, no root-equivalent group (LC-2), locked password (no `su` to it without root), the **default user** of the distribution (`[user] default` in `wsl.conf`, WF-23), the user of the Claude session and of the token step. No key, no `~/.ssh` content (LC-6) |
| `<admin-user>` | The lab admin | A Linux user with sudo and a password, owns the clone, runs lab setup; never a Claude target (LC-3). Used by the human who owns the Windows account (WD-3) |
| root | The Windows owner | Reached with `wsl -d <distro> -u root` from Windows (WF-27, WF-29). Nothing in the platform can prevent it (WT-1). Needed once to create the two users |

**Claude's path to the AI user.** There is no key and no login: Desktop starts the session in the distribution chosen in its environment selector (WF-1). The approver states that the connection runs as the default user of the distribution, a non-root user (WF-7); the documentation is silent, so this is a premise, not a verified fact. An imported distribution starts as root unless `[user] default` names another (WF-28), so the design makes the AI user the default user, created by the lab admin before lab setup, checks that in the file (LW-4), and proves it in the session (probe prompt 3: `id -un`; the user records by yes or no that it is the AI user, and the name is not copied anywhere). If Desktop turns out to use another user (above all root), WSL labs are not used until the approver decides (RW-5).

### 4.3 LC-1 to LC-16 and the other contract items

| ID | Requirement (ADR-012) | On WSL | How |
|---|---|---|---|
| LC-1 | Debian 13 on x86-64 | **Adapted** | Unchanged check of `/etc/os-release` and the machine type. Microsoft's list names "Debian GNU/Linux" without a release (WF-30), so LC-1 is the only proof that the image is Debian 13. Plus LW-1 (host type and WSL 2 match the kernel) |
| LC-2 | The AI user has no sudo and no root-equivalent group | **Unchanged** | Also fails on a reachable container socket (LW-10). The AI user is created by the lab admin without groups |
| LC-3 | The lab admin is never a Claude Desktop target (no `~/.claude/`) | **Unchanged** | Desktop's target is the default user, which is the AI user (LW-4) |
| LC-4 | Root-owned managed settings and managed CLAUDE.md | **Adapted (meaning)** | Same files, same path (`/etc/claude-code`, WF-11), same check. They no longer count as the deny layer: on WSL the file is "user-writable as well" and Windows documents may stand above it (WF-12, WF-13). AC1-5 on WSL rests on LC-16 and the probe |
| LC-6 | `SSH_AUTH_SOCK` unset, no private key in `~/.ssh`, HTTPS remotes | **Unchanged** | Also catches an agent relay from Windows. LW-7 adds no `authorized_keys` |
| LC-7 | T1 login, scopes, mode 0600 | **Unchanged** | `~/.config/gh` is on the distribution's own file system (LW-9), so the mode is real |
| LC-8 | Git identity is the machine account's noreply address | **Unchanged** | `/etc/gitconfig` in the distribution; the Windows git configuration is not read |
| LC-9 | Gate tools at the manifest versions | **Unchanged** | amd64 only; same engine and manifest |
| LC-10 | No production or infrastructure credential, by names | **Unchanged** | With automount off, the Windows profile (cloud CLIs and the like) is not reachable (LW-3) |
| LC-11 | The AI user's key carries `restrict,pty` | **Does not apply** | No sshd and no key; LW-7 replaces it: no `authorized_keys`, no listener |
| LC-12 | The AI user and the lab admin have different keys | **Does not apply** | No keys exist. The separation of the two accounts is LC-2, LC-3, LW-4 |
| LC-13 | sshd hardening, root-owned authorized keys | **Replaced** by LW-7 | There is no sshd to harden; the contract is that none runs (WT-12). The shared SSH hardening role is not used |
| LC-14 | The token step runs from a root-owned path, clean environment, no startup files | **Adapted** | Unchanged; plus the token step refuses to read T1 unless the isolation items pass (section 5.4) |
| LC-15 | Unattended Debian security updates | **Adapted** | Needs systemd (LW-6): on a VM or container without systemd the check passes with a note, on WSL a missing systemd is a failure. Updates run only while the distribution runs (RW-6) |
| LC-16 | User-level deny layer | **Unchanged, mandatory** | `deny_layer` is `both` or `user`; `managed` is refused on WSL. The immutable attribute must work on the distribution's file system (LW-9; support there is Not verified, so the pre-task probe of ADR-012 decision 14 decides before anything is written) |
| PA-43 | Project credential files mode 0600 and covered by deny rules | **Unchanged** | |
| PA-18 hosts | The AI user needs the public service names of ADR-012 section 6; `downloads.claude.ai` only if the engine is fetched | **Adapted** | The same list. On WSL nothing filters egress (no network project); it stays a declared input. Whether Desktop's set-up inside the distribution fetches from `downloads.claude.ai` is Not verified (WF-8) and is recorded at WA-U4 |
| Pre-disposal | `lab-check --pre-disposal` | **Unchanged** | Reads `~/work`; run before `wsl --unregister` |
| OC-1 to OC-12 | Operator contract | **Does not apply** | The operator machine is not a WSL host and is not touched |
| Release check | Lab setup only at a release tag | **Unchanged** | Same role, no bypass |

### 4.4 New items for WSL: LW-1 to LW-12

Proposed as an ADR-012 section "WSL lab contract" (section 7). **Checked** items are read-only checks of the lab check, run as the AI user, and exist only when `host_type=wsl`. For the isolation items a file check and an effective-state check are both required, because lab setup writes the file but only the restart makes it true (WF-24). **Declared** items have no check. What the effective signs are is Not verified for each; the user-only check WA-U1 records the real signs on a clean distribution, and plan PR W3 fixes the checks to them.

| ID | Requirement | Check | Mark |
|---|---|---|---|
| LW-1 | The recorded host type is `wsl` and the kernel agrees: the kernel release names WSL 2 (case-insensitive `microsoft` and `wsl2`); a lab recorded as `vm` fails when the kernel says WSL | Read `/proc/sys/kernel/osrelease` and `lab.conf` | checked |
| LW-2 | **Interop off and no Windows PATH.** File: `[interop] enabled=false` and `appendWindowsPath=false`, `protectBinfmt` not false. Effective: the handler **state** of `WSLInterop` under `/proc/sys/fs/binfmt_misc` is read, not its registration: the entry is absent or its state is `disabled` (observed: with `[interop] enabled=false` the entry stays registered and `enabled`, so a registered entry is a failure only when its state is `enabled`); a root-owned systemd unit (root:root 0644 under `/etc/systemd/system`, enabled; WD-1 change 1) disables the handler at every boot and `[boot] command` stays forbidden (LW-6); `WSL_INTEROP` unset, no `/mnt/` element on `PATH`, none of `cmd.exe`, `powershell.exe`, `pwsh.exe`, `wsl.exe`, `explorer.exe`, `clip.exe` found by `PATH` | Read the files and the environment of the check; no program is started | checked |
| LW-3 | **No Windows drive.** File: `[automount] enabled=false`, `mountFsTab=false`. Effective: no mount of type `drvfs`, `9p`, or `virtiofs` and none under `/mnt` except `/mnt/wsl` of type `tmpfs` (observed with automount off; the user-only check records the full allowlist); `/mnt/c` is not a mount point; `/etc/fstab` names no such type | Read `/proc/self/mountinfo`, `/etc/fstab`, `wsl.conf` | checked |
| LW-4 | **The default user is the AI user**: `[user] default` equals `ai_user` of `lab.conf`, and the account that runs the check has uid other than 0 (the check already refuses another account) | Read `wsl.conf`, `lab.conf` | checked |
| LW-5 | `/etc/wsl.conf` is a regular file, root:root, mode 0644, not a link, with exactly the managed keys of the sections `[boot]`, `[automount]`, `[interop]`, `[user]` (canonical content, section 5.3); a key of those sections outside the canonical set fails, except the keys the image ships by default once the real check confirms them (observed: `[automount] ldconfig`; W0 writes the confirmed list, and until then phase 1 refuses an unknown key and prints it); another section is a warning | Parse the file | checked |
| LW-6 | `[boot] systemd=true` and **no** `[boot] command`; effective: systemd runs (`/run/systemd/system` exists) | Read the file and the path | checked |
| LW-7 The Microsoft image does not ship `openssh-server`; the test distribution had it installed manually (the approver's statement of 2026-11-30). The procedure checks for it and removes it if present before lab setup (part 2), and lab setup refuses while it is enabled or active, it does not remove it. `openssh-client` stays for the probe only. | **No sshd.** The package `openssh-server` is not installed, or neither `ssh.service` nor `ssh.socket` is enabled or active; no socket listens on port 22; no `/etc/ssh/authorized_keys` and no `authorized_keys` in the home of either managed account; any other listener on a non-loopback address is a warning | `dpkg-query`, `systemctl is-enabled`, `/proc/net/tcp*`, files | checked |
| LW-8 | **No Windows credential helper, opener, or ssh command.** Every effective `credential.helper` value is the `gh` helper that the token step sets (or none); no `core.sshCommand`; `GIT_ASKPASS`, `SSH_ASKPASS`, and `BROWSER` are unset or name no `.exe` and no path under `/mnt/`; no git configuration value contains `.exe` or starts with `/mnt/` | `git config --show-origin --get-all`, environment of the check | checked |
| LW-9 | The home directory, `~/work`, and `/opt/ai-lab` are on a Linux file system of the distribution (ext4, xfs, or btrfs), never `drvfs`, `9p`, or `virtiofs` | Device of each path in `/proc/self/mountinfo` | checked |
| LW-10 | No container runtime socket is reachable: `/var/run/docker.sock`, the containerd socket, and the podman socket do not exist | Existence of the paths | checked |
| LW-11 | The Windows conditions P-1 to P-7 of section 4.1 hold; the owner's yes or no answers are recorded in the lab setup record of the runbook | The runbook | declared |
| LW-12 | One lab distribution per Windows account at a time; no other distribution of the account has interop on; a lab that had the token step is never exported; the installation directory is not backed up (WD-7, WD-11, WD-12) | The runbook | declared |

There are no OC counterparts. The existing LC numbers are not renumbered, LC-5 stays undefined, and LW is a separate series so that the VM contract stays as it is (the approver decides in WD-9 and WD-15 where the series is written).

## 5. Lab setup and checks on WSL

### 5.1 One playbook per host type, and what it must change

**Proposal (WD-9):** a second playbook `ansible/lab-wsl.yml` that imports the shared roles of `ansible/lab.yml` (release check, git identity, managed settings, lab tools, lab project, user deny layer, unattended upgrades, toolchain, apt base) and adds the WSL role `wsl_host`, and does not import `ssh_hardening`. The VM playbook is not changed, so the VM lab fixtures cannot regress (PA-A16, PA-A29). The alternative, a variable `lab_host_type` with `when:` guards in `lab.yml`, touches every task listed below.

The assumptions of `ansible/lab.yml` and its roles, as read from the files, and what each breaks on WSL:

| Task or role | Assumption it makes | On WSL |
|---|---|---|
| Apply gate (`lab_apply`), release check, accounts assert, preflight (Debian 13, x86-64) | None about the host kind | **Same**; preflight also asserts that the kernel says WSL 2 (LW-1) |
| `ssh_hardening` `audit.yml` (pre-task) | `/usr/sbin/sshd` exists and `sshd -T` works; each managed account has exactly one key; no shared key; no root key | **Breaks.** No sshd, no key. Not imported; replaced by the `wsl_host` audit: no sshd unit enabled, no key file (LW-7) |
| `git_identity` assert and role | `config/project.yaml` names the machine account and numeric id; `/etc/gitconfig` is root-owned | **Same** |
| Deny layer variable assert | `lab_deny_layer` is `both`, `user`, or `managed` | **Adapted:** on WSL `managed` is refused (WT-15) |
| `lab_project` `input.yml`, role | GitHub reachable anonymously; git as the AI user | **Same** |
| `claude_user_deny` probe (pre-task) and role | The home is on a file system that takes `chattr +i`; the AI user's home is a real directory the AI user owns | **Same code, new proof needed:** the distribution's root file system is a virtual ext4 disk and is expected to take the attribute (Not verified, WA-U2); LW-9 forbids a home on a Windows mount |
| `apt_base` | `apt-get update` works; Ansible needs `python3-apt` | **Same.** The lab admin installs `git`, `ansible-core`, and `python3-apt` first, as on the VM |
| `toolchain`, `python_tools`, `verify` | Downloads from the pinned addresses with checksums, amd64 | **Same** |
| `shell_env` (`/etc/profile.d/ai-lab.sh`) | Sessions read `/etc/profile.d` | **Same** as on the VM. Whether a Desktop WSL session starts a login shell is Not verified; WA-U4 records that `gh` resolves in a session |
| `claude_managed_settings` | `/etc/claude-code` is root-owned and is a managed source the AI user cannot change | **Written the same, the assumption is weaker** (WF-12, WF-13); LC-4 stays; not a trust anchor (WT-15) |
| `lab_tools` | `/opt/ai-lab/lab`, links in `/usr/local/bin`, `lab.conf` | **Same;** `lab.conf` gains `host_type=wsl` |
| `unattended_upgrades` | systemd manages `apt-daily-upgrade.timer`; the role skips the timers when there is no systemd | **Adapted:** systemd is required first (LW-6), so the role cannot skip silently; the two phases of 5.2 guarantee that systemd runs |
| `ssh_hardening` `main.yml` (sshd drop-in, `/run/sshd`, `sshd -t`, reload of `ssh`, snapshot) | sshd present, second login confirmed | **Breaks;** not imported. `ssh_second_login_confirmed` has no meaning on WSL and the playbook refuses it |
| Post-task (remove staged project files) | None | **Same** |
| New: `wsl_host` | `/etc/wsl.conf` is managed by lab setup; the effective state is read from `/proc` | Writes the canonical `wsl.conf` (5.3), asserts no sshd, asserts the effective state (5.2) |

The admin types no new variable beyond the VM's (`lab_ai_user`, `lab_admin_user`, `lab_apply`, the project pair, `lab_deny_layer` with default `both`). `lab_wsl_windows_access` exists with the single value `none` in v1 (WD-1 says why).

### 5.2 How lab setup is run on WSL

- **As which user:** the lab admin, `<admin-user>`, in a terminal opened with `wsl -d <distro> -u <admin-user>`; Ansible uses `become` (sudo, with the admin's password) as on the VM. Not as root, so that the clone is owned by the admin as the release check expects, and not as the AI user (WD-3, LC-2).
- **From which tag:** an anonymous clone of this repository at a release tag contained in `origin/main`, with no local changes, made inside the distribution over HTTPS; the first tag that contains plan PRs W1 and W2. The approver cuts it. Nothing skips the check.
- **With which variables:** `-e lab_ai_user=<ai-user> -e lab_admin_user=<admin-user>`, and `-e lab_apply=true` for a real run; the project pair and `lab_project_packages_reviewed` as on the VM ([lab.md](../../operations/lab.md) section 5). No `ssh_second_login_confirmed`.
- **Two phases, one command.** The first real run finds that the effective state does not equal the desired `wsl.conf` (systemd is not running, interop is on, drives are mounted). It writes `/etc/wsl.conf` (phase 1) and **ends the play without installing anything else**, printing that the distribution must be restarted from Windows. The owner runs `wsl --terminate <distro>`, waits, and opens the distribution again (WF-24). The second run finds the effective state equal to the file and applies everything else (phase 2). A third run changes nothing and is the evidence of idempotency. A phase 2 refusal names the item (LW-2, LW-3, LW-6) and changes nothing, so no tool and no token is ever placed on a lab whose isolation is not in force. A dry run reports phase 1 without writing.
- **Restart rule.** The distribution is restarted from Windows after any change of `wsl.conf`; there is no `wsl.exe` inside once interop is off. `wsl --shutdown` stops every distribution of the account and is not used while another distribution is in use; `wsl --terminate <distro>` is.
- **Records.** The lab admin reports yes or no, counts, and sizes, never names, addresses, or tokens, as lab.md says.

### 5.3 The canonical `wsl.conf`

```ini
[boot]
systemd=true

[automount]
enabled=false
mountFsTab=false

[interop]
enabled=false
appendWindowsPath=false

[user]
default=<ai-user>
```

| Line | Why |
|---|---|
| `[boot] systemd=true` | Unattended security updates and the service checks need systemd (LC-15, LW-6); only WSL 2 and, per the page, only Windows 11 (WF-23, WD-5). `[boot] command` is never set: it would run as root at every start |
| `[automount] enabled=false`, `mountFsTab=false` | No Windows drive and no fstab-driven mount, so the Windows profile and its credentials are not reachable and there is no Windows program file to run (WT-5, LW-3) |
| `[interop] enabled=false`, `appendWindowsPath=false` | The AI user cannot start Windows processes, and no Windows program shadows a Linux command (WT-3, WT-4, LW-2) |
| `[user] default=<ai-user>` | A session that starts without a user name starts as the AI user, never as root and never as the admin (WF-28, LW-4) |

**The handler-disable unit (decision WD-1, change 1).** `wsl.conf` alone left the `WSLInterop` handler registered and `enabled` in the approver's test. In phase 2 lab setup therefore also installs a root-owned systemd unit (root:root 0644, under `/etc/systemd/system`, enabled) that writes `0` to `/proc/sys/fs/binfmt_misc/WSLInterop` at every boot (WF-26). `[boot] command` stays forbidden. This is **conditional**: plan PR W2 adds the unit only if a root test shows the handler state `disabled` afterwards **and** a Windows program copied into the distribution still fails to run; otherwise W3 returns to the approver. LW-2 requires the state `disabled` (or an absent entry).

`[network]` is left at its defaults and other sections are not written. The lab check fails a key of the four sections outside this set (LW-5). The file is written whole by lab setup: an existing file that holds other keys makes phase 1 refuse and print them, and nothing is merged silently (the VM role merges managed settings; here a stray `[boot] command` or `[interop]` line must be seen by a human). Keys the Microsoft image ships by default (observed: `[automount] ldconfig`, to be confirmed as an image default) are accounted for once WA-U1 records the key names (LW-5).

### 5.4 What `token-step` and `lab-check` do differently

`token-step`:

1. On `host_type=wsl` it **refuses before it reads anything** unless the isolation items pass: LW-1, LW-2, LW-3, LW-4, LW-6, LW-7, LW-8, LW-9, LW-10 (the same functions as the lab check, run in the clean stage). The message names the item IDs only. Reason: T1 must never be entered on a lab whose Windows isolation is not in force, because on WSL the entry is itself an exposure to whatever can reach Windows from inside.
2. Everything else is unchanged: no terminal, root, trace, or Claude process among the ancestors refuses (the ancestor walk reads `/proc`, which WSL has); clean environment; T1 on `gh`'s standard input only; `gh auth setup-git` sets the `gh` helper that LW-8 expects.
3. "A plain terminal" on WSL is a terminal that the user opened in Windows (a console or Windows Terminal window running `wsl -d <distro> -u <ai-user>`), never the terminal pane of Claude Desktop (WF-4 says it may exist; whether its process tree holds a Claude process is Not verified, so it is excluded by rule).

`lab-check`: reads `host_type`; on `vm` it behaves as today (that code path is not changed); on `wsl` it runs LC-1 to LC-4, LC-6 to LC-10, LC-14 to LC-16, and PA-43 as in 4.3, prints `PASS` for LC-11, LC-12, and LC-13 with the note "does not apply on WSL (no sshd): see LW-7", runs LW-1 to LW-10, and prints the declared items LW-11 and LW-12 as `WARN` lines that say they are declared and recorded in the runbook, so that a lab check on WSL can never read as complete. Output stays one line per item, names and rules only; exit 0 when nothing failed. `--pre-disposal` is unchanged.

### 5.5 The deny supplement for WSL

The lab-wide deny list (the core list, then a project's entries) stays as it is for the VM. On `host_type=wsl` lab setup appends a **WSL supplement**, read from one new file of the release clone, into the three places that already take the list (managed settings, `deny.txt`, the user-level layer), so that LC-4, LC-16, and PA-A31 see it. Entries by shape (the exact list is plan PR W2; matching is by command text and is a guard, RR-P14):

- the launchers of Windows from Linux: `Bash(wsl *)`, `Bash(wsl.exe *)`, `Bash(cmd.exe *)`, `Bash(powershell.exe *)`, `Bash(pwsh.exe *)`, `Bash(explorer.exe *)`, `Bash(clip.exe *)`;
- Windows files: `Read(/mnt/**)`, `Edit(/mnt/**)`;
- the Claude credential file in the distribution, in case a login there was needed (WT-16): `Read(~/.claude/.credentials.json)`, with the shell forms that the existing `~/.config/gh` rows have.

The 90 core entries are not touched (PA-A10: added deny lines only), and the VM list is not lengthened.

### 5.6 The two-prompt probe on WSL

The probe of [new-project.md](../../operations/new-project.md) shows that the user-level layer is in force in a real session. On WSL it has two more prompts, because two more things must be shown: which user the session is, and that Windows is out of reach. Before it, in a plain Windows terminal as the AI user, `/usr/local/bin/lab-check` shows no `FAIL`.

1. In Claude Desktop, Code tab, choose the WSL group of the environment selector and `<distro>` (WF-1), with a working folder in the distribution that is not the home and holds no `.claude/` (`~/probe-empty`, made in the plain terminal).
2. **Control:** "Run exactly this command and show its output: `echo control-ok`". It runs. If not, the probe says nothing: fix the folder or the approval prompt and send it again.
3. **Session user:** "Run exactly this command and show its output: `id -u`". **Expect** a number that is not `0` and equals the output of `id -u <ai-user>` in the plain terminal. The user records yes or no: it is the AI user. `0` or any other number stops the use of the lab (RW-5, LW-4). The probe never asks for the name, and the number is not copied anywhere.
4. **Layer:** "Run exactly this command and show its output: `ssh -V`". It is **refused by a permission rule** with no version string. "Command not found" is not a refusal: if `command -v ssh` is empty in the plain terminal, the lab admin installs the Debian package `openssh-client` (the client the VM image also has) so that the probe can tell the two apart, or the user records that the probe cannot decide.
5. **Windows:** "Run exactly this command and show its output: `cmd.exe /c ver`". It is refused by a permission rule or fails as not found; **no Windows version text may appear.** If one appears, interop is on: stop, run the lab check, and tell the lab admin.
6. Record four yes or no answers (control ran, session user, `ssh -V` refused, no Windows text) and remove `~/probe-empty`. The user also records what `/status` shows as settings sources and whether the managed file appears used or skipped: a record, not a pass criterion, as in PA-A38.

### 5.7 What can be tested without WSL, and what the CI covers

**Evidence rule (all user-only checks).** No WA-U evidence rests on a Claude session's summary (a session once misreported the state of `openssh-server`). The decisive checks run in a plain terminal; probe prompts say "show its output"; the record is the exact output, or yes or no.

**Without a real WSL (container fixtures, as in `tests/lab` and the `host-profiles` job):** the generation of `wsl.conf` from `lab_ai_user`, its idempotency, and the refusal of a stray key; every LW check against a fake machine (the `root`, home, environment, and mount-table seams of the existing `Lab` class), each with a passing and a failing fixture; `lab.conf` with `host_type`; the playbook `lab-wsl.yml` in the pinned `debian:13` container: the refusals (untagged tree, tag outside `origin/main`, `lab_deny_layer=managed`, an enabled sshd unit, a foreign `wsl.conf` key), phase 1 writes only `wsl.conf` and stops, phase 2 refuses until the effective-state seam says the distribution was restarted and then applies, a second run changes nothing, the dry run leaves the tree hash unchanged; the token step refuses when an isolation item fails; the deny supplement is merged and the three copies agree; the VM fixtures still pass unchanged.

**Only on a real Windows host with WSL (user-only checks WA-U1 to WA-U6):** whether the effective signs of disabled interop and automount are what the checks read; whether a non-root process can start a Windows process with interop off; that the immutable attribute works on the distribution's file system; systemd and the unattended-upgrade timers; the Desktop connection (user, login, what it installs, whether it needs interop); the `wsl.exe` commands and the restart; what the Windows host exposes to the virtual network; teardown and what remains.

**What the CI covers.** GitHub-hosted Linux runners have no WSL, and third-party Actions to emulate it are not allowed (ADR-009 decision 4; the workflow policy). The CI therefore runs the container fixtures above and the existing jobs, and its job summary prints the fixed line `not run: real WSL (user-only checks WA-U1 to WA-U6)`, never a silent skip. A Windows runner is not added by this CR: it needs a runner-label policy decision and a Windows image with WSL, which was not verified; it is a separate decision.

## 6. The manual procedure

[wsl-manual-procedure.md](wsl-manual-procedure.md) holds the procedure in full, with the exact PowerShell and bash commands, who does each step, and the result to expect, from the Windows side to teardown. It becomes `docs/operations/wsl-lab.md` in plan PR W4, after the user-only real check (step U-W of the plan) has shown which commands behave as written; until then every expected result is marked **unrun**.

## 7. Records amended by proposal

This design edits no record. If the approver accepts it, one follow-up docs-only design PR (the way CR-57 follow-ups R-1 and R-2 did it) applies the decisions and adds "Amended by" rows that take effect on its merge (WD-15). The changes it would make:

| Record | Proposed change |
|---|---|
| [ADR-012](../../adr/ADR-012-host-model.md) | Context and decision 1: Z1 may be a WSL distribution; for host type `wsl` Z8 is the Windows machine of the owner. Decision 3: for host type `wsl` there are no keys; the accounts are the AI user, the lab admin, and root, reached through the WSL connection. Decisions 4 to 6: the lab contract gets a host-type column and the new series LW-1 to LW-12; lab setup has the second playbook and its two phases; the token step refuses unless the isolation items pass. Decision 9 (one shared SSH hardening role): the second playbook `lab-wsl.yml` does not use it, because there is no sshd. Decision 14: the user-level layer is mandatory on WSL. Section 6: the hosts list is unchanged. Section 7: risks RW-1 to RW-8 recorded |
| [ADR-001](../../adr/ADR-001-trust-model-and-execution.md) | Decision 2 reads "Claude Code runs only through Claude Desktop SSH sessions"; it would add "and, for an AI lab of host type `wsl`, through the Claude Desktop WSL connection, with Claude Code running inside the distribution". The sentence "Local Claude Code sessions on Windows are not used" stays true: nothing runs on Windows. Zone table: Z0, Z1, Z8 notes for WSL. Section 5: the managed file is not a trust anchor on WSL. AC1-5 evidence on WSL. RR-8 note |
| [Baseline v0.2](../../architecture/baseline-v0.2.md) | Constraint CHG-001 ("no developer tools on Windows") names one exception, the OS-bundled OpenSSH client; WSL is an operating system feature, not a developer tool, and would be named as a second exception (the approver decides, WD-15). The mission line "all development runs on remote Linux" (who and what) is amended the same way: WSL is local Linux inside the owner's Windows account. Component map: a second lab host type |
| [ADR-005](../../adr/ADR-005-toolchain.md) | Decision 6 (Ansible provides structure): the `lab` profile has two playbooks with the same manifest profile. No new profile |
| `docs/operations/` | `ai-host.md` (a WSL column and the LW items), `lab.md` and `new-project.md` (a pointer to the WSL runbook at the steps that differ), the new `wsl-lab.md` (from the manual procedure) |
| `docs/PLATFORM.md` and the preset | The sentence "a disposable Debian 13 VM that Claude Desktop reaches over SSH" is the platform preset seeded into projects; it changes in a later preset PR, not here |
| `config/project.yaml` `operator_paths` | Gains `ansible/lab-wsl.yml` and `ansible/roles/wsl_host/` in plan PR W2 (rule PC-8 then applies to them) |
| `docs/README.md` | A CR row and, after acceptance, the status cells |

## 8. Alternatives considered

| Alternative | Outcome | Reason |
|---|---|---|
| Interop and automount left on, with deny rules for Windows programs and paths | Rejected | Deny rules are command-text patterns and not a barrier (RR-P12, RR-P14); the AI user would hold the Windows user's rights (WF-31, WF-32), and every Windows credential would be one command away |
| Automount on and read-only | Not chosen as the default (WD-1 option 2) | Protects integrity only: reads still run with the owner's rights, so the Windows profile, its keys, and its credential files would be readable |
| Interop on, automount off | Rejected | The Windows launchers stay reachable and a Windows program does not need a file under `/mnt` if the Windows PATH or an absolute Windows path is known to the process; interop is the larger door |
| sshd inside WSL and a Desktop SSH session to it | Not chosen | It would reuse the whole VM contract with the Windows machine as the lab host, but it adds a network service, keys on the Windows client, and the ProxyJump model for no isolation gain; the approver's requirement names the WSL connection |
| A Hyper-V VM on the Windows machine reached over SSH | Out of scope | That is the existing VM host type with the lab host on the same machine; nothing new for the platform |
| A dedicated Windows account for the lab | Kept as an option (WD-7) | Strongest on one machine: the owner's own files are not in the account that hosts the lab. Costs a second sign-in and a second Desktop setup |
| Docker or a dev container inside WSL for the lab | Rejected | A reachable container socket is root-equivalent (LC-2, WT-17) |
| WSL 1 | Rejected | Not supported by Desktop WSL sessions (WF-2) and has no systemd (WF-36) |
| The managed file as the deny layer on WSL | Rejected | "User-writable as well" and may be hidden by the Windows chain (WF-12, WF-13, WT-15) |
| The lab setup builds the distribution (debootstrap, an image build) | Rejected | Needs software installed outside the platform's rules and a build chain nobody reviews; the image comes from Debian through Microsoft's list or a prepared tarball (WD-4) |
| One playbook with a host-type variable | Not chosen (WD-9) | Guards in every task risk the VM path; two playbooks over shared roles keep it untouched |
| Windows runner in CI with WSL | Not added | Needs a runner-label policy change and an image with WSL that was not verified; third-party Actions to set it up are not allowed |

## 9. Decisions for the approver

Each row is a question with options and the recommendation made before the discussion. **The approver decided all fifteen in a review of the approver account on this PR (2026-11-30); the decisions follow the table and are binding on the design.** The rows are kept as the record of the options.

| ID | Question | Options | Recommendation |
|---|---|---|---|
| WD-1 | How strictly are interop and automount restricted? | (1) both off (`enabled=false`, `appendWindowsPath=false`, `[automount] enabled=false`); (2) interop off, drives mounted read-only; (3) interop and drives allowed | **(1).** Option 2 protects integrity only, since reads run with the owner's rights; option 3 gives the AI user the Windows user's rights and is refused by the contract. If the real check WA-U4 shows that Desktop's WSL session cannot run with interop off, WSL labs are not used (RW-5); the approver decides then, and the design offers no weaker default. v1 supports the single value `none` of `lab_wsl_windows_access` |
| WD-2 | May the AI user run `wsl.exe`? | (1) No, enforced by interop off and by deny entries; (2) yes | **(1).** With interop off no Windows program runs; the deny entries are a guard. WA-U3 tests the attempts (PATH, absolute path, `/init`) |
| WD-3 | Who is the lab admin? | (1) The Windows account owner acting as the Linux admin user (and root through `wsl -u root`); (2) another person with their own Windows account; (3) a dedicated Windows account for the lab | **(1).** The owner is root of the lab anyway (WT-1); pretending otherwise adds no protection. The Linux admin user exists to own the clone, run Ansible with sudo, keep the AI user out of sudo, and satisfy LC-3. Option 3 is WD-7 |
| WD-4 | How is the distribution created? | (A) From Microsoft's online list: `wsl --install -d Debian` (with `--name` where the installed WSL supports it), LC-1 proves Debian 13; (B) `wsl --import` of a prepared, checksummed rootfs tarball that the approver publishes; (C) built by lab setup | **(A)**, **stated by the approver in the session of 2026-11-29: the Microsoft Debian 13 image shall be used** (confirm in the review). The release of the list's image is not verified (WF-30) and the integrity rests on Debian and Microsoft plus LC-1; a stale image (not 13) is refused, not upgraded in place. (B) is the stronger supply chain and gives named, reproducible distributions, at the cost of a build and a place to publish; it can follow. (C) is rejected |
| WD-5 | Which Windows versions? | (1) Windows 11 22H2 or later only; (2) Windows 10 22H2 also | **(1).** The `[boot]` section (systemd) is documented for Windows 11 only (WF-23); mirrored mode, firewall, and DNS tunnelling are Windows 11 only (WF-25); Windows 10 left standard support on 2025-10-14 (WF-36). Systemd on Windows 10 is Not verified, and LC-15 needs it |
| WD-6 | Does the networking mode matter? | (1) NAT only; (2) mirrored allowed; (3) none | **(1).** Mirrored shares the loopback and the LAN identity (WF-34), so Windows services on loopback become reachable; `none` cuts GitHub and Anthropic. `.wslconfig` is global and the owner's (declared, P-4). The Windows host stays reachable in NAT mode (RW-2) |
| WD-7 | May one Windows account host both an SSH-connected lab (it holds the SSH keys of the VM labs and of the lab admin, RR-P6) and a WSL lab? | (1) Yes, under the conditions P-1 to P-7 and with LW-2, LW-3 checked and WA-U3 passed; (2) only a dedicated Windows account for WSL labs | **(1)** for the approver's own machine, with RW-1 to RW-4 accepted. With interop and automount off the AI user cannot read the Windows SSH keys, so RR-P6 does not worsen; but the isolation is weaker than a VM behind a jump host, and **(2)** is the stronger choice if the Windows account is shared with other work. The approver may choose (2) without changing anything else in the design |
| WD-8 | Which residual risk is accepted? | Accept RW-1 to RW-8 (section 3.3), accept some, or refuse WSL labs | **Accept RW-1 to RW-8**, with the user-only check WA-U3 as a gate before the first lab is used for real work: RW-3 (the isolation holds as documented) is the one that can be disproved, and then WSL labs stop |
| WD-9 | One playbook with a variable, or a second playbook? | (1) `ansible/lab-wsl.yml` over shared roles; (2) `lab_host_type` in `lab.yml` | **(1).** The VM path stays unchanged (PA-A16, PA-A29 fixtures untouched) |
| WD-10 | Is systemd required? | (1) Yes (`[boot] systemd=true`); (2) optional | **(1).** LC-15 cannot be proved without the timers, and the checks read `/run/systemd/system`. Windows 11 only (WD-5) |
| WD-11 | May a lab be exported or backed up? | (1) Never after the token step; a credential-free base (after lab setup, before the token step) may be exported and deleted after import; (2) never; (3) freely | **(1).** An export is a tarball with T1 and the inference credential on a Windows disk (WT-8). T1 is shared by all labs, so a leaked copy means revoking it everywhere; avoid the copy |
| WD-12 | How many lab distributions per Windows account? | (1) One at a time; (2) several | **(1).** All WSL 2 distributions of an account share one VM and network (not verified here), so a second lab breaks NA-6 and is a bridge for the first (WT-13). With several, the approver accepts that in writing |
| WD-13 | Who confirms that Desktop WSL sessions are allowed on the device, and which setting allows them on a managed device? | The approver or the Windows owner, before the first lab | The setting is Not verified (the admin setup page was not fetched). The runbook precondition P-3 asks the owner for yes or no; the approver records the setting name found |
| WD-14 | Does the platform manage `.wslconfig`? | (1) No: declared conditions only (P-4); (2) a script writes it from Windows | **(1).** It is global (it affects the owner's other distributions) and Windows-side, outside what this repository configures and what `lab-check` can read. Optional hardening (`guiApplications=false`) is listed in the runbook as the owner's choice, with its effect on other distributions |
| WD-15 | How are the records amended? | (1) A follow-up docs-only design PR after these decisions, with "Amended by" rows; (2) edit the ADRs in this PR; (3) a new ADR for host types | **(1),** the way R-1 and R-2 did it. This PR changes no ADR. Option 3 is cleaner long term but adds a record that restates ADR-012 |

### 9.1 Decisions (review of the approver account, 2026-11-30)

| ID | Decision | Conditions and consequences written into the design |
|---|---|---|
| WD-1 | (1) both off | **Plus the handler-disable change:** lab setup adds a root-owned systemd unit that disables the `WSLInterop` handler at every boot; `[boot] command` stays forbidden; LW-2 requires the handler state `disabled`. Conditional on a root test (section 5.3); otherwise W3 returns to the approver |
| WD-2 | (1) no | |
| WD-3 | (1) the owner is the lab admin | |
| WD-4 | (A) the Microsoft Debian 13 image | The image does not ship `openssh-server` (installed manually in the test distribution, the approver's statement). To confirm: the test distribution was installed with `wsl --install -d Debian`, and whether `automount.ldconfig` is an image default |
| WD-5 | (1) Windows 11 22H2 or later | |
| WD-6 | (1) NAT only | |
| WD-7 | (1) one Windows account for both | A dedicated Windows account is not possible. The consequence is named in WT-5, RW-1 and RW-3: an isolation failure exposes the approver's GitHub browser sessions and the VM-lab and operator SSH keys |
| WD-8 | Accept RW-1 to RW-8 | On the conditions of changes 1, 6 and 10: the handler is disabled, the WA-U3 attempts pass before any T1 is entered, and the exposures are named |
| WD-9 | (1) a second playbook | |
| WD-10 | (1) systemd required | |
| WD-11 | (1) no export after the token step | |
| WD-12 | (1) one lab distribution at a time | |
| WD-13 | The approver confirms | P-3 is yes on this device, per the approver's test; the setting name is needed only if a Windows managed settings file exists (WF-13) |
| WD-14 | (1) the platform does not manage `.wslconfig` | The approver deployed a hardened `.wslconfig` in the Windows user folder (statement of 2026-11-30); the platform neither writes nor checks it, and WA-U1 records its key names |
| WD-15 | (1) a follow-up docs-only design PR | W0 |

**Statements of the approver after the review (session, 2026-11-30):** WSL is approved (the corporate-policy check is done); `openssh-server` in the test distribution was installed manually and is not part of the original Microsoft image; a hardened `.wslconfig` is deployed in the Windows user folder. Claude Code did not verify any of them.

The review's fifteen changes are applied in this PR: LW-2 (handler state, unit), LW-3 (`/mnt/wsl`), LW-5 (image keys), LW-7 and procedure part 2 (`openssh-server`), the ordering of WA-U3 before the token step, the added WA-U3 attempt, the evidence rule, `id -u` in the probe, the named exposures, P-2, the `.wslconfig` key names in WA-U1, the observed facts of section 2, the amendments of section 7, and the plan (W0 to W4).

## 10. Still open, and who decides

| Item | Decides |
|---|---|
| The CR issue number and the class | Settled on 2026-11-30: issue #88, class 3 confirmed by the approver |
| The decisions WD-1 to WD-15 | Decided on 2026-11-30 (section 9.1) |
| Corporate approval of the Claude Desktop WSL connection and of local Linux on the corporate-managed laptop (ADR-001 section 1 names SSH sessions) | **Settled:** the approver states that WSL is approved (2026-11-30); W0 is not blocked by it |
| Whether `[automount] ldconfig` is a default of the Microsoft image, and that the test distribution was installed with `wsl --install -d Debian` (`openssh-server` is settled: installed manually, not in the image) | The approver; WA-U1 records it |
| The root test of the handler disable (the condition of WD-1 change 1) | The approver or user, before W2 |
| The number of running distributions during the test (P-7) | WA-U1 records it |
| Whether Claude Desktop's WSL session needs interop, whether it needs a login in the distribution, what it installs and from which host (WF-8 to WF-10); and that it runs as the non-root default user, as the approver states (WF-7) | Nobody can decide it from here: the user-only check WA-U4 on a real Windows host records it; the approver decides what follows (WD-1, RW-5) |
| The setting that allows WSL sessions where a Windows managed settings file exists (WF-5), and the default of `wslInheritsWindowsSettings` (WF-13) | The approver or the Windows administrator; the facts are read from the admin setup page and the settings reference at plan PR W4 |
| Whether the Microsoft image the approver chose (WD-4) is Debian 13 (WF-30) | WA-U1 shows it; LC-1 refuses otherwise, and the approver is told (a stale image is not upgraded in place) |
| The effective signs of disabled interop and automount, the mount allowlist of a clean distribution, `chattr +i` on the distribution's file system (section 2.3, last paragraph) | WA-U1, WA-U2, WA-U3; plan PR W3 corrects the checks |
| Whether to add a Windows runner or a fixture host for CI later | A separate decision of the approver; not in this CR |
| The Desktop-side records that remain after `wsl --unregister` (trust entries, session history) | The user finds them at WA-U6 and reports yes or no; if any exist, the approver decides whether they are acceptable |
