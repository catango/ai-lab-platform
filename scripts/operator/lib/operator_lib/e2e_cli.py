"""The wrapper of the end-to-end run: the modes of `scripts/operator/e2e` (CR-39 design 15.3, plan row 12; T-24, T-27, T-28, T-32, T-33, T-35).

`main` is the entry point; every effect that a test replaces is a parameter (`input_fn`, `getpass_fn`, `opener`, `require_release`, `template_loader`,
`template_check`, `executors_factory`, `engine_factory`, `remote_for`). The default mode is the dry run: it reads the repository's own files, the pins,
and the template clone, prints the plan and the confirmation code, and calls nothing (no network, no token). `--apply` needs the typed confirmation code
and a release tag contained in `origin/main`, asks for the three logins and tokens (tokens with `getpass`, never from `argv` or the environment), runs
the engine with the credential broker and the real executors, writes `report.json`, `summary.txt`, and `record.md`, and always cleans up, also on SIGINT
and SIGTERM. Nothing here posts anything: the record is posted by the approver by hand.
"""
import hashlib
import os
import platform
import re
import secrets
import signal
import sys
import time
from types import SimpleNamespace

from . import credentials, exitcodes, github, modes, process, release
from . import e2e_broker as broker_lib
from . import e2e_confirm as confirm
from . import e2e_engine as engine_lib
from . import e2e_exec
from . import e2e_guards as guards
from . import e2e_modes
from . import e2e_phases
from . import e2e_pins as pins_lib
from . import e2e_plan as plan
from . import e2e_policy as pol
from . import e2e_preflight as preflight_lib
from . import e2e_pseudo as pseudo
from . import e2e_record as record_lib
from . import e2e_report as report_lib
from . import e2e_table as table
from . import e2e_template as template_lib

ROOT = guards.ROOT
OPERATOR = os.path.join(ROOT, "scripts", "operator")
PINS = os.path.join(OPERATOR, "e2e-pins.toml")
DESIRED = os.path.join(OPERATOR, "github-desired-state.toml")
DESCRIPTION = "Run the template end to end against throwaway GitHub repositories with three test accounts (dry run by default)."
ROLE_LABELS = {"owner": "TE-O", "approver": "TE-A", "machine": "TE-M"}
SIGNALS = (signal.SIGINT, signal.SIGTERM)


def add_arguments(parser):
    parser.add_argument("--preflight", action="store_true", help="ask for the three tokens and run phase S0 with a client that refuses every write")
    parser.add_argument("--facts", nargs="?", const="", metavar="RUN_ID", help="re-collect the facts of a run's repositories (GET only); with --last the stored summary")
    parser.add_argument("--record", nargs="?", const="", metavar="RUN_ID", help="render record.md again from a stored report (no network, no token)")
    parser.add_argument("--cleanup", metavar="PREFIX", help="the janitor: list (or, with --apply, delete) the throwaway repositories that start with PREFIX (e2e-)")
    parser.add_argument("--last", action="store_true", help="with --facts or --record: the newest stored run")
    parser.add_argument("--template-dir", metavar="DIR", help="a clone of the template at the commit of scripts/operator/e2e-pins.toml")


def _usage(message):
    print(f"e2e: {message}", file=sys.stderr)
    raise SystemExit(exitcodes.USAGE)


def select_mode(mode, args):
    """The name of the mode, or a usage error (exit 2): one mode per run, `--apply` only where it means something, `--last` or a run ID."""
    named = [n for n, on in (("preflight", args.preflight), ("facts", args.facts is not None), ("record", args.record is not None),
                             ("cleanup", args.cleanup is not None)) if on]
    if len(named) > 1:
        _usage("choose one of --preflight, --facts, --record, --cleanup")
    if not named:
        if args.last:
            _usage("--last goes with --facts or --record")
        return "apply" if mode.apply else "dry-run"
    name = named[0]
    if mode.apply and name != "cleanup":
        _usage(f"--apply does not go with --{name}")
    if name in ("facts", "record"):
        value = args.facts if name == "facts" else args.record
        if bool(value) == bool(args.last):
            _usage(f"--{name} takes a run ID or --last, not both and not neither")
    elif args.last:
        _usage("--last goes with --facts or --record")
    return name


def run_id_new():
    alphabet = "abcdefghijklmnopqrstuvwxyz0123456789"
    return "e2e-" + "".join(secrets.choice(alphabet) for _ in range(8))


