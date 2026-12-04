import unittest

import e2e_helpers as h
from operator_lib import e2e_graphql as graphql
from operator_lib import e2e_policy as pol
from pr_contract.errors import ApiError


class Allowed(unittest.TestCase):
    def test_a_triple_of_the_table_is_sent(self):
        with h.World() as w:
            client = w.client()
            reply = client.request("owner", "GET", "/user")
            self.assertEqual((reply.status, reply.body["login"]), (200, h.OWNER))
            self.assertEqual(w.fake.calls(), [("owner", "GET", "/user")])
            self.assertEqual([(c.role, c.method, c.template) for c in client.calls], [("owner", "GET", "/user")])

    def test_the_repositories_of_the_run_are_reachable(self):
        with h.World() as w:
            client = w.client()
            w.fake.new_repo(h.OWNER, h.RUN_ID)
            w.fake.new_repo(h.OWNER, h.RUN_ID + "-tpl")
            self.assertEqual(client.request("owner", "GET", f"/repos/{h.OWNER}/{h.RUN_ID}").status, 200)
            self.assertEqual(client.request("owner", "GET", f"/repos/{h.OWNER}/{h.RUN_ID}-tpl").status, 200)
            self.assertEqual(client.request("owner", "GET", f"/repos/{h.OWNER}/{h.RUN_ID}/topics?per_page=1").status, 200)

    def test_an_http_error_is_data_not_an_exception(self):
        with h.World() as w:
            self.assertEqual(w.client().request("owner", "GET", f"/repos/{h.OWNER}/{h.RUN_ID}").status, 404)


