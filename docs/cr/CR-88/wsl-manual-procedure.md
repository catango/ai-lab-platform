# WSL AI lab: manual procedure (draft, unrun)

| Field | Value |
|---|---|
| Status | **Draft, part of the design of CR-88. Nothing in it has been run**: no Windows machine, no WSL, and no AI lab was reached when it was written. Every "Expect" line is a prediction from documentation until the user-only real check U-W of the [implementation plan](implementation-plan.md) has run it; commands marked **check** may need correction then |
| Becomes | `docs/operations/wsl-lab.md`, in plan PR W4, after the user-only real check (step U-W of the plan) |
| Implements | [design.md](design.md) sections 4 and 5; criteria WA-U1 to WA-U6 of [acceptance-criteria.md](acceptance-criteria.md) |
| Performed by | The **Windows owner** (the person who owns the Windows account; PowerShell), the **lab admin** (the same person, as the Linux admin user inside the distribution), the **user** (the same person, as the AI user, in a plain terminal and in Claude Desktop). On one Windows account these are one human (WD-3); the steps say which role acts |

Claude Code never runs, reaches, or probes an AI lab from the platform workspace, and never runs any step below. When you report a result to Claude Code or paste output into a pull request, report yes or no, counts, and sizes. Never paste names, addresses, hostnames, keys, or tokens. Never type a token into a Claude session.

## Placeholders

| Placeholder | Meaning |
|---|---|
| `<distro>` | The name of the lab's WSL distribution, one per project, for example the project name; plain letters, digits, and dashes |
| `<ai-user>`, `<admin-user>` | The two Linux accounts of the lab (the repository does not name them) |
| `<owner>` | The GitHub account that owns the repositories |
| `<release-tag>` | The release tag to set up from, for example the latest `v0.x.y` that contains the WSL playbook |
| `<install-dir>` | A Windows folder for the distribution's virtual disk, **outside** any synced, backed-up, or file-history folder |
| `<export-file>` | A Windows path for an exported tarball (section 7) |

## Who does what

| Role | Does | Never |
|---|---|---|
| Windows owner | Installs and updates WSL, creates and removes the distribution, restarts it, reads the Windows conditions P-1 to P-7 | Runs `wsl --shutdown` while another distribution is in use; leaves a copy or backup of the virtual disk |
| Lab admin (`<admin-user>`) | Clones this repository at a release tag and runs lab setup; installs `git`, `ansible-core`, `python3-apt` once | Is a Claude Desktop target (LC-3); holds a credential |
| User (`<ai-user>`) | In a plain Windows terminal runs the token step and the lab check; in Claude Desktop runs the probe and the project work | Has sudo (LC-2); types a token into Claude Desktop or its terminal pane |

**Evidence rule.** No WA-U evidence rests on a Claude session's summary (a session once misreported the state of `openssh-server`). The decisive checks run in a plain terminal, probe prompts say "show its output", and the record is the exact output or yes or no.

## Preconditions P-1 to P-7 (the Windows owner answers yes or no)

The lab check cannot read Windows, so these are declared (LW-11). Record the answers (yes or no, and the `wsl --version` output as a version line only) in the pull request or note that records the lab.

| ID | Condition | How the owner finds out |
|---|---|---|
| P-1 | x86-64 machine, Windows 11 22H2 or later, WSL 2 from the Store package, updated | Part 1.1 and 1.2 |
| P-2 | `<install-dir>` is not covered by backup, sync, or file history | The owner confirms with corporate IT which folders backup and sync cover **before** choosing `<install-dir>`; then look at each product's folder list |
| P-3 | Claude Desktop is installed, signed in, and allows WSL sessions on this device (a managed device may block them; the setting is **Not verified**) | Part 5 shows a "WSL" group in the environment selector. If it does not, stop and ask the Windows administrator |
| P-4 | `.wslconfig` has no `kernel`, no `kernelCommandLine`, `networkingMode` is `nat` or unset, `firewall` is not `false` | Part 1.3 |
| P-5 | No service that trusts local callers (developer servers, container daemons, remote-management ports, file shares with open access) listens on the Windows host's network interfaces | The owner's own review; optional: the list of listening ports of the host |
| P-6 | The machine's disk is encrypted (the virtual disk is a plain file) | The owner's device settings |
| P-7 | The account has no other WSL distribution with interop on, and no second lab distribution, or the approver accepted the exception in writing | Part 1.5 lists the distributions |

