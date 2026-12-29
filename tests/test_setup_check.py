"""Workspace check: acceptance case numbering (standard library only)."""

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent


def load_check():
    spec = importlib.util.spec_from_file_location("check_setup", ROOT / "tools" / "check_setup.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def document(cases, status):
    rows = lambda ids: "\n".join(f"| {i} | x | y |" for i in ids)
    return f"# Cases\n\n{rows(cases)}\n\n## Implementation status\n\n{rows(status)}\n"


class TestAcceptanceCaseCheck(unittest.TestCase):

    def setUp(self):
        self.check = load_check()
        self.ids = [f"A{i:02}" for i in range(1, 26)]

    def test_project_document_has_all_25_cases(self):
        text = (ROOT / "docs" / "acceptance.md").read_text("utf-8")
        self.assertEqual(self.check.acceptance_cases(text), 25)

    def test_complete_tables_pass(self):
        self.assertEqual(self.check.acceptance_cases(document(self.ids, self.ids)), 25)

    def test_missing_out_of_order_or_extra_cases_fail(self):
        broken = [
            document(self.ids[:15], self.ids),                     # only the first 15 cases
            document(self.ids, self.ids[:-1]),                     # status row missing
            document(self.ids[:10] + self.ids[11:], self.ids),     # gap
            document([self.ids[1], self.ids[0]] + self.ids[2:], self.ids),
            document(self.ids + ["A26"], self.ids),
            document(self.ids, self.ids + ["A25"]),                # duplicate status row
            "| A01 | no status section |",
        ]
        for text in broken:
            with self.subTest(text=text[:60]), self.assertRaises(SystemExit):
                self.check.acceptance_cases(text)


if __name__ == "__main__":
    unittest.main()
