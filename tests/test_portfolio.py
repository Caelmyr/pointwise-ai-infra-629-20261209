from fractions import Fraction
import unittest

from signoff.evidence.contracts import Paired
from signoff.evidence.service import Report
from signoff.portfolio.checks import recover
from signoff.portfolio.contracts import Plan, Policy
from signoff.portfolio.service import choose
from signoff.wire.contracts import Reject


def lane(key, profile='pilot', risk=625, slots=1, capacity=10, minimum=4):
    return dict(slice=key, profile=profile, risk_bps=risk, slots=slots, capacity=capacity, min_pairs=minimum)


def policy(*lanes, risk=1000, slots=2):
    return Policy.decode(dict(policy='desk', risk_limit_bps=risk, slot_limit=slots, lanes=list(lanes)))


class TestPortfolio(unittest.TestCase):
    def test_exact_probability_threshold_and_support(self):
        desk = policy(lane('a'), lane('a', 'adjacent', risk=624), lane('a', 'more', minimum=5))
        report = Report('a', Paired(4, 0, 40), Fraction(1, 16))
        self.assertEqual([x.profile for x in desk.eligible([report])], ['pilot'])
        self.assertEqual(desk.eligible([Report('a', Paired(0, 0, 0), Fraction(1))]), ())

    def test_policy_orders_lanes_and_bounds_profile_shape(self):
        desk = policy(lane('b'), lane('a', 'ramp'), lane('a'))
        self.assertEqual(desk.slices, ('a', 'b'))
        self.assertEqual([(x.slice, x.profile) for x in desk.lanes], [('a', 'pilot'), ('a', 'ramp'), ('b', 'pilot')])
        with self.assertRaisesRegex(Reject, 'duplicate'):
            policy(lane('a'), lane('a', capacity=20))
        with self.assertRaisesRegex(Reject, 'work_limit'):
            policy(*(lane('a', f'p{i}') for i in range(5)))
        with self.assertRaisesRegex(Reject, 'work_limit'):
            policy(*(lane(f'a{i}') for i in range(17)))
        with self.assertRaisesRegex(Reject, 'risk_limit_bps'):
            policy(lane('a'), risk=1001)

    def test_plan_accumulates_both_policy_charges(self):
        desk = policy(lane('a', risk=300, slots=2), lane('b', risk=400, capacity=13), risk=700, slots=3)
        p = Plan().add(desk.lanes[0]).add(desk.lanes[1])
        self.assertEqual((p.coverage, p.slots, p.risk, p.capacity), (2, 3, 700, 23))
        self.assertTrue(p.fits(desk))
        self.assertFalse(p.fits(policy(lane('a'), risk=699, slots=3)))
        self.assertFalse(p.fits(policy(lane('a'), risk=700, slots=2)))

    def test_choose_respects_exclusivity(self):
        desk = policy(lane('a', risk=200), lane('a', 'ramp', risk=300, capacity=25), risk=800, slots=2)
        report = Report('a', Paired(8, 0, 0), Fraction(1, 256))
        result = choose(desk, [report])
        self.assertEqual(result.coverage, 1)
        self.assertEqual(result.capacity, 25)
        self.assertEqual(result.lanes[0].profile, 'ramp')

    def test_choose_respects_shared_budget(self):
        desk = policy(lane('a', capacity=12), lane('b', capacity=11), risk=1000, slots=2)
        records = [Report(key, Paired(8, 0, 0), Fraction(1, 256)) for key in desk.slices]
        result = choose(desk, records)
        self.assertEqual(result.coverage, 1)
        self.assertEqual(result.lanes[0].slice, 'a')
        self.assertEqual(result.risk, 625)

    def test_recover_detects_forged_row_and_summary(self):
        desk = policy(lane('a'))
        found = Plan().add(desk.lanes[0])
        reply = dict(ok=True, op='release', **found.row())
        self.assertEqual(recover(desk, reply), found)
        with self.assertRaisesRegex(Reject, 'summary.*capacity'):
            recover(desk, dict(reply, capacity=7))
        with self.assertRaisesRegex(Reject, 'summary.*coverage'):
            recover(desk, dict(reply, coverage=True))
        reply['assignments'][0]['capacity'] = 100
        with self.assertRaisesRegex(Reject, 'authority'):
            recover(desk, reply)

    def test_recover_rejects_duplicate_and_excess_rollback(self):
        desk = policy(lane('a', risk=300), lane('a', 'ramp', risk=500), lane('b', risk=400), slots=1)
        a, ramp, b = desk.lanes
        duplicate = Plan().add(a).add(ramp)
        excess = Plan().add(a).add(b)
        with self.assertRaisesRegex(Reject, 'duplicate'):
            recover(desk, dict(ok=True, op='release', **duplicate.row()))
        with self.assertRaisesRegex(Reject, 'budget'):
            recover(desk, dict(ok=True, op='release', **excess.row()))
        with self.assertRaisesRegex(Reject, 'not_released'):
            recover(desk, dict(ok=False, op='release', **excess.row()))