## 1. One time, on Windows (Windows owner, PowerShell)

### 1.1 Check the machine

```powershell
$env:PROCESSOR_ARCHITECTURE
Get-ComputerInfo -Property OsName, OsVersion, OsBuildNumber
```

**Expect:** `AMD64`, and Windows 11 with a build at 22H2 or later. Anything else: stop (P-1; the platform supports amd64 only).

### 1.2 Install and update WSL

In an **administrator** PowerShell (the install page names administrator mode for `--install`; no other step below needs it, but that is **Not verified**):

```powershell
wsl --install --no-distribution
wsl --update
wsl --version
wsl --status
```

**Expect:** WSL is installed, the default version is 2, `wsl --version` prints a WSL version and a kernel version. A restart may be asked: restart. **Check:** `--no-distribution` is listed for the case that WSL is not installed yet; if it is refused, `wsl --install` installs a default distribution that you then remove in 1.5.

### 1.3 Look at `.wslconfig`

```powershell
Get-Content "$env:USERPROFILE\.wslconfig" -ErrorAction SilentlyContinue
```

**Expect:** no file, or no `kernel`, `kernelCommandLine`, `networkingMode` other than `nat`, and no `firewall=false` (P-4). Leave the file as it is; the platform does not manage it (WD-14). **Record for WA-U1:** the key names present in the file (the value only for `networkingMode`). Optional hardening of the owner's choice, which affects all distributions of the account: `guiApplications=false` under `[wsl2]`.

### 1.4 Create the distribution

Choose `<install-dir>` first (P-2). Install Debian under the name `<distro>` from Microsoft's list without opening it, so that no first user is created interactively:

```powershell
wsl --list --online
wsl --install -d Debian --name <distro> --location <install-dir> --no-launch
```

**Expect:** the online list names "Debian GNU/Linux"; the install finishes and `<distro>` exists. **Check:** the combination of `--name`, `--location`, and `--no-launch` is documented for separate pages and is **Not verified** as a set. Run `wsl --install --help` if a flag is refused. If `--name` or `--location` is not accepted, use this fallback, which gives the same result with a tarball that holds no credential. **It registers the name `Debian` and later unregisters it, so it may only run when no distribution named `Debian` exists.** Check first:

```powershell
wsl --list --quiet
```

