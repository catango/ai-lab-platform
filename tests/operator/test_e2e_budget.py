"""T-53 (CR-39 design 17.5): polling caps and delays, the one resend of a GET, the cleanup reserve per role, and a GraphQL error body as a stop.

Nothing here waits: the client and the engine take a `sleep` that the tests replace with a recorder, and the fake GitHub is a loopback server.
"""
import email.message
import io
import unittest
import urllib.error
from unittest import mock

import e2e_helpers as h
import e2e_run as run
from operator_lib import e2e_engine as engine_lib
from operator_lib import e2e_graphql as graphql
from operator_lib import e2e_phases as phases
from operator_lib import e2e_plan as plan
from operator_lib import e2e_policy as pol
from operator_lib import e2e_table as table
from operator_lib.e2e_engine_pr import StepFailed
from pr_contract.errors import ApiError

READY = {"query": graphql.TEMPLATE_READY, "variables": {"id": "PR_kwDOAbc123"}}
TOPICS = f"/repos/{h.OWNER}/{h.RUN_ID}/topics"


class Flaky:
    """The opener of a client that wraps the fake's: each request takes the next entry of `script` (None: pass through, "transport": a dropped
    connection, a number: an HTTP error with that status). `sent` lists what was sent."""

    def __init__(self, inner, script):
        self.inner, self.script, self.sent = inner, list(script), []

    def open(self, request, timeout=None):
        step = self.script.pop(0) if self.script else None
        self.sent.append(request.get_method())
        if step == "transport":
            raise urllib.error.URLError("connection dropped")
        if isinstance(step, int):
            raise urllib.error.HTTPError(request.full_url, step, "injected", email.message.Message(), io.BytesIO(b'{"message": "injected"}'))
        return self.inner.open(request, timeout=timeout)


def flaky_client(world, script):
    sleeps, opener = [], Flaky(world.fake.opener(), script)
    return world.client(opener=opener, sleep=sleeps.append), opener, sleeps


def error_of(result, check):
    return next(c for p in result.report["phases"] for c in p["assertions"] if c["id"] == check).get("error")


def e2e_repos(result):
    return [name for name in result.world.fake.repos if "/e2e-" in name]


