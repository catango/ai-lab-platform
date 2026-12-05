"""The wrapper of the end-to-end run, `scripts/operator/e2e` (CR-39 plan row 12): one test per case of T-24, T-27, T-28, T-32, T-33, T-35, and T-49.

T-24 runs with a stub engine, the other groups with the engine of row 11 on the fake GitHub (a loopback server; the socket guard of `e2e_helpers`
stays on) and the fake executors. The real executors run in `test_e2e_exec.py`. All tokens, logins, and ids here are invented."""
import contextlib
import datetime
import io
import json
import os
import pathlib
import shutil
import signal
import stat
import subprocess
import tempfile
import time
import unittest

import helpers
import e2e_fake_executors as ex
import e2e_helpers as h
from operator_lib import e2e_cli, e2e_confirm, e2e_pins, e2e_policy, e2e_pseudo, e2e_report, release
from operator_lib import e2e_scenario as scenario_lib

HERE = pathlib.Path(__file__).parent
FIXTURES = HERE / "fixtures" / "e2e"
PINS_SET = FIXTURES / "pins-set.toml"
PINS_UNSET = FIXTURES / "pins-unset.toml"
PINS_REAL = helpers.OPERATOR_DIR / "e2e-pins.toml"
DESIRED = helpers.OPERATOR_DIR / "github-desired-state.toml"
NOW = datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.timezone.utc)
COMMIT = "a" * 40
CHECK = release.ReleaseCheck(True, COMMIT, "v1.2.3")
TOKENS = {role: f"faketoken{role}" + "x" * 20 for role in h.IDS}   # shaped like a token: letters, digits, underscore
ROLES = ("owner", "approver", "machine")


class Answers:
    """A scripted `input` or `getpass`: the end of the script is the end of input."""

    def __init__(self, values):
        self.values, self.prompts = list(values), []

    def __call__(self, prompt=""):
        self.prompts.append(prompt)
        if not self.values:
            raise EOFError
        return self.values.pop(0)


class StubEngine:
    """Stands in for the engine in the T-24 tests: counts the runs and returns a valid report."""
    runs = 0

    def __init__(self, config, client, recorder, identities):
        self.config = config

    def run(self):
        type(self).runs += 1
        return h.fake_report()


def no_network(request, timeout=None):
    raise AssertionError("this mode must make no network call")


class Opener:
    def open(self, request, timeout=None):
        return no_network(request, timeout)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = pathlib.Path(self.tmp.name)
        self.home, self.parent, self.tpl = base / "home", base / "broker", base / "tpl"
        self.home.mkdir()
        self.parent.mkdir()
        (self.tpl / "template-dev" / "e2e").mkdir(parents=True)
        shutil.copy(FIXTURES / "gh-grammar.toml", self.tpl / "template-dev" / "e2e" / "gh-grammar.toml")
        self.lines = []
        self.scenario = scenario_lib.load(FIXTURES / "scenario.toml")
        StubEngine.runs = 0

    @property
    def state(self):
        return self.home / ".local" / "state" / "operator"

    def code(self, pins=PINS_SET, commit=COMMIT, date="2026-01-02"):
        return e2e_confirm.confirmation_code(commit, e2e_pins.load(pins).digest, date)

    def call(self, *argv, inputs=(), tokens=(), pins=PINS_SET, with_template=True, **over):
        answers, secrets = Answers(inputs), Answers(tokens)
        argv = list(argv) + (["--template-dir", str(self.tpl)] if with_template else [])
        kwargs = dict(environ={"HOME": str(self.home)}, input_fn=answers, getpass_fn=secrets, out=self.lines.append, opener=Opener(),
                      require_release=lambda root, out=print: CHECK, now=NOW,
                      template_loader=lambda directory: (self.scenario, lambda: ex.template_files(h.production())), template_check=lambda d, p: None,
                      pins_path=str(pins), broker_parent=str(self.parent), new_run_id=lambda: h.RUN_ID, desired_path=str(DESIRED), polls=3, sleep=lambda seconds: None,
                      engine_factory=StubEngine, executors_factory=lambda ctx: None)
        kwargs.update(over)
        with contextlib.redirect_stderr(io.StringIO()):
            try:
                code = e2e_cli.main(argv, **kwargs)
            except SystemExit as stop:
                code = stop.code
        return code, answers, secrets

    def apply_inputs(self, code=None, logins=None, retype=None):
        logins = logins or {"owner": h.OWNER, "approver": h.APPROVER, "machine": h.MACHINE}
        return [code or self.code(), *(logins[r] for r in ROLES), retype if retype is not None else logins["owner"]]

    def text(self):
        return "\n".join(self.lines)


