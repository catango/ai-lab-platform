"""The credential broker of the end-to-end run (CR-39 design 15.3, Q25 option A, plan row 12; T-27).

The broker runs in a thread of the wrapper, in a private directory (mode 0700) with a Unix socket (mode 0600), for the length of one run. It answers
the `gh` stand-in and the `GIT_ASKPASS` helper (`e2e_standin`), which run in the children and hold no token:

- `gh` requests go through the policy client, as the machine role: the policy table and the GraphQL allow-list of row 11 judge each one, so a request
  that the table does not list comes back refused. The token stays in the policy client.
- A git credential prompt is answered only for the two repositories of the run on the git host (`https://github.com/<owner>/<run>.git` and `-tpl.git`;
  git puts the path in the prompt because the executors set `credential.useHttpPath`), with a fixed user name and the machine token.

The directory also holds the launchers that the children find first on `PATH` (`gh`) and as `GIT_ASKPASS`. `stop` closes the socket and removes the
whole directory. Standard library only (a local socket is no network endpoint).
"""
import json
import os
import re
import shutil
import socket
import stat
import struct
import tempfile
import threading
import urllib.parse

from pr_contract.errors import ApiError, NotFound

from . import e2e_policy as pol
from . import e2e_standin as standin

USERNAME = "x-access-token"
_PROMPT = re.compile(r"(Username|Password) for '([^'\0\n]{1,300})': ?")
_LAUNCHER = "#!/usr/bin/env python3\nimport sys\nsys.path.insert(0, {lib!r})\nfrom operator_lib import e2e_standin\nsys.exit(e2e_standin.{entry}())\n"
LIB_DIR = os.path.normpath(os.path.join(os.path.dirname(os.path.realpath(__file__)), ".."))


class Broker:
    def __init__(self, client, *, role="machine", parent=None, lib_dir=LIB_DIR):
        self.client, self.role = client, role
        self.root = tempfile.mkdtemp(prefix="e2e-run-", dir=parent)   # mode 0700
        os.chmod(self.root, 0o700)
        self.bin = os.path.join(self.root, "bin")
        self.work = os.path.join(self.root, "work")
        self.socket_path = os.path.join(self.root, "broker.sock")
        for path in (self.bin, self.work):
            os.mkdir(path, 0o700)
        self.log = []          # (method, path, status, body) of every request that went through the client, in memory only
        self.refusals = 0
        self._server = None
        self._thread = None
        self._stop = threading.Event()
        self._lib = lib_dir
        self._write_launchers()

    def _write_launchers(self):
        for name, entry in (("gh", "gh_cli"), ("askpass", "askpass_cli")):
            path = os.path.join(self.bin, name)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(_LAUNCHER.format(lib=self._lib, entry=entry))
            os.chmod(path, 0o700)

    @property
    def askpass(self):
        return os.path.join(self.bin, "askpass")

    # -- lifecycle
    def start(self):
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        old = os.umask(0o177)
        try:
            server.bind(self.socket_path)
        finally:
            os.umask(old)
        os.chmod(self.socket_path, 0o600)
        server.listen(8)
        server.settimeout(0.2)
        self._server = server
        self._thread = threading.Thread(target=self._serve, name="e2e-broker", daemon=True)
        self._thread.start()
        return self

    def stop(self):
        """Close the socket and remove the directory (idempotent)."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None
        if self._server is not None:
            self._server.close()
            self._server = None
        shutil.rmtree(self.root, ignore_errors=True)

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()
        return False

    # -- serving
    def _serve(self):
        while not self._stop.is_set():
            try:
                conn, _ = self._server.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            with conn:
                try:
                    conn.settimeout(30)
                    if not self._peer_ok(conn):
                        continue
                    reply = self.handle(self._read(conn))
                    conn.sendall((json.dumps(reply, separators=(",", ":")) + "\n").encode("utf-8"))
                except (OSError, ValueError):
                    continue
                except Exception:   # noqa: BLE001 - a request that breaks the parser (RecursionError) or a bug must not end the thread: later calls would look unreachable
                    try:
                        conn.sendall(b'{"refused":"the request could not be processed"}\n')
                    except OSError:
                        pass

    @staticmethod
    def _peer_ok(conn):
        """The peer is a process of the same user (where the system tells: SO_PEERCRED)."""
        if not hasattr(socket, "SO_PEERCRED"):
            return True
        creds = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
        return struct.unpack("3i", creds)[1] == os.getuid()

    @staticmethod
    def _read(conn):
        buffer = b""
        while b"\n" not in buffer:
            chunk = conn.recv(65536)
            if not chunk or len(buffer) > standin.MAX_LINE:
                raise ValueError("no complete request")
            buffer += chunk
        return json.loads(buffer.split(b"\n", 1)[0].decode("utf-8"))

    def handle(self, message):
        """The answer to one request (a dict). Never holds a token; a refusal holds the fixed text of the policy."""
        if not isinstance(message, dict):
            return {"refused": "not a request"}
        if message.get("op") == "gh":
            return self._gh(message.get("request"))
        if message.get("op") == "askpass":
            return self._askpass(message.get("prompt"))
        return {"refused": "unknown request"}

    def _gh(self, request):
        if not isinstance(request, dict) or set(request) != {"method", "path", "body"} or not isinstance(request["method"], str) \
                or not isinstance(request["path"], str) or not (request["body"] is None or isinstance(request["body"], dict)):
            return {"refused": "not a request of the stand-in"}
        try:
            reply = self.client.request(self.role, request["method"], request["path"], request["body"])
        except pol.PolicyViolation as violation:
            self.refusals += 1
            return {"refused": f"refused by the policy of the end-to-end run ({violation})"}
        except pol.RateLimited:
            return {"error": "rate limited"}
        except (ApiError, NotFound):
            return {"error": "the request failed"}
        self.log.append((request["method"], request["path"], reply.status, reply.body))
        return {"status": reply.status, "body": reply.body}

    def _askpass(self, prompt):
        found = _PROMPT.fullmatch(prompt) if isinstance(prompt, str) else None
        if not found:
            return {"refused": "not a git credential prompt"}
        url = urllib.parse.urlsplit(found.group(2))
        try:
            port = url.port
        except ValueError:
            port = -1
        try:
            allowed = {self.client.git_remote(name) for name in (self.client.scope.run, self.client.scope.tpl)}
        except (AttributeError, pol.PolicyViolation):
            allowed = set()
        # `credential.useHttpPath=true` (GITCONFIG of the executors) makes git put the path of the remote in the prompt, so the answer can be limited to
        # the run's two repositories: /<owner>/<run>.git and /<owner>/<run>-tpl.git
        if url.scheme != "https" or url.hostname != pol.GIT_HOST or port is not None or url.path not in allowed \
                or url.query or url.fragment or "?" in found.group(2) or "#" in found.group(2):
            return {"refused": "the helper answers only for the repositories of the run on the git host"}
        if found.group(1) == "Username":
            return {"answer": USERNAME}
        secret = self.client.git_credential(self.role)
        return {"answer": secret} if secret else {"refused": "no credential for this role"}