class Resend(unittest.TestCase):
    """RL-3: a GET is sent once more after 2 seconds; nothing else is."""

    def test_a_get_is_resent_once_after_a_transport_error_or_a_502_503_504(self):
        for first in ("transport", 502, 503, 504):
            with self.subTest(first=first), h.World() as w:
                client, opener, sleeps = flaky_client(w, [first])
                reply = client.request("owner", "GET", "/user")
                self.assertEqual(200, reply.status)
                self.assertEqual(["GET", "GET"], opener.sent)
                self.assertEqual([2], sleeps)

    def test_an_answer_that_came_back_is_a_call_of_the_account_and_is_recorded(self):
        with h.World() as w:
            client, _, _ = flaky_client(w, [502])
            client.request("owner", "GET", "/user")
            self.assertEqual([502, 200], [call.status for call in client.calls])

    def test_a_failed_attempt_is_a_call_too_recorded_with_status_0(self):
        """GitHub may have counted a request that never came back, so the report's counts must not be lower than the account's use."""
        with h.World() as w:
            client, _, _ = flaky_client(w, ["transport"])
            client.request("owner", "GET", "/user")
            self.assertEqual([("owner", 0), ("owner", 200)], [(c.role, c.status) for c in client.calls])
        with h.World() as w:
            client, _, _ = flaky_client(w, ["transport", "transport"])
            with self.assertRaises(ApiError):
                client.request("owner", "GET", "/user")
            self.assertEqual([0, 0], [c.status for c in client.calls])
        with h.World() as w:     # a write is not resent, but its attempt is recorded
            client, _, _ = flaky_client(w, ["transport"])
            with self.assertRaises(ApiError):
                client.request("owner", "PUT", TOPICS, {"names": [pol.TOPIC]})
            self.assertEqual([0], [c.status for c in client.calls])
        self.assertEqual("0xx", pol.status_class(0))

    def test_a_redirect_or_a_bad_body_is_not_a_transport_error_and_is_not_resent(self):
        self.assertTrue(pol._transport(ApiError("network error (URLError)")))
        self.assertFalse(pol._transport(ApiError("unexpected redirect (HTTP 302)")))
        self.assertFalse(pol._transport(ApiError("malformed response")))

    def test_the_resend_is_one_only(self):
        with h.World() as w:
            client, opener, sleeps = flaky_client(w, [502, 503])
            self.assertEqual(503, client.request("owner", "GET", "/user").status)
            self.assertEqual((["GET", "GET"], [2]), (opener.sent, sleeps))
        with h.World() as w:
            client, opener, sleeps = flaky_client(w, ["transport", "transport", None])
            with self.assertRaises(ApiError):
                client.request("owner", "GET", "/user")
            self.assertEqual((["GET", "GET"], [2]), (opener.sent, sleeps))

    def test_a_write_is_never_resent(self):
        body = {"names": [pol.TOPIC]}
        for first in ("transport", 502, 503, 504):
            with self.subTest(first=first), h.World() as w:
                client, opener, sleeps = flaky_client(w, [first])
                try:
                    client.request("owner", "PUT", TOPICS, body)
                except ApiError:
                    pass
                self.assertEqual((["PUT"], []), (opener.sent, sleeps))

    def test_a_graphql_call_is_never_resent(self):
        for first in ("transport", 502, 503, 504):
            with self.subTest(first=first), h.World() as w:
                client, opener, sleeps = flaky_client(w, [first])
                try:
                    client.request("machine", "POST", "/graphql", READY)
                except ApiError:
                    pass
                self.assertEqual((["POST"], []), (opener.sent, sleeps))

    def test_a_429_is_never_resent_and_stops_the_run(self):
        with h.World() as w:
            client, opener, sleeps = flaky_client(w, [429])
            with self.assertRaises(pol.RateLimited):
                client.request("owner", "GET", "/user")
            self.assertEqual((["GET"], []), (opener.sent, sleeps))

    def test_a_403_with_no_budget_is_never_resent_and_stops_the_run(self):
        with h.World() as w:
            w.fake.set_limit("owner", core=5, used=5)
            client, opener, sleeps = flaky_client(w, [])
            with self.assertRaises(pol.RateLimited):
                client.request("owner", "GET", "/user")
            self.assertEqual((["GET"], []), (opener.sent, sleeps))

    def test_the_client_that_a_test_builds_never_sleeps_for_real(self):
        with h.World() as w:
            self.assertIsNot(pol.time.sleep, w.client().sleep)


class GraphqlErrorBody(unittest.TestCase):
    """A GraphQL answer over the limit is a 200 with an error body: the client stops the run on it, and on nothing else."""

    def test_an_error_body_of_type_rate_limited_is_a_stop(self):
        with h.World() as w:
            w.fake.set_limit("machine", graphql=1)
            client = w.client()
            client.request("machine", "POST", "/graphql", READY)
            with self.assertRaises(pol.RateLimited):
                client.request("machine", "POST", "/graphql", READY)

    def test_another_error_body_is_not_a_stop(self):
        reply = mock.Mock(body={"errors": [{"type": "NOT_FOUND", "message": "no such node"}]})
        self.assertFalse(pol._graphql_limited(reply))
        self.assertFalse(pol._graphql_limited(mock.Mock(body={"data": {}})))
        self.assertTrue(pol._graphql_limited(mock.Mock(body={"errors": [{"type": "RATE_LIMITED"}]})))
        self.assertTrue(pol._graphql_limited(mock.Mock(body={"errors": [{"code": "graphql_rate_limit"}]})))

    def test_the_run_stops_on_it_runs_s11_and_makes_no_further_graphql_call(self):
        result = run.run_engine("graphql-limited")
        self.assertEqual("fail", result.report["run"]["result"])
        self.assertEqual("pass", result.phase_results()["S11"])
        self.assertEqual([], e2e_repos(result))
        calls = [c for c in result.client.calls if c.template == "/graphql"]
        self.assertEqual(1, len(calls))
        failed = [c for c, r in result.results().items() if r == "fail"]
        self.assertTrue(failed)
        self.assertEqual("RateLimited", error_of(result, failed[0]))   # the report holds the type name only, never a value of a response


