"""The real executors of the end-to-end run (CR-39 design 15.3 and 15.5, plan row 12): `git` and the template's scripts, run as the machine account.

`RealExecutors` implements the `Executors` interface of the engine. It runs only `git`, `python3`, and `bash` (T-34), through `operator_lib.process`
(no shell, a fixed allowlist), from a throwaway work directory with a minimal child environment: the stand-in `gh` first on `PATH`, `GIT_ASKPASS`
pointing at the broker's helper, a private `HOME`, and no token in `argv` or the environment (the broker holds the one credential, in the wrapper's
memory). Output is sanitised (`sanitize.scrub`) before the engine sees it. Each step returns an `Outcome(exit_code, text, facts)` with the facts that
the engine's assertions read; the fake of `tests/operator/e2e_fake_executors.py` is the specification of their names (`e2e_engine_pr`).

Git runs with `core.autocrlf=false`, in the global configuration of the private home and on the command line of the steps that this module starts.
"""
import json
import os
import re

from . import e2e_exec_facts as facts_lib
from . import e2e_scenario as scenario_lib
from . import process
from .e2e_engine import Executors, Outcome
from .e2e_pins import RUNNERS
from .sanitize import scrub

ALLOW = frozenset({"git", "python3", "bash"})
AT = "@"
MAX_TEXT = 60000
_BRANCH = re.compile(r"(?!-)[A-Za-z0-9._/-]{1,99}")
_SCRIPT = re.compile(r"[a-z][a-z-]{0,39}")
STATE = ".template/state.toml"
MANIFEST = ".template/manifest.toml"
OVERRIDES = ".template/overrides.toml"
GITCONFIG = "[core]\n\tautocrlf = false\n\tfileMode = true\n[init]\n\tdefaultBranch = main\n[credential]\n\thelper =\n\tuseHttpPath = true\n[advice]\n\tdetachedHead = false\n"


class StepError(Exception):
    """A step cannot start (a path or a name outside what the run allows). The message is fixed text."""


