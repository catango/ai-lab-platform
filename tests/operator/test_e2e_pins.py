"""The pin file and the confirmation code of the end-to-end run (T-24, plan row 12, decision A and B)."""
import datetime
import pathlib
import unittest

import helpers
from operator_lib import e2e_confirm, e2e_pins

REAL = helpers.OPERATOR_DIR / "e2e-pins.toml"
FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "e2e" / "pins-set.toml"
UNSET = pathlib.Path(__file__).parent / "fixtures" / "e2e" / "pins-unset.toml"


def text(**over):
    values = {"schema_version": "1", "template_repo": '"example-owner/example-template"', "template_commit": '"' + "a" * 40 + '"', "gate_arches": '["amd64"]'}
    values.update(over)
    return "\n".join(f"{k} = {v}" for k, v in values.items() if v is not None).encode()


class ThePinFile(unittest.TestCase):
    def test_the_pin_file_of_the_repository_is_set_to_the_first_pin(self):
        """Plan row 14: the commit of the template tag v0.1.1; a later pin move changes these values in a pin PR."""
        pins = e2e_pins.load(REAL)
        self.assertFalse(pins.unset)
        self.assertIsNone(pins.refusal())
        self.assertEqual("catango/ai-software-template", pins.template_repo)
        self.assertEqual("058eb8e41e7d3124b3cb977ac1b2970ab7d7ca24", pins.template_commit)
        self.assertEqual(("amd64",), pins.gate_arches)

    def test_an_unset_fixture_pin_refuses_apply(self):
        """The unset state (what the repository shipped before row 14) is tested on a fixture."""
        pins = e2e_pins.load(UNSET)
        self.assertTrue(pins.unset)
        self.assertEqual("", pins.template_commit)
        self.assertIn("unset", pins.refusal())

    def test_a_fixture_pin_is_set_and_carries_the_architectures(self):
        pins = e2e_pins.load(FIXTURE)
        self.assertFalse(pins.unset)
        self.assertIsNone(pins.refusal())
        self.assertEqual(("amd64",), pins.gate_arches)
        self.assertEqual(64, len(pins.digest))

    def test_without_gate_arches_apply_is_refused(self):
        pins = e2e_pins.parse(text(gate_arches="[]"))
        self.assertIn("gate_arches", pins.refusal())

    def test_an_architecture_without_a_runner_label_refuses_apply(self):
        """`gate_arches` are written into the generated project's configuration, one leg each; this release knows the runner of amd64 only (design 15.1)."""
        self.assertEqual({"amd64": "ubuntu-24.04"}, e2e_pins.RUNNERS)
        self.assertIsNone(e2e_pins.parse(text(gate_arches='["amd64"]')).refusal())
        for arches in ('["arm64"]', '["amd64", "arm64"]', '["riscv64"]'):
            with self.subTest(arches=arches):
                self.assertIn("runner label", e2e_pins.parse(text(gate_arches=arches)).refusal())

    def test_the_schema_is_closed(self):
        e2e_pins.parse(text())
        for label, data in (("an unknown key", text() + b"\nextra = 1"), ("a missing key", text(gate_arches=None)), ("a wrong version", text(schema_version="2")),
                            ("a short commit", text(template_commit='"abc"')), ("an upper-case commit", text(template_commit='"' + "A" * 40 + '"')),
                            ("a commit with no repository", text(template_repo='""')), ("a repository with a scheme", text(template_repo='"https://x/y"')),
                            ("an architecture with a space", text(gate_arches='["a b"]')), ("a repeated architecture", text(gate_arches='["amd64", "amd64"]')),
                            ("an architecture that is a number", text(gate_arches="[1]")), ("not TOML", b"= ="), ("not UTF-8", b"\xff\xfe"),
                            ("too large", text() + b"\n#" + b"x" * 9000), ("a bool as the version", text(schema_version="true"))):
            with self.subTest(label), self.assertRaises(e2e_pins.PinError):
                e2e_pins.parse(data)

    def test_the_digest_is_the_hash_of_the_bytes(self):
        self.assertNotEqual(e2e_pins.parse(text()).digest, e2e_pins.parse(text(gate_arches='["amd64", "arm64"]')).digest)
        self.assertEqual(e2e_pins.parse(text()).digest, e2e_pins.parse(text()).digest)


class TheCode(unittest.TestCase):
    COMMIT, PIN = "c" * 40, "d" * 64

    def code(self, commit=None, pin=None, date="2026-12-04"):
        return e2e_confirm.confirmation_code(commit or self.COMMIT, pin or self.PIN, date)

    def test_the_code_is_eight_hex_characters_and_the_same_for_one_commit_pin_and_day(self):
        code = self.code()
        self.assertRegex(code, r"[0-9a-f]{8}")
        self.assertEqual(code, self.code())

    def test_another_day_commit_or_pin_gives_another_code(self):
        codes = {self.code(), self.code(date="2026-12-05"), self.code(commit="e" * 40), self.code(pin="f" * 64)}
        self.assertEqual(4, len(codes))

    def test_the_date_is_the_utc_date(self):
        late = datetime.datetime(2026, 12, 4, 23, 30, tzinfo=datetime.timezone(datetime.timedelta(hours=-5)))   # 04:30 UTC the next day
        self.assertEqual("2026-12-05", e2e_confirm.utc_date(late))

    def test_only_the_exact_code_confirms(self):
        code = self.code()
        self.assertTrue(e2e_confirm.confirmed(code, lambda prompt: code))
        self.assertTrue(e2e_confirm.confirmed(code, lambda prompt: f" {code}\n"))
        for answer in ("", "yes", code[:7], code + "0", code.upper(), "0" * 8):
            self.assertFalse(e2e_confirm.confirmed(code, lambda prompt, a=answer: a), answer)

    def test_the_end_of_input_declines(self):
        def eof(prompt):
            raise EOFError
        self.assertFalse(e2e_confirm.confirmed(self.code(), eof))
        self.assertIsNone(e2e_confirm.typed("x", eof))


if __name__ == "__main__":
    unittest.main()