class PollSites(unittest.TestCase):
    """RL-1 and RL-2: the cap and the delays are data of the phase table; the engine stops at the cap, and the reserve is the sum of cap - planned."""

    @classmethod
    def setUpClass(cls):
        cls.sleeps = []
        cls.result = run.run_engine(sleeps=cls.sleeps)

    def test_every_site_waits_its_delays_and_stops_at_its_cap(self):
        for step, _ in plan.poll_sites():
            with self.subTest(site=step.sid):
                made = []
                self.sleeps.clear()
                with self.assertRaises(StepFailed) as ctx:
                    self.result.engine.poll(step.sid, lambda: made.append(1) and None)
                self.assertEqual(f"{step.sid}: not ready within {step.cap} polls", str(ctx.exception))
                self.assertEqual(list(step.delays), self.sleeps)
                self.assertEqual(step.cap, len(made))

    def test_a_site_stops_at_the_first_round_that_finds_the_result(self):
        step = phases.STEPS["S7.checks.first"]
        self.sleeps.clear()
        found, rounds = self.result.engine.poll(step.sid, iter([None, "ready", "late"]).__next__)
        self.assertEqual(("ready", 2), (found, rounds))
        self.assertEqual(list(step.delays[:2]), self.sleeps)

    def test_the_sites_are_the_ones_of_rl_2_with_s7_as_two_sites(self):
        found = {step.sid: (step.role, step.times, step.cap, step.delays) for step, _ in plan.poll_sites()}
        slow, quick = (30, 60, 90, 120, 180), (2, 4, 8, 16)
        self.assertEqual({
            "S2.poll": ("approver", 3, 5, (2, 4, 8, 16, 32)),
            "S4.list.approver": ("approver", 2, 4, quick), "S4.list.machine": ("machine", 2, 4, quick),
            "S6.checks": ("approver", 3, 5, slow), "S8.checks": ("approver", 3, 5, slow), "S9.checks": ("approver", 3, 5, slow),
            "S7.checks.first": ("machine", 2, 3, (40, 80, 160)), "S7.checks.second": ("machine", 2, 3, (40, 80, 160)),
        }, found)

    def test_the_poll_reserve_is_the_sum_of_cap_minus_planned_per_role(self):
        reserve = {row.role: row.poll_reserve for row in plan.budget() if row.resource == "core"}
        expected = {role: sum(step.cap - step.times for step, _ in plan.poll_sites() if step.role == role) for role in table.ROLES}
        self.assertEqual(expected, reserve)
        self.assertEqual({"owner": 0, "approver": 10, "machine": 4}, reserve)

    def test_the_default_run_polls_no_more_than_planned(self):
        for site, count in self.result.engine.state["polls"].items():
            self.assertLessEqual(count, phases.STEPS[site].times, site)


def calls_at_the_end_of(role, phase_id):
    """How many calls `role` has made when `phase_id` ends in a run without trouble (counted by the fake: the same figure in every run of it)."""
    held, ends, original = {}, {}, engine_lib.Engine.run_phase

    def spy(self, phase, cleanup=False):
        original(self, phase, cleanup)
        ends[phase.id] = held["world"].fake.counters(role)["core"]

    with mock.patch.object(engine_lib.Engine, "run_phase", spy):
        run.run_engine(setup=lambda world: held.update(world=world))
    return ends[phase_id]


def drain(role, after_phase):
    """A setup: when `role` has made the last call of `after_phase`, another user of the account leaves it with the calls of the role's S11."""
    n = calls_at_the_end_of(role, after_phase)

    def setup(world):
        world.fake.b["drain"] = (role, n, phases.role_calls("S11", role))
    return setup


