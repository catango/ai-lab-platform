#!/usr/bin/env bash
# CR-88 open-items check, Linux side (run inside the WSL distribution). DRAFT, UNRUN.
#
# Read-only by default: it prints names, counts, and yes/no only (no user name, path of a home,
# address, key, or token). Only --handler-test changes anything: it writes to the kernel's
# binfmt_misc handler (not persistent, it is restored before the script ends) and needs root.
#
# Items: OI-1 root test of the handler disable (condition of WD-1 change 1, before W2);
#        OI-2 keys of the shipped /etc/wsl.conf (is [automount] ldconfig an image default?);
#        OI-3 openssh-server state; OI-4 what the Desktop session left under ~/.claude (WF-8, WF-10).
# The Windows side (distribution counts, managed settings file, .wslconfig keys, fresh image) is
# open-items-windows.ps1.
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: open-items-linux.sh [--ai-user NAME] [--handler-test [--windows-program PATH] [--dry-run]]

  (no option)          read-only report of OI-2, OI-3, OI-4 and the handler state
  --ai-user NAME       the AI user: its home is read for OI-4 and it runs the Windows program (needs root)
  --handler-test       OI-1: disable the WSLInterop handler, try the Windows program as the AI user,
                       restore the handler. Needs root and --windows-program and --ai-user
  --windows-program P  a harmless Windows console program the owner copied into the distribution
                       (for example a copy of whoami.exe under /tmp), readable and executable by the AI user
  --dry-run            with --handler-test: print what would be done and change nothing
EOF
}

handler_test=0
dry_run=0
ai_user=""
win_prog=""
while (($#)); do
  case "$1" in
    --handler-test) handler_test=1 ;;
    --dry-run) dry_run=1 ;;
    --ai-user)
      shift
      ai_user="${1:-}"
      ;;
    --windows-program)
      shift
      win_prog="${1:-}"
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *)
      usage >&2
      exit 2
      ;;
  esac
  shift || true
done

say() { printf '%s\n' "$*"; }
handler=/proc/sys/fs/binfmt_misc/WSLInterop

handler_state() {
  if [[ -r $handler ]]; then
    head -n 1 -- "$handler"
  else
    say absent
  fi
}

say "CR-88 open items, Linux side (names, counts, yes/no only)"

# ---- facts that every item needs
say "ID: VERSION_ID=$(. /etc/os-release && printf '%s' "${VERSION_ID:-unknown}")"
say "ID: running as uid zero: $([[ $(id -u) -eq 0 ]] && echo yes || echo no)"
say "ID: systemd is process 1: $([[ $(ps -p 1 -o comm= 2>/dev/null) == systemd ]] && echo yes || echo no)"
say "ID: WSLInterop handler state: $(handler_state)"
say "ID: WSL_INTEROP set: $([[ -n ${WSL_INTEROP:-} ]] && echo yes || echo no)"
mounts_mnt=$(awk '$5 ~ "^/mnt" {n++} END {print n+0}' /proc/self/mountinfo)
say "ID: mounts under /mnt: $mounts_mnt (types: $(awk '$5 ~ "^/mnt" {for (i = 6; i <= NF; i++) if ($i == "-") {print $(i + 1); break}}' /proc/self/mountinfo | sort -u | tr '\n' ' '))"