def read_roles(input_fn, getpass_fn, out, production):
    """(typed logins, retyped owner, tokens), or None after a printed refusal. G-1 runs on the typed logins before any token is asked for. The
    tokens are read with getpass and returned to the caller only."""
    typed = {}
    for role in table.ROLES:
        value = confirm.typed(f"Login of the test {role} (not a production account): ", input_fn)
        if not github.valid_login(value):
            out("refused: a login is missing or is not a GitHub login")
            return None
        typed[role] = value
    retyped = confirm.typed("Retype the owner login to confirm the test owner: ", input_fn)
    try:
        guards.g1_typed_logins(typed, production)
    except guards.Refused as refused:
        out(f"refused: {refused}")
        return None
    tokens = {}
    try:
        for role in table.ROLES:
            tokens[role] = credentials.prompt_token(f"{ROLE_LABELS[role]} {role}", getpass_fn=getpass_fn)
    except credentials.TokenError as error:
        out(f"refused: {error}")
        return None
    return typed, retyped or "", tokens


def git_version():
    try:
        result = process.run(["git", "--version"], allow=frozenset({"git"}), timeout=15)
    except (process.CommandMissing, process.CommandTimeout, process.PolicyViolation):
        return "unknown"
    found = re.search(r"git version ([0-9]+\.[0-9]+(?:\.[0-9]+)?)", result.stdout)
    return found.group(1) if found else "unknown"


def tool_facts(check, pins):
    return {"platform_tag": check.tag, "platform_commit": check.commit, "template_commit": pins.template_commit or None, "python": platform.python_version(),
            "git": git_version(), "os": platform.system().lower(), "arch": platform.machine()}


def default_executors(ctx):
    def who():
        return {role: (ctx.typed[role], ctx.identities.ids.get(role)) for role in ctx.typed}
    return e2e_exec.RealExecutors(broker=ctx.broker, scenario=ctx.scenario, owner=ctx.scope.owner, run_repo=ctx.scope.run, tpl_repo=ctx.scope.tpl,
                                  identity=who, remote_for=ctx.remote_for, gate_arches=ctx.pins.gate_arches)


def default_remote_for(client):
    return lambda name: "https://github.com/" + client.git_remote(name).lstrip("/")


class Interrupt:
    """SIGINT and SIGTERM raise KeyboardInterrupt once (the engine then runs S11); further signals are ignored while the cleanup runs."""

    def __enter__(self):
        self.saved = {}

        def handler(signum, frame):
            self.ignore()
            raise KeyboardInterrupt
        try:
            for sig in SIGNALS:
                self.saved[sig] = signal.signal(sig, handler)
        except ValueError:   # not the main thread: the default handlers stay
            self.saved = {}
        return self

    def ignore(self):
        for sig in self.saved:
            signal.signal(sig, signal.SIG_IGN)

    def __exit__(self, *exc):
        for sig, old in self.saved.items():
            signal.signal(sig, old)
        return False


def main(argv=None, **kwargs):
    """Parse the command line with the shared modes (a usage error exits 2), then `run`."""
    mode, args = modes.parse_mode(sys.argv[1:] if argv is None else argv, "e2e", DESCRIPTION, add_arguments)
    return run(mode, args, **kwargs)


def run(mode, args, *, environ=None, input_fn=input, getpass_fn=credentials.getpass.getpass, out=print, opener=None,
        require_release=release.require_release_commit, now=None, template_loader=template_lib.load, template_check=template_lib.verify,
        executors_factory=default_executors, engine_factory=engine_lib.Engine, remote_for=None, root=ROOT, pins_path=PINS, desired_path=DESIRED,
        broker_parent=None, sleep=time.sleep, new_run_id=run_id_new):
    name = select_mode(mode, args)
    env = SimpleNamespace(environ=os.environ if environ is None else environ, input_fn=input_fn, getpass_fn=getpass_fn, out=out, opener=opener,
                          now=now, template_loader=template_loader, template_check=template_check, executors_factory=executors_factory,
                          engine_factory=engine_factory, remote_for=remote_for, root=root, pins_path=pins_path, desired_path=desired_path,
                          broker_parent=broker_parent, sleep=sleep, new_run_id=new_run_id)
    check = require_release(root, out=out)
    try:
        production = guards.load_production(root)
    except guards.Refused as refused:
        out(f"refused: {refused}")
        return exitcodes.FAILED
    home = env.environ.get("HOME", "")
    out_root = os.path.join(home, ".local", "state", "operator")
    if name in ("record", "facts", "apply") and not os.path.isabs(home):
        out("refused: HOME is not set to an absolute path")
        return exitcodes.FAILED
    try:
        if name == "record":
            lines, code = e2e_modes.render_record(out_root, args.record or None, production)
        elif name == "facts" and args.last:
            lines, code = e2e_modes.last_summary(out_root)
        elif name == "facts":
            lines, code = e2e_modes.run_facts(args.facts, production=production, input_fn=input_fn, getpass_fn=getpass_fn, opener=opener)
        elif name == "cleanup":
            lines, code = e2e_modes.run_cleanup(args.cleanup, mode.apply, production=production, input_fn=input_fn, getpass_fn=getpass_fn, opener=opener)
        else:
            return scenario_mode(name, args, check, production, out_root, env)
    except KeyboardInterrupt:
        out("interrupted: nothing was changed")
        return 130
    for line in lines:
        out(line)
    return code


