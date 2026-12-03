#!/usr/bin/env bash
# CR-88 open-items check, Linux side (run inside the WSL distribution). DRAFT, UNRUN.
#
# Read-only by default: it prints names, counts, and yes/no only (no user name, path of a home,
# address, key, or token). Only --handler-test changes anything: it writes to the kernel's
# binfmt_misc handler (not persistent, it is restored before the script ends) and needs root.
#
# Items: OI-1 root test of the handler disable (condition of WD-1 change 1, before W2);
#        OI-2 keys of /etc/wsl.conf (a fresh image ships [boot] systemd only: any other key was added);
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
                       (for example a copy of whoami.exe under /tmp), readable and executable by the AI user;
                       it is run through bash's exec, so nothing but bash is needed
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
binfmt=/proc/sys/fs/binfmt_misc

# Interop entries: every binfmt_misc entry named WSLInterop* or whose interpreter line is /init.
# (That WSL registers its interop handler with the interpreter /init is Not verified; the name test
# is the second way in. The report lists every entry it counts, so a late second entry shows.)
interop_entries() {
  local f n
  [[ -d $binfmt ]] || return 0
  for f in "$binfmt"/*; do
    [[ -f $f ]] || continue
    n=${f##*/}
    case $n in register | status) continue ;; esac
    if [[ $n == WSLInterop* ]] || grep -qx 'interpreter /init' -- "$f" 2>/dev/null; then
      printf '%s\n' "$n"
    fi
  done
}

entry_state() {
  head -n 1 -- "$binfmt/$1" 2>/dev/null || say unreadable
}

# absent: no interop entry; enabled: at least one is enabled; disabled: all are disabled.
handler_state() {
  local n any=0 en=0
  while read -r n; do
    [[ -n $n ]] || continue
    any=1
    if [[ $(entry_state "$n") != disabled ]]; then en=1; fi
  done < <(interop_entries)
  if ((any == 0)); then
    say absent
  elif ((en == 1)); then
    say enabled
  else
    say disabled
  fi
}

entries_report() {
  local n out=""
  while read -r n; do
    [[ -n $n ]] || continue
    out+="$n=$(entry_state "$n") "
  done < <(interop_entries)
  printf '%s' "${out:-none}"
}

say "CR-88 open items, Linux side (names, counts, yes/no only)"

# ---- facts that every item needs
say "ID: VERSION_ID=$(. /etc/os-release && printf '%s' "${VERSION_ID:-unknown}")"
say "ID: running as uid zero: $([[ $(id -u) -eq 0 ]] && echo yes || echo no)"
say "ID: systemd is process 1: $([[ $(ps -p 1 -o comm= 2>/dev/null) == systemd ]] && echo yes || echo no)"
say "ID: interop binfmt_misc entries (name=state): $(entries_report)"
say "ID: interop handler state (all entries): $(handler_state)"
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
    say "OI-2: [automount] ldconfig is present (a fresh image does not ship it: it fails as an unknown key, design LW-5)"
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
# Any listening TCP socket not bound to a loopback address: the whole IPv4 loopback block (first octet 127;
# the resolver stub of systemd-resolved is one), ::1, and the IPv4-mapped form of the block. /proc/net/tcp
# holds addresses as little-endian hex, so an address with first octet 127 ends in 7F; the checks use substr()
# because older mawk lacks regular-expression repetition.
nonloop_ports=""
nonloop_n=0
while read -r h; do
  [[ -n $h ]] || continue
  nonloop_ports+="$((16#$h)) "
  nonloop_n=$((nonloop_n + 1))