class T24ConfirmationCode(Base):
    def test_the_dry_run_prints_the_plan_and_the_code_and_calls_nothing(self):
        code, answers, secrets = self.call()
        self.assertEqual(0, code)
        self.assertEqual(([], []), (answers.prompts, secrets.prompts))   # no token, no typed answer
        self.assertIn(self.code(), self.text())
        self.assertIn("S0", self.text())
        self.assertFalse(self.state.exists())

    def test_the_dry_run_with_the_pin_of_the_repository_says_set_and_the_pin_digest_changes_the_code(self):
        """Plan row 14: the shipped pin is set; its digest is part of the code, so it differs from the fixture pin's code."""
        code, _, _ = self.call(pins=PINS_REAL)
        self.assertEqual(0, code)
        self.assertIn("pin: set", self.text())
        self.assertIn(self.code(PINS_REAL), self.text())
        self.assertNotEqual(self.code(PINS_REAL), self.code(PINS_SET))

    def test_the_dry_run_works_with_an_unset_fixture_pin_and_says_so(self):
        code, _, _ = self.call(pins=PINS_UNSET)
        self.assertEqual(0, code)
        self.assertIn("pin: unset", self.text())
        self.assertIn(self.code(PINS_UNSET), self.text())

    def test_the_code_follows_the_commit_the_pin_and_the_date(self):
        base = self.code()
        self.assertEqual(8, len(base))
        self.assertNotEqual(base, self.code(commit="b" * 40))
        self.assertNotEqual(base, self.code(date="2026-01-03"))
        self.assertNotEqual(base, e2e_confirm.confirmation_code(COMMIT, "0" * 64, "2026-01-02"))
        self.call()
        self.assertIn(base, self.text())

    def test_apply_with_the_right_code_runs_the_engine(self):
        code, _, _ = self.call("--apply", inputs=self.apply_inputs(), tokens=[TOKENS[r] for r in ROLES])
        self.assertEqual(0, code)
        self.assertEqual(1, StubEngine.runs)

    def test_apply_without_the_code_changes_nothing(self):
        for label, inputs in (("a wrong code", ["00000000"]), ("an empty line", [""]), ("the end of input", [])):
            with self.subTest(label):
                self.lines.clear()
                code, _, secrets = self.call("--apply", inputs=inputs, tokens=[TOKENS[r] for r in ROLES])
                self.assertEqual(1, code)
                self.assertEqual(0, StubEngine.runs)
                self.assertEqual([], secrets.prompts)           # no token was asked for
                self.assertFalse(self.state.exists())
                self.assertEqual([], list(self.parent.iterdir()))   # no broker was started

    def test_dry_run_and_apply_together_are_a_usage_error(self):
        code, _, _ = self.call("--dry-run", "--apply")
        self.assertEqual(2, code)
        self.assertEqual(0, StubEngine.runs)

    def test_apply_is_refused_while_the_pin_is_unset(self):
        code, answers, secrets = self.call("--apply", pins=PINS_UNSET, inputs=["00000000"])
        self.assertEqual(1, code)
        self.assertIn("unset", self.text())
        self.assertEqual(([], []), (answers.prompts, secrets.prompts))

    def pins_file(self, arches):
        path = pathlib.Path(self.tmp.name) / "pins.toml"
        path.write_text(PINS_SET.read_text().replace('["amd64"]', arches))
        self.assertIn(arches, path.read_text())
        return path

    def test_apply_with_an_architecture_that_has_no_runner_label_is_refused_before_any_prompt(self):
        for arches in ('["arm64"]', '["amd64", "arm64"]'):
            with self.subTest(arches=arches):
                pins = self.pins_file(arches)
                code, answers, secrets = self.call("--apply", pins=pins, inputs=[self.code(pins)], tokens=[TOKENS[r] for r in ROLES])
                self.assertEqual(1, code)
                self.assertIn("runner label", self.text())
                self.assertEqual(([], []), (answers.prompts, secrets.prompts))
                self.assertEqual(0, StubEngine.runs)

    def test_the_architectures_of_the_pin_reach_the_engine_as_they_are(self):
        seen = []

        class Recording(StubEngine):
            def __init__(self, config, client, recorder, identities):
                seen.append(config.gate_arches)
                super().__init__(config, client, recorder, identities)

        code, _, _ = self.call("--apply", inputs=self.apply_inputs(), tokens=[TOKENS[r] for r in ROLES], engine_factory=Recording)
        self.assertEqual(0, code)
        self.assertEqual([tuple(e2e_pins.load(PINS_SET).gate_arches)], seen)

    def test_the_run_is_refused_unless_head_is_a_release_tag_in_origin_main(self):
        repo = pathlib.Path(self.tmp.name) / "repo"
        repo.mkdir()
        git = lambda *a: subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t" + helpers.AT + "example.invalid", *a],  # noqa: E731
                                        check=True, capture_output=True)
        git("init", "-q", "-b", "main")
        (repo / "f").write_text("x")
        git("add", "f")
        git("commit", "-q", "-m", "one")
        code, answers, _ = self.call("--apply", require_release=release.require_release_commit, root=str(repo), inputs=["00000000"])
        self.assertEqual(1, code)                                # no release tag on HEAD
        self.assertEqual(0, StubEngine.runs)
        self.assertEqual([], answers.prompts)
        self.assertIn("refused", self.text())