class NoRequestIsBuilt(unittest.TestCase):
    def refused(self, guard, role, method, path, **kw):
        with h.World() as w:
            client = w.client(**kw)
            with self.assertRaises(pol.PolicyViolation) as ctx:
                client.request(role, method, path)
            self.assertEqual(ctx.exception.guard, guard)
            self.assertEqual(w.fake.requests, 0, "a request reached the server")

    def test_g5_other_repository_of_the_owner(self):
        self.refused("G-5", "owner", "GET", f"/repos/{h.OWNER}/other-repo")

    def test_g5_other_owner(self):
        self.refused("G-5", "owner", "GET", f"/repos/someoneelse/{h.RUN_ID}")

    def test_g5_other_run_id(self):
        self.refused("G-5", "owner", "DELETE", f"/repos/{h.OWNER}/e2e-zzzzzzzz")

    def test_g5_the_template_copy_takes_no_pull_request_call(self):
        self.refused("G-5", "machine", "POST", f"/repos/{h.OWNER}/{h.RUN_ID}-tpl/pulls")

    def test_g5_a_path_that_climbs_or_hides_the_repository(self):
        for path in (f"/repos/{h.OWNER}/{h.RUN_ID}/../other", f"/repos/{h.OWNER}/{h.RUN_ID}/%2e%2e/x", f"/repos/{h.OWNER}//{h.RUN_ID}"):
            with self.subTest(path=path):
                self.refused("G-7", "owner", "GET", path)

    def test_g7_a_triple_outside_the_table(self):
        self.refused("G-5", "machine", "DELETE", f"/repos/{h.OWNER}/{h.RUN_ID}")
        self.refused("G-7", "approver", "POST", "/user/repos")
        self.refused("G-7", "owner", "GET", "/orgs/anything")
        self.refused("G-7", "owner", "TRACE", "/user")

    def test_g7_a_url_is_not_a_path(self):
        self.refused("G-7", "owner", "GET", "https://elsewhere.invalid/user")
        self.refused("G-7", "owner", "GET", "user")

    def test_g7_a_role_without_a_token(self):
        with h.World(tokens={"owner": h.TOKENS["owner"], "approver": h.TOKENS["approver"]}) as w:
            with self.assertRaises(pol.PolicyViolation):
                w.client().request("machine", "GET", "/user")
            self.assertEqual(w.fake.requests, 0)

    def test_g7_read_only_refuses_every_write(self):
        for method, path in (("POST", "/user/repos"), ("PUT", f"/repos/{h.OWNER}/{h.RUN_ID}/topics"), ("PATCH", f"/repos/{h.OWNER}/{h.RUN_ID}"),
                             ("DELETE", f"/repos/{h.OWNER}/{h.RUN_ID}")):
            with self.subTest(method=method):
                self.refused("G-7", "owner", method, path, read_only=True)

    def test_g7_read_only_still_reads_and_its_transport_is_read_only_too(self):
        with h.World() as w:
            client = w.client(read_only=True)
            self.assertEqual(client.request("owner", "GET", "/user").status, 200)
            self.assertTrue(all(c.read_only for c in client._clients.values()))

    def test_g9_the_unauthenticated_lookup_is_for_production_accounts_only(self):
        self.refused("G-9", "anon", "GET", "/users/some-other-account")
        with h.World() as w:
            reply = w.client().request("anon", "GET", f"/users/{w.prod.approver_login}")
            self.assertEqual(reply.status, 200)
            self.assertEqual(w.fake.calls(), [("anon", "GET", f"/users/{w.prod.approver_login}")])

    def test_g9_an_authenticated_role_cannot_look_up_users(self):
        self.refused("G-7", "owner", "GET", "/users/anyone")

    def graphql(self, w, body):
        return w.client().request("machine", "POST", "/graphql", body)

    def refused_graphql(self, guard, body):
        with h.World() as w:
            with self.assertRaises(pol.PolicyViolation) as caught:
                self.graphql(w, body)
            self.assertEqual(guard, caught.exception.guard)
            self.assertEqual(0, w.fake.requests)

    def test_g5_a_graphql_document_that_reads_a_repository_names_only_this_runs_repository(self):
        base = {"owner": h.OWNER, "name": h.RUN_ID, "number": 3}
        for variables in ({**base, "owner": "someoneelse"}, {**base, "name": "other"}, {**base, "name": h.RUN_ID + "-tpl"}):
            with self.subTest(variables=variables):
                self.refused_graphql("G-5", {"query": graphql.THREADS, "variables": variables})

    def test_g5_variables_that_are_missing_extra_or_of_the_wrong_shape_are_refused(self):
        base = {"owner": h.OWNER, "name": h.RUN_ID, "number": 3}
        bad = [None, {}, {"owner": h.OWNER}, {"name": h.RUN_ID, "number": 3}, {**base, "extra": 1}, {**base, "number": "3"}, {**base, "number": 0},
               {**base, "number": True}, {k: v for k, v in base.items() if k != "number"}]
        for variables in bad:
            with self.subTest(variables=variables):
                self.refused_graphql("G-5", {"query": graphql.THREADS, "variables": variables})
        self.refused_graphql("G-5", {"query": graphql.TEMPLATE_THREADS, "variables": {**base, "after": "bad cursor!"}})

    def test_g7_a_document_outside_the_fixed_set_is_refused(self):
        own = f'query {{ repository(owner: "{h.OWNER}", name: "{h.RUN_ID}") {{ id }} }}'
        other = 'query { repository(owner: "someoneelse", name: "x") { id } }'
        for text in (own, other, "query { x }", graphql.THREADS + " ", graphql.TEMPLATE_READY.replace("markPullRequestReadyForReview", "closePullRequest"),
                     "mutation($id: ID!) { deleteRepository(input: {repositoryId: $id}) { clientMutationId } }"):
            with self.subTest(text=text[:40]):
                self.refused_graphql("G-7", {"query": text, "variables": {"id": "PR_x"}})

    def test_g7_a_body_without_a_query_string_or_with_other_keys_is_refused(self):
        for body in (None, [], "query", {}, {"variables": {}}, {"query": 5}, {"query": None, "variables": {}},
                     {"query": graphql.TEMPLATE_READY, "variables": {"id": "PR_x"}, "operationName": "x"}):
            with self.subTest(body=body):
                self.refused_graphql("G-7", body)

    def test_g5_a_node_id_document_takes_exactly_its_variables_in_the_shape_of_ids(self):
        ready = graphql.TEMPLATE_READY
        for variables in (None, {}, {"id": 5}, {"id": "PR x"}, {"id": "PR_x", "owner": h.OWNER}, {"id": "PR_x" * 40}):
            with self.subTest(variables=variables):
                self.refused_graphql("G-5", {"query": ready, "variables": variables})
        self.refused_graphql("G-5", {"query": graphql.TEMPLATE_REPLY, "variables": {"thread": "PRRT_x"}})

    def test_the_documents_of_the_engine_and_the_template_scripts_are_accepted(self):
        base = {"owner": h.OWNER, "name": h.RUN_ID, "number": 3}
        sent = [(graphql.THREADS, base), (graphql.TEMPLATE_THREADS, {**base, "after": None}), (graphql.TEMPLATE_REVIEWS, base),
                (graphql.TEMPLATE_NODE, {"id": "PRRT_x"}), (graphql.TEMPLATE_READY, {"id": "PR_x"}),
                (graphql.TEMPLATE_REPLY, {"thread": "PRRT_x", "body": "A reply, with any text: \"quoted\"."})]
        with h.World() as w:
            for text, variables in sent:
                with self.subTest(text=text[:40]):
                    self.assertEqual(200, self.graphql(w, {"query": text, "variables": variables}).status)

    def test_the_janitor_sends_no_graphql(self):
        with h.World() as w:
            client = w.client(scope=pol.JanitorScope(h.OWNER))
            with self.assertRaises(pol.PolicyViolation):
                client.request("machine", "POST", "/graphql", {"query": graphql.THREADS, "variables": {"owner": h.OWNER, "name": "x", "number": 1}})

    def test_the_base_is_the_github_api_over_https(self):
        for base in ("https://redirect.invalid", "http://api.github.com", "https://github.com", "https://api.github.com:8443"):
            with self.subTest(base=base), self.assertRaises(pol.PolicyViolation):
                pol.PolicyClient(pol.RunScope(h.OWNER, h.RUN_ID), h.TOKENS, base=base)

    def test_a_run_id_and_an_owner_are_checked(self):
        for bad in ("e2e-ABCD1234", "e2e-abc", "x2e-abcd1234", "e2e-abcd1234-tpl"):
            with self.subTest(run_id=bad), self.assertRaises(ValueError):
                pol.RunScope(h.OWNER, bad)
        with self.assertRaises(ValueError):
            pol.RunScope("bad owner", h.RUN_ID)

    def test_the_git_remote_is_a_repository_of_the_run(self):
        client = pol.PolicyClient(pol.RunScope(h.OWNER, h.RUN_ID), h.TOKENS)
        self.assertEqual(client.git_remote(h.RUN_ID), f"/{h.OWNER}/{h.RUN_ID}.git")
        self.assertEqual(client.git_remote(h.RUN_ID + "-tpl"), f"/{h.OWNER}/{h.RUN_ID}-tpl.git")
        for repo in ("e2e-zzzzzzzz", "notes", "../x", h.RUN_ID + "-tpl-tpl"):
            with self.subTest(repo=repo), self.assertRaises(pol.PolicyViolation):
                client.git_remote(repo)