done < <(awk '
  FNR > 1 && $4 == "0A" {
    split($2, a, ":"); addr = a[1]; l = length(addr)
    loop = (l == 8 && substr(addr, 7, 2) == "7F") || \
      (l == 32 && (addr == "00000000000000000000000001000000" || \
        (substr(addr, 1, 24) == "0000000000000000FFFF0000" && substr(addr, 31, 2) == "7F")))
    if (!loop) print a[2]
  }' /proc/net/tcp /proc/net/tcp6 2>/dev/null | sort -u)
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
mapfile -t entries < <(interop_entries)
((${#entries[@]} > 0)) || fail "no interop entry under binfmt_misc (nothing to disable: record that no entry exists)"
declare -A prev
for n in "${entries[@]}"; do
  [[ -w $binfmt/$n ]] || fail "an interop entry is not writable"
  prev[$n]=$(entry_state "$n")
done

before=$(handler_state)
say "OI-1: interop entries before (name=state): $(entries_report)"
if ((dry_run)); then
  say "OI-1: dry run: would run the program as the AI user (20 s limit), write 0 to each of the ${#entries[@]} interop entries, run it again, restore every entry that was enabled"
  exit 0
fi

# The program runs through bash's exec, which names why an exec failed; only the class is printed, never a path.
prog_rc=0
prog_kind=""
run_prog() {
  local out
  prog_rc=0
  # shellcheck disable=SC2016 # $1 is meant to expand in the inner bash, not here
  out=$(LC_ALL=C timeout 20 runuser -u "$ai_user" -- bash -c 'exec "$1"' _ "$win_prog" 2>&1 >/dev/null) || prog_rc=$?
  if ((prog_rc == 0)); then
    prog_kind=ran
  elif ((prog_rc == 124)); then
    prog_kind=timeout
  elif [[ $out == *"Exec format error"* ]]; then
    prog_kind=ENOEXEC
  elif [[ $out == *"Permission denied"* ]]; then
    prog_kind=EACCES
  elif [[ $out == *"No such file"* ]]; then
    prog_kind=ENOENT
  else
    prog_kind=other
  fi
}

run_prog
say "OI-1: program run with the handler '$before': exit $prog_rc, class $prog_kind (the approver's test saw exit 1 and a vsock accept timeout: class other)"
case $prog_kind in
  ran)
    say "OI-1: STOP, WA-U3 FAILED: a Windows program ran as the AI user although interop is configured off. Nothing was changed. Run lab-check and tell the approver"
    exit 3
    ;;
  EACCES | ENOENT)
    say "OI-1: INVALID TEST: the program could not be started at all ($prog_kind). Nothing was changed. Fix the copy and repeat"
    exit 2
    ;;
esac

restore() {
  local n
  for n in "${entries[@]}"; do
    if [[ ${prev[$n]} == enabled ]]; then echo 1 >"$binfmt/$n" 2>/dev/null || true; fi
  done
}
trap restore EXIT
for n in "${entries[@]}"; do echo 0 >"$binfmt/$n"; done
after=$(handler_state)
say "OI-1: interop entries after the write (name=state): $(entries_report)"
run_prog
say "OI-1: program run with the handler '$after': exit $prog_rc, class $prog_kind (expected: ENOEXEC, the kernel has no handler for the file)"
restore
trap - EXIT
say "OI-1: interop entries restored (name=state): $(entries_report)"

if [[ $after != disabled ]]; then
  say "OI-1: CONDITION NOT MET: the interop entries do not all read disabled after the write (state '$after'). W2 does not start; the approver decides"
elif [[ $prog_kind == ENOEXEC ]]; then
  say "OI-1: CONDITION MET: every interop entry reads disabled and the copied Windows program cannot be executed (ENOEXEC). W2 may add the boot unit"
elif [[ $prog_kind == timeout ]]; then
  say "OI-1: INCOMPLETE: the program timed out; repeat, and record it as a failure to run only if the approver agrees"
elif [[ $prog_kind == ran ]]; then
  say "OI-1: CONDITION NOT MET, WA-U3 FAILED: the Windows program ran with every interop entry disabled. W2 does not start; the approver decides"
else
  say "OI-1: CONDITION NOT MET: class $prog_kind (exit $prog_rc) is not ENOEXEC; the program was started or failed in another way. W2 does not start; the approver decides"
fi