class RealExecutors(Executors):
    """`broker` gives the work directory, the launchers, and the socket; `identity()` returns {role: (login, id or None)}; `remote_for(name)` the
    https URL of a repository of this run (tests give a local path); `gate_arches` the architectures of the run's configuration."""

    def __init__(self, *, broker, scenario, owner, run_repo, tpl_repo, identity, remote_for, gate_arches=("amd64",), run=process.run, timeout=300):
        self.broker, self.scenario = broker, scenario
        self.owner, self.run_repo, self.tpl_repo = owner, run_repo, tpl_repo
        self.identity, self.remote_for, self.gate_arches = identity, remote_for, tuple(gate_arches)
        self.process, self.timeout = run, timeout
        self.home = os.path.join(broker.work, "home")
        self.repo = os.path.join(broker.work, "repo")
        os.makedirs(self.home, mode=0o700, exist_ok=True)
        self.gitconfig = os.path.join(self.home, "gitconfig")
        with open(self.gitconfig, "w", encoding="utf-8") as handle:
            handle.write(GITCONFIG)
        self.listed_removals = None
        self.commands = []   # the argv of every command that was started (no token is in any of them), for the tests

    # -- processes
    def env(self, *, anonymous=False):
        env = {"HOME": self.home, "GIT_CONFIG_GLOBAL": self.gitconfig, "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"}
        who = self.identity().get("machine")
        if who and who[0]:
            email = f"{who[1]}+{who[0]}" if who[1] else who[0]
            env.update(GIT_AUTHOR_NAME=who[0], GIT_COMMITTER_NAME=who[0], GIT_AUTHOR_EMAIL=f"{email}{AT}users.noreply.github.com",
                       GIT_COMMITTER_EMAIL=f"{email}{AT}users.noreply.github.com")
        if not anonymous:
            env.update(GIT_ASKPASS=self.broker.askpass, E2E_BROKER_SOCKET=self.broker.socket_path)
        return env

    def path(self):
        return self.broker.bin + os.pathsep + (os.environ.get("PATH") or os.defpath)

    def start(self, argv, *, cwd=None, anonymous=False):
        """Run one command; returns (exit code, scrubbed output, stdout). A command that cannot start or times out has exit 127 or 124."""
        self.commands.append(tuple(argv))
        try:
            result = self.process(list(argv), allow=ALLOW, extra_env=self.env(anonymous=anonymous), cwd=cwd or self.repo, path=self.path(),
                                  timeout=self.timeout)
        except process.CommandMissing:
            return 127, "the command is not installed", ""
        except process.CommandTimeout:
            return 124, "the command timed out", ""
        return result.returncode, scrub(result.stdout + result.stderr)[:MAX_TEXT], result.stdout

    def git_(self, *args, cwd=None, anonymous=False):
        return self.start(["git", "-c", "core.autocrlf=false", *args], cwd=cwd, anonymous=anonymous)

    def chain(self, *commands):
        """Run git commands in order; the Outcome of the first one that fails, else of the last."""
        code, text, out = 0, "", ""
        for args in commands:
            code, text, out = self.git_(*args)
            if code != 0:
                break
        return code, text, out

    def head(self):
        code, _, out = self.git_("rev-parse", "HEAD")
        return out.strip() if code == 0 and re.fullmatch(r"[0-9a-f]{40}", out.strip()) else None

    # -- files
    def file_path(self, rel, *, create=False):
        """The absolute path of a file inside the work tree; a link, an absolute path, a `..` segment, or a `.git` segment raises StepError."""
        if not isinstance(rel, str) or rel.startswith("/") or "\\" in rel or any(p in ("", ".", "..") or p.lower() == ".git" for p in rel.split("/")):
            raise StepError("a path outside the work tree")
        current = self.repo
        for part in rel.split("/"):
            current = os.path.join(current, part)
            if os.path.islink(current):
                raise StepError("a link inside the work tree")
        if not create and not os.path.isfile(current):
            raise StepError("no such file in the work tree")
        os.makedirs(os.path.dirname(current), exist_ok=True)
        return current

    def append_line(self, rel, line):
        path = self.file_path(rel)
        with open(path, "rb") as handle:
            data = handle.read()
        if data and not data.endswith(b"\n"):
            data += b"\n"
        data += line.encode("utf-8") + b"\n"
        with open(path, "wb") as handle:
            handle.write(data)
        return data.count(b"\n")

    def tracked(self):
        code, _, out = self.git_("ls-files", "-z")
        return [p for p in out.split("\0") if p] if code == 0 else []

    def read(self, rel):
        try:
            with open(self.file_path(rel), "rb") as handle:
                return handle.read()
        except (OSError, StepError):
            return b""

    def branch(self, name):
        if not isinstance(name, str) or not _BRANCH.fullmatch(name) or ".." in name or name.endswith(("/", ".lock")):
            raise StepError("a branch name outside what the run uses")
        return name

    # -- git
    def git(self, step, params):
        handler = getattr(self, "g_" + step.sid.replace(".", "_").replace("-", "_"), None)
        if handler is None:
            return Outcome(1, "a git step that this executor does not know")
        try:
            return handler(params)
        except StepError as error:
            return Outcome(1, str(error))

    def url(self, name):
        return self.remote_for(name)

    def g_S5_clone(self, params):
        name = params.get("repo")
        if name not in (self.run_repo, self.tpl_repo):
            raise StepError("a repository outside this run")
        code, text, _ = self.git_("clone", "-c", "core.autocrlf=false", "-c", "core.fileMode=true", "-q", self.url(name), self.repo, cwd=self.broker.work)
        return Outcome(code, text)

    def g_S5_branch(self, params):
        return Outcome(*self.git_("switch", "-q", "-c", self.branch(params["branch"]))[:2])

    def g_S6_commit(self, params):
        code, text, _ = self.chain(("add", "-A"), ("commit", "-q", "-m", params["message"]))
        return Outcome(code, text)

    def push(self, params):
        branch = self.branch(params["branch"])
        code, text, _ = self.git_("push", "-q", "origin", f"refs/heads/{branch}:refs/heads/{branch}")
        sha = self.head() if code == 0 else None
        return Outcome(code if sha or code else 1, text, {"sha": sha})

    g_S6_push = g_S7_push = g_S7_push2 = g_S8_push = push

    def fresh_branch(self, params, new=None):
        base = self.branch(params["branch"] if new is None else params["base"])
        steps = [("fetch", "-q", "origin"), ("switch", "-q", base), ("merge", "-q", "--ff-only", f"origin/{base}")]
        if new is not None:
            steps.append(("switch", "-q", "-c", self.branch(new)))
        return self.chain(*steps)

    def g_S7_branch(self, params):
        code, text, _ = self.fresh_branch(params, params["branch"])
        return Outcome(code, text)

    def g_S9_pull(self, params):
        code, text, _ = self.fresh_branch(params)
        return Outcome(code, text)

    def g_S10_pull(self, params):
        code, text, _ = self.fresh_branch(params)
        version, commit = facts_lib.parse_state(self.read(STATE).decode("utf-8", "replace"))
        return Outcome(code, text, {"state_version": version, "state_commit": commit})

    def commit_file(self, rel, message):
        return self.chain(("add", "--", rel), ("commit", "-q", "-m", message))

    def g_S7_edit(self, params):
        lines = self.append_line(params["path"], params["line"])
        code, text, _ = self.commit_file(params["path"], params["message"])
        return Outcome(code, text, {"line": lines})

    def g_S8_fix(self, params):
        self.append_line(params["path"], params["line"])
        code, text, _ = self.commit_file(params["path"], params["message"])
        return Outcome(code, text)

    def g_S7_override(self, params):
        path = self.file_path(params["path"], create=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(params["content"])
        code, text, _ = self.commit_file(params["path"], params["message"])
        return Outcome(code, text)

    def g_S9_tag_read(self, params):
        if params.get("repo") != self.tpl_repo:
            raise StepError("a repository outside this run")
        code, text, out = self.start(["git", "-c", "core.autocrlf=false", "-c", "credential.helper=", "ls-remote", "--tags", self.url(self.tpl_repo)],
                                     cwd=self.broker.work, anonymous=True)
        tags = sorted({m.group(1) for m in re.finditer(r"\trefs/tags/([^\s^]+)", out)})
        return Outcome(code, text, {"tags": tags})

    # -- scripts
    def run_config(self):
        who = self.identity()
        if not self.gate_arches or any(arch not in RUNNERS for arch in self.gate_arches):
            raise StepError("an architecture that the run has no runner label for")
        arches = "".join(f'[[architectures]]\nname = "{a}"\nrunner = "{RUNNERS[a]}"\nrunner_private = "{RUNNERS[a]}"\n' for a in self.gate_arches)
        approver_id = who["approver"][1]
        if not isinstance(approver_id, int):
            raise StepError("the approver id is not known yet")
        return "\n".join([
            "[project]", f'name = "{self.run_repo}"', 'description = "A throwaway project of the end-to-end run."', "",
            "[github]", f'owner = "{self.owner}"', f'approver_login = "{who["approver"][0]}"', f"approver_id = {approver_id}",
            f'machine_login = "{who["machine"][0]}"', 'visibility = "public"', "",
            "[template]", f'source = "{self.owner}/{self.tpl_repo}"', "",
            "[workflow]", f'design_repos = ["{self.owner}/design-records"]', "operator_paths = []", "", arches]) + "\n"

    def write_config(self, argv):
        if "--config" not in argv:
            return
        target = os.path.abspath(argv[argv.index("--config") + 1])
        if os.path.dirname(target) != os.path.abspath(self.broker.work) or os.path.islink(target):
            raise StepError("the run configuration belongs in the work directory")
        content = self.run_config()   # validated before the file is created: a refusal leaves nothing behind
        with open(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600), "w", encoding="utf-8") as handle:
            handle.write(content)

    def interpreter(self, name):
        if not _SCRIPT.fullmatch(name):
            raise StepError("not a script name")
        first = self.read(f"scripts/{name}").split(b"\n", 1)[0].decode("utf-8", "replace")
        if not first.startswith("#!"):
            raise StepError("the script has no interpreter line")
        for program in ("python3", "bash"):
            if re.search(rf"(?:^|[/ ]){program}(?:\s|$)", first):
                return program
        raise StepError("the script's interpreter is not python3 or bash")

    def script(self, step, argv, params):
        form = scenario_lib.form_by_id(self.scenario, step.form)
        try:
            program = self.interpreter(form["script"])
            if step.form in ("init", "init-dry-run"):
                self.write_config(argv)
            before = {"head": self.head(), "branches": self.branches(), "posts": self.pulls_posted()}
            code, text, out = self.start([program, f"scripts/{form['script']}", *argv])
            outcome = Outcome(code, text, self.script_facts(step.form, code, out, before))
            if step.form.startswith("body-"):
                outcome.text = scrub(out)[:MAX_TEXT]
            return outcome
        except StepError as error:
            return Outcome(1, str(error))

    def branches(self):
        return self.git_("branch", "--list", "--all")[2]

    def pulls_posted(self):
        return [e for e in self.broker.log if e[0] == "POST" and re.fullmatch(r"/repos/[^/]+/[^/]+/pulls", e[1])]

    def script_facts(self, form, code, out, before):
        name = "f_" + form.replace("-", "_")
        handler = getattr(self, name, None)
        return handler(code, out, before) if handler else {}

    def template_only(self):
        patterns = facts_lib.manifest_class(self.read(MANIFEST).decode("utf-8", "replace"), "template-only")
        return sorted(p for p in self.tracked() if facts_lib.in_class(patterns, p))

    def f_init_dry_run(self, code, out, before):
        listed, announced = facts_lib.parse_removals(out)
        if self.listed_removals is None:
            self.listed_removals = self.template_only()
        clean = self.git_("status", "--porcelain", "--untracked-files=all")[2] == ""
        return {"removals_listed": code == 0 and bool(listed) and sorted(listed) == self.listed_removals and announced == len(listed), "wrote_nothing": clean}

    def f_init(self, code, out, before):
        expected = self.listed_removals or []
        left = sum(1 for p in expected if os.path.lexists(os.path.join(self.repo, p)))
        names = [p for p in self.git_("ls-files", "-z", "--cached", "--others", "--exclude-standard")[2].split("\0") if p]
        files = {rel: self.read(rel) for rel in names}
        return {"template_only_left": left, "unfilled_placeholders": facts_lib.count_placeholders(files), "rulesets": facts_lib.parse_rulesets(out)}

    def f_threads_list(self, code, out, before):
        parsed = facts_lib.parse_threads(out)
        if parsed is None:
            return {}
        roles, excluded = parsed
        return {"kept_roles": roles, "excluded_machine": excluded.get("machine"), "excluded_edited_by_other": excluded.get("edited")}

    def f_threads_reply(self, code, out, before):
        return {"reply_posted": code == 0 and ("replied on" in out or "already replied" in out)}

    def f_sync_check(self, code, out, before):
        lag, up = facts_lib.parse_lag(out)
        return {"lag_releases": lag, "up_to_date": up}

    def f_sync_dry_run(self, code, out, before):
        return {"created_branch": self.branches() != before["branches"], "created_pr": len(self.pulls_posted()) != len(before["posts"]),
                "nothing_to_do": "Nothing to do" in out}

    def f_sync(self, code, out, before):
        overwritten, honoured, seeded = facts_lib.parse_sync_plan(out)
        posted = self.pulls_posted()[len(before["posts"]):]
        pr = posted[-1][3] if posted and isinstance(posted[-1][3], dict) else {}
        head = ((pr.get("head") or {}).get("sha") if isinstance(pr.get("head"), dict) else None) or self.head()
        seeded = [p for p in seeded if p != STATE]
        return {"pr_number": pr.get("number"), "head_sha": head, "draft": pr.get("draft"), "overwritten": overwritten, "overrides_honoured": honoured,
                "seeded_files_changed": seeded}
