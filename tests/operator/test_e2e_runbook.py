"""CR-39 plan row 13 (`e2e-runbook`), acceptance T-26, permission part: the runbook and the token rows of the operator runbook name exactly the
permission union that the dry run prints, and every call of the plan has an entry in the policy table.

The union is `e2e_phases.permission_union(role)`, the function that `e2e_plan.permission_lines` prints from. The documents are read as Markdown
tables, so the permission cells have a fixed form, defined in `docs/operations/e2e.md` section 2: a classic scope is a code span of lower-case
letters and underscores (`public_repo`); a fine-grained permission is a code span `Name: level` with the level `read` or `write`. A cell names
nothing but code spans of that form, and exactly the union.

The text checks of `tests/ci/test_runbooks.py` for operations documents (no address, email, or fingerprint; links resolve; no removed subject;
the index lists the document) are repeated here for `e2e.md`.
"""
import re
import unittest

import helpers  # noqa: F401
from operator_lib import e2e_phases as phases
from operator_lib import e2e_plan as plan
from operator_lib import e2e_table as table

ROOT = helpers.ROOT
E2E_MD = "docs/operations/e2e.md"
OPERATOR_MD = "docs/operations/operator.md"
SCOPE = re.compile(r"[a-z_]+")
PERMISSION = re.compile(r"([A-Za-z]+): (read|write)")
PRINTED = re.compile(r"^  (TE-[OAM]) (\w+) \((fine-grained|classic)[^)]*\): (.*)$")


def read(rel):
    return (ROOT / rel).read_text()


def section(text, start, end):
    """The text from the heading line that starts with `start` to the next heading line that starts with `end`."""
    return text.split("\n" + start, 1)[1].split("\n" + end, 1)[0]


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def spans(cell):
    return re.findall(r"`([^`]+)`", cell)


def token_rows(body, label, permission_cell):
    """[(token label, kind, code spans)] of the table rows of `body` whose first cell matches `label`; the type cell (index 2) starts with Fine-grained
    or Classic, and the code spans are read from the cell `permission_cell`."""
    found = []
    for line in body.splitlines():
        if not line.startswith("|"):
            continue
        row = cells(line)
        named = re.match(label, row[0])
        if not named:
            continue
        kind = row[2].split()[0].lower()
        if kind not in ("fine-grained", "classic"):
            raise AssertionError(f"the type cell of a {named.group(1)} row starts with neither Fine-grained nor Classic")
        found.append((named.group(1), kind, spans(row[permission_cell])))
    return found


def expected():
    """{(token label, kind): (set of code spans, printed text)} from the code: the union per role, as the dry run prints it."""
    printed = {}
    for line in plan.permission_lines()[1:]:
        found = PRINTED.match(line)
        assert found, "a permission line of the dry run has a form this test does not know"
        printed[(found.group(1), found.group(3))] = found.group(4)
    want = {}
    for role in table.ROLES:
        classic, fine = phases.permission_union(role)
        label = plan.TOKENS[role]
        if table.TOKEN_TYPE[role] == "fine-grained":
            want[(label, "fine-grained")] = ({f"{name}: {level}" for name, level in fine.items()}, printed[(label, "fine-grained")])
            want[(label, "classic")] = (set(classic), printed[(label, "classic")])
        else:
            want[(label, "classic")] = (set(classic), printed[(label, "classic")])
    assert set(printed) == set(want), "the dry run prints a token line that the union does not have"
    return want


def printed_form(kind, found):
    """The text of the dry run for a cell: the table's code spans in the order of the cell."""
    if kind == "fine-grained":
        return ", ".join(f"{m.group(1)} {'read and write' if m.group(2) == 'write' else 'read'}" for m in map(PERMISSION.fullmatch, found)) or "none"
    return ", ".join(found) or "none"


def check_rows(rows, where):
    """Raise AssertionError unless `rows` hold, per token and kind, exactly one row that names exactly the union (and prints as the dry run does)."""
    want = expected()
    seen = {}
    for label, kind, found in rows:
        key = (label, kind)
        if key in seen:
            raise AssertionError(f"{where}: {label} has two {kind} rows")
        seen[key] = found
    if set(seen) != set(want):
        raise AssertionError(f"{where}: the rows are {sorted(seen)}, the union has {sorted(want)}")
    for key, found in seen.items():
        spans_wanted, printed = want[key]
        pattern = PERMISSION if key[1] == "fine-grained" else SCOPE
        if not all(pattern.fullmatch(s) for s in found):
            raise AssertionError(f"{where}: {key} has a code span outside the fixed form")
        if len(found) != len(set(found)) or set(found) != spans_wanted:
            raise AssertionError(f"{where}: {key} names {sorted(found)}, the plan needs {sorted(spans_wanted)}")
        if printed_form(key[1], found) != printed:
            raise AssertionError(f"{where}: {key} does not read as the dry run prints it ({printed})")


