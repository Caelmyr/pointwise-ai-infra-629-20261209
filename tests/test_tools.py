import io
import json
from pathlib import Path
import subprocess
import sys
import unittest

from signoff.portfolio.contracts import Plan, Policy
from signoff.wire.contracts import Reject, encode
from tools import drive, handover, live, pack


ROOT = Path(__file__).resolve().parents[1]


def rows(raw):
    return [json.loads(line) for line in raw.splitlines()]


def desk():
    return Policy.decode(json.loads((ROOT / 'examples' / 'desk.json').read_bytes()))


def release(policy, key='chat', profile='pilot', revision=1):
    lane = next(row for row in policy.lanes if (row.slice, row.profile) == (key, profile))
    return dict(ok=True, op='release', revision=revision, **Plan().add(lane).row())


class TestTools(unittest.TestCase):
    def test_pack_matches_distinct_pair_totals(self):
        paired = b''.join(encode(dict(slice=key, control=old, candidate=new)) for key, old, new in (
            ('a', True, False), ('z', False, False), ('a', False, True), ('z', True, True),
            ('a', False, True), ('a', False, True), ('z', False, True)))
        expected = {'a': [3, 1, 0], 'z': [1, 0, 2]}
        for width in (1, 2, 5, 8):
            with self.subTest(width=width):
                stream = io.BytesIO()
                pack.pack(io.BytesIO(paired), stream, width)
                totals = dict(a=[0, 0, 0], z=[0, 0, 0])
                for seq, frame in enumerate(rows(stream.getvalue()), 1):
                    self.assertEqual((frame['op'], frame['seq']), ('evidence', seq))
                    for key, *counts in frame['rows']:
                        totals[key] = [a + b for a, b in zip(totals[key], counts)]
                self.assertEqual(totals, expected)

    def test_pack_reports_physical_line_of_bad_outcome(self):
        first = encode(dict(slice='a', control=False, candidate=True))
        last = encode(dict(slice='a', control=0, candidate=True))
        output = io.BytesIO()
        with self.assertRaisesRegex(ValueError, 'line 3: boolean outcome'):
            pack.pack(io.BytesIO(first + b'\n' + last), output, 3)
        self.assertEqual(output.getvalue(), b'')

    def test_handover_creates_first_claim_only_from_release(self):
        authority = desk()
        releases = [dict(ok=False, error='sealed', op='release'), dict(ok=True, op='inspect'),
                    release(authority, revision=17), release(authority, 'tools', revision=18)]
        source = io.BytesIO(b''.join(encode(row) for row in releases))
        result = list(handover.claims(authority, source, 4))
        self.assertEqual(result, [dict(op='claim', revision=17, requests=3, slice='chat', profile='pilot'),
                                  dict(op='claim', revision=18, requests=4, slice='tools', profile='pilot')])

    def test_handover_detects_unauthorized_quota(self):
        authority = desk()
        answer = release(authority)
        answer['assignments'][0]['capacity'] += 1
        answer['capacity'] += 1
        with self.assertRaisesRegex(Reject, 'authority'):
            list(handover.claims(authority, io.BytesIO(encode(answer)), 4))

    def test_drive_is_reproducible_and_traverses_both_packets(self):
        authority = Policy.decode(drive.release_policy(841, 3))
        self.assertEqual(len(authority.lanes), 6)
        self.assertEqual(len(authority.slices), 3)
        events = list(drive.events(841, 3, 3))
        self.assertEqual(events, list(drive.events(841, 3, 3)))
        self.assertNotEqual(events, list(drive.events(842, 3, 3)))
        for offset in range(0, len(events), 6):
            campaign, first, second, final, snapshot, end = events[offset:offset + 6]
            self.assertEqual(campaign['op'], 'open')
            self.assertEqual([row[0] for row in first['rows']], [row[0] for row in reversed(second['rows'])])
            self.assertEqual([first['seq'], second['seq']], [1, 2])
            self.assertEqual([final['op'], snapshot['op'], end['op']], ['release', 'inspect', 'close'])
            self.assertEqual({row[0] for row in first['rows']}, set(authority.slices))

    def test_driver_keeps_rejections_and_follows_with_live_claim(self):
        source = io.BytesIO(b''.join(encode(row) for row in (
            dict(op='inspect'), dict(op='open', campaign='test'),
            dict(op='evidence', seq=1, rows=[['tools', 6, 0, 0]]),
            dict(op='release'), dict(op='inspect'), dict(op='close'), dict(op='inspect'))))
        outgoing = io.BytesIO()
        live.run(ROOT / 'examples' / 'desk.json', source, outgoing, 5)
        answers = rows(outgoing.getvalue())
        self.assertEqual(len(answers), 8)
        self.assertEqual((answers[0]['error'], answers[-1]['error']), ('inactive', 'inactive'))
        self.assertEqual([row['line'] for row in answers], list(range(1, 9)))
        self.assertEqual(answers[4], dict(line=5, ok=True, op='claim', slice='tools', profile='pilot',
                                         revision=1, remaining=0))
        self.assertEqual(answers[5]['grants'], {'tools': {'profile': 'pilot', 'remaining': 0}})

    def test_cli_returns_actionable_bad_policy_error(self):
        command = [sys.executable, '-B', '-m', 'signoff', '--policy', 'examples/tradeoff.ndjson']
        run = subprocess.run(command, input=b'', cwd=ROOT, capture_output=True, timeout=5)
        self.assertEqual(run.returncode, 2)
        self.assertIn(b'signoff: policy:', run.stderr)
        self.assertEqual(run.stdout, b'')

    def test_empty_and_blank_pair_streams_emit_no_packets(self):
        for raw in (b'', b'\n', b' \n\t\n'):
            with self.subTest(raw=raw):
                sink = io.BytesIO()
                pack.pack(io.BytesIO(raw), sink, 10)
                self.assertEqual(sink.getvalue(), b'')

    def test_driver_does_not_claim_for_a_zero_capacity_release(self):
        incoming = io.BytesIO(b'{"op":"open","campaign":"empty"}\n'
                              b'{"op":"release"}\n{"op":"inspect"}\n{"op":"close"}\n')
        outgoing = io.BytesIO()
        live.run(ROOT / 'examples' / 'desk.json', incoming, outgoing, 20)
        result = rows(outgoing.getvalue())
        self.assertEqual([row['op'] for row in result], ['open', 'release', 'inspect', 'close'])
        self.assertEqual(result[1]['capacity'], 0)
        self.assertEqual(result[2]['grants'], {})

    def test_handover_cli_reports_bad_reply(self):
        command = [sys.executable, '-B', '-m', 'tools.handover', '--policy', 'examples/desk.json']
        result = subprocess.run(command, input=b'[]\n', cwd=ROOT, capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 2)
        self.assertIn(b'fields', result.stderr)
        self.assertEqual(result.stdout, b'')
