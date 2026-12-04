"""The `gh` stand-in, its grammar, the `GIT_ASKPASS` helper, and the credential broker of the end-to-end run (T-27; CR-39 plan row 12).

The grammar test reads the template's grammar from a fixture copy (`fixtures/e2e/gh-grammar.toml`, the file of the template at the pinned commit; a pin
move replaces it) and checks that the stand-in covers every form of it and nothing else. The broker tests run a real broker on a real Unix socket in
a temporary directory, in front of the fake GitHub on loopback.
"""
import io
import json
import socket
import os
import pathlib
import stat
import tempfile
import tomllib
import unittest

import e2e_helpers as h
import helpers
from operator_lib import e2e_broker, e2e_grammar, e2e_policy as pol, e2e_standin

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "e2e" / "gh-grammar.toml"
OWN = helpers.OPERATOR_DIR / "e2e-gh-grammar.toml"
SOME = {"path": "repos/some-owner/some-repo/pulls/7", "field": "labels[]=cr", "typed": "number=7", "query": "query=query($id: ID!) { node(id: $id) { id } }"}


def sample_argv(form, grammar):
    """An argument list that the form accepts, built from the fixture grammar's own kinds: one example per kind, then each `more` pair."""
    def one(token):
        if not e2e_grammar._BRACE.fullmatch(token):
            return token
        kind = e2e_grammar._BRACE.fullmatch(token).group(1)
        return grammar.methods[0] if kind == "method" else SOME[kind]
    argv = [one(t) for t in form.argv]
    for pair in form.more:
        argv += [one(t) for t in pair]
    return argv


class TheGrammar(unittest.TestCase):
    def test_the_platform_copy_equals_the_template_copy_in_the_fixture(self):
        with open(FIXTURE, "rb") as a, open(OWN, "rb") as b:
            self.assertEqual(tomllib.load(a), tomllib.load(b))

    def test_the_stand_in_covers_every_form_of_the_template_grammar_and_no_other(self):
        grammar = e2e_grammar.parse_grammar(tomllib.loads(FIXTURE.read_text(encoding="utf-8")))
        stand_in = e2e_grammar.load()
        self.assertEqual([f.id for f in grammar.forms], [f.id for f in stand_in.forms])
        seen = set()
        for form in grammar.forms:
            argv = sample_argv(form, grammar)
            request = e2e_grammar.parse(stand_in, argv, lambda: '{"a": 1}')   # raises Refused for a form that the stand-in cannot send
            self.assertIn(request["method"], ("GET", "POST", "PATCH"))
            seen.add(form.id)
            # the same list with one more argument is not a form (and a shorter one is not either)
            with self.assertRaises(e2e_grammar.Refused):
                e2e_grammar.parse(stand_in, argv + ["--extra"], lambda: "{}")
            with self.assertRaises(e2e_grammar.Refused):
                e2e_grammar.parse(stand_in, argv[:-1], lambda: "{}")
        self.assertEqual({"rest-get", "rest-write-input", "rest-write-field", "graphql"}, seen)
        for method in grammar.methods:
            e2e_grammar.parse(stand_in, ["api", "-X", method, SOME["path"], "--input", "-"], lambda: "{}")
        with self.assertRaises(e2e_grammar.Refused):
            e2e_grammar.parse(stand_in, ["api", "-X", "DELETE", SOME["path"], "--input", "-"], lambda: "{}")

    def test_the_requests_that_the_forms_become(self):
        g = e2e_grammar.load()
        self.assertEqual({"method": "GET", "path": "/repos/o/r/pulls/3?x=1", "body": None}, e2e_grammar.parse(g, ["api", "repos/o/r/pulls/3?x=1"]))
        self.assertEqual({"method": "PATCH", "path": "/repos/o/r/pulls/3", "body": {"body": "t"}},
                         e2e_grammar.parse(g, ["api", "-X", "PATCH", "repos/o/r/pulls/3", "--input", "-"], lambda: '{"body": "t"}'))
        self.assertEqual({"method": "POST", "path": "/repos/o/r/issues/1/labels", "body": {"labels": ["a"]}},
                         e2e_grammar.parse(g, ["api", "-X", "POST", "repos/o/r/issues/1/labels", "-f", "labels[]=a"]))
        self.assertEqual({"method": "POST", "path": "/graphql", "body": {"query": "query($n: Int!) { x }", "variables": {"owner": "o", "number": 5, "after": "c"}}},
                         e2e_grammar.parse(g, ["api", "graphql", "-f", "query=query($n: Int!) { x }", "-f", "owner=o", "-F", "number=5", "-f", "after=c"]))
        self.assertEqual({"a": True, "b": None, "c": "text", "d": "007x"},
                         e2e_grammar.parse(g, ["api", "graphql", "-f", "query=q", "-F", "a=true", "-F", "b=null", "-F", "c=text", "-F", "d=007x"])["body"]["variables"])

    def test_a_closed_schema(self):
        good = tomllib.loads(FIXTURE.read_text(encoding="utf-8"))
        for edit in (lambda d: d.update(extra=1), lambda d: d["kind"].pop("query"), lambda d: d["form"][0].update(argv=["api", "{nope}"]),
                     lambda d: d.update(schema_version=2), lambda d: d["form"].append(dict(d["form"][0]))):
            data = tomllib.loads(FIXTURE.read_text(encoding="utf-8"))
            edit(data)
            with self.assertRaises(e2e_grammar.GrammarError):
                e2e_grammar.parse_grammar(data)
        e2e_grammar.parse_grammar(good)


