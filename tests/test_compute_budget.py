import math
import unittest
from unittest.mock import patch
try:
    from t265_reborn.verification import ExtraComputeBudget
except ImportError:
    ExtraComputeBudget=None


@unittest.skipIf(ExtraComputeBudget is None,'Optional processing dependencies unavailable')
class ComputeBudgetTests(unittest.TestCase):
    def test_denied_action_does_not_run(self):
        budget=ExtraComputeBudget(2,{'depth':3})
        result=budget.run('depth',lambda:self.fail('Unaffordable action ran'))
        self.assertFalse(result.executed)
        self.assertEqual(budget.spent_ms,0)
        self.assertEqual(budget.denied['depth'],1)

    def test_actual_cost_and_overrun_prevent_next_admission(self):
        budget=ExtraComputeBudget(3,{'check':1})
        with patch('t265_reborn.verification.time.perf_counter',side_effect=[0,.004]):
            result=budget.run('check',lambda:'answer')
        self.assertEqual(result.value,'answer')
        self.assertEqual(budget.spent_ms,4)
        self.assertEqual(budget.overrun_actions,1)
        self.assertFalse(budget.run('check',lambda:None).executed)

    def test_failed_native_work_still_spends_budget(self):
        budget=ExtraComputeBudget(3,{'check':1})
        def fails():raise RuntimeError('native failure')
        with patch('t265_reborn.verification.time.perf_counter',side_effect=[0,.002]):
            with self.assertRaisesRegex(RuntimeError,'native failure'):
                budget.run('check',fails)
        self.assertEqual(budget.spent_ms,2)
        self.assertEqual(budget.executed['check'],1)

    def test_nonfinite_costs_are_rejected(self):
        for value in (math.nan,math.inf,-1):
            with self.assertRaises(ValueError):ExtraComputeBudget(value,{'depth':1})
            with self.assertRaises(ValueError):ExtraComputeBudget(1,{'depth':value})
            with self.assertRaises(ValueError):ExtraComputeBudget(1,{'depth':1}).account(value)
