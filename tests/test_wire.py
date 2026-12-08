import io
import unittest

from signoff.wire.client import Client, ClientError
from signoff.wire.contracts import MAX_LINE, Reject, decode, encode, fields, integer, name
from signoff.wire.service import frames, serve


class Echo:
    def handle(self, body):
        data = fields(body, 'token')
        return {'token': name(data['token'], 'token')}


class PartialWriter(io.BytesIO):
    def write(self, data):
        return super().write(data[:2])


class StalledWriter(io.BytesIO):
    def write(self, _):
        return 0


class TestWire(unittest.TestCase):
    def assert_reject(self, code, field, action, *args):
        with self.assertRaises(Reject) as context:
            action(*args)
        self.assertEqual((context.exception.code, context.exception.field), (code, field))

    def test_nested_duplicate_key(self):
        # TRAP-12: repeated object keys would silently replace evidence fields.
        self.assert_reject('duplicate', 'json', decode, b'{"outer":{"a":1,"a":2}}')
        self.assertEqual(decode(b'{"left":{"a":1},"right":{"a":2}}')['right']['a'], 2)

    def test_utf8_and_numbers(self):
        self.assert_reject('json', 'body', decode, b'"\xff"')
        for token in (b'NaN', b'Infinity', b'-Infinity'):
            with self.subTest(token=token):
                self.assert_reject('json', 'number', decode, token)
        row = {'token': 'é'}
        self.assertEqual(decode(encode(row)), row)

    def test_integer_range_excludes_bool(self):
        for value in (True, False, 1.0, '1', None):
            with self.subTest(value=value):
                self.assert_reject('range', 'seq', integer, value, 'seq', 1, 10)
        self.assertEqual(integer(1, 'seq', 1, 10), 1)
        self.assertEqual(integer(10, 'seq', 1, 10), 10)
        self.assert_reject('range', 'seq', integer, 11, 'seq', 1, 10)

    def test_name_checks_full_string(self):
        for token in ('', '1ab', 'ab\n', 'café', 'a' * 33, []):
            with self.subTest(token=token):
                self.assert_reject('name', 'token', name, token, 'token')
        self.assertEqual(name('a' * 32, 'token'), 'a' * 32)
        self.assertEqual(name('Ab_7-b', 'token'), 'Ab_7-b')

    def test_oversize_line_reports_once_and_resumes(self):
        # TRAP-58: discarding an oversized frame must enable resumption.
        source = io.BytesIO(b'x' * (MAX_LINE * 2) + b'\n\n' + encode({'token': 'final'}))
        result = list(frames(source))
        self.assertEqual([frame.line for frame in result], [1, 3])
        self.assertEqual(result[0].body.code, 'oversize')
        self.assertEqual(result[-1].body, {'token': 'final'})

    def test_line_at_limit_and_unterminated_frame(self):
        data = b'"' + b'a' * (MAX_LINE - 2) + b'"'
        source = io.BytesIO(data + b'\n' + b'"tail"')
        first, second = list(frames(source))
        self.assertEqual(len(first.body), MAX_LINE - 2)
        self.assertEqual(second.body, 'tail')
        self.assertEqual(second.line, 2)

    def test_serve_maps_protocol_and_framing_errors(self):
        source = io.BytesIO(b'{}\n\n{"token":3}\n{\n{"token":"next"}\n')
        sink = io.BytesIO()
        serve(source, sink, Echo())
        rows = list(map(decode, sink.getvalue().splitlines()))
        self.assertEqual(rows, [
            dict(line=1, ok=False, error='fields', field='object'),
            dict(line=3, ok=False, error='name', field='token'),
            dict(line=4, ok=False, error='json', field='body'),
            dict(line=5, ok=True, token='next'),
        ])

    def test_client_completes_short_writes(self):
        incoming = io.BytesIO(encode(dict(line=1, ok=True, token='next')))
        outgoing = PartialWriter()
        client = Client(incoming, outgoing)
        reply = client.request({'token': 'next'})
        self.assertEqual(reply, dict(line=1, ok=True, token='next'))
        self.assertEqual(outgoing.getvalue(), encode({'token': 'next'}))
        self.assertFalse(client.closed)

    def test_client_authenticates_reply_line(self):
        for reply in (dict(line=2, ok=True), dict(line=True, ok=True), dict(line=1, ok=1), []):
            with self.subTest(reply=reply):
                client = Client(io.BytesIO(encode(reply)), io.BytesIO())
                with self.assertRaisesRegex(ClientError, 'does not match'):
                    client.request({'op': 'inspect'})
                with self.assertRaisesRegex(ClientError, 'previously failed'):
                    client.request({'op': 'inspect'})

    def test_client_does_not_retry_stalled_write(self):
        client = Client(io.BytesIO(), StalledWriter())
        with self.assertRaisesRegex(ClientError, 'no progress'):
            client.request({'op': 'inspect'})
        self.assertEqual(client.line, 0)
        self.assertTrue(client.closed)