class T27Credentials(Base):
    def run_fake(self, inputs=None):
        with h.World(tokens=TOKENS) as world:
            result = self.call("--apply", opener=world.fake.opener(), engine_factory=e2e_cli.engine_lib.Engine,
                               executors_factory=lambda ctx: ex.FakeExecutors(world, ctx.client, ctx.scenario),
                               inputs=inputs or self.apply_inputs(), tokens=[TOKENS[r] for r in ROLES])
            return world, result

    def test_the_tokens_come_from_getpass_only(self):
        secret_in_env = "envtoken" + "y" * 24
        with h.World(tokens=TOKENS) as world:
            code, answers, secrets = self.call("--apply", opener=world.fake.opener(), engine_factory=e2e_cli.engine_lib.Engine,
                                               environ={"HOME": str(self.home), "GH_TOKEN": secret_in_env, "GITHUB_TOKEN": secret_in_env},
                                               executors_factory=lambda ctx: ex.FakeExecutors(world, ctx.client, ctx.scenario),
                                               inputs=self.apply_inputs(), tokens=[TOKENS[r] for r in ROLES])
        self.assertEqual(0, code, self.text())
        self.assertEqual(3, len(secrets.prompts))
        self.assertTrue(all("token" in p and TOKENS["owner"] not in p for p in secrets.prompts))
        self.assertNotIn(secret_in_env, self.text())
        self.assertEqual(5, len(answers.prompts))              # the code, three logins, the owner retyped

    def test_a_production_login_is_refused_before_any_token_is_asked_for(self):
        prod = h.production()
        logins = {"owner": h.OWNER, "approver": prod.approver_login, "machine": h.MACHINE}
        code, _, secrets = self.call("--apply", inputs=self.apply_inputs(logins=logins), tokens=[TOKENS[r] for r in ROLES])
        self.assertEqual(1, code)
        self.assertEqual([], secrets.prompts)
        self.assertEqual(0, StubEngine.runs)

    def test_a_wrong_owner_retype_stops_the_run_in_phase_s0(self):
        world, (code, _, _) = self.run_fake(inputs=self.apply_inputs(retype="someoneelse"))
        self.assertEqual(1, code)
        self.assertEqual([], world.fake.writes())              # nothing was created
        report = json.loads((self.state / "e2e" / h.RUN_ID / "report.json").read_text())
        self.assertEqual("fail", report["run"]["result"])

    def test_two_roles_typed_with_one_login_are_refused(self):
        logins = {"owner": h.OWNER, "approver": h.OWNER, "machine": h.MACHINE}
        code, _, secrets = self.call("--apply", inputs=self.apply_inputs(logins=logins), tokens=[TOKENS[r] for r in ROLES])
        self.assertEqual(1, code)
        self.assertEqual([], secrets.prompts)

    def test_a_token_that_does_not_look_like_a_token_is_refused(self):
        code, _, _ = self.call("--apply", inputs=self.apply_inputs(), tokens=["short", TOKENS["approver"], TOKENS["machine"]])
        self.assertEqual(1, code)
        self.assertEqual(0, StubEngine.runs)

    def test_no_token_login_or_id_is_in_any_output_or_file(self):
        world, (code, _, _) = self.run_fake()
        self.assertEqual(0, code, self.text())
        found = [self.text()]
        for base in (self.home, self.parent):
            for path in base.rglob("*"):
                if path.is_file():
                    found.append(path.read_bytes().decode("latin-1"))
        ids = h.identities(tokens=list(TOKENS.values()))
        blob = "\n".join(found)
        self.assertEqual(0, e2e_pseudo.leak_count(blob, ids))
        for token in TOKENS.values():
            self.assertNotIn(token, blob)