class Delete(unittest.TestCase):
    def world_with(self, w, topics):
        repo = w.fake.new_repo(h.OWNER, h.RUN_ID)
        repo["topics"] = list(topics)
        return repo

    def test_g6_a_repository_with_the_topic_is_deleted(self):
        with h.World() as w:
            self.world_with(w, ["e2e-throwaway"])
            reply = w.client().request("owner", "DELETE", f"/repos/{h.OWNER}/{h.RUN_ID}")
            self.assertEqual(reply.status, 204)
            self.assertNotIn(f"{h.OWNER}/{h.RUN_ID}", w.fake.repos)

    def test_g6_the_topic_is_read_first_and_without_it_nothing_is_deleted(self):
        for topics in ([], ["other-topic"]):
            with self.subTest(topics=topics), h.World() as w:
                self.world_with(w, topics)
                with self.assertRaises(pol.PolicyViolation) as ctx:
                    w.client().request("owner", "DELETE", f"/repos/{h.OWNER}/{h.RUN_ID}")
                self.assertEqual(ctx.exception.guard, "G-6")
                self.assertIn(f"{h.OWNER}/{h.RUN_ID}", w.fake.repos)
                self.assertEqual([m for _, m, _ in w.fake.calls()], ["GET"])

    def test_g6_an_absent_repository_is_not_deleted(self):
        with h.World() as w:
            with self.assertRaises(pol.PolicyViolation):
                w.client().request("owner", "DELETE", f"/repos/{h.OWNER}/{h.RUN_ID}")
            self.assertEqual([m for _, m, _ in w.fake.calls()], ["GET"])

    def test_g6_the_janitor_needs_the_pattern_the_owner_and_the_topic_too(self):
        with h.World() as w:
            other = w.fake.new_repo(h.OWNER, "e2e-zzzzzzzz")
            other["topics"] = ["e2e-throwaway"]
            keep = w.fake.new_repo(h.OWNER, "e2e-yyyyyyyy")
            keep["topics"] = []
            important = w.fake.new_repo(h.OWNER, "important")
            important["topics"] = ["e2e-throwaway"]
            janitor = w.client(scope=pol.JanitorScope(h.OWNER))
            self.assertEqual(janitor.request("owner", "DELETE", f"/repos/{h.OWNER}/e2e-zzzzzzzz").status, 204)
            with self.assertRaises(pol.PolicyViolation) as ctx:
                janitor.request("owner", "DELETE", f"/repos/{h.OWNER}/e2e-yyyyyyyy")
            self.assertEqual(ctx.exception.guard, "G-6")
            for path in (f"/repos/{h.OWNER}/important", f"/repos/someoneelse/e2e-zzzzzzzz"):
                with self.assertRaises(pol.PolicyViolation) as ctx:
                    janitor.request("owner", "DELETE", path)
                self.assertEqual(ctx.exception.guard, "G-5")
            self.assertEqual(sorted(w.fake.repos), sorted([f"{h.OWNER}/e2e-yyyyyyyy", f"{h.OWNER}/important"]))

    def test_only_the_owner_role_deletes(self):
        with h.World() as w:
            self.world_with(w, ["e2e-throwaway"])
            for role in ("approver", "machine"):
                with self.assertRaises(pol.PolicyViolation):
                    w.client().request(role, "DELETE", f"/repos/{h.OWNER}/{h.RUN_ID}")
            self.assertEqual([c for c in w.fake.writes()], [])