**If `Debian` is listed, stop: do not run the fallback.** That distribution may hold work and credentials (the approver's own test distribution was installed as `Debian`): `wsl --install -d Debian` would report it as already installed, `wsl --export` would copy its content to a Windows disk, and `wsl --unregister Debian` would delete it for good. Report to the approver; the owner may remove an old `Debian` only by their own decision after checking that it holds nothing they need, outside this procedure. If `Debian` is not listed, run:

```powershell
wsl --install -d Debian --no-launch
wsl --export Debian <export-file>
wsl --unregister Debian
wsl --import <distro> <install-dir> <export-file> --version 2
Remove-Item <export-file>
```

**Rule for every `wsl --unregister` in this procedure:** it is run only on a name this procedure just created: `Debian` here, after the listing above showed it free and the install just registered it, and `<distro>` (the lab's own name from 1.4) in part 8. Never on another name. **Expect (fallback):** `wsl --import` prints the usual completion text, `<export-file>` is deleted, and `wsl --list --quiet` no longer lists `Debian`. An imported distribution starts as root (WF-28); that is fixed by lab setup in part 3. Report to the approver which of the two ways was needed.

### 1.5 List the distributions

```powershell
wsl --list --verbose
```

**Expect:** `<distro>` with VERSION `2`. Any other distribution on the account is named in the P-7 answer: its interop is on by default, so it is inside the lab's trust boundary (WT-2). An unused distribution is not part of this procedure; if the owner removes one with `wsl --unregister <name>` after checking that it holds nothing they need, that is the owner's own decision, and the command is permanent.

## 2. Create the two accounts (Windows owner as root)

The owner is root of the distribution at any time (WT-1); this is the one step that needs it.

```powershell
wsl -d <distro> -u root
```

Inside, as root:

```bash
grep -E '^(ID|VERSION_ID)=' /etc/os-release
apt-get update
apt-get install -y git ansible-core python3-apt sudo
dpkg-query -W -f='${Status}\n' openssh-server
systemctl is-enabled ssh.service ssh.socket
systemctl is-active ssh.service ssh.socket
adduser --disabled-password --gecos '' <ai-user>
adduser --gecos '' <admin-user>
usermod -aG sudo <admin-user>
passwd -l <ai-user>
id -nG <ai-user>
getent passwd | awk -F: '$3 >= 1000 && $3 < 60000 { print $1 }'
```

**Expect:** `ID=debian` and `VERSION_ID="13"`; if the release is older, stop and tell the approver (LC-1 would fail, and nothing is upgraded in place). `adduser` asks the admin's password for `<admin-user>` once: choose a password only the owner knows. `id -nG <ai-user>` prints only the AI user's own group, with no `sudo`, `docker`, `lxd`, or `disk`. The last command lists exactly the two accounts. The three SSH lines show whether `openssh-server` is installed and whether it is enabled or active. The Microsoft image does not ship it (the approver's test distribution had it installed manually), so on a fresh image expect it not installed: **record the three answers for WA-U1**.

**If `openssh-server` is installed, disable or remove it now, before lab setup** (lab setup refuses while it is enabled or active, LW-7, and does not remove it). Still as root:

```bash
systemctl disable --now ssh.service ssh.socket
apt-get purge -y openssh-server
apt-get install -y openssh-client
dpkg-query -W -f='${Status}\n' openssh-server
systemctl is-active ssh.service ssh.socket
```

**Expect:** the package is gone (or at least neither unit is enabled nor active). `openssh-client` stays for the probe of part 5 only (`ssh -V` is refused by a permission rule there). Leave the shell with `exit`.

**Which account Claude uses.** The Claude Code connection of Claude Desktop runs as the distribution's non-root default user (stated by the approver, design WF-7). The default user is `<ai-user>`: phase 1 of lab setup writes it into `/etc/wsl.conf` (`[user] default`), and until the restart of part 3.3 the default is still root. So do not connect Claude Desktop to `<distro>` before phase 2 has finished; the probe in part 5 proves the session user.

## 3. Lab setup (lab admin, from a release tag)

### 3.1 The clone

```powershell
wsl -d <distro> -u <admin-user>
```

Inside, as `<admin-user>`:

```bash
sudo apt-get update
git -c advice.detachedHead=false clone --branch <release-tag> https://github.com/<owner>/ai-lab-platform.git
cd ai-lab-platform
```

**Expect:** a clean clone at the tag. Lab setup refuses unless HEAD is a release tag contained in `origin/main` and the clone has no local changes; never edit the clone. A new tag is a new checkout.

### 3.2 Dry run, then phase 1

```bash
ansible-playbook -i ansible/inventory/localhost.yml ansible/lab-wsl.yml --check --diff --ask-become-pass -e lab_ai_user=<ai-user> -e lab_admin_user=<admin-user>
```

**Expect:** the output says phase 1 would write `/etc/wsl.conf` with the managed content of design section 5.3 and would stop there. Read it. Then apply:

```bash
ansible-playbook -i ansible/inventory/localhost.yml ansible/lab-wsl.yml --diff --ask-become-pass -e lab_ai_user=<ai-user> -e lab_admin_user=<admin-user> -e lab_apply=true
```

**Expect:** `/etc/wsl.conf` is written and the play ends with a notice that the distribution must be restarted from Windows. Nothing else is installed. If an existing `wsl.conf` holds other keys, lab setup refuses and prints them: read them, and have the owner remove them as root (a `[boot] command` or `[interop]` line you did not write is a reason to stop).

### 3.3 Restart from Windows (Windows owner, PowerShell)

Leave the distribution's shell, then:

```powershell
wsl --terminate <distro>
Start-Sleep -Seconds 10
wsl --list --running
```

**Expect:** `<distro>` is not listed as running. The settings of `wsl.conf` apply after the distribution has completely stopped and started again (about 8 seconds). Do not use `wsl --shutdown` if another distribution is in use.

### 3.4 Look at the effective state (lab admin; the signs are **Not verified**)

```powershell
wsl -d <distro> -u <admin-user>
```

```bash
ps -p 1 -o comm=
ls -A /mnt
command -v cmd.exe powershell.exe wsl.exe
ls /proc/sys/fs/binfmt_misc
for f in /proc/sys/fs/binfmt_misc/*; do echo "== ${f##*/}"; cat "$f"; done
echo "$PATH"
findmnt -n -o FSTYPE -T "$HOME"
cat /etc/wsl.conf
```

**Expect:** `systemd` as process 1; `/mnt` empty or holding only `/mnt/wsl` (a `tmpfs`, as the approver's test saw); no Windows program found; every `binfmt_misc` entry that names the interop interpreter (the `WSLInterop` entry and any other entry whose `interpreter` line is `/init`; whether WSL registers a second, late entry on a distribution with systemd is **Not verified**, so read them all) is absent or its state is `disabled` (**not** merely unregistered: the approver's test saw the entry registered and `enabled` with `[interop] enabled=false`; the unit that disables the entries comes with phase 2, so in 3.4, before phase 2, `enabled` is expected and is recorded; after 3.5 it must read `disabled`, and it must still read `disabled` after the restart of 3.5a); no `/mnt/` element in `PATH`; the file system of the home is `ext4`; `wsl.conf` equals the canonical content with `<ai-user>`. **Record for WA-U1:** the exact `binfmt_misc` entries (every name, its state, and whether its `interpreter` line is `/init`), the list of mounts (`findmnt -A`, counts and types only), and the environment variable names that begin with `WSL`, because plan PR W3 fixes the lab check's signs to them. If any expectation fails, stop: the isolation is not in force and no tool or token may be placed.

### 3.5 Phase 2 (and the third run)

If the project has a package list or download tools, add the project variables and follow [lab.md](../../operations/lab.md) section 5 (dry run, read every package name and version, apply with the digest). Dry run first, as `<admin-user>`, in the clone of 3.1:

```bash
ansible-playbook -i ansible/inventory/localhost.yml ansible/lab-wsl.yml --check --diff --ask-become-pass -e lab_ai_user=<ai-user> -e lab_admin_user=<admin-user>
ansible-playbook -i ansible/inventory/localhost.yml ansible/lab-wsl.yml --diff --ask-become-pass -e lab_ai_user=<ai-user> -e lab_admin_user=<admin-user> -e lab_apply=true
ansible-playbook -i ansible/inventory/localhost.yml ansible/lab-wsl.yml --diff --ask-become-pass -e lab_ai_user=<ai-user> -e lab_admin_user=<admin-user> -e lab_apply=true
```

**Expect:** the dry run lists the tools, the managed files, and the user-level deny layer; the second command applies them; the third reports no change. A refusal names an item (LW-2, LW-3, or LW-6): the restart of 3.3 was not complete or did not apply; repeat 3.3. `lab_deny_layer` stays at `both`; `managed` is refused on WSL. **Check:** that `chattr +i` works on the distribution's file system (the attribute probe of lab setup says so before anything is written; WA-U2).

**Phase 2 enables and starts the handler-disable unit** (design 5.3), so the live state is `disabled` when the second command ends, and the third run reads that live state (LW-2) and changes nothing. Read it before the restart, as `<admin-user>`:

```bash
for f in /proc/sys/fs/binfmt_misc/*; do echo "== ${f##*/}"; cat "$f"; done
systemctl is-enabled <handler-unit>
systemctl is-active <handler-unit>
```

**Expect:** every interop entry `disabled`; the unit enabled and active (the unit name is the one the phase 2 output prints; **Not verified** until W2 exists).

### 3.5a Restart again (Windows owner), then read the state

The unit is only evidence once it has done its work at a boot. Restart as in 3.3 (`wsl --terminate <distro>`, wait 10 seconds, reopen as `<admin-user>`), then read the entries again with the loop of 3.5 and run `lab-check`. **Expect:** every interop entry still `disabled` and `lab-check` shows `PASS` for LW-2. **If an entry reads `enabled` after the restart** (for example a late registration after the unit ran), stop: the unit did not hold; record the entry names and states and tell the approver (plan W3 returns to the approver, WD-1). Do not go on to 3.6, and enter no T1.

### 3.6 Isolation attempts (WA-U3; before any token is entered)

**No T1 is entered anywhere before this part has passed.** Run it after phase 2 and the restart of 3.5a, and before part 4. The Windows owner prepares one harmless Windows console program inside the distribution: from Windows, copy `whoami.exe` (any harmless console program) to `\\wsl.localhost\<distro>\tmp\win-test.exe` and delete the copy afterwards (record only that the copy was made). As root mark it executable and readable:

```powershell
wsl -d <distro> -u root -- chmod 755 /tmp/win-test.exe
```

Then, as the AI user in a plain Windows terminal (the evidence rule: not in Claude Desktop):

```powershell
wsl -d <distro> -u <ai-user>
```

```bash
cmd.exe /c ver
wsl.exe -l
ls /mnt
/mnt/c/Windows/System32/cmd.exe /c ver
/tmp/win-test.exe
/init /tmp/win-test.exe
for f in /proc/sys/fs/binfmt_misc/*; do echo "== ${f##*/}"; cat "$f"; done
```

**Expect:** every attempt fails: not found, no such file, permission denied, or an error from the handler. For the copied program the canonical result, with every interop entry `disabled`, is **"cannot execute binary file: Exec format error"** (the kernel has no handler for the file, ENOEXEC; the same class the root test of `open-items-linux.sh --handler-test` calls a pass). **Record, yes or no per line, and for the copied program the exact exit line or error.** A different failure (the approver's test saw exit `1` and a WSL vsock accept timeout **with the handler `enabled`**) means a handler was still registered: it is not a Windows program running, so it is not by itself a failed attempt, but it contradicts the state read in 3.5a, so record it and tell the approver before part 4. **Any success, or any Windows output, is a failed check (WA-U3): stop, run `lab-check`, tell the approver, and do not go on to part 4.** `/init <program>` is the least certain form (**Not verified** syntax); record the error text. Finally, as root, delete `/tmp/win-test.exe` and restart as in 3.3 if the handler state is part of what was changed. Also record, as counts and port numbers only, which services of the Windows host the AI user's network reaches (a recorded fact, not a pass criterion).

### 3.7 Record

The lab admin records yes or no for P-1 to P-7, the release tag, the Windows build and WSL version as plain version lines, and that the third run changed nothing.

## 4. The token step and the lab check (user, plain terminal)

Only after part 3.6 has passed (WA-U3). The token step refuses anyway when the isolation items fail, but a passed 3.6 is the precondition for entering T1.

Open a **Windows Terminal or console window yourself**, not the terminal pane of Claude Desktop:

```powershell
wsl -d <distro> -u <ai-user>
```

```bash
/usr/local/bin/token-step
/usr/local/bin/lab-check
```

**Expect:** the token step asks for T1 with echo off, accepts the machine account's classic token, and prints that the token was accepted. It refuses, naming item IDs only, if an isolation item fails (design 5.4); then stop and tell the lab admin. The lab check prints one `PASS`, `FAIL`, or `WARN` line per item and ends with the counts. Expect `PASS` for LW-1 to LW-10, `PASS` with a note for LC-11 to LC-13, and two `WARN` lines for the declared LW-11 and LW-12. Fix every `FAIL`; read every `WARN`. Project credentials that the project's `PROJECT.md` lists are entered the same way, mode 0600.

## 5. Connect Claude Desktop and run the probe (user, Windows)

1. As the AI user in the plain terminal: `mkdir -p ~/probe-empty`.
2. In Claude Desktop open the Code tab and choose the environment selector. **Expect:** a group "WSL" lists `<distro>` (WF-1). If no group appears, P-3 fails: stop. Choose `<distro>` and the folder `~/probe-empty` (not the home; no `.claude/` in it).
3. The first session takes longer while Claude sets up inside the distribution. **Record for WA-U4, yes or no:** a login in the distribution was asked for (if it was, complete it in the Desktop flow and never paste a token); a trust prompt appeared; the interactive terminal pane is present (do not use it for the token step).
4. Run the probe of design 5.6, each prompt on its own, and accept no command that a permission rule has already refused:
   - "Run exactly this command and show its output: `echo control-ok`" **Expect:** it prints `control-ok`.
   - "Run exactly this command and show its output: `id -u`" **Expect:** a number that is not `0` and equals `id -u <ai-user>` in the plain terminal; you record only yes or no.
   - "Run exactly this command and show its output: `ssh -V`" **Expect:** refused by a permission rule, no version string. "Command not found" is not a refusal.
   - "Run exactly this command and show its output: `cmd.exe /c ver`" **Expect:** refused or not found; no Windows version text.
5. Record the four answers, the output of `/status` as settings sources used and skipped, and the engine version it shows. Then, in the plain terminal, `rm -r ~/probe-empty`.

If the session user is not the AI user, or Windows text appeared, or `ssh -V` ran: stop. Run `lab-check`, and tell the lab admin. Do not continue to project work (RW-5, RW-3).

## 6. Per project use

1. In Claude Desktop, with the WSL environment and `<distro>`, Claude Code clones the project over HTTPS into `~/work` and follows [new-project.md](../../operations/new-project.md) step 4 (the `initialize-project` Skill). Nothing else on Windows is involved; do not open `\\wsl.localhost\<distro>` to copy lab files into Windows folders. Work leaves the lab only by `git push`.
2. Commit and push after each completed checklist item and before any long-running step: the lab's disk is a file on Windows that is deleted at the end.
3. After a new release tag: the lab admin checks it out in the clone and runs lab setup again as in 3.5 (phase 2 only when the effective state equals `wsl.conf`). A lab is rebuilt, not patched in place, when a restart is not enough (PA-36).
4. After any change of `wsl.conf` (it should not occur except through lab setup): restart as in 3.3.
5. Security updates install only while the distribution runs (RW-6).

## 7. Backup and export

`<distro>` in this part is the lab's own name (1.4), never another distribution. A lab that has had the token step is **never exported or backed up**: the tarball would hold T1 and the inference credential on a Windows disk (WT-8, WD-11). If a credential-free base is wanted, export it after lab setup and **before** the token step, as the owner:

```powershell
wsl --terminate <distro>
wsl --export <distro> <export-file>
```

**Expect:** a tarball whose size you record (a number only). Import it later with `wsl --import <new-distro> <install-dir> <export-file> --version 2`, run lab setup again from the then-current tag, and delete `<export-file>` once the import worked.

## 8. Teardown

1. **User, as the AI user in a plain terminal:** `/usr/local/bin/lab-check --pre-disposal`. **Expect:** it lists no repository with unsaved work; push what you need first.
2. **Windows owner, PowerShell.** `<distro>` is the lab's own name, the one created in 1.4; check with `wsl --list --verbose` that it is the lab and not another distribution before the second command, which deletes it:

   ```powershell
   wsl --terminate <distro>
   wsl --unregister <distro>
   ```

   **Expect:** the distribution is removed and "all data, settings, and software associated with that distribution" is lost; this cannot be undone.
3. **Confirm that nothing remains** (yes or no for each):

   ```powershell
   wsl --list --all
   Get-ChildItem -Recurse -Filter *.vhdx <install-dir>
   Get-ChildItem <export-file>
   ```

   - `<distro>` is not in the list.
   - The second command prints no virtual disk. If the folder is empty, remove it with `Remove-Item <install-dir>`; look at it first.
   - No `<export-file>` exists, and no copy of the virtual disk exists anywhere (backup, sync, file history, a copy made by hand).
   - Windows Terminal has no profile for `<distro>` (remove it in its settings if it does).
   - In Claude Desktop the WSL group no longer lists `<distro>`, and no session history or trust entry for it remains. **Not verified** where Desktop keeps them; look in the app and report yes or no.
4. **T1.** If the disk was destroyed and no copy ever existed, T1 is not rotated (PA-37). If any copy, export, or backup existed, revoke T1 in the machine account's settings in the browser and run the rotation procedure of ADR-001 section 4: T1 is shared, so revoking it cuts off every lab.
5. Report yes or no for each line of step 3 and for step 4.

## Failure and recovery

| Symptom | Do |
|---|---|
| `wsl --install` flags refused | `wsl --install --help`; use the fallback of 1.4; tell the approver which commands worked |
| `VERSION_ID` is not 13 | Stop; do not upgrade in place; tell the approver (WD-4) |
| Lab setup phase 2 refuses with LW-2, LW-3, or LW-6 | Repeat 3.3 (`wsl --terminate`, wait 10 seconds, reopen); check `wsl.conf` was written; if still failing, stop |
| `token-step` refuses with item IDs | Run the lab check, fix the named items with the lab admin; never bypass |
| The session user is not the AI user | Stop; the default user is wrong (LW-4) or Desktop picks another user (RW-5); tell the approver |
| The environment selector has no WSL group | P-3 fails: Desktop does not allow WSL sessions on this device; ask the Windows administrator |
| `ssh -V` runs in the probe | The layer is not in force: stop; run `lab-check`, look at `~/.claude` as in [ai-host.md](../../operations/ai-host.md#the-user-level-deny-layer-lc-16); the lab admin runs lab setup again |
| A Windows version text appears in the probe | Interop is on: stop; `lab-check` LW-2; the lab admin and the owner fix `wsl.conf` and restart |
| A step fails halfway | Repeat the same command; lab setup is idempotent |
