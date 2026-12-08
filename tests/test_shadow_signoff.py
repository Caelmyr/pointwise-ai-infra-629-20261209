"""Regression tests for the Shadow Signoff exercise contract.

Covers the two reported anomalies (tie-invariant exact probabilities and the
Pareto-aware single allocation), the worked examples, the stated boundary
cases (exact caps, adjacent out-of-bounds, all ties, maximum legal counts,
same-sequence retry) and multi-round independence in one process.
"""
import json
import random
import subprocess
import sys
import unittest
from fractions import Fraction
from itertools import product
from pathlib import Path

from signoff.evidence.contracts import MAX_TIES, Paired
from signoff.evidence.service import Ledger, Report, probability
from signoff.portfolio.contracts import Policy, Plan
from signoff.portfolio.service import assignment_key, choose, pareto_frontier
from signoff.release.service import Session
from signoff.wire.contracts import Reject, decode

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / 'examples'


def load_policy(name):
    return Policy.decode(decode((EXAMPLES / name).read_bytes()))


def run_ndjson_through_session(policy, filename):
    """Mirror signoff.wire.serve for a file of command lines (no framing)."""
    session = Session(policy)
    replies = []
    for raw in (EXAMPLES / filename).read_bytes().splitlines():
        if not raw.strip():
            continue
        message = decode(raw)
        try:
            replies.append(session.handle(message))
        except Reject as exc:
            replies.append({'ok': False, 'error': exc.code, 'field': exc.field,
                            'op': message.get('op') if isinstance(message, dict) else None})
    return replies


def release_of(replies):
    return next(r for r in replies if r.get('op') == 'release')


def reports_from_release(release):
    return [Report(e['slice'], Paired(e['wins'], e['losses'], e['ties']),
                   Fraction(e['p'][0], e['p'][1])) for e in release['evidence']]


class TestProbabilityEvidence(unittest.TestCase):
    def test_tie_counts_never_change_the_directional_probability(self):
        self.assertEqual(probability(Paired(7, 0, 0)), Fraction(1, 128))
        self.assertEqual(probability(Paired(7, 0, 3950)), Fraction(1, 128))
        self.assertEqual(probability(Paired(6, 0, 0)), Fraction(1, 64))
        self.assertEqual(probability(Paired(6, 0, 1000)), Fraction(1, 64))
        # Losses stay part of the discordant trial count; ties do not.
        self.assertEqual(probability(Paired(4, 2, 10 ** 9)), Fraction(11, 32))
        # No directional pairs -> probability 1, even with enormous ties.
        self.assertEqual(probability(Paired(0, 0, MAX_TIES)), Fraction(1, 1))

    def test_packetization_and_row_order_are_invariant(self):
        expected = {'a': Paired(7, 1, 4000), 'b': Paired(6, 0, 1000)}
        layouts = [
            [['a', 7, 1, 4000], ['b', 6, 0, 1000]],
            [['b', 6, 0, 1000], ['a', 7, 1, 4000]],
            [['a', 4, 0, 3000], ['b', 6, 0, 1000],
             ['a', 3, 1, 999], ['a', 0, 0, 1]],
            [['a', 3, 1, 950], ['b', 6, 0, 1], ['a', 4, 0, 3050],
             ['b', 0, 0, 999]],
        ]
        for layout in layouts:
            ledger = Ledger(('a', 'b'))
            ledger.receive(layout)
            reports = {r.slice: r.pairs for r in ledger.reports()}
            self.assertEqual(reports, expected)

    def test_contest_and_paired_have_identical_directional_receipts(self):
        policy = load_policy('contest.json')
        contest = run_ndjson_through_session(policy, 'contest.ndjson')
        paired = run_ndjson_through_session(policy, 'paired.ndjson')
        rc, rp = release_of(contest), release_of(paired)

        self.assertEqual((rc['coverage'], rc['capacity'], rc['risk_bps'], rc['slots']),
                         (2, 12, 600, 2))
        self.assertEqual((rp['coverage'], rp['capacity'], rp['risk_bps'], rp['slots']),
                         (2, 12, 600, 2))
        ac = {(a['slice'], a['profile']): a for a in rc['assignments']}
        ap = {(a['slice'], a['profile']): a for a in rp['assignments']}
        self.assertEqual(set(ac), {('embed', 'pilot'), ('tools', 'pilot')})
        self.assertEqual(ac, ap)

        ec = {e['slice']: e for e in rc['evidence']}
        ep = {e['slice']: e for e in rp['evidence']}
        for slice_name in ('chat', 'tools', 'embed'):
            self.assertEqual((ec[slice_name]['wins'], ec[slice_name]['losses'], ec[slice_name]['p']),
                             (ep[slice_name]['wins'], ep[slice_name]['losses'], ep[slice_name]['p']))
        # Ties remain visible in the receipt and differ between the files.
        self.assertEqual({e['slice']: e['ties'] for e in rp['evidence']},
                         {'chat': 3950, 'embed': 1, 'tools': 1000})
        self.assertEqual({e['slice']: e['ties'] for e in rc['evidence']},
                         {'chat': 0, 'embed': 0, 'tools': 0})

        # Claims redeem only the issued slices/profiles/allowances.
        contest_claims = [r for r in contest if r.get('op') == 'claim' and 'remaining' in r]
        self.assertEqual([(r['slice'], r['remaining']) for r in contest_claims],
                         [('tools', 0), ('embed', 0)])
        rejected_chat = [r for r in contest if r.get('ok') is False and r.get('field') == 'slice']
        self.assertEqual(len(rejected_chat), 1)