def scenario_mode(name, args, check, production, out_root, env):
    """The dry run, `--preflight`, and `--apply`: they need the pins, the template clone, and its scenario."""
    out = env.out
    try:
        pins = pins_lib.load(env.pins_path)
    except pins_lib.PinError as error:
        out(f"refused: the pin file is not valid ({error})")
        return exitcodes.FAILED
    if name != "dry-run" and pins.refusal():
        out(f"refused: {pins.refusal()}")
        return exitcodes.FAILED
    if not args.template_dir:
        print("e2e: --template-dir is required (a clone of the template at the commit of the pin file)", file=sys.stderr)
        return exitcodes.USAGE
    try:
        if not pins.unset:
            env.template_check(args.template_dir, pins)
        scenario, read_tree = env.template_loader(args.template_dir)
        if not pins.unset:
            template_lib.check_grammar(args.template_dir)
    except template_lib.TemplateError as error:
        out(f"refused: {error}")
        return exitcodes.FAILED
    except OSError:
        out("refused: the template clone cannot be read")
        return exitcodes.FAILED
    try:
        files = read_tree()   # the clone's files, read once: the dry run counts the non-text ones (S1.blob), and the engine uses the same read
        non_text = template_lib.non_text_files(files)
    except template_lib.TemplateError as error:
        out(f"refused: {error}")
        return exitcodes.FAILED
    except OSError:
        out("refused: the template clone cannot be read")
        return exitcodes.FAILED
    code = confirm.confirmation_code(check.commit, pins.digest, confirm.utc_date(env.now))
    if name == "dry-run":
        out(plan.render(scenario, non_text).rstrip("\n"))
        out("pin: " + ("unset (--apply is refused until plan row 14 sets it)" if pins.unset else "set, the template clone is at the pinned commit"))
        out(f"confirmation code for --apply (this release commit, this pin, today's UTC date): {code}")
        return exitcodes.OK
    run = SimpleNamespace(name=name, check=check, pins=pins, production=production, out_root=out_root, scenario=scenario, read_tree=lambda: files, non_text=non_text, code=code,
                          run_id=env.new_run_id(), env=env)
    try:
        with Interrupt() as guard:
            run.guard = guard
            return preflight_mode(run) if name == "preflight" else apply_mode(run)
    except KeyboardInterrupt:
        out("interrupted before anything was created")
        return 130


def _identities(typed, tokens, run_id, production):
    return pseudo.Identities(logins=typed, run_repo=run_id, tokens=list(tokens.values()), production_logins=[production.approver_login, production.machine_login],
                             production_ids=sorted(production.ids))


def _client(scope, tokens, production, read_only, opener, sleep):
    return pol.PolicyClient(scope, tokens, production_logins=[production.approver_login, production.machine_login], read_only=read_only, opener=opener,
                            sleep=sleep)


