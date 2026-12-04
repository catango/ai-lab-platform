"""The `gh` stand-in and the `GIT_ASKPASS` helper of the end-to-end run (CR-39 design 15.3, Q25 option A, plan row 12; T-27).

They run in the children of the wrapper (the template's scripts, `git`), hold no token, and ask the broker (`e2e_broker`) over the Unix socket that
`E2E_BROKER_SOCKET` names. The stand-in accepts only the argument forms of the grammar (`e2e_grammar`), forwards the request that it builds, and
prints the answer as `gh api` does: the body on standard output, and exit status 1 with a line on standard error for an HTTP status of 300 or
more. The helper answers a git credential prompt with whatever the broker returns and nothing else. Standard library only.
"""
import json
import os
import socket
import sys

from . import e2e_grammar

ENV_SOCKET = "E2E_BROKER_SOCKET"
MAX_LINE = 4 * 1024 * 1024
TIMEOUT = 120


def ask(path, message, timeout=TIMEOUT):
    """Send one JSON line to the broker at `path` and return its one JSON line as a dict."""
    data = (json.dumps(message, separators=(",", ":")) + "\n").encode("utf-8")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(timeout)
        conn.connect(path)
        conn.sendall(data)
        buffer = b""
        while b"\n" not in buffer and len(buffer) <= MAX_LINE:
            chunk = conn.recv(65536)
            if not chunk:
                break
            buffer += chunk
    reply = json.loads(buffer.split(b"\n", 1)[0].decode("utf-8"))
    if not isinstance(reply, dict):
        raise ValueError("the broker's answer is not an object")
    return reply


def _say(stream, text):
    stream.write(text + "\n")


def gh_cli(args=None, *, env=None, stdin=None, out=None, err=None, ask_fn=ask, grammar=None):
    """The `gh` command: exit status 0 for a 2xx answer, 1 for anything else."""
    args = list(sys.argv[1:] if args is None else args)
    env = os.environ if env is None else env
    out, err = out or sys.stdout, err or sys.stderr
    try:
        grammar = grammar or e2e_grammar.load()
        request = e2e_grammar.parse(grammar, args, (lambda: (stdin or sys.stdin).read(e2e_grammar.MAX_STDIN + 1)))
    except e2e_grammar.Refused as refused:
        _say(err, f"gh: refused by the end-to-end run's stand-in: {refused}")
        return 1
    except e2e_grammar.GrammarError:
        _say(err, "gh: the stand-in's grammar cannot be read")
        return 1
    path = env.get(ENV_SOCKET)
    if not path:
        _say(err, "gh: the credential broker of the end-to-end run is not reachable")
        return 1
    try:
        reply = ask_fn(path, {"op": "gh", "request": request})
    except (OSError, ValueError):
        _say(err, "gh: the credential broker of the end-to-end run is not reachable")
        return 1
    if "refused" in reply or "error" in reply:
        _say(err, "gh: " + str(reply.get("refused") or reply.get("error"))[:300])
        return 1
    status, body = reply.get("status"), reply.get("body")
    if isinstance(status, bool) or not isinstance(status, int):
        _say(err, "gh: the broker's answer has no status")
        return 1
    if body is not None:
        _say(out, json.dumps(body, ensure_ascii=False, separators=(",", ":")))
    if status >= 300:
        _say(err, f"gh: HTTP {status}")
        return 1
    return 0


def askpass_cli(args=None, *, env=None, out=None, ask_fn=ask):
    """The `GIT_ASKPASS` helper: prints the broker's answer to the prompt in the one argument, or nothing and status 1."""
    args = list(sys.argv[1:] if args is None else args)
    env = os.environ if env is None else env
    out = out or sys.stdout
    path = env.get(ENV_SOCKET)
    if len(args) != 1 or not path:
        return 1
    try:
        reply = ask_fn(path, {"op": "askpass", "prompt": args[0]})
    except (OSError, ValueError):
        return 1
    answer = reply.get("answer")
    if not isinstance(answer, str):
        return 1
    _say(out, answer)
    return 0