class T28Broker(Base):
    def test_the_broker_directory_and_socket_are_private_and_gone_at_the_end(self):
        seen = {}

        def factory(ctx):
            seen["root"] = ctx.broker.root
            seen["dir"] = stat.S_IMODE(os.stat(ctx.broker.root).st_mode)
            seen["sock"] = stat.S_IMODE(os.stat(ctx.broker.socket_path).st_mode)
            return ex.FakeExecutors(world, ctx.client, ctx.scenario)
        with h.World(tokens=TOKENS) as world:
            code, _, _ = self.call("--apply", opener=world.fake.opener(), engine_factory=e2e_cli.engine_lib.Engine, executors_factory=factory,
                                   inputs=self.apply_inputs(), tokens=[TOKENS[r] for r in ROLES])
        self.assertEqual(0, code, self.text())
        self.assertEqual((0o700, 0o600), (seen["dir"], seen["sock"]))
        self.assertFalse(os.path.exists(seen["root"]))

    def test_a_signal_runs_the_cleanup_and_exits_130(self):
        for signum in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(signal=signum.name):
                self.lines.clear()
                shutil.rmtree(self.state, ignore_errors=True)

                class Signalling(ex.FakeExecutors):
                    def git(self, step, params):
                        if step.sid == "S5.clone":
                            os.kill(os.getpid(), signum)
                            time.sleep(2)   # the handler raises KeyboardInterrupt here
                        return super().git(step, params)
                before = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}
                with h.World(tokens=TOKENS) as world:
                    code, _, _ = self.call("--apply", opener=world.fake.opener(), engine_factory=e2e_cli.engine_lib.Engine,
                                           executors_factory=lambda ctx: Signalling(world, ctx.client, ctx.scenario),
                                           inputs=self.apply_inputs(), tokens=[TOKENS[r] for r in ROLES])
                    left = [name for name in world.fake.repos if name.split("/")[1].startswith("e2e-")]
                self.assertEqual(130, code, self.text())
                self.assertEqual([], left)                                     # S11 ran
                self.assertEqual(before, {s: signal.getsignal(s) for s in before})   # the handlers are restored
                report = json.loads((self.state / "e2e" / h.RUN_ID / "report.json").read_text())
                self.assertEqual(130, report["run"]["exit_code"])
                self.assertEqual([], list(self.parent.iterdir()))


class FullRun(Base):
    def test_a_full_fake_apply_writes_the_report_the_summary_and_the_record(self):
        with h.World(tokens=TOKENS) as world:
            code, _, _ = self.call("--apply", opener=world.fake.opener(), engine_factory=e2e_cli.engine_lib.Engine,
                                   executors_factory=lambda ctx: ex.FakeExecutors(world, ctx.client, ctx.scenario),
                                   inputs=self.apply_inputs(), tokens=[TOKENS[r] for r in ROLES])
            self.assertEqual({}, {n: r for n, r in world.fake.repos.items() if n.split("/")[1].startswith("e2e-")})   # cleaned up
        self.assertEqual(0, code, self.text())
        directory = self.state / "e2e" / h.RUN_ID
        report = json.loads((directory / "report.json").read_text())
        e2e_report.validate(report)
        self.assertEqual("pass", report["run"]["result"])
        for name in ("report.json", "summary.txt", "record.md"):
            self.assertEqual(0o600, stat.S_IMODE(os.stat(directory / name).st_mode), name)
        self.assertIn("result=pass", self.text())
        self.assertIn("record written", self.text())
        self.assertIn(h.RUN_ID, self.lines[0])               # the run ID is printed first


