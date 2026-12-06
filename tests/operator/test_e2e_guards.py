import pathlib
import tempfile
import unittest

import e2e_helpers as h
from operator_lib import e2e_guards as guards
from operator_lib import e2e_plan as plan
from operator_lib import e2e_phases as phases
from operator_lib import e2e_preflight as pre


class Recorder:
    def __init__(self):
        self.results = {}

    def __call__(self, check_id, ok, facts):
        self.results[check_id] = (ok, facts)


def run_preflight(w, *, typed=None, retyped=None, read_only=True):
    typed = typed or w.typed
    record = Recorder()
    result = pre.preflight(w.client(read_only=read_only), typed, w.prod, retyped or typed["owner"], record)
    return result, record


class Happy(unittest.TestCase):
    def test_a_clean_preflight_passes_all_eight_assertions(self):
        with h.World() as w:
            result, record = run_preflight(w)
            self.assertEqual(sorted(record.results), [f"S0.{n}" for n in range(1, 9)])
            self.assertTrue(all(ok for ok, _ in record.results.values()), record.results)
            self.assertEqual(record.results["S0.5"][1]["scopes"]["owner"], "unknown")
            self.assertEqual((result.leftovers, result.invitations), (0, {"approver": 0, "machine": 0}))
            self.assertTrue(all(m == "GET" for _, m, _ in w.fake.calls()))

    def test_the_facts_hold_no_login_id_or_token(self):
        with h.World() as w:
            _, record = run_preflight(w)
            text = repr(record.results)
            for secret in (*w.typed.values(), *map(str, w.ids.values()), *h.TOKENS.values(), w.prod.approver_login, str(w.prod.approver_id)):
                self.assertNotIn(secret, text)

    def test_a_token_set_that_is_exactly_the_table_passes_s0_5(self):
        classic = {"owner": ["delete_repo", "public_repo", "workflow"], "approver": ["public_repo"], "machine": ["public_repo", "workflow"]}
        for scopes in (classic, {**classic, "owner": None}):
            with self.subTest(owner=scopes["owner"]), h.World(scopes=scopes) as w:
                _, record = run_preflight(w)
                self.assertTrue(record.results["S0.5"][0])
                self.assertEqual((record.results["S0.5"][1]["missing"], record.results["S0.5"][1]["extra"]), ({}, {}))

    def test_scopes_that_do_not_cover_the_table_fail_s0_5_and_the_facts_name_them(self):
        with h.World(scopes={"owner": None, "approver": ["read:user"], "machine": ["public_repo", "workflow"]}) as w:
            _, record = run_preflight(w)
            ok, facts = record.results["S0.5"]
            self.assertFalse(ok)
            self.assertEqual((facts["missing"], facts["extra"]), ({"approver": ["public_repo"]}, {"approver": ["read:user"]}))

    def test_a_scope_beyond_the_table_fails_s0_5_for_each_role(self):
        base = {"owner": ["delete_repo", "public_repo", "workflow"], "approver": ["public_repo"], "machine": ["public_repo", "workflow"]}
        for role in base:
            with self.subTest(role=role), h.World(scopes={**base, role: base[role] + ["admin:org"]}) as w:
                _, record = run_preflight(w)
                ok, facts = record.results["S0.5"]
                self.assertFalse(ok)
                self.assertEqual((facts["missing"], facts["extra"]), ({}, {role: ["admin:org"]}))

    def test_repo_in_place_of_public_repo_fails_s0_5_for_approver_and_machine(self):
        for role, scopes in (("approver", ["repo"]), ("machine", ["repo", "workflow"])):
            with self.subTest(role=role), h.World(scopes={"owner": None, "approver": ["public_repo"], "machine": ["public_repo", "workflow"], role: scopes}) as w:
                _, record = run_preflight(w)
                ok, facts = record.results["S0.5"]
                self.assertFalse(ok)
                self.assertEqual((facts["missing"], facts["extra"]), ({role: ["public_repo"]}, {role: ["repo"]}))

    def test_a_fine_grained_owner_is_not_judged(self):
        self.assertEqual(pre.scope_findings("owner", "unknown"), ([], []))
        self.assertTrue(pre.scopes_match("owner", "unknown"))
        self.assertFalse(pre.not_classic("owner", "unknown"))
        with h.World() as w:   # the default world: owner fine-grained, approver and machine classic and exactly the table
            _, record = run_preflight(w)
            self.assertEqual(record.results["S0.5"][1]["not_classic"], [])
            self.assertTrue(record.results["S0.5"][0])

    def test_a_fine_grained_approver_or_machine_fails_s0_5_and_the_fact_names_the_role(self):
        base = {"owner": None, "approver": ["public_repo"], "machine": ["public_repo", "workflow"]}
        for roles in (["approver"], ["machine"], ["approver", "machine"]):
            with self.subTest(roles=roles), h.World(scopes={**base, **{role: None for role in roles}}) as w:
                _, record = run_preflight(w)
                ok, facts = record.results["S0.5"]
                self.assertFalse(ok)
                self.assertEqual(facts["not_classic"], roles)
                self.assertEqual((facts["missing"], facts["extra"]), ({}, {}))
                for role in roles:
                    self.assertEqual(facts["scopes"][role], "unknown")
        self.assertEqual((pre.scope_findings("approver", "unknown"), pre.not_classic("approver", "unknown"), pre.scopes_match("machine", "unknown")),
                         (([], []), True, False))

    def test_the_findings_of_the_policy_table(self):
        self.assertEqual(pre.scope_findings("approver", ["public_repo"]), ([], []))
        self.assertEqual(pre.scope_findings("machine", ["public_repo"]), (["workflow"], []))
        self.assertEqual(pre.scope_findings("approver", ["repo", "gist"]), (["public_repo"], ["gist", "repo"]))

    def test_mutation_check_the_old_cover_rule_let_an_extra_scope_pass(self):
        """The rule before this change (present scopes cover the needed ones, `repo` implies `public_repo`) accepts what S0.5 now refuses:
        the extra-scope tests above can fail, and fail only because of the new rule."""
        def old_scopes_cover(role, scopes):
            if scopes == "unknown":
                return True
            have = set(scopes)
            for scope in list(have):
                have |= {"repo": {"public_repo"}}.get(scope, set())
            return set(phases.permission_union(role)[0]) <= have
        for role, scopes in (("approver", ["public_repo", "admin:org"]), ("approver", ["repo"]), ("machine", ["repo", "workflow", "delete_repo"])):
            self.assertTrue(old_scopes_cover(role, scopes), (role, scopes))
            self.assertFalse(pre.scopes_match(role, scopes), (role, scopes))

    def test_public_ids_that_differ_from_the_preset_fail_s0_8(self):
        with h.World() as w:
            w.fake.accounts[w.prod.approver_login]["id"] += 1
            _, record = run_preflight(w)
            self.assertFalse(record.results["S0.8"][0])