def owner_only(self, phase):
    """The reserve check of a client that looks at the owner and nothing else (the mutation of the test below)."""
    left = self.remaining("owner")
    need = phases.role_calls("S11", "owner") + phases.role_calls(phase.id, "owner", self.cfg.non_text)
    if left is not None and left < need:
        raise engine_lib.CleanupReserve(f"{phase.id}: cleanup reserve, owner")


CASES = (("owner", "S2", "S3"), ("approver", "S2", "S4"), ("machine", "S1", "S4"))


class CleanupReserve(unittest.TestCase):
    """RL-5: before each phase but S11, every role's calls left must cover its S11 calls plus its calls of the phase; else the run stops."""

    def check_stop(self, role, after, stops_at, result):
        self.assertEqual("fail", result.report["run"]["result"])
        self.assertEqual(1, result.report["run"]["exit_code"])
        failed = {c: error_of(result, c) for c, r in result.results().items() if r == "fail"}
        self.assertEqual(1, len(failed), failed)
        message = next(iter(failed.values()))
        self.assertTrue(message.startswith(f"{stops_at}: cleanup reserve, the {role} account has "), message)
        phase_ids = [p.id for p in phases.PHASES]
        for later in phase_ids[phase_ids.index(stops_at) + 1:-1]:
            self.assertEqual("skip", result.phase_results()[later], later)
        self.assertEqual("pass", result.phase_results()["S11"])

    def test_each_role_stops_the_run_and_cleanup_is_verified(self):
        for role, after, stops_at in CASES:
            with self.subTest(role=role):
                result = run.run_engine(setup=drain(role, after))
                self.check_stop(role, after, stops_at, result)
                self.assertEqual([], e2e_repos(result), "a repository was left behind")
                self.assertEqual([], [c for c in result.client.calls if c.role == role and c.status == 403], "the role ran out of calls in S11")

    def test_the_account_of_the_stop_has_the_calls_of_s11_left_and_no_more(self):
        for role, after, _ in CASES:
            with self.subTest(role=role):
                result = run.run_engine(setup=drain(role, after))
                used = result.world.fake.counters(role)["core"]
                limit = result.world.fake.limit_of(next(a for a, v in result.world.fake.accounts.items() if v["role"] == role), "core")
                self.assertEqual(limit, used, "S11 used exactly the calls that were left")

    def test_a_role_with_enough_calls_does_not_stop_the_run(self):
        result = run.run_engine()
        self.assertEqual("pass", result.report["run"]["result"])

    def test_checking_only_the_owner_fails_the_machine_and_the_approver_cases(self):
        """Mutation check: with a reserve check that reads the owner alone, the machine and the approver run into 403s and no phase stops on the reserve."""
        for role, after, _ in CASES[1:]:
            with self.subTest(role=role), mock.patch.object(engine_lib.Engine, "keep_cleanup_reserve", owner_only):
                result = run.run_engine(setup=drain(role, after))
                self.assertFalse(any("cleanup reserve" in (error_of(result, c) or "") for c, r in result.results().items() if r == "fail"))
                self.assertTrue([c for c in result.client.calls if c.role == role and c.status == 403], "the role was not left without calls")

    def test_before_the_first_response_the_remaining_of_s0_6_less_the_calls_since_is_used(self):
        result = run.run_engine()
        engine = result.engine
        for role in table.ROLES:
            with self.subTest(role=role):
                start = next(row["remaining"] for row in engine.pre.rate.values() if row["role"] == role and row["resource"] == "core")
                made = sum(1 for c in engine.client.calls[engine.pre.mark:] if c.role == role and c.template != "/rate_limit")
                with mock.patch.object(engine.client, "rate", {}):
                    self.assertEqual(start - made, engine.remaining(role))
                self.assertEqual(engine.client.rate[role][0], engine.remaining(role))

    def test_an_attempt_without_an_answer_is_not_subtracted_from_the_remaining_of_s0_6(self):
        engine = run.run_engine().engine
        with mock.patch.object(engine.client, "rate", {}):
            before = engine.remaining("approver")
            engine.client.calls.append(pol.CallRecord("approver", "GET", "/user", 0))
            self.assertEqual(before, engine.remaining("approver"))
            engine.client.calls.append(pol.CallRecord("approver", "GET", "/user", 200))
            self.assertEqual(before - 1, engine.remaining("approver"))

    def test_nothing_is_known_before_s0_6(self):
        with h.World() as w:
            client = w.client()
            result = run.run_engine()
            fresh = engine_lib.Engine(result.engine.cfg, client, result.engine.rec, result.engine.ids)
            self.assertIsNone(fresh.remaining("owner"))
            fresh.keep_cleanup_reserve(phases.BY_ID["S1"])   # no figure, no stop

    def test_the_need_of_a_role_is_its_s11_calls_plus_its_calls_of_the_phase(self):
        self.assertEqual({"owner": 4, "approver": 3, "machine": 4}, {role: phases.role_calls("S11", role) for role in table.ROLES})
        self.assertEqual(18, phases.role_calls("S3", "owner"))
        self.assertEqual(0, phases.role_calls("S3", "machine"))
        self.assertEqual(8, phases.role_calls("S1", "owner"))
        self.assertEqual(8 + 5, phases.role_calls("S1", "owner", non_text=5))