class T32Facts(Base):
    def seed(self, world, *names):
        for name in names:
            world.fake.new_repo(h.OWNER, name, topics=[e2e_policy.TOPIC])

    def test_facts_reads_with_a_client_that_refuses_every_write(self):
        with h.World(tokens=TOKENS) as world:
            self.seed(world, h.RUN_ID)
            code, _, secrets = self.call("--facts", h.RUN_ID, opener=world.fake.opener(), inputs=[h.OWNER], tokens=[TOKENS["owner"]])
            self.assertEqual(0, code, self.text())
            self.assertEqual([], world.fake.writes())
            self.assertEqual(1, len(secrets.prompts))
        self.assertIn("<tpl>: absent", self.text())            # a repository that is gone is `absent`, not an error
        self.assertNotIn(h.OWNER, self.text())

    def test_the_policy_client_of_facts_mode_refuses_a_write(self):
        with h.World(tokens=TOKENS) as world:
            client = world.client(read_only=True)
            with self.assertRaises(e2e_policy.PolicyViolation):
                client.request("owner", "DELETE", f"/repos/{h.OWNER}/{h.RUN_ID}")
            self.assertEqual([], world.fake.writes())

    def test_facts_with_a_bad_run_id_is_a_usage_error(self):
        code, _, _ = self.call("--facts", "not-a-run", inputs=[h.OWNER], tokens=[TOKENS["owner"]])
        self.assertEqual(2, code)

    def test_facts_last_makes_no_network_call_and_reads_the_stored_summary(self):
        self.store_report()
        code, answers, secrets = self.call("--facts", "--last")      # the opener of the harness fails the test on any call
        self.assertEqual(0, code, self.text())
        self.assertEqual(([], []), (answers.prompts, secrets.prompts))
        self.assertIn("result=pass", self.text())

    def test_facts_last_without_a_stored_run_says_so(self):
        code, _, _ = self.call("--facts", "--last")
        self.assertEqual(1, code)
        self.assertIn("no stored run", self.text())

    def test_last_goes_with_facts_or_record_only(self):
        self.assertEqual(2, self.call("--last")[0])
        self.assertEqual(2, self.call("--facts", h.RUN_ID, "--last")[0])
        self.assertEqual(2, self.call("--facts")[0])
        self.assertEqual(2, self.call("--preflight", "--facts", h.RUN_ID)[0])
        self.assertEqual(2, self.call("--apply", "--facts", "--last")[0])

    def store_report(self):
        ids = h.identities()
        e2e_report.write_run(str(self.state), h.fake_report(ids, free_text=False), ids)