class TestAllocationRule(unittest.TestCase):
    def test_contest_policy_issues_the_dominating_two_slice_plan(self):
        policy = load_policy('contest.json')
        release = release_of(run_ndjson_through_session(policy, 'contest.ndjson'))
        plan = choose(policy, reports_from_release(release))
        self.assertEqual([(l.slice, l.profile) for l in plan.lanes],
                         [('embed', 'pilot'), ('tools', 'pilot')])
        self.assertEqual((plan.coverage, plan.capacity, plan.risk, plan.slots),
                         (2, 12, 600, 2))
        self.assertTrue(plan.fits(policy))

    def test_tradeoff_policy_chooses_a_frontier_tradeoff_and_reports_it(self):
        policy = load_policy('desk.json')
        release = release_of(run_ndjson_through_session(policy, 'tradeoff.ndjson'))
        plan = choose(policy, reports_from_release(release))
        # Both (chat/ramp)=(1,10) and (chat/pilot+tools)=(2,7) are Pareto
        # trade-offs; the deterministic coverage-first desk picks the latter.
        self.assertEqual((plan.coverage, plan.capacity), (2, 7))
        self.assertEqual([(l.slice, l.profile) for l in plan.lanes],
                         [('chat', 'pilot'), ('tools', 'pilot')])
        self.assertEqual((release['coverage'], release['capacity']), (2, 7))
        # The receipt assignments are exactly the installed lanes.
        self.assertEqual([(a['slice'], a['profile']) for a in release['assignments']],
                         [(l.slice, l.profile) for l in plan.lanes])

    def test_exact_risk_and_slot_caps_are_valid(self):
        raw_lanes = [
            dict(slice='a', profile='pilot', risk_bps=300, slots=2,
                 capacity=10, min_pairs=1),
            dict(slice='b', profile='pilot', risk_bps=300, slots=2,
                 capacity=11, min_pairs=1)]
        reports = [Report('a', Paired(8, 0, 0), Fraction(1, 256)),
                   Report('b', Paired(8, 0, 0), Fraction(1, 256))]
        desk = Policy.decode(dict(policy='cap', risk_limit_bps=600,
                                  slot_limit=4, lanes=raw_lanes))
        plan = choose(desk, reports)
        self.assertEqual((plan.coverage, plan.capacity, plan.risk, plan.slots),
                         (2, 21, 600, 4))  # both sums exactly at the limits

        tight_risk = Policy.decode(dict(policy='cap', risk_limit_bps=599,
                                        slot_limit=4, lanes=raw_lanes))
        plan = choose(tight_risk, reports)
        self.assertEqual((plan.coverage, plan.capacity, plan.lanes[0].slice), (1, 11, 'b'))

        tight_slots = Policy.decode(dict(policy='cap', risk_limit_bps=600,
                                          slot_limit=3, lanes=raw_lanes))
        plan = choose(tight_slots, reports)
        self.assertEqual((plan.coverage, plan.capacity, plan.lanes[0].slice), (1, 11, 'b'))

    def test_adjacent_probability_boundary(self):
        def session_with_risk(risk):
            policy = Policy.decode(dict(
                policy='edge', risk_limit_bps=1000, slot_limit=2,
                lanes=[dict(slice='a', profile='pilot', risk_bps=risk, slots=1,
                            capacity=5, min_pairs=4)]))
            session = Session(policy)
            session.handle(dict(op='open', campaign='c'))
            session.handle(dict(op='evidence', seq=1, rows=[['a', 4, 0, 40]]))
            return session.handle(dict(op='release'))
        # 4/4 directional -> p = 1/16 = 625 bps; ties (40) are ignored.
        over = session_with_risk(624)
        self.assertEqual((over['coverage'], over['capacity'], over['assignments']), (0, 0, []))
        at = session_with_risk(625)
        self.assertEqual((at['coverage'], at['capacity']), (1, 5))
        self.assertEqual(at['evidence'][0]['p'], [1, 16])

    def test_all_ties_release_empty_but_keeps_evidence(self):
        policy = Policy.decode(dict(
            policy='ties', risk_limit_bps=1000, slot_limit=2,
            lanes=[dict(slice='a', profile='pilot', risk_bps=1000, slots=1,
                        capacity=5, min_pairs=1)]))
        session = Session(policy)
        session.handle(dict(op='open', campaign='tie'))
        accepted = session.handle(dict(op='evidence', seq=1, rows=[['a', 0, 0, 500]]))
        self.assertEqual(accepted['pairs'], 500)
        release = session.handle(dict(op='release'))
        self.assertEqual((release['coverage'], release['capacity'], release['assignments']),
                         (0, 0, []))
        self.assertEqual(release['evidence'][0],
                         {'slice': 'a', 'wins': 0, 'losses': 0, 'ties': 500, 'p': [1, 1]})
        with self.assertRaisesRegex(Reject, 'unassigned'):
            session.handle(dict(op='claim', revision=release['revision'], slice='a',
                                profile='pilot', requests=1))

    def test_max_legal_discordant_and_tie_counts_settle(self):
        policy = Policy.decode(dict(
            policy='max', risk_limit_bps=1000, slot_limit=2,
            lanes=[dict(slice='a', profile='pilot', risk_bps=1000, slots=1,
                        capacity=100, min_pairs=128)]))
        session = Session(policy)
        session.handle(dict(op='open', campaign='max'))
        first = session.handle(dict(op='evidence', seq=1,
                                    rows=[['a', 127, 0, MAX_TIES - 1]]))
        self.assertEqual(first['pairs'], 127 + MAX_TIES - 1)
        second = session.handle(dict(op='evidence', seq=2, rows=[['a', 1, 0, 1]]))
        self.assertEqual(second['pairs'], 2)
        release = session.handle(dict(op='release'))
        self.assertEqual(release['evidence'][0]['p'], [1, 1 << 128])
        self.assertEqual((release['coverage'], release['capacity']), (1, 100))
        claim = session.handle(dict(op='claim', revision=release['revision'], slice='a',
                                   profile='pilot', requests=100))
        self.assertEqual(claim['remaining'], 0)

    def test_choose_matches_independent_brute_force_oracle(self):
        rng = random.Random(6291)
        for case in range(120):
            slice_count = rng.randrange(1, 5)
            lanes = []
            for si in range(slice_count):
                for pi in range(rng.randrange(1, 4)):
                    lanes.append(dict(
                        slice=f's{si}', profile=f'p{pi}',
                        risk_bps=rng.randrange(1, 200), slots=rng.randrange(1, 4),
                        capacity=rng.randrange(1, 30), min_pairs=rng.randrange(1, 9)))
            policy = Policy.decode(dict(
                policy=f'rand{case}', risk_limit_bps=rng.randrange(0, 400),
                slot_limit=rng.randrange(0, 8), lanes=lanes))
            reports = [Report(s, Paired(8, 0, 0), Fraction(0, 1))
                       for s in policy.slices]
            chosen = choose(policy, reports)

            choices_per_slice = [
                [None] + [lane for lane in policy.lanes if lane.slice == slice_name]
                for slice_name in policy.slices]
            feasible = []
            for combo in product(*choices_per_slice):
                combo_lanes = tuple(lane for lane in combo if lane is not None)
                plan = Plan(combo_lanes,
                            sum(lane.risk for lane in combo_lanes),
                            sum(lane.slots for lane in combo_lanes),
                            sum(lane.capacity for lane in combo_lanes))
                if plan.fits(policy):
                    feasible.append(plan)
            oracle = min(feasible,
                         key=lambda p: (-p.coverage, -p.capacity, assignment_key(p)))
            self.assertEqual(chosen, oracle, f'case {case}')
            self.assertIn(chosen, pareto_frontier(feasible))


