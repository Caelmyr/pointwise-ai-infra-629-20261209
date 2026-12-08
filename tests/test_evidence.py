from fractions import Fraction
import unittest

from signoff.evidence.contracts import MAX_TIES, Observation, Paired
from signoff.evidence.pairing import Packetizer, PairOutcome
from signoff.evidence.service import Ledger
from signoff.wire.contracts import Reject


class TestEvidence(unittest.TestCase):
    def test_classifies_outcome_pairs(self):
        outcomes = {(False, True): Paired(1, 0, 0), (True, False): Paired(0, 1, 0),
                    (True, True): Paired(0, 0, 1), (False, False): Paired(0, 0, 1)}
        for (control, candidate), counts in outcomes.items():
            with self.subTest(control=control, candidate=candidate):
                pair = PairOutcome.decode(dict(slice='x', control=control, candidate=candidate))
                self.assertEqual(pair.slice, 'x')
                self.assertEqual(pair.counts, counts)
        with self.assertRaisesRegex(Reject, 'boolean'):
            PairOutcome.decode(dict(slice='x', control=0, candidate=True))

    def test_packetizer_reduces_per_slice(self):
        packetizer = Packetizer(4)
        for pair in (PairOutcome('z', True, False), PairOutcome('a', True, True), PairOutcome('z', False, True)):
            self.assertIsNone(packetizer.accept(pair))
        result = packetizer.accept(PairOutcome('z', True, False))
        self.assertEqual(result, dict(op='evidence', seq=1, rows=[['a', 0, 0, 1], ['z', 1, 2, 0]]))
        self.assertIsNone(packetizer.drain())
        self.assertIsNone(packetizer.accept(PairOutcome('a', True, True)))
        self.assertEqual(packetizer.drain(), dict(op='evidence', seq=2, rows=[['a', 0, 0, 1]]))

    def test_packetizer_respects_row_and_directional_packet_width(self):
        packetizer = Packetizer(2000)
        for index in range(128):
            self.assertIsNone(packetizer.accept(PairOutcome(f'a{index}', True, True)))
        packet = packetizer.accept(PairOutcome('tail', False, True))
        self.assertEqual(len(packet['rows']), 128)
        for _ in range(127):
            self.assertIsNone(packetizer.accept(PairOutcome('tail', False, True)))
        packet = packetizer.accept(PairOutcome('tail', True, False))
        self.assertEqual(packet, dict(op='evidence', seq=2, rows=[['tail', 128, 0, 0]]))
        self.assertEqual(packetizer.drain(), dict(op='evidence', seq=3, rows=[['tail', 0, 1, 0]]))

    def test_observation_checks_aggregate_count(self):
        with self.assertRaisesRegex(Reject, 'work_limit'):
            Observation.load(['x', 100, 29, 0])
        with self.assertRaisesRegex(Reject, 'empty'):
            Observation.load(['x', 0, 0, 0])
        with self.assertRaisesRegex(Reject, 'ties'):
            Observation.load(['x', 100, 28, MAX_TIES + 1])
        self.assertEqual(Observation.load(['x', 100, 28, MAX_TIES]).pairs.size, MAX_TIES + 128)

    def test_packet_repetition_is_merged_before_commit(self):
        # TRAP-60: packet layout cannot change the directional totals.
        ledger = Ledger(('a', 'b'))
        self.assertEqual(ledger.receive([['b', 1, 0, 7], ['b', 1, 1, 9], ['a', 2, 0, 0]]), 21)
        first, second = ledger.reports()
        self.assertEqual((first.slice, second.slice), ('a', 'b'))
        self.assertEqual(first.pairs, Paired(2, 0, 0))
        self.assertEqual(second.pairs, Paired(2, 1, 16))

    def test_rejected_packet_has_no_partial_commit(self):
        ledger = Ledger(('a', 'b'))
        ledger.receive([['a', 3, 1, 8]])
        with self.assertRaisesRegex(Reject, 'unknown'):
            ledger.receive([['a', 20, 1, 2], ['b', 8, 1, 1], ['outside', 1, 0, 0]])
        report = ledger.reports()
        self.assertEqual(report[0].pairs, Paired(3, 1, 8))
        self.assertEqual(report[1].pairs, Paired())
        self.assertEqual(ledger.receive([['b', 8, 1, 1]]), 10)

    def test_cross_packet_tie_and_directional_caps(self):
        ledger = Ledger(('a', 'b'))
        ledger.receive([['a', 127, 0, MAX_TIES - 1]])
        ledger.receive([['a', 1, 0, 1]])
        saved = ledger.reports()
        for invalid in (['a', 0, 1, 0], ['a', 0, 0, 1]):
            with self.subTest(invalid=invalid):
                with self.assertRaisesRegex(Reject, 'work_limit'):
                    ledger.receive([['b', 1, 0, 0], invalid])
                self.assertEqual(ledger.reports(), saved)

    def test_directional_reports_use_exact_reduced_fractions(self):
        ledger = Ledger(('a', 'b', 'c', 'd'))
        ledger.receive([['a', 1, 1, 0], ['b', 4, 0, 0], ['c', 128, 0, 0]])
        reports = {r.slice: r for r in ledger.reports()}
        self.assertEqual(reports['a'].probability, Fraction(3, 4))
        self.assertEqual(reports['b'].probability, Fraction(1, 16))
        self.assertEqual(reports['c'].row()['p'], [1, 1 << 128])
        self.assertEqual(reports['d'].row()['p'], [1, 1])