def e2e_rows(text):
    return token_rows(section(text, "## 2. The tokens", "## 3. "), r"^`(TE-[OAM])`$", 3)


def operator_rows(text):
    return token_rows(section(text, "## 5. Credentials", "### 5.1"), r"^\*\*(TE-[OAM])\*\*", 2)


class PermissionUnion(unittest.TestCase):
    def test_the_token_table_of_the_runbook_names_exactly_the_union(self):
        check_rows(e2e_rows(read(E2E_MD)), E2E_MD)

    def test_the_token_rows_of_the_operator_runbook_name_exactly_the_union(self):
        check_rows(operator_rows(read(OPERATOR_MD)), OPERATOR_MD)

    def test_the_union_is_what_the_policy_table_and_the_phases_give(self):
        self.assertEqual(phases.permission_union("approver"), (["public_repo"], {}))
        self.assertEqual(phases.permission_union("machine"), (["public_repo", "workflow"], {}))
        self.assertEqual(phases.permission_union("owner")[0], ["delete_repo", "public_repo", "workflow"])

    def test_a_changed_scope_is_caught(self):
        for mutate in (lambda t: t.replace("| Classic | `public_repo` |", "| Classic | `repo` |"),
                       lambda t: t.replace("`Workflows: write`", "`Workflows: read`"),
                       lambda t: t.replace("`Contents: write`, ", ""),
                       lambda t: t.replace("`public_repo`, `workflow` |", "`public_repo`, `workflow`, `delete_repo` |")):
            text = read(E2E_MD)
            changed = mutate(text)
            self.assertNotEqual(changed, text)
            with self.assertRaises(AssertionError):
                check_rows(e2e_rows(changed), E2E_MD)
        text = read(OPERATOR_MD)
        changed = text.replace("`delete_repo`, `public_repo`, `workflow`", "`public_repo`, `workflow`")
        self.assertNotEqual(changed, text)
        with self.assertRaises(AssertionError):
            check_rows(operator_rows(changed), OPERATOR_MD)

    def test_every_call_of_the_plan_has_a_table_entry(self):
        self.assertEqual(phases.rest_keys() - set(table.BY_KEY), set(), "a call of the plan without a table entry")
        for step in phases.all_rest():
            self.assertIn(step.key, table.BY_KEY)
        for op in phases.git_ops():
            self.assertIn(op.tag, table.PERMISSIONS, "a git operation whose permission tag the table does not have")


class RunbookText(unittest.TestCase):
    """The checks of tests/ci/test_runbooks.py for operations documents, for the e2e runbook."""

    WORDS = ("o" + "ci", "terra" + "form", "to" + "fu", "lab" + " vm", "operator" + " vm")
    STALE = re.compile(r"\b(" + "|".join(re.escape(w) for w in WORDS) + r")\b", re.I)
    FIXED_WINDOW = re.compile(r"\b[0-9]{1,3}(\.[0-9]{1,3}){3}\b|[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}|SHA256:[A-Za-z0-9+/]{20,}")

    def test_the_runbook_exists(self):
        self.assertTrue((ROOT / E2E_MD).is_file())

    def test_it_names_no_address_email_or_fingerprint(self):
        self.assertEqual(self.FIXED_WINDOW.findall(read(E2E_MD)), [])

    def test_it_carries_none_of_the_removed_subjects(self):
        self.assertEqual([m.group(0) for m in self.STALE.finditer(read(E2E_MD))], [])

    def test_every_relative_link_resolves(self):
        base = (ROOT / E2E_MD).parent
        for target in re.findall(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", read(E2E_MD)):
            if "://" not in target:
                self.assertTrue((base / target).exists(), target)

    def test_the_index_lists_it(self):
        self.assertIn("(operations/e2e.md)", read("docs/README.md"))

    def test_it_says_where_the_machine_side_stands_and_does_not_describe_it(self):
        text = read(E2E_MD)
        self.assertIn("The machine side is added later", text)
        self.assertNotIn("targets file", text)

    def test_the_operator_runbook_no_longer_says_that_only_t2_and_t3_exist(self):
        row = [line for line in read(OPERATOR_MD).splitlines() if line.startswith("| Credentials it may hold")]
        self.assertEqual(len(row), 1)
        for token in ("T2", "T3", "TE-O", "TE-A", "TE-M"):
            self.assertIn(token, row[0])
        self.assertIn("e2e.md", read(OPERATOR_MD))


if __name__ == "__main__":
    unittest.main()