class Transport(unittest.TestCase):
    def test_a_redirect_is_not_followed(self):
        with h.World("redirect") as w:
            with self.assertRaises(ApiError):
                w.client().request("owner", "GET", "/user")
            self.assertEqual(w.fake.requests, 1)

    def test_the_default_opener_follows_no_redirect(self):
        client = pol.PolicyClient(pol.RunScope(h.OWNER, h.RUN_ID), h.TOKENS)
        names = {type(handler).__name__ for handler in client._clients["owner"]._opener.handlers}
        self.assertIn("_NoRedirect", names)
        self.assertNotIn("HTTPRedirectHandler", names)

    def test_only_the_api_host_over_https_is_asked_for(self):
        with h.World() as w:
            opener = w.fake.opener()
            w.client(opener=opener).request("owner", "GET", "/user")
            self.assertEqual(set(opener.seen_hosts), {("https", "api.github.com")})

    def test_a_rate_limit_stops_the_run(self):
        with h.World("rate-limit") as w:
            client = w.client()
            with self.assertRaises(pol.RateLimited):
                for _ in range(100):
                    client.request("owner", "GET", "/user")
            self.assertLessEqual(w.fake.requests, 31)

    def test_no_token_in_the_text_of_the_client_or_of_a_refusal(self):
        with h.World() as w:
            client = w.client()
            try:
                client.request("owner", "GET", "/orgs/anything")
            except pol.PolicyViolation as error:
                text = str(error)
            for token in h.TOKENS.values():
                self.assertNotIn(token, repr(client) + text)
                self.assertNotIn(token, repr(client._clients["owner"]))

    def test_the_suite_opens_no_socket_to_anything_but_loopback(self):
        import socket
        sock = socket.socket()
        self.addCleanup(sock.close)
        with self.assertRaises(h.ForbiddenSocket):
            sock.connect(("192.0.2.1", 80))
        with self.assertRaises(h.ForbiddenSocket):
            sock.connect_ex(("example.invalid", 443))


if __name__ == "__main__":
    unittest.main()
