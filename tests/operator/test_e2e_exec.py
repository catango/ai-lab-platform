"""The real executors of the end-to-end run against local git repositories (CR-39 plan row 12, T-27, T-34; decision C).

No network: the remotes are bare repositories in a temporary directory, the GitHub side is the fake on loopback behind a real broker and a real stand-in
`gh` that a fixture script starts as a child process. The fixture scripts are not the template's: they only make the calls that the table lists, to show
that the commands, the environment, the path, and the output of the real executors are what the design says. Tokens are invented."""
import http.server
import os
import pathlib
import shutil
import stat
import subprocess
import tempfile
import threading
import tomllib
import unittest
from unittest import mock

import e2e_helpers as h
import helpers
from operator_lib import e2e_broker, e2e_exec, e2e_phases, e2e_pins, process
from operator_lib import e2e_scenario as scenario_lib

FIXTURES = pathlib.Path(__file__).parent / "fixtures" / "e2e"
TOKENS = {role: f"faketoken{role}" + "x" * 20 for role in h.IDS}
TPL = h.RUN_ID + "-tpl"
IDENT = ("-c", "user.name=fixture", "-c", "user.email=fixture" + helpers.AT + "example.invalid")


def git(*args, cwd=None):
    return subprocess.run(["git", *IDENT, *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


SCRIPT = '''#!/usr/bin/env python3
import os, subprocess, sys
mode = sys.argv[1] if len(sys.argv) > 1 else "get"
if mode == "env":
    print("\\n".join(sorted(os.environ)))
elif mode == "leak":
    print("someone" + "@" + "example.invalid", ".".join(["192", "0", "2", "7"]))
elif mode == "delete":
    sys.exit(subprocess.run(["gh", "api", "-X", "DELETE", "repos/%(owner)s/%(run)s"]).returncode)
elif mode == "which":
    print(subprocess.run(["sh", "-c", "command -v gh"], capture_output=True, text=True).stdout.strip())
elif mode == "get":
    sys.exit(subprocess.run(["gh", "api", "repos/%(owner)s/%(run)s"]).returncode)
'''


class RealGit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = pathlib.Path(self.tmp.name)
        self.world = h.World(tokens=TOKENS)
        self.world.__enter__()
        self.addCleanup(self.world.__exit__, None, None, None)
        self.client = self.world.client()
        self.broker = e2e_broker.Broker(self.client, parent=str(self.base)).start()
        self.addCleanup(self.broker.stop)
        self.remotes = {h.RUN_ID: self.bare(h.RUN_ID, scripts=True), TPL: self.bare(TPL, scripts=False, tags=("v0.0.1", "v0.0.2"))}
        self.calls = []

        def run(argv, **kwargs):
            self.calls.append((list(argv), kwargs))
            return process.run(argv, **kwargs)
        scenario = scenario_lib.load(FIXTURES / "scenario.toml")
        ids = {"owner": h.IDS["owner"], "approver": h.IDS["approver"], "machine": h.IDS["machine"]}
        logins = {"owner": h.OWNER, "approver": h.APPROVER, "machine": h.MACHINE}
        self.ex = e2e_exec.RealExecutors(broker=self.broker, scenario=scenario, owner=h.OWNER, run_repo=h.RUN_ID, tpl_repo=TPL,
                                         identity=lambda: {role: (logins[role], ids[role]) for role in logins}, remote_for=self.remotes.__getitem__,
                                         run=run, timeout=60)

    def bare(self, name, *, scripts, tags=()):
        work, bare = self.base / (name + "-work"), self.base / (name + ".git")
        work.mkdir()
        git("init", "-q", "-b", "main", cwd=work)
        (work / "README.md").write_text("# x\n")
        (work / ".template").mkdir()
        (work / ".template" / "manifest.toml").write_text('name = "t"\n')
        (work / ".template" / "state.toml").write_text('version = "0.0.1"\ncommit = "' + "c" * 40 + '"\n')
        if scripts:
            (work / "scripts").mkdir()
            for script in ("review-threads", "initialize-project", "pr-body"):
                (work / "scripts" / script).write_text(SCRIPT % {"owner": h.OWNER, "run": h.RUN_ID})
            (work / "scripts" / "wrong-shell").write_text("#!/bin/sh\necho no\n")
        git("add", "-A", cwd=work)
        git("commit", "-q", "-m", "seed", cwd=work)
        for tag in tags:
            git("tag", tag, cwd=work)
        git("init", "-q", "--bare", "-b", "main", str(bare))
        git("push", "-q", str(bare), "main", "--tags", cwd=work)
        return str(bare)

    def step(self, sid):
        return e2e_phases.STEPS[sid]

    def clone(self):
        outcome = self.ex.git(self.step("S5.clone"), {"repo": h.RUN_ID})
        self.assertEqual(0, outcome.exit_code, outcome.text)

    def started(self):
        return [argv for argv, _ in self.calls]


class TheGitSteps(RealGit):
    def test_clone_branch_commit_push_round_trip(self):
        self.clone()
        self.assertEqual(0, self.ex.git(self.step("S5.branch"), {"branch": "init", "base": "main"}).exit_code)
        pathlib.Path(self.ex.repo, "new.txt").write_text("hello\n")
        self.assertEqual(0, self.ex.git(self.step("S6.commit"), {"branch": "init", "message": "Initialize"}).exit_code)
        pushed = self.ex.git(self.step("S6.push"), {"branch": "init"})
        self.assertEqual(0, pushed.exit_code, pushed.text)
        self.assertEqual(git("rev-parse", "refs/heads/init", cwd=self.remotes[h.RUN_ID]), pushed.facts["sha"])

    def test_an_edit_reports_the_line_and_a_fresh_branch_follows_the_default(self):
        self.clone()
        self.assertEqual(0, self.ex.git(self.step("S7.branch"), {"branch": "edit", "base": "main"}).exit_code)
        edited = self.ex.git(self.step("S7.edit"), {"branch": "edit", "path": "README.md", "line": "- one more", "message": "Edit"})
        self.assertEqual((0, 2), (edited.exit_code, edited.facts["line"]))
        override = self.ex.git(self.step("S7.override"), {"branch": "edit", "path": ".template/overrides.toml", "content": "x = 1\n", "message": "Override"})
        self.assertEqual(0, override.exit_code, override.text)
        pull = self.ex.git(self.step("S10.pull"), {"branch": "main"})
        self.assertEqual(0, pull.exit_code, pull.text)
        self.assertEqual(("0.0.1", "c" * 40), (pull.facts["state_version"], pull.facts["state_commit"]))

    def test_git_runs_with_autocrlf_off_a_private_home_and_nothing_secret(self):
        self.clone()
        self.ex.git(self.step("S5.branch"), {"branch": "b", "base": "main"})
        self.assertEqual("false", git("config", "core.autocrlf", cwd=self.ex.repo))
        tokens = list(TOKENS.values())
        with mock.patch.dict(os.environ, {"GH_TOKEN": "envtoken" + "y" * 24, "GITHUB_TOKEN": "envtoken" + "y" * 24}):
            self.ex.git(self.step("S9.pull"), {"branch": "main"})
        for argv, kwargs in self.calls:
            self.assertIn(argv[0], e2e_exec.ALLOW)
            env = kwargs["extra_env"]
            self.assertEqual(self.ex.home, env["HOME"])
            self.assertEqual("1", env["GIT_CONFIG_NOSYSTEM"])
            self.assertTrue(kwargs["path"].startswith(self.broker.bin + os.pathsep))     # the stand-in `gh` is found first
            for value in [*argv, *env.values(), kwargs["path"]]:
                self.assertFalse(any(token in str(value) for token in tokens + ["envtoken"]), argv)
            self.assertTrue(set(env) <= {"HOME", "GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM", "GIT_TERMINAL_PROMPT", "GIT_ASKPASS", "E2E_BROKER_SOCKET",
                                         "GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"}, sorted(env))
        email = self.calls[-1][1]["extra_env"]["GIT_AUTHOR_EMAIL"]
        self.assertTrue(email.endswith(helpers.AT + "users.noreply.github.com"))

    def git_prompts(self, config_path):
        """The first credential prompt that git builds for a remote that asks for a login, with this global configuration (a local http server answers
        401; the askpass script records the prompt). Returns the prompt text."""
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(401)
                self.send_header("WWW-Authenticate", 'Basic realm="x"')
                self.end_headers()

            def log_message(self, *args):
                pass
        server = http.server.HTTPServer(("localhost", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        record = self.base / f"prompts-{server.server_port}.txt"
        script = self.base / f"record-askpass-{server.server_port}"
        script.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$1\" >> {record}\necho x\n")
        script.chmod(0o700)
        env = dict(self.ex.env(), GIT_CONFIG_GLOBAL=str(config_path), GIT_ASKPASS=str(script), PATH=os.defpath)
        subprocess.run(["git", "ls-remote", f"http://localhost:{server.server_port}/{h.OWNER}/{h.RUN_ID}.git"], env=env, capture_output=True, timeout=60)
        prompts = record.read_text().splitlines()
        return prompts[0], server.server_port

    def test_git_puts_the_repository_path_in_the_prompt_and_the_broker_answers_only_for_the_run(self):
        """`credential.useHttpPath` is what lets the broker limit the token to the run's two repositories: check with git itself."""
        prompt, port = self.git_prompts(self.ex.gitconfig)
        self.assertEqual(f"Username for 'http://localhost:{port}/{h.OWNER}/{h.RUN_ID}.git': ", prompt)
        plain = self.base / "plain-gitconfig"
        plain.write_text(pathlib.Path(self.ex.gitconfig).read_text().replace("\tuseHttpPath = true\n", ""))
        without, port2 = self.git_prompts(plain)
        self.assertEqual(f"Username for 'http://localhost:{port2}': ", without)      # git sends no path unless told to
        as_github = prompt.replace(f"http://localhost:{port}", "https://github.com")
        self.assertEqual({"answer": "x-access-token"}, self.broker.handle({"op": "askpass", "prompt": as_github}))
        self.assertIn("answer", self.broker.handle({"op": "askpass", "prompt": as_github.replace("Username", "Password")}))
        other = as_github.replace(h.RUN_ID, "e2e-zzzzzzzz")
        self.assertEqual(["refused"], list(self.broker.handle({"op": "askpass", "prompt": other})))
        self.assertEqual(["refused"], list(self.broker.handle({"op": "askpass", "prompt": without.replace(f"http://localhost:{port2}", "https://github.com")})))

    def test_the_tag_read_is_anonymous_and_lists_the_tags(self):
        outcome = self.ex.git(self.step("S9.tag-read"), {"repo": TPL})
        self.assertEqual((0, ["v0.0.1", "v0.0.2"]), (outcome.exit_code, outcome.facts["tags"]))
        env = self.calls[-1][1]["extra_env"]
        self.assertNotIn("GIT_ASKPASS", env)
        self.assertNotIn("E2E_BROKER_SOCKET", env)

    def test_a_repository_branch_or_path_outside_the_run_is_refused(self):
        self.assertEqual(1, self.ex.git(self.step("S5.clone"), {"repo": "e2e-zzzzzzzz"}).exit_code)
        self.assertEqual(1, self.ex.git(self.step("S9.tag-read"), {"repo": h.RUN_ID}).exit_code)
        self.clone()
        for branch in ("-x", "a..b", "x.lock", "x/", "", "a b"):
            with self.subTest(branch=branch):
                self.assertEqual(1, self.ex.git(self.step("S5.branch"), {"branch": branch, "base": "main"}).exit_code)
        for path in ("../x", "/etc/passwd", "a/../../x", "a\\b", ".", ""):
            with self.subTest(path=path):
                self.assertEqual(1, self.ex.git(self.step("S8.fix"), {"branch": "main", "path": path, "line": "x", "message": "m"}).exit_code)
        os.symlink("/etc", os.path.join(self.ex.repo, "link"))
        self.assertEqual(1, self.ex.git(self.step("S7.override"), {"branch": "main", "path": "link/x", "content": "x", "message": "m"}).exit_code)

    def test_a_path_with_a_git_segment_is_refused_and_nothing_is_written_there(self):
        self.clone()
        for path in (".git/config", ".git/hooks/pre-commit", "a/.git/config", ".GIT/config", ".Git/hooks/x", "sub/.git"):
            for sid, params in (("S7.override", {"content": "x"}), ("S8.fix", {"line": "x"}), ("S7.edit", {"line": "x"})):
                with self.subTest(path=path, step=sid):
                    outcome = self.ex.git(self.step(sid), {"branch": "main", "path": path, "message": "m", **params})
                    self.assertEqual(1, outcome.exit_code)
        self.assertFalse(os.path.exists(os.path.join(self.ex.repo, ".git", "hooks", "pre-commit")))
        self.assertFalse(os.path.exists(os.path.join(self.ex.repo, "a")))
        # names that merely start with .git are fine
        self.assertEqual(0, self.ex.git(self.step("S7.override"), {"branch": "main", "path": ".github/x.toml", "content": "x = 1\n", "message": "m"}).exit_code)
        self.assertEqual(0, self.ex.git(self.step("S7.override"), {"branch": "main", "path": ".gitignore", "content": "x\n", "message": "m"}).exit_code)

    def test_only_git_python3_and_bash_are_ever_started(self):
        self.clone()
        self.ex.git(self.step("S5.branch"), {"branch": "b", "base": "main"})
        self.ex.script(self.step("S6.body"), ["init"], {})
        self.assertTrue(self.started())
        self.assertEqual({"git", "python3"}, {argv[0] for argv in self.started()})
        self.assertTrue(all(argv[0] in ("git", "python3", "bash") for argv in self.started()))


class TheScripts(RealGit):
    def setUp(self):
        super().setUp()
        self.clone()

    def run_script(self, sid, argv, **params):
        return self.ex.script(self.step(sid), argv, params)

    def test_a_script_reaches_github_only_through_the_stand_in_and_the_policy_client(self):
        outcome = self.run_script("S8.list", ["get"], pr=7)   # the fixture script asks for the run repository
        self.assertEqual(1, outcome.exit_code)               # the fake has no such repository yet: the stand-in passes a 404 on as a failure
        self.world.fake.new_repo(h.OWNER, h.RUN_ID, topics=["e2e-throwaway"])
        outcome = self.run_script("S8.list", ["get"], pr=7)
        self.assertEqual(0, outcome.exit_code, outcome.text)
        self.assertIn(h.RUN_ID, outcome.text)
        self.assertEqual("GET", self.broker.log[-1][0])
        self.assertEqual([], self.world.fake.writes())

    def test_a_request_outside_the_grammar_or_the_policy_is_refused(self):
        self.world.fake.new_repo(h.OWNER, h.RUN_ID, topics=["e2e-throwaway"])
        outcome = self.run_script("S8.list", ["delete"], pr=7)
        self.assertEqual(1, outcome.exit_code)
        self.assertEqual([], self.world.fake.writes())
        self.assertIn(h.RUN_ID, "".join(self.world.fake.repos))

    def test_the_child_environment_holds_no_token_and_no_inherited_variable(self):
        with mock.patch.dict(os.environ, {"GH_TOKEN": "envtoken" + "y" * 24, "SOME_SECRET": "z"}):
            outcome = self.run_script("S8.list", ["env"], pr=7)
        names = outcome.text.split()
        self.assertEqual(0, outcome.exit_code, outcome.text)
        for name in ("GH_TOKEN", "GITHUB_TOKEN", "SOME_SECRET"):
            self.assertNotIn(name, names)
        self.assertIn("GIT_ASKPASS", names)
        self.assertIn("E2E_BROKER_SOCKET", names)

    def test_the_stand_in_is_first_on_the_path_and_there_is_no_gh_binary_in_use(self):
        outcome = self.run_script("S8.list", ["which"], pr=7)
        self.assertEqual(os.path.join(self.broker.bin, "gh"), outcome.text.strip())

    def test_output_is_sanitised_before_the_engine_sees_it(self):
        outcome = self.run_script("S8.list", ["leak"], pr=7)
        self.assertEqual(0, outcome.exit_code)
        self.assertEqual("<email> <ip>", outcome.text.strip())

    def test_a_script_with_another_interpreter_is_refused_and_nothing_starts_for_it(self):
        before = len(self.started())
        scenario = self.ex.scenario
        step = mock.Mock(form="threads-list")
        with mock.patch.object(scenario_lib, "form_by_id", return_value={"id": "threads-list", "script": "wrong-shell", "args": []}):
            outcome = self.ex.script(step, [], {})
        self.assertEqual(1, outcome.exit_code)
        self.assertEqual(before, len(self.started()))
        self.assertIsNotNone(scenario)

    def test_the_run_configuration_is_written_into_the_work_directory_only(self):
        config = os.path.join(self.broker.work, "run-config.toml")
        outcome = self.run_script("S5.dry-run", ["--config", config, "--dry-run"])
        self.assertEqual(0, outcome.exit_code, outcome.text)
        self.assertEqual(0o600, stat.S_IMODE(os.stat(config).st_mode))
        text = pathlib.Path(config).read_text()
        for token in TOKENS.values():
            self.assertNotIn(token, text)
        self.assertIn("approver_id", text)
        elsewhere = os.path.join(self.tmp.name, "elsewhere.toml")
        self.assertEqual(1, self.run_script("S5.dry-run", ["--config", elsewhere, "--dry-run"]).exit_code)
        self.assertFalse(os.path.exists(elsewhere))

    def test_the_configured_architectures_are_the_legs_and_only_a_known_runner_is_accepted(self):
        """`gate_arches` are the architectures written into the generated project's configuration; its ci.yml plans one leg `quality-gate-<arch>` for each."""
        config = os.path.join(self.broker.work, "run-config.toml")
        self.assertEqual({"amd64": "ubuntu-24.04"}, e2e_pins.RUNNERS)
        self.assertEqual(0, self.run_script("S5.dry-run", ["--config", config, "--dry-run"]).exit_code)
        parsed = tomllib.loads(pathlib.Path(config).read_text())
        self.assertEqual([{"name": "amd64", "runner": "ubuntu-24.04", "runner_private": "ubuntu-24.04"}], parsed["architectures"])
        for arches in (("amd64", "arm64"), ("arm64",), (), ("amd64", "amd64x")):
            with self.subTest(arches=arches):
                self.ex.gate_arches = arches
                if os.path.exists(config):
                    os.unlink(config)
                outcome = self.run_script("S5.dry-run", ["--config", config, "--dry-run"])     # a StepError, not a KeyError, and nothing is written
                self.assertEqual((1, "an architecture that the run has no runner label for"), (outcome.exit_code, outcome.text))
                self.assertFalse(os.path.exists(config))


if __name__ == "__main__":
    unittest.main()