class T33Janitor(Base):
    def world(self):
        world = h.World(tokens=TOKENS)
        fake = world.fake
        topic = [e2e_policy.TOPIC]
        fake.new_repo(h.OWNER, "e2e-abcd1234", topics=topic)
        fake.new_repo(h.OWNER, "e2e-abcd1234-tpl", topics=topic)
        fake.new_repo(h.OWNER, "e2e-notamatch", topics=topic)             # a name that is not a run name
        fake.new_repo(h.OWNER, "e2e-notopic1")                           # a run name with no topic
        fake.new_repo(h.OWNER, "keepme", topics=topic)                   # not the prefix
        fake.new_repo("someoneelse", "e2e-other123", topics=topic, collaborators={h.OWNER})   # listed, but another owner's
        return world

    def names(self, world):
        return sorted(name for name in world.fake.repos)

    def test_a_dry_run_lists_and_deletes_nothing(self):
        with self.world() as world:
            code, _, _ = self.call("--cleanup", "e2e-", opener=world.fake.opener(), inputs=[h.OWNER], tokens=[TOKENS["owner"]])
            self.assertEqual(0, code, self.text())
            self.assertEqual([], world.fake.writes())
        self.assertIn("would delete: e2e-abcd1234", self.text())
        self.assertIn("would delete: e2e-abcd1234-tpl", self.text())
        self.assertIn("1 unrelated name, 1 another owner, 1 no topic", self.text())
        self.assertNotIn("keepme", self.text())

    def test_apply_with_the_typed_prefix_deletes_only_the_matching_repositories(self):
        with self.world() as world:
            code, _, _ = self.call("--cleanup", "e2e-", "--apply", opener=world.fake.opener(), inputs=[h.OWNER, "e2e-", h.OWNER], tokens=[TOKENS["owner"]])
            self.assertEqual(0, code, self.text())
            self.assertEqual([f"{h.OWNER}/{n}" for n in ("e2e-notamatch", "e2e-notopic1", "keepme")] + ["someoneelse/e2e-other123"], self.names(world))
            self.assertEqual(2, len([w for w in world.fake.writes() if w[1] == "DELETE"]))

    def test_the_owner_is_compared_without_regard_to_case(self):
        """GitHub treats logins case-insensitively; the owner typed as `Example-Owner` still finds the repositories listed under `example-owner`."""
        typed = h.OWNER.swapcase()
        self.assertNotEqual(typed, h.OWNER)
        with self.world() as world:
            code, _, _ = self.call("--cleanup", "e2e-", opener=world.fake.opener(), inputs=[typed], tokens=[TOKENS["owner"]])
            self.assertEqual(0, code, self.text())
        self.assertIn("would delete: e2e-abcd1234", self.text())
        self.assertIn("would delete: e2e-abcd1234-tpl", self.text())
        self.assertNotIn("someoneelse", self.text().replace("another owner", ""))

    def test_a_second_run_deletes_nothing(self):
        with self.world() as world:
            self.call("--cleanup", "e2e-", "--apply", opener=world.fake.opener(), inputs=[h.OWNER, "e2e-", h.OWNER], tokens=[TOKENS["owner"]])
            deletes = len(world.fake.writes())
            self.lines.clear()
            code, _, _ = self.call("--cleanup", "e2e-", "--apply", opener=world.fake.opener(), inputs=[h.OWNER], tokens=[TOKENS["owner"]])
            self.assertEqual(0, code)
            self.assertEqual(deletes, len(world.fake.writes()))
        self.assertIn("nothing to delete", self.text())

    def test_a_prefix_that_does_not_start_with_e2e_is_refused(self):
        for prefix in ("", "x", "e2e", "keep", "E2E-", "e2e-abcd1234-tpl-x", "e2e-ABC"):
            with self.subTest(prefix=prefix):
                code, answers, _ = self.call("--cleanup", prefix, "--apply", inputs=[h.OWNER], tokens=[TOKENS["owner"]])
                self.assertEqual(2, code)
                self.assertEqual([], answers.prompts)

    def test_a_wrong_retyped_prefix_or_owner_deletes_nothing(self):
        for label, inputs in (("a wrong prefix", [h.OWNER, "e2e-a", h.OWNER]), ("a wrong owner", [h.OWNER, "e2e-", "someoneelse"]), ("end of input", [h.OWNER])):
            with self.subTest(label), self.world() as world:
                code, _, _ = self.call("--cleanup", "e2e-", "--apply", opener=world.fake.opener(), inputs=inputs, tokens=[TOKENS["owner"]])
                self.assertEqual(1, code)
                self.assertEqual([], world.fake.writes())

    def test_a_production_owner_login_is_refused(self):
        prod = h.production()
        code, _, secrets = self.call("--cleanup", "e2e-", inputs=[prod.approver_login], tokens=[TOKENS["owner"]])
        self.assertEqual(1, code)
        self.assertEqual([], secrets.prompts)


class T49Record(Base):
    def test_record_renders_again_from_the_stored_report_without_the_network(self):
        ids = h.identities()
        e2e_report.write_run(str(self.state), h.fake_report(ids, free_text=False), ids)
        for argv in (("--record", h.RUN_ID), ("--record", "--last")):
            with self.subTest(argv=argv):
                self.lines.clear()
                code, answers, secrets = self.call(*argv)
                self.assertEqual(0, code, self.text())
                self.assertEqual(([], []), (answers.prompts, secrets.prompts))
                self.assertTrue((self.state / "e2e" / h.RUN_ID / "record.md").is_file())
                self.assertIn("record written", self.text())

    def test_record_without_a_stored_run_says_so(self):
        code, _, _ = self.call("--record", "--last")
        self.assertEqual(1, code)

    def test_record_does_not_go_with_apply(self):
        self.assertEqual(2, self.call("--apply", "--record", "--last")[0])


if __name__ == "__main__":
    unittest.main()
