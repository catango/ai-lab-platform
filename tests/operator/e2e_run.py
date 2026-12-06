"""Run the end-to-end engine against the fake GitHub, for the engine tests (CR-39 plan row 11): one function that wires a world, a policy client,
fake executors, a recorder, and the engine, and returns what a test looks at. Nothing here reads a token or opens a non-loopback socket."""
import pathlib
from dataclasses import dataclass

import e2e_fake_executors as ex
import e2e_helpers as h
from operator_lib import e2e_engine, e2e_report
from operator_lib import e2e_phases
from operator_lib import e2e_scenario as scenario_lib
from operator_lib import e2e_template as template_lib

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCENARIO = pathlib.Path(__file__).parent / "fixtures" / "e2e" / "scenario.toml"
DESIRED = ROOT / "scripts" / "operator" / "github-desired-state.toml"
TEMPLATE_COMMIT = "c" * 40


@dataclass
class Run:
    report: dict
    world: object
    engine: object
    executors: object
    client: object
    second_cleanup: dict = None

    def results(self):
        return {c["id"]: c["result"] for p in self.report["phases"] for c in p["assertions"]}

    def phase_results(self):
        return {p["id"]: p["result"] for p in self.report["phases"]}


def run_engine(behaviour="default", *, fail=None, facts=None, interrupt_at=None, setup=None, read_only=False, cleanup_twice=False, scenario_edit=None,
               sleeps=None, **world_args):
    """Run S0 to S11 and return a Run. `setup(world)` may prepare the fake before the run (leftover repositories, say)."""
    with h.World(behaviour, **world_args) as world:
        if setup:
            setup(world)
        client = world.client(read_only=read_only, sleep=(sleeps.append if sleeps is not None else (lambda seconds: None)))
        scenario = scenario_lib.load(SCENARIO)
        if scenario_edit:
            scenario_edit(scenario)  # after validation: what the engine does with a value that the validator would let through
        executors = ex.FakeExecutors(world, client, scenario, fail=fail, facts=facts, interrupt_at=interrupt_at)
        ids = h.identities()
        config = e2e_engine.Config(scenario=scenario, production=world.prod, typed=world.typed, retyped_owner=world.typed["owner"], run_id=h.RUN_ID,
                                   template_files=lambda: ex.template_files(world.prod), template_commit=TEMPLATE_COMMIT, executors=executors,
                                   desired_state_path=str(DESIRED), sleep=(sleeps.append if sleeps is not None else (lambda seconds: None)),
                                   non_text=template_lib.non_text_files(ex.template_files(world.prod)))
        recorder = e2e_report.Recorder(ids, h.RUN_ID)
        engine = e2e_engine.Engine(config, client, recorder, ids)
        report = engine.run()
        again = None
        if cleanup_twice:
            for check in e2e_phases.BY_ID["S11"].checks:
                recorder.results.pop(check.id)
            engine.run_phase(e2e_phases.BY_ID["S11"], cleanup=True)
            again = {c.id: recorder.results[c.id]["result"] for c in e2e_phases.BY_ID["S11"].checks}
        return Run(report, world, engine, executors, client, again)