class TestLongRunningProcess(unittest.TestCase):
    def test_24_rounds_in_one_session_settle_independently_with_chaos(self):
        from tools import drive
        policy = Policy.decode(drive.release_policy(60523, 16))
        session = Session(policy)
        events = list(drive.events(60523, 24, 16))
        pos = 0
        for round_index in range(24):
            open_ev, seq1, seq2, release_ev, inspect_ev, close_ev = events[pos:pos + 6]
            pos += 6
            self.assertEqual(session.handle(open_ev)['campaign'], f'shadow-{round_index}')
            session.handle(seq1)
            # Duplicate accepted packet is a sequence rejection with no state change.
            with self.assertRaisesRegex(Reject, 'sequence'):
                session.handle(seq1)
            # Failed packet at the next sequence is atomic and retried.
            with self.assertRaisesRegex(Reject, 'unknown'):
                session.handle(dict(op='evidence', seq=2,
                                    rows=[['slice-00', 1, 0, 0], ['ghost', 1, 0, 0]]))
            session.handle(seq2)
            release = session.handle(release_ev)
            revision = release['revision']
            self.assertEqual(revision, round_index + 1)
            if round_index > 0 and release['assignments']:
                lane = release['assignments'][0]
                with self.assertRaisesRegex(Reject, 'stale'):
                    session.handle(dict(op='claim', revision=revision - 1,
                                        slice=lane['slice'], profile=lane['profile'], requests=1))
            for lane in release['assignments']:
                claimed = 0
                while claimed < lane['capacity']:
                    amount = min(lane['capacity'] - claimed, 100)
                    result = session.handle(dict(
                        op='claim', revision=revision, slice=lane['slice'],
                        profile=lane['profile'], requests=amount))
                    claimed += amount
                    self.assertEqual(result['remaining'], lane['capacity'] - claimed)
                with self.assertRaisesRegex(Reject, 'budget'):
                    session.handle(dict(op='claim', revision=revision, slice=lane['slice'],
                                        profile=lane['profile'], requests=1))
            inspect = session.handle(inspect_ev)
            self.assertTrue(inspect['sealed'])
            self.assertEqual(set(inspect['grants']),
                             {l['slice'] for l in release['assignments']})
            self.assertTrue(all(g['remaining'] == 0 for g in inspect['grants'].values()))
            session.handle(close_ev)
        with self.assertRaisesRegex(Reject, 'inactive'):
            session.handle(dict(op='inspect'))


class TestCliExamples(unittest.TestCase):
    def test_contest_cli_receipt_reports_two_slices_twelve(self):
        command = [sys.executable, '-B', '-m', 'signoff', '--policy',
                   'examples/contest.json']
        result = subprocess.run(command, input=(EXAMPLES / 'contest.ndjson').read_bytes(),
                                cwd=ROOT, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        replies = [json.loads(line) for line in result.stdout.splitlines()]
        release = next(r for r in replies if r.get('op') == 'release')
        self.assertEqual((release['coverage'], release['capacity']), (2, 12))
        self.assertEqual({a['slice'] for a in release['assignments']}, {'embed', 'tools'})
        # The chat/ramp claim from the scripted file is refused, not silently issued.
        self.assertTrue(any(r.get('ok') is False and r.get('field') == 'slice'
                            for r in replies))


if __name__ == '__main__':
    unittest.main()
