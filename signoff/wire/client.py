"""Blocking client for producers that submit one request and consume one reply."""
from .contracts import MAX_LINE, Reject, decode, encode


class ClientError(Exception):
    pass


class Client:
    def __init__(self, source, sink):
        self.source = source
        self.sink = sink
        self.line = 0
        self.closed = False

    def request(self, message):
        if self.closed:
            raise ClientError('transport previously failed')
        raw = encode(message)
        if len(raw) - 1 > MAX_LINE:
            raise ValueError('request exceeds the wire limit')
        try:
            self._write(raw)
            self.line += 1
            reply = self._read()
        except (OSError, Reject, ClientError):
            self.closed = True
            raise
        return reply

    def _write(self, raw):
        offset = 0
        while offset != len(raw):
            length = self.sink.write(raw[offset:])
            if not length:
                raise ClientError('request write made no progress')
            offset += length
        self.sink.flush()

    def _read(self):
        raw = self.source.readline(MAX_LINE + 2)
        if not raw or len(raw) > MAX_LINE + 1 or not raw.endswith(b'\n'):
            raise ClientError('missing or oversized reply')
        reply = decode(raw)
        if (not isinstance(reply, dict) or type(reply.get('ok')) is not bool or
                type(reply.get('line')) is not int or reply['line'] != self.line):
            raise ClientError('reply does not match the request')
        return reply