class CostScan(unittest.TestCase):
    """`e2e_graphql.cost` reads a text in one pass (CodeQL flagged a regular expression over it as polynomial)."""

    def test_a_long_text_of_repetitions_is_read_at_once(self):
        import time
        started = time.monotonic()
        for text in ("a" + " " * 200000 + "0" * 200000, "(" * 50000, "a(" + "0" * 200000, "{" * 50000 + "}" * 50000):
            graphql.cost(text)
        self.assertLess(time.monotonic() - started, 2.0)

    def test_unbalanced_braces_do_not_raise(self):
        self.assertEqual(1, graphql.cost("}}}"))
        self.assertEqual(1, graphql.cost("query { a "))

    def test_nested_parentheses_in_the_arguments_count_for_their_field(self):
        self.assertEqual(1, graphql.cost("query { a(x: f(1), first: 5) { id } }"))


class ReportCounts(unittest.TestCase):
    """Design 17.8: the report holds each role's calls against `needed` as counts in `tool` (T-55 compares them on the first real run)."""

    @classmethod
    def setUpClass(cls):
        cls.result = run.run_engine()

    def test_the_counts_are_the_calls_that_count_against_the_limit_and_the_needed_of_the_plan(self):
        found = self.result.report["tool"]["calls_vs_needed"]
        for role in table.ROLES:
            with self.subTest(role=role):
                counted = sum(1 for c in self.result.client.calls if c.role == role and c.template != "/rate_limit")
                self.assertEqual({"calls": counted, "needed": plan.needed(role, "core", self.result.engine.cfg.non_text)}, found[role])

    def test_an_attempt_without_an_answer_is_in_the_count(self):
        engine = run.run_engine().engine
        before = engine.tool_facts()["calls_vs_needed"]["approver"]["calls"]
        engine.client.calls.append(pol.CallRecord("approver", "GET", "/user", 0))
        self.assertEqual(before + 1, engine.tool_facts()["calls_vs_needed"]["approver"]["calls"])
        self.assertEqual(1, engine.tool_facts()["calls_by_outcome"].get("0xx"))

    def test_a_run_without_trouble_stays_within_needed_for_every_role(self):
        for role, row in self.result.report["tool"]["calls_vs_needed"].items():
            self.assertLessEqual(row["calls"], row["needed"], role)

    def test_the_schema_keeps_its_name_and_accepts_the_counts_only_as_numbers(self):
        self.assertEqual("e2e-report/1", self.result.report["schema"])
        e2e_report = __import__("operator_lib.e2e_report", fromlist=["validate"])
        e2e_report.validate(self.result.report)
        broken = {**self.result.report, "tool": {k: v for k, v in self.result.report["tool"].items() if k != "calls_vs_needed"}}
        with self.assertRaises(e2e_report.ReportError):
            e2e_report.validate(broken)


if __name__ == "__main__":
    unittest.main()
