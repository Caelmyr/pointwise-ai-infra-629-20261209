import json
from pathlib import Path
import subprocess
import sys
import unittest

from signoff.release.service import Session
from signoff.wire.contracts import Reject
from tests.test_portfolio import lane, policy


class TestRelease(unittest.TestCase):
    def setUp(self):
        self.desk = Session(policy(lane('a', capacity=8), lane('b', capacity=4)))

    def send(self, op, **fields):
        return self.desk.handle(dict(op=op, **fields))

    def start(self, campaign='campaign'):
        return self.send('open', campaign=campaign)

    def evidence(self, sequence=1):
        return self.send('evidence', seq=sequence, rows=[['a', 8, 0, 0]])

    def claim(self, rev=1, requests=1, key='a', profile='pilot'):
        return self.send('claim', revision=rev, requests=requests, slice=key, profile=profile)

    def test_lifecycle(self):
        with self.assertRaisesRegex(Reject, 'inactive'):
            self.send('release')
        self.assertEqual(self.start(), dict(op='open', campaign='campaign', policy='desk'))
        with self.assertRaisesRegex(Reject, 'active'):
            self.start('parallel')
        self.assertEqual(self.send('inspect'), dict(op='inspect', campaign='campaign', seq=0, sealed=False, grants={}))
        self.assertEqual(self.send('close'), dict(op='close', campaign='campaign'))
        self.assertEqual(self.start('next')['campaign'], 'next')

    def test_failed_evidence_replays_at_same_sequence(self):
        self.start()
        with self.assertRaisesRegex(Reject, 'sequence'):
            self.evidence(2)
        with self.assertRaisesRegex(Reject, 'unknown'):
            self.send('evidence', seq=1, rows=[['a', 8, 0, 0], ['outside', 1, 0, 0]])
        self.assertEqual(self.send('inspect')['seq'], 0)
        self.assertEqual(self.evidence(), dict(op='evidence', seq=1, pairs=8))
        report = self.send('release')
        self.assertEqual(report['evidence'][0]['wins'], 8)
        self.assertEqual(report['evidence'][1]['wins'], 0)
        self.assertEqual(report['seq'], 1)

    def test_sealing_stops_mutations(self):
        self.start()
        self.evidence()
        report = self.send('release')
        self.assertEqual(report['revision'], 1)
        self.assertEqual(report['capacity'], 8)
        for op in ('evidence', 'release'):
            fields = {'seq': 2, 'rows': [['b', 8, 0, 0]]} if op == 'evidence' else {}
            with self.subTest(op=op):
                with self.assertRaisesRegex(Reject, 'sealed'):
                    self.send(op, **fields)
        self.assertEqual(self.send('inspect')['seq'], 1)
        self.assertEqual(self.send('inspect')['grants'], {'a': {'profile': 'pilot', 'remaining': 8}})

    def test_claims_consume_exact_allowance_and_reject_atomically(self):
        self.start()
        with self.assertRaisesRegex(Reject, 'unreleased'):
            self.claim()
        self.evidence()
        self.send('release')
        for arguments, error in (({'requests': 9}, 'budget'), ({'key': 'b'}, 'unassigned'),
                                 ({'profile': 'ramp'}, 'unassigned'), ({'requests': False}, 'range')):
            with self.subTest(arguments=arguments):
                with self.assertRaisesRegex(Reject, error):
                    self.claim(**arguments)
                self.assertEqual(self.send('inspect')['grants']['a']['remaining'], 8)
        self.assertEqual(self.claim(requests=7)['remaining'], 1)
        self.assertEqual(self.claim()['remaining'], 0)
        with self.assertRaisesRegex(Reject, 'budget'):
            self.claim()
        self.assertEqual(self.send('inspect')['grants']['a']['remaining'], 0)

    def test_reopening_invalidates_same_slice_grant(self):
        # TRAP-57: a prior grant cannot turn into a new receipt after reentry.
        for campaign, revision in [('first', 1), ('second', 2)]:
            self.start(campaign)
            self.evidence()
            self.assertEqual(self.send('release')['revision'], revision)
            if revision == 2:
                with self.assertRaisesRegex(Reject, 'stale'):
                    self.claim(rev=1)
            self.assertEqual(self.claim(rev=revision, requests=8)['remaining'], 0)
            self.assertEqual(self.send('close')['campaign'], campaign)
        self.start('empty')
        self.assertEqual(self.send('release')['coverage'], 0)
        self.assertEqual(self.send('inspect')['grants'], {})

    def test_real_cli_and_live_claim(self):
        root = Path(__file__).resolve().parents[1]
        data = (b'{"op":"open","campaign":"cli"}\n'
                b'{"op":"evidence","seq":1,"rows":[["chat",7,0,0]]}\n'
                b'{"op":"release"}\n{"op":"inspect"}\n{"op":"close"}\n')
        command = [sys.executable, '-B', '-m', 'tools.live', '--policy', 'examples/desk.json', '--batch-limit', '1']
        result = subprocess.run(command, input=data, cwd=root, capture_output=True, check=True, timeout=5)
        replies = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([row['op'] for row in replies], ['open', 'evidence', 'release', 'claim', 'inspect', 'close'])
        release, claim, inspect = replies[2:5]
        self.assertEqual(claim['revision'], release['revision'])
        self.assertEqual(claim['slice'], 'chat')
        self.assertEqual(claim['remaining'], release['capacity'] - 1)
        self.assertEqual(inspect['grants'], {'chat': {'profile': claim['profile'], 'remaining': claim['remaining']}})
        self.assertEqual(result.stderr, b'')