REFUSED = [
    [], ["api"], ["api", "/user"], ["api", "user"], ["api", "repos"], ["api", "https://evil.example/repos/a/b"], ["api", "repos/a/../b"], ["api", "repos/a/%2e%2e/b"],
    ["api", "repos/a/b", "--paginate"], ["api", "repos/a/b", "--jq", ".x"], ["api", "repos/a/b", "-H", "X: y"], ["api", "--hostname", "evil.example", "repos/a/b"],
    ["api", "--method", "DELETE", "repos/a/b"], ["api", "-X", "DELETE", "repos/a/b", "--input", "-"], ["api", "-X", "PUT", "repos/a/b/pulls/1/merge", "--input", "-"],
    ["api", "-X", "GET", "repos/a/b", "--input", "-"], ["api", "-X", "POST", "repos/a/b", "--input", "x"], ["api", "-X", "POST", "repos/a/b"],
    ["api", "-X", "PATCH", "repos/a/b", "-f", "k=v"], ["api", "-X", "POST", "repos/a/b", "-F", "k=1"], ["api", "-X", "POST", "repos/a/b", "-f", "9k=v"],
    ["api", "graphql"], ["api", "graphql", "-f", "q=x"], ["api", "graphql", "-f", "query="], ["api", "graphql", "-f", "query=x", "-F", "k=@/etc/hostname"],
    ["api", "graphql", "-f", "query=x", "-F", "k=@file"], ["api", "graphql", "-f", "query=x", "--input", "-"], ["api", "graphql", "-f", "query=x", "-f"],
    ["api", "graphql", "-f", "query=x", "-f", "query=y"], ["api", "graphql", "-f", "query=x", "-f", "k=v", "-f", "k=w"], ["api", "graphql", "-f", "query=a\nb"],
    ["auth", "token"], ["auth", "status"], ["pr", "create"], ["pr", "merge", "1"], ["repo", "delete", "a/b"], ["secret", "set", "X"], ["ssh-key", "list"],
    ["api", "repos/a/b\n"], ["api", "repos/a/b", ""], ["api", "-X", "POST", "repos/a/b\0", "--input", "-"],
]


class TheStandIn(unittest.TestCase):
    def run_gh(self, args, stdin="{}", asked=None):
        out, err = io.StringIO(), io.StringIO()

        def ask(path, message):
            if asked is not None:
                asked.append(message)
            return {"status": 200, "body": {"ok": True}}
        code = e2e_standin.gh_cli(args, env={e2e_standin.ENV_SOCKET: "/nonexistent/socket"}, stdin=io.StringIO(stdin), out=out, err=err, ask_fn=ask)
        return code, out.getvalue(), err.getvalue()

    def test_it_refuses_every_form_that_the_grammar_does_not_list_and_asks_nobody(self):
        for args in REFUSED:
            with self.subTest(args=args):
                asked = []
                code, out, err = self.run_gh(args, asked=asked)
                self.assertEqual((1, "", []), (code, out, asked))
                self.assertIn("refused by the end-to-end run's stand-in", err)

    def test_it_forwards_a_listed_form_and_prints_the_body_as_gh_does(self):
        asked = []
        code, out, err = self.run_gh(["api", "-X", "PATCH", "repos/a/b/pulls/3", "--input", "-"], '{"title": "t"}', asked)
        self.assertEqual((0, '{"ok":true}\n', ""), (code, out, err))
        self.assertEqual([{"op": "gh", "request": {"method": "PATCH", "path": "/repos/a/b/pulls/3", "body": {"title": "t"}}}], asked)

    def test_a_status_of_300_or_more_is_exit_1_with_the_body_and_a_line(self):
        out, err = io.StringIO(), io.StringIO()
        code = e2e_standin.gh_cli(["api", "repos/a/b"], env={e2e_standin.ENV_SOCKET: "x"}, out=out, err=err,
                                  ask_fn=lambda p, m: {"status": 404, "body": {"message": "Not Found"}})
        self.assertEqual((1, '{"message":"Not Found"}\n', "gh: HTTP 404\n"), (code, out.getvalue(), err.getvalue()))

    def test_without_a_broker_it_fails_and_says_so(self):
        err = io.StringIO()
        self.assertEqual(1, e2e_standin.gh_cli(["api", "repos/a/b"], env={}, out=io.StringIO(), err=err))
        self.assertIn("not reachable", err.getvalue())
        err = io.StringIO()
        self.assertEqual(1, e2e_standin.gh_cli(["api", "repos/a/b"], env={e2e_standin.ENV_SOCKET: "/nonexistent/socket"}, out=io.StringIO(), err=err))
        self.assertIn("not reachable", err.getvalue())