# ---- OI-2: keys of /etc/wsl.conf (names only)
say "OI-2: section and key names in /etc/wsl.conf (values not printed):"
if [[ -r /etc/wsl.conf ]]; then
  awk '
    /^[[:space:]]*\[/ { gsub(/[[:space:]]/, ""); sec = $0; print "  " sec; next }
    /^[[:space:]]*[A-Za-z][A-Za-z0-9._-]*[[:space:]]*=/ { k = $0; sub(/[[:space:]]*=.*/, "", k); gsub(/^[[:space:]]+/, "", k); print "    " k }
  ' /etc/wsl.conf
  if awk '/^\[automount\]/ {s = 1; next} /^\[/ {s = 0} s && /^[[:space:]]*ldconfig[[:space:]]*=/ {f = 1} END {exit !f}' /etc/wsl.conf; then
    say "OI-2: [automount] ldconfig is present (whether it is an image default: run open-items-windows.ps1 -FreshImage)"
  else
    say "OI-2: [automount] ldconfig is absent"
  fi
else
  say "  no /etc/wsl.conf"
fi

# ---- OI-3: openssh-server
pkg=$(dpkg-query -W -f='${Status}' openssh-server 2>/dev/null || true)
if [[ $pkg == *"install ok installed"* ]]; then
  say "OI-3: openssh-server installed: yes"
else
  say "OI-3: openssh-server installed: no"
fi
for u in ssh.service ssh.socket; do
  say "OI-3: $u enabled=$(systemctl is-enabled "$u" 2>/dev/null || true) active=$(systemctl is-active "$u" 2>/dev/null || true)"
done
say "OI-3: listeners on port 22: $(awk 'FNR > 1 && $4 == "0A" && ($2 ~ /:0016$/) {n++} END {print n+0}' /proc/net/tcp /proc/net/tcp6 2>/dev/null)"
# Any listening TCP socket not bound to the loopback address (an active sshd with no port-22 listener may use another port).
nonloop_ports=""
nonloop_n=0
while read -r h; do
  [[ -n $h ]] || continue
  nonloop_ports+="$((16#$h)) "
  nonloop_n=$((nonloop_n + 1))
done < <(awk 'FNR > 1 && $4 == "0A" && $2 !~ /^(0100007F|00000000000000000000000001000000):/ {split($2, a, ":"); print a[2]}' /proc/net/tcp /proc/net/tcp6 2>/dev/null | sort -u)
say "OI-3: distinct ports of TCP sockets listening beyond the loopback address: $nonloop_n (port numbers: ${nonloop_ports:-none})"

# ---- OI-4: what a Desktop session left in the AI user's home (names only)
oi4_home=""
if [[ -n $ai_user ]]; then
  if [[ $(id -u) -eq 0 ]]; then
    oi4_home=$(getent passwd "$ai_user" | cut -d: -f6 || true)
  else
    say "OI-4: --ai-user needs root; reading the current user's home instead"
    oi4_home=$HOME
  fi
else
  oi4_home=$HOME
fi
say "OI-4: top-level names under .claude, .claude/remote, .local/bin of the AI user (after a Desktop session; run as the AI user or as root with --ai-user):"
for d in .claude .claude/remote .local/bin; do
  if [[ -n $oi4_home && -d $oi4_home/$d ]]; then
    say "  $d: $(find "$oi4_home/$d" -mindepth 1 -maxdepth 1 -printf '%f ' 2>/dev/null)"
  else
    say "  $d: absent"
  fi
done
say "OI-4: by hand, yes or no (a script cannot see them): did Desktop ask for a login or open a browser during the first session; did it show a trust prompt"

# ---- OI-1: the root test of the handler disable
if ((handler_test == 0)); then
  say "OI-1: not run (use --handler-test as root with --ai-user and --windows-program)"
  exit 0
fi

fail() {
  say "OI-1: $*"
  exit 2
}
[[ $(id -u) -eq 0 ]] || fail "needs root"
[[ -n $ai_user ]] || fail "needs --ai-user"
[[ -n $win_prog ]] || fail "needs --windows-program"
id -- "$ai_user" >/dev/null 2>&1 || fail "the AI user does not exist"
[[ -f $win_prog ]] || fail "the Windows program is not a file"
if ! runuser -u "$ai_user" -- test -x "$win_prog"; then fail "the AI user cannot execute the Windows program"; fi
[[ -w $handler ]] || fail "no writable $handler (nothing to disable: record that the entry is absent)"

before=$(handler_state)
say "OI-1: handler state before: $before"
if ((dry_run)); then
  say "OI-1: dry run: would run the program as the AI user (20 s limit), write 0 to the handler, run it again, restore '$before'"
  exit 0
fi

run_prog() {
  local rc=0
  timeout 20 runuser -u "$ai_user" -- "$win_prog" >/dev/null 2>&1 || rc=$?
  printf '%s' "$rc"
}

rc_before=$(run_prog)
say "OI-1: program run with the handler '$before': exit $rc_before (the approver's test saw exit 1 and a vsock accept timeout; 0 means a Windows program ran: stop, WA-U3 failed)"

restore() {
  if [[ $before == enabled ]]; then echo 1 >"$handler" 2>/dev/null || true; fi
}
trap restore EXIT
echo 0 >"$handler"
after=$(handler_state)
say "OI-1: handler state after the write: $after"
rc_after=$(run_prog)
say "OI-1: program run with the handler '$after': exit $rc_after"
restore
trap - EXIT
say "OI-1: handler state restored: $(handler_state)"

if [[ $after == disabled && $rc_after -ne 0 && $rc_after -ne 126 && $rc_after -ne 127 && $rc_after -ne 124 ]]; then
  say "OI-1: CONDITION MET: the handler reads disabled and a copied Windows program fails to run (exit $rc_after). W2 may add the boot unit"
elif [[ $after == disabled && $rc_after -eq 124 ]]; then
  say "OI-1: INCOMPLETE: the program timed out; record it as a failure to run only if the owner agrees, else repeat"
else
  say "OI-1: CONDITION NOT MET (handler '$after', exit $rc_after; 126 and 127 mean the program could not be started at all, an invalid test). W3 returns to the approver"
fi
