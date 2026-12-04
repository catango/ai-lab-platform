"""The stored runs of the end-to-end run (CR-39 plan row 12, T-32, T-49): where `report.json` lives and how `record.md` is written."""
import os
import pathlib
import stat
import tempfile
import time
import unittest

import e2e_helpers as h
from operator_lib import e2e_report, e2e_store as store


class TheStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name

    def put(self, run_id="e2e-abcd1234", **kw):
        ids = h.identities()
        report = h.fake_report(ids, free_text=False)
        report["run"]["id"] = run_id
        e2e_report.write_run(self.root, report, ids)
        return report

    def test_a_stored_report_is_found_validated_and_returned_with_its_bytes(self):
        self.put()
        report, data = store.load_report(self.root, "e2e-abcd1234")
        self.assertEqual("e2e-abcd1234", report["run"]["id"])
        self.assertEqual(data, e2e_report.report_bytes(report))

    def test_the_newest_run_is_the_last_one(self):
        self.assertIsNone(store.last_run_id(self.root))
        self.put("e2e-aaaaaaaa")
        os.utime(pathlib.Path(self.root, "e2e", "e2e-aaaaaaaa", "report.json"), (1, 1))
        self.put("e2e-bbbbbbbb")
        self.assertEqual("e2e-bbbbbbbb", store.last_run_id(self.root))

    def test_a_bad_run_id_or_a_missing_or_damaged_report_is_refused(self):
        for run_id in ("../x", "e2e-ABCD1234", "", None, "e2e-abcd1234/../../x"):
            with self.subTest(run_id=run_id), self.assertRaises(store.StoreError):
                store.run_dir(self.root, run_id)
        with self.assertRaises(store.StoreError):
            store.load_report(self.root, "e2e-abcd1234")
        self.put()
        path = pathlib.Path(self.root, "e2e", "e2e-abcd1234", "report.json")
        path.write_text("{}")
        with self.assertRaises(store.StoreError):
            store.load_report(self.root, "e2e-abcd1234")

    def test_the_record_is_written_private_and_replaced_without_following_a_link(self):
        self.put()
        path = store.write_record(self.root, "e2e-abcd1234", "first\n")
        self.assertEqual(0o600, stat.S_IMODE(os.stat(path).st_mode))
        store.write_record(self.root, "e2e-abcd1234", "second\n")
        self.assertEqual("second\n", pathlib.Path(path).read_text())
        os.unlink(path)
        target = pathlib.Path(self.tmp.name, "target")
        target.write_text("keep")
        os.symlink(target, path)
        with self.assertRaises(store.StoreError):
            store.write_record(self.root, "e2e-abcd1234", "x\n")
        self.assertEqual("keep", target.read_text())


if __name__ == "__main__":
    unittest.main()
