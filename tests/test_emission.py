"""Subsidy math against the Q512 consensus source, and the supply tool."""
import unittest

from qbot import emission
from qbot.agent import Session, format_result
from qbot.tools import Tool, ToolRegistry
from tests.test_session_and_fallback import FakeModel, FakeRules, registry as base_registry


# Official projections from tests/unit/subsidy_tests.cpp (CumulativeBlockSubsidy).
PROJECTIONS = {
    1: 657_000_000_000_000,
    5: 2_208_571_200_000_000,
    10: 2_932_275_810_816_000,
    20: 3_300_819_336_403_200,
    50: 4_089_219_336_403_200,
    100: 5_403_219_336_403_200,
}

# Official per-epoch subsidies from the same test file, in base units.
EPOCH_SUBSIDY = [
    2_500_000_000, 2_000_000_000, 1_600_000_000, 1_280_000_000, 1_024_000_000,
    819_200_000, 655_360_000, 524_288_000, 419_430_400, 335_544_320,
    268_435_456, 214_748_364, 171_798_691, 137_438_952, 109_951_161,
    100_000_000, 100_000_000,
]


class EmissionMathTests(unittest.TestCase):
    def test_matches_upstream_epoch_table(self):
        for epoch, amount in enumerate(EPOCH_SUBSIDY):
            self.assertEqual(emission.subsidy_for_epoch(epoch), amount)
            first = epoch * emission.BLOCKS_PER_EPOCH
            self.assertEqual(emission.subsidy_at_height(first), amount)
            if epoch:
                self.assertEqual(emission.subsidy_at_height(first - 1),
                                 EPOCH_SUBSIDY[epoch - 1])

    def test_matches_upstream_cumulative_projections(self):
        for years, base in PROJECTIONS.items():
            self.assertEqual(emission.cumulative_scheduled(years * emission.BLOCKS_PER_EPOCH),
                             base)

    def test_tail_start(self):
        self.assertEqual(emission.FIRST_TAIL_HEIGHT, 3_942_000)
        self.assertEqual(emission.subsidy_at_height(3_942_000), emission.COIN)
        self.assertEqual(emission.PRE_TAIL_SCHEDULED, 3_169_419_336_403_200)
        self.assertEqual(emission.PRE_TAIL_SPENDABLE, 3_169_416_836_403_200)
        self.assertEqual(emission.PRE_TAIL_SCHEDULED - emission.PRE_TAIL_SPENDABLE,
                         25 * emission.COIN)
        self.assertEqual(emission.cumulative_scheduled(3_942_000),
                         emission.PRE_TAIL_SCHEDULED)


class SupplyToolTests(unittest.TestCase):
    def test_summary_has_exact_pre_tail_totals(self):
        r = emission.supply_schedule()
        self.assertEqual(r["first_tail_height"], 3_942_000)
        self.assertEqual(r["pre_tail_scheduled_base_units"], 3_169_419_336_403_200)
        self.assertEqual(r["pre_tail_spendable_base_units"], 3_169_416_836_403_200)
        self.assertEqual(r["tail_per_year"], "262,800.00000000 Q512")
        self.assertTrue(r["no_premine"])
        self.assertIn("31,694,168.36403200 Q512", r["say"])

    def test_at_first_tail_height(self):
        r = emission.supply_schedule(height=3_942_000)
        self.assertEqual(r["subsidy"], "1.00000000 Q512")
        self.assertTrue(r["in_tail"])
        self.assertEqual(r["scheduled_issuance_before_height_base_units"],
                         3_169_419_336_403_200)


class SupplyQuestionTests(unittest.TestCase):
    def registry(self):
        reg = ToolRegistry()
        reg.register(emission.supply_tool())
        return reg

    def test_intent_answers_tail_question_without_a_node(self):
        s = Session(self.registry(), FakeRules(), None)
        r = s.ask("how many coins will be produced when the 1 coin tail starts")
        self.assertEqual(r.source, "tool")
        self.assertTrue(r.text.startswith(
            "31,694,168.36403200 Q512 will have been produced"))
        self.assertIn("31,694,168", r.text)
        self.assertIn("31,694,193.36403200 Q512", r.text)
        self.assertIn("3,169,419,336,403,200", r.text)
        self.assertIn("3,942,000", r.text)
        self.assertIn("262,800", r.text)

    def test_format_uses_exact_base_units(self):
        text = format_result("supply_schedule",
                             {"ok": True, "result": emission.supply_schedule()})
        self.assertTrue(text.startswith(
            "31,694,168.36403200 Q512 will have been produced"))
        self.assertIn("3,169,419,336,403,200", text)
        self.assertIn("31,694,193.36403200 Q512", text)
        self.assertIn("3,942,000", text)
        self.assertIn("262,800", text)