def preflight_mode(run):
    env, out = run.env, run.env.out
    out("== e2e preflight (read-only: the client refuses every write) ==")
    got = read_roles(env.input_fn, env.getpass_fn, out, run.production)
    if got is None:
        return exitcodes.FAILED
    typed, retyped, tokens = got
    ids = _identities(typed, tokens, run.run_id, run.production)
    client = _client(pol.RunScope(typed["owner"], run.run_id), tokens, run.production, True, env.opener, env.sleep)
    results = []
    try:
        preflight_lib.preflight(client, typed, run.production, retyped, lambda cid, ok, facts: results.append((cid, ok, facts)), run.non_text)
    except guards.Refused as refused:
        print_results(out, results, ids)   # the assertions that were evaluated before the refusal, S0.6 with the figures of every role
        out(f"refused: {refused}")
        return exitcodes.FAILED
    except (pol.PolicyViolation, pol.RateLimited) as error:
        out(f"failed: {error if isinstance(error, pol.PolicyViolation) else 'rate limited'}")
        return exitcodes.FAILED
    except Exception as error:   # noqa: BLE001 - a network or shape problem ends the mode; the message is the type only
        out(f"failed: {type(error).__name__}")
        return exitcodes.FAILED
    print_results(out, results, ids)
    out("preflight: nothing was changed.")
    return exitcodes.OK if all(ok for _, ok, _ in results) else exitcodes.FAILED


def print_results(out, results, ids):
    """One block per assertion; a fact that is a table of its own (S0.6 per role and resource) is one line per entry, `key: name value, ...`."""
    for cid, ok, facts in results:
        out(f"{cid} {'pass' if ok else 'fail'}: {e2e_phases.CHECKS[cid].text}")
        for key, value in sorted(pseudo.clean_value(facts, ids).items()):
            out(f"    {key}: " + ", ".join(f"{name} {item}" for name, item in value.items()) if isinstance(value, dict) else f"    {key}: {value}")


def apply_mode(run):
    env, out = run.env, run.env.out
    out(f"run id: {run.run_id}")
    out(f"release: tag {run.check.tag}, commit {run.check.commit[:12]}")
    if not confirm.confirmed(run.code, env.input_fn):
        out("declined: the confirmation code was not typed as the dry run printed it; nothing was changed")
        return exitcodes.FAILED
    got = read_roles(env.input_fn, env.getpass_fn, out, run.production)
    if got is None:
        return exitcodes.FAILED
    typed, retyped, tokens = got
    scope = pol.RunScope(typed["owner"], run.run_id)
    client = _client(scope, tokens, run.production, False, env.opener, env.sleep)
    ids = _identities(typed, tokens, run.run_id, run.production)
    recorder = report_lib.Recorder(ids, run.run_id)
    remote_for = env.remote_for or default_remote_for(client)
    with broker_lib.Broker(client, parent=env.broker_parent) as broker:
        ctx = SimpleNamespace(client=client, broker=broker, scenario=run.scenario, scope=scope, identities=ids, typed=typed, pins=run.pins,
                              remote_for=remote_for)
        config = engine_lib.Config(scenario=run.scenario, production=run.production, typed=typed, retyped_owner=retyped, run_id=run.run_id,
                                   template_files=run.read_tree, template_commit=run.pins.template_commit, executors=env.executors_factory(ctx),
                                   config_path=os.path.join(broker.work, "run-config.toml"), desired_state_path=env.desired_path, sleep=env.sleep,
                                   tool=tool_facts(run.check, run.pins),
                                   gate_arches=tuple(run.pins.gate_arches), non_text=run.non_text)
        report = env.engine_factory(config, client, recorder, ids).run()
    run.guard.ignore()   # a signal after the engine has finished must not lose the report
    return finish(run, report, ids)


def finish(run, report, ids):
    """Write the files, print the summary and the record. The exit code is the run's (0 pass, 1 fail, 130 interrupt)."""
    out = run.env.out
    digest = hashlib.sha256(report_lib.report_bytes(report)).hexdigest()
    record = record_lib.render(report, digest, ids)
    try:
        _, withheld, _ = report_lib.write_run(run.out_root, report, ids, record.text if record.status == "written" else None)
    except (OSError, report_lib.ReportError) as error:
        out(f"failed: the report could not be written ({type(error).__name__})")
        return exitcodes.FAILED
    for line in report_lib.summary_lines(report):
        out(line)
    out("report refused by the leak check: counts only were written; record withheld" if withheld else record_lib.summary_note(record))
    if record.status == "written" and not withheld:
        out("")
        for line in record.text.splitlines():
            out(line)
    out(f"files: e2e/{run.run_id} below the operator state directory (report.json, summary.txt, record.md; mode 0600)")
    if report["run"]["result"] != "pass":
        out("a failed run: if the cleanup could not be verified, run `e2e --cleanup e2e-` (a dry run first)")
    out("The record is posted by the approver by hand; nothing in this script posts it. Revoke the three tokens now.")
    code = report["run"]["exit_code"]
    return exitcodes.FAILED if withheld and code == 0 else code