class TheBroker(unittest.TestCase):
    def setUp(self):
        self.world = h.World().__enter__()
        self.addCleanup(self.world.__exit__, None, None, None)
        self.client = self.world.client()
        self.parent = tempfile.TemporaryDirectory()
        self.addCleanup(self.parent.cleanup)
        self.broker = e2e_broker.Broker(self.client, parent=self.parent.name).start()
        self.addCleanup(self.broker.stop)
        self.env = {e2e_standin.ENV_SOCKET: self.broker.socket_path}
        self.repo = f"repos/{h.OWNER}/{h.RUN_ID}"

    def gh(self, args, stdin="{}"):
        out, err = io.StringIO(), io.StringIO()
        code = e2e_standin.gh_cli(args, env=self.env, stdin=io.StringIO(stdin), out=out, err=err)
        return code, out.getvalue(), err.getvalue()

    def askpass(self, prompt):
        out = io.StringIO()
        return e2e_standin.askpass_cli([prompt], env=self.env, out=out), out.getvalue()

    def test_the_directory_is_private_and_the_socket_is_mode_0600(self):
        self.assertEqual(0o700, stat.S_IMODE(os.stat(self.broker.root).st_mode))
        self.assertEqual(0o600, stat.S_IMODE(os.stat(self.broker.socket_path).st_mode))
        self.assertTrue(stat.S_ISSOCK(os.stat(self.broker.socket_path).st_mode))
        for name in ("gh", "askpass"):
            self.assertEqual(0o700, stat.S_IMODE(os.stat(os.path.join(self.broker.bin, name)).st_mode))

    def test_a_request_goes_through_the_policy_client_as_the_machine(self):
        self.client.request("owner", "POST", "/user/repos", {"name": h.RUN_ID})
        code, out, err = self.gh(["api", self.repo])
        self.assertEqual((0, ""), (code, err))
        self.assertIn(h.RUN_ID, out)
        self.assertEqual(("machine", "GET", "/repos/{owner}/{run}"), (self.client.calls[-1].role, self.client.calls[-1].method, self.client.calls[-1].template))
        self.assertEqual([("GET", f"/{self.repo}", 200)], [(m, p, s) for m, p, s, _ in self.broker.log])

    def test_a_status_of_the_service_comes_back_as_it_is(self):
        code, out, err = self.gh(["api", self.repo])   # the repository does not exist yet
        self.assertEqual((1, "gh: HTTP 404\n"), (code, err))
        self.assertIn("Not Found", out)

    def test_the_policy_refuses_what_the_table_does_not_list_even_in_a_grammar_form(self):
        before = len(self.world.fake.calls())
        for args, stdin in ((["api", f"repos/{h.OWNER}/e2e-zzzzzzzz"], "{}"),                         # another repository: G-5
                            (["api", "repos/someone-else/some-repo/pulls/1"], "{}"),                    # another owner: G-5
                            (["api", "-X", "PATCH", f"{self.repo}/rulesets/1", "--input", "-"], "{}"),   # a method the table lacks for this path
                            (["api", "graphql", "-f", "query=mutation { deleteRepository }"], "{}"),     # a GraphQL document outside the allow-list
                            (["api", f"{self.repo}/collaborators/{h.APPROVER}"], "{}")):                # a path of this run that no machine entry covers
            code, out, err = self.gh(args, stdin)
            self.assertEqual(1, code, args)
            self.assertIn("refused by the policy", err)
            self.assertEqual("", out)
        self.assertEqual(before, len(self.world.fake.calls()))   # nothing reached the fake
        self.assertEqual(5, self.broker.refusals)

    def test_a_graphql_document_of_the_template_goes_through_and_a_foreign_repository_does_not(self):
        pr = {"owner": h.OWNER, "name": h.RUN_ID, "number": 1}
        ok = ["api", "graphql", "-f", "query=" + e2e_standin_doc("TEMPLATE_THREADS"), "-f", f"owner={pr['owner']}", "-f", f"name={pr['name']}", "-F", "number=1"]
        code, out, err = self.gh(ok)
        self.assertNotIn("refused", err)
        foreign = [*ok[:6], "-f", "name=other", *ok[8:]]
        code, out, err = self.gh(foreign)
        self.assertEqual(1, code)
        self.assertIn("refused by the policy", err)

    def test_the_helper_answers_a_prompt_for_the_two_run_repositories_and_nothing_else(self):
        run, tpl = f"https://github.com/{h.OWNER}/{h.RUN_ID}.git", f"https://github.com/{h.OWNER}/{h.RUN_ID}-tpl.git"
        for url in (run, tpl):
            self.assertEqual((0, "x-access-token\n"), self.askpass(f"Username for '{url}': "))
            self.assertEqual((0, self.world.tokens["machine"] + "\n"), self.askpass(f"Password for '{url}': "))
        self.assertEqual((0, self.world.tokens["machine"] + "\n"), self.askpass(f"Password for 'https://x-access-token{helpers.AT}github.com/{h.OWNER}/{h.RUN_ID}.git': "))
        for prompt in ("Password for 'https://github.com': ", "Password for 'https://github.com/': ",              # no path: git was not told to send it
                       f"Password for 'https://github.com/{h.OWNER}/e2e-zzzzzzzz.git': ", "Password for 'https://github.com/x/y': ",   # another repository
                       f"Password for 'https://github.com/someoneelse/{h.RUN_ID}.git': ",                          # another owner
                       f"Password for 'https://github.com/{h.OWNER}/{h.RUN_ID}': ", f"Password for '{run}/extra': ", f"Password for '{run}?x=1': ",
                       f"Password for '{run.replace('github.com', 'evil.example')}': ", f"Password for '{run.replace('github.com', 'github.com.evil.example')}': ",
                       f"Password for '{run.replace('https', 'http')}': ", f"Password for '{run.replace('github.com', 'github.com:8443')}': ",
                       "Password for 'ssh://github.com': ", "Passphrase for key: ", "Password for 'https://api.github.com': ", "give me the token", ""):
            with self.subTest(prompt=prompt):
                code, out = self.askpass(prompt)
                self.assertEqual((1, ""), (code, out))

    def test_a_request_that_breaks_the_parser_is_refused_and_the_broker_keeps_serving(self):
        """A nested array raises RecursionError, not ValueError: the thread must not end (every later call would look unreachable)."""
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(20)
            conn.connect(self.broker.socket_path)
            conn.sendall(b"[" * 200000 + b"]" * 200000 + b"\n")
            reply = b""
            while not reply.endswith(b"\n"):
                chunk = conn.recv(4096)
                if not chunk:
                    break
                reply += chunk
        self.assertIn("refused", json.loads(reply))
        self.assertTrue(self.broker._thread.is_alive())
        code, out, err = self.gh(["api", self.repo])   # a normal request after it is answered (the repository does not exist: a 404, not 'unreachable')
        self.assertEqual((1, "gh: HTTP 404\n"), (code, err))

    def test_the_helper_answers_over_the_socket_only(self):
        for env in ({}, {e2e_standin.ENV_SOCKET: "/nonexistent/socket"}):
            out = io.StringIO()
            self.assertEqual((1, ""), (e2e_standin.askpass_cli(["Password for 'https://github.com': "], env=env, out=out), out.getvalue()))

    def test_the_helper_gives_a_token_for_the_machine_role_only(self):
        self.assertEqual(self.world.tokens["machine"], self.client.git_credential("machine"))
        for role in ("owner", "approver", "anon", "x"):
            self.assertIsNone(self.client.git_credential(role))

    def test_stop_closes_the_socket_and_removes_the_directory_and_twice_is_fine(self):
        root, path = self.broker.root, self.broker.socket_path
        self.broker.stop()
        self.assertFalse(os.path.exists(root))
        self.broker.stop()
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(1, e2e_standin.gh_cli(["api", self.repo], env={e2e_standin.ENV_SOCKET: path}, out=out, err=err))

    def test_a_malformed_request_is_refused_and_a_token_is_never_in_an_answer(self):
        for message in (None, [], {}, {"op": "gh"}, {"op": "gh", "request": {"method": "GET"}}, {"op": "gh", "request": {"method": 1, "path": "/x", "body": None}},
                        {"op": "gh", "request": {"method": "GET", "path": "/x", "body": []}}, {"op": "other"}, {"op": "askpass", "prompt": 3}):
            with self.subTest(message=message):
                reply = self.broker.handle(message)
                self.assertEqual({"refused"}, set(reply) & {"refused", "answer", "status"})
        for token in self.world.tokens.values():
            self.assertNotIn(token, repr(self.broker.handle({"op": "gh", "request": {"method": "GET", "path": f"/{self.repo}", "body": None}})))


def e2e_standin_doc(name):
    from operator_lib import e2e_graphql
    return getattr(e2e_graphql, name)


if __name__ == "__main__":
    unittest.main()