class Refusals(unittest.TestCase):
    """One test per case; each is refused before any write, and where the guard is code-only before any call."""

    def refused(self, code, *, world=None, typed=None, retyped=None):
        w = world or h.World()
        with w:
            with self.assertRaises(guards.Refused) as ctx:
                run_preflight(w, typed=typed, retyped=retyped)
            self.assertEqual(ctx.exception.code, code)
            self.assertEqual(w.fake.writes(), [])
            return w, ctx.exception

    def test_g1_each_production_login_is_refused_for_each_role_ignoring_case(self):
        prod = h.production()
        for login in (prod.approver_login, prod.machine_login):
            for role in ("owner", "approver", "machine"):
                for variant in (login, login.upper()):
                    with self.subTest(role=role, variant=variant == login):
                        typed = {"owner": h.OWNER, "approver": h.APPROVER, "machine": h.MACHINE, role: variant}
                        w, error = self.refused("G-1", typed=typed)
                        self.assertEqual(w.fake.requests, 0, "G-1 refuses before any call")
                        self.assertNotIn(login, str(error))

    def test_g1_the_owner_of_the_repository_files_is_refused_too(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "config").mkdir()
            (root / "config" / "project.yaml").write_text(
                'github:\n  owner: "fileowner"\n  approver_login: "fileapprover"  # c\n  machine_login: "filemachine"\n  machine_user_id: 5\n')
            (root / "preset.toml").write_text('[github]\nowner = "presetowner"\napprover_login = "fileapprover"\napprover_id = 4\nmachine_login = "filemachine"\n')
            prod = guards.load_production(root)
            for login in ("fileowner", "PRESETOWNER", "fileapprover", "filemachine"):
                with self.subTest(login=login), self.assertRaises(guards.Refused) as ctx:
                    guards.g1_typed_logins({"owner": login, "approver": h.APPROVER, "machine": h.MACHINE}, prod)
                self.assertEqual(ctx.exception.code, "G-1")
            self.assertEqual(prod.ids, frozenset({4, 5}))

    def test_g1_the_files_are_required(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(guards.Refused):
            guards.load_production(tmp)

    def test_g1_a_login_must_be_a_login_and_typed_once(self):
        prod = h.production()
        with self.assertRaises(guards.Refused):
            guards.g1_typed_logins({"owner": "bad login", "approver": h.APPROVER, "machine": h.MACHINE}, prod)
        with self.assertRaises(guards.Refused):
            guards.g1_typed_logins({"owner": h.OWNER, "approver": h.APPROVER}, prod)

    def test_g2_a_token_of_the_production_approver_or_machine_id_is_refused(self):
        prod = h.production()
        for role, uid in (("approver", prod.approver_id), ("machine", prod.machine_id), ("owner", prod.approver_id)):
            with self.subTest(role=role):
                ids = dict(h.IDS, **{role: uid})
                self.refused("G-2", world=h.World(ids=ids))

    def test_g3_a_token_whose_login_differs_from_the_typed_one_is_refused(self):
        w = h.World()
        w.typed["approver"] = "someonelse"  # typed differs from what the token's account says
        w.fake.accounts["exampleapprover"]["token"] = h.TOKENS["approver"]
        self.refused("G-3", world=w, typed={**w.typed, "approver": "someonelse"})

    def test_g3_two_roles_on_one_user_are_refused(self):
        # two logins that GitHub resolves to one user (a renamed account): the same id behind both tokens
        w, error = self.refused("G-3", world=h.World(ids={**h.IDS, "machine": h.IDS["approver"]}))
        self.assertIn("one user", str(error))

    def test_g3_one_login_typed_twice_is_refused_before_any_call(self):
        w, _ = self.refused("G-3", typed={"owner": h.OWNER, "approver": h.APPROVER, "machine": h.APPROVER.upper()})
        self.assertEqual(w.fake.requests, 0)

    def test_g4_an_organisation_as_owner_is_refused(self):
        self.refused("G-4", world=h.World(owner_type="Organization"))

    def test_g4_an_owner_login_that_was_not_retyped_is_refused(self):
        self.refused("G-4", retyped=h.OWNER + "x")

    def test_g8_an_existing_e2e_repository_is_refused(self):
        w = h.World()
        w.fake.new_repo(h.OWNER, "e2e-leftover")
        self.refused("G-8", world=w)

    def test_g8_a_pending_invitation_is_refused(self):
        w = h.World()
        repo = w.fake.new_repo(h.OWNER, "a-repository-of-another-kind")
        w.fake.invitations.append({"id": 5, "repo": f"{h.OWNER}/{repo['name']}", "invitee": h.MACHINE, "state": "pending"})
        self.refused("G-8", world=w)

    def test_a_refusal_is_recorded_as_a_failed_assertion(self):
        w = h.World(owner_type="Organization")
        record = Recorder()
        with w, self.assertRaises(guards.Refused):
            pre.preflight(w.client(), w.typed, w.prod, h.OWNER, record)
        self.assertEqual(record.results["S0.4"], (False, {"guard": "G-4"}))
        self.assertNotIn("S0.5", record.results)


NEEDED = {row.label: row.needed for row in plan.budget()}    # owner 51, approver 49, machine core 51, machine graphql (points)


class RatePerRole(unittest.TestCase):
    """T-51 (design 17.6): S0.6 reads `GET /rate_limit` with each role's own token and holds each role and resource against its `needed`. One case for
    each bullet of the criterion; every refusal comes before any write and nothing is called afterwards."""

    def refused(self, w, *, non_text=0):
        record = Recorder()
        with self.assertRaises(guards.Refused) as ctx:
            pre.preflight(w.client(read_only=True), w.typed, w.prod, w.typed["owner"], record, non_text)
        self.assertEqual(ctx.exception.code, "S0.6")
        self.assertEqual(w.fake.writes(), [])
        self.assertEqual(w.fake.calls()[-1][2], "/rate_limit", "nothing is called after the refusal that the S0.6 reads and then the check")
        ok, facts = record.results["S0.6"]
        self.assertFalse(ok)
        for later in ("S0.7", "S0.8"):
            self.assertNotIn(later, record.results)
        return str(ctx.exception), facts

    def test_all_roles_pass_and_each_role_reads_its_own_rate_limit(self):
        with h.World() as w:
            result, record = run_preflight(w)
            ok, facts = record.results["S0.6"]
            self.assertTrue(ok)
            reads = [role for role, method, path in w.fake.log if path == "/rate_limit"]
            self.assertEqual(sorted(reads), ["approver", "machine", "owner"])
            self.assertEqual(sorted(facts), ["approver", "machine core", "machine graphql", "owner"])
            for label, line in facts.items():
                self.assertEqual(sorted(line), ["limit", "needed", "remaining", "reset", "resource", "role"], label)
                self.assertEqual(line["needed"], NEEDED[label])
                self.assertEqual((line["limit"], line["reset"]), (5000, str(h.fakes.Fake.RESET)))
            self.assertEqual(facts["machine graphql"]["resource"], "graphql")
            self.assertNotIn("refusal", facts)
            self.assertEqual(result.remaining, 4999)   # the owner's `GET /user` came first

    def test_a_role_short_on_remaining_is_refused_with_its_reset_and_the_latest_reset_wins(self):
        with h.World() as w:
            w.fake.set_limit("approver", core=60, used=20, reset=1700000300)       # 39 left (the `GET /user` of S0 came first), needs 49
            message, facts = self.refused(w)
            self.assertIn("wait for the reset: until 1700000300 (approver)", message)
            self.assertEqual((facts["approver"]["remaining"], facts["approver"]["needed"]), (39, 49))
        with h.World() as w:
            w.fake.set_limit("owner", core=60, used=15, reset=1700000100)
            w.fake.set_limit("approver", core=60, used=20, reset=1700000900)
            w.fake.set_limit("machine", core=60, used=30, reset=1700000500)
            message, _ = self.refused(w)
            self.assertIn("wait for the reset: until 1700000900 (owner, approver, machine core)", message)
            self.assertNotIn("waiting does not help", message)

    def test_a_limit_below_needed_is_refused_as_not_helped_by_waiting_and_names_the_role(self):
        for role, label in (("owner", "owner"), ("approver", "approver"), ("machine", "machine core")):
            with self.subTest(role=role), h.World() as w:
                w.fake.set_limit(role, core=NEEDED[label] - 1)
                message, _ = self.refused(w)
                self.assertIn(f"limit below the budget: waiting does not help ({label})", message)

    def test_a_missing_non_integer_or_zero_limit_or_remaining_is_refused_as_such(self):
        good = {"limit": 5000, "remaining": 5000, "reset": 1700000000}
        cases = {"limit missing": {k: v for k, v in good.items() if k != "limit"}, "remaining missing": {k: v for k, v in good.items() if k != "remaining"},
                 "limit text": {**good, "limit": "5000"}, "limit null": {**good, "limit": None}, "limit bool": {**good, "limit": True},
                 "limit float": {**good, "limit": 5000.0}, "remaining text": {**good, "remaining": "5000"}, "limit zero": {**good, "limit": 0}}
        for name, block in cases.items():
            for role in ("owner", "approver", "machine"):
                with self.subTest(case=name, role=role), h.World() as w:
                    login = w.typed[role]
                    w.fake.rate_override[login] = {"core": block, "graphql": good}
                    message, facts = self.refused(w)
                    self.assertIn("no judgement possible", message)
                    self.assertIn(role, message)
                    self.assertNotIn("waiting does not help", message)
        with h.World() as w:                       # no `core` block at all, and no resources at all
            w.fake.rate_override[w.typed["owner"]] = {}
            self.assertIn("no judgement possible", self.refused(w)[0])

    def test_a_remaining_of_zero_under_a_usable_limit_is_short_and_carries_the_reset(self):
        """A used-up account is a role that is short: wait for its reset (a narrowing of design 17.6 item 7, which listed zero as unreadable)."""
        block = {"limit": 5000, "remaining": 0, "reset": 1700000777}
        for role, label in (("owner", "owner"), ("approver", "approver"), ("machine", "machine core")):
            with self.subTest(role=role), h.World() as w:
                w.fake.rate_override[w.typed[role]] = {"core": block, "graphql": {"limit": 5000, "remaining": 5000, "reset": 1700000000}}
                message, facts = self.refused(w)
                self.assertIn(f"wait for the reset: until 1700000777 ({label})", message)
                self.assertNotIn("no judgement possible", message)
                self.assertNotIn("waiting does not help", message)
                self.assertEqual(0, facts[label]["remaining"])

    def test_a_limit_above_5000_passes(self):
        with h.World() as w:
            for role in ("owner", "approver", "machine"):
                w.fake.set_limit(role, core=15000, graphql=15000)
            _, record = run_preflight(w)
            self.assertTrue(record.results["S0.6"][0])
            self.assertEqual(record.results["S0.6"][1]["owner"]["limit"], 15000)

    def test_the_machines_graphql_limit_and_remaining_are_checked_in_points(self):
        needed = NEEDED["machine graphql"]
        with h.World() as w:
            w.fake.set_limit("machine", core=5000, graphql=needed - 1)
            message, facts = self.refused(w)
            self.assertIn("limit below the budget: waiting does not help (machine graphql)", message)
            self.assertEqual((facts["machine graphql"]["limit"], facts["machine graphql"]["needed"]), (needed - 1, needed))
        with h.World() as w:
            login = w.fake.set_limit("machine", core=5000, graphql=5000, reset=1700000700)
            w.fake.used[login]["graphql"] = 5000 - (needed - 1)
            message, _ = self.refused(w)
            self.assertIn("wait for the reset: until 1700000700 (machine graphql)", message)
        with h.World() as w:                       # a machine at exactly its needed points passes
            login = w.fake.set_limit("machine", core=5000, graphql=5000)
            w.fake.used[login]["graphql"] = 5000 - needed
            self.assertTrue(run_preflight(w)[1].results["S0.6"][0])

    def test_the_owners_needed_includes_one_call_per_non_text_file(self):
        with h.World() as w:
            w.fake.set_limit("owner", core=NEEDED["owner"] + 2)
            self.assertTrue(run_preflight(w)[1].results["S0.6"][0])
        with h.World() as w:
            w.fake.set_limit("owner", core=NEEDED["owner"] + 2)
            record = Recorder()
            with self.assertRaises(guards.Refused):
                pre.preflight(w.client(read_only=True), w.typed, w.prod, w.typed["owner"], record, 3)
            self.assertEqual(record.results["S0.6"][1]["owner"]["needed"], NEEDED["owner"] + 3)

    def test_a_refusal_in_apply_is_before_any_write_and_nothing_is_called_afterwards(self):
        import e2e_run as run
        result = run.run_engine(setup=lambda w: w.fake.set_limit("approver", core=60, used=30, reset=1700000300))
        fake = result.world.fake
        self.assertEqual(fake.writes(), [])
        self.assertEqual(result.results()["S0.6"], "fail")
        self.assertEqual({result.results()[c] for c in ("S0.7", "S0.8", "S1.1", "S11.1")}, {"skip"})
        self.assertEqual(fake.calls()[-1][2], "/rate_limit")
        self.assertEqual(result.report["run"]["result"], "fail")

    def test_mutation_check_the_old_rule_let_a_short_approver_pass(self):
        """The rule before this change read the owner's `remaining` against 150 percent of the sum over all roles: it passes where a per-role check
        refuses, so the cases above can fail, and fail only because of the per-role rule."""
        with h.World() as w:
            w.fake.set_limit("approver", core=60, used=30)
            owner_remaining = w.fake.limit_of(w.typed["owner"], "core")
            old_need = -(-(43 + 32 + 37) * 3 // 2)       # 150 percent of the planned calls of every role
            self.assertGreaterEqual(owner_remaining, old_need)
            self.refused(w)


if __name__ == "__main__":
    unittest.main()
