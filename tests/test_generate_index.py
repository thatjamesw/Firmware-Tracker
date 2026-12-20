import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from generate_index import format_age


class SummaryTests(unittest.TestCase):
    def test_age_at_first_year_boundary(self):
        for days, expected in [(359, "11 months"), (360, "12 months"), (364, "12 months"), (365, "1 year")]:
            with self.subTest(days=days):
                self.assertEqual(format_age(days), expected)
