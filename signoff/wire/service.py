from dataclasses import dataclass

from .contracts import MAX_LINE, Reject, decode, encode


@dataclass(frozen=True)
class Frame:
    line: int
    body: object

    def reply(self, result):
        return {'line': self.line, 'ok': True, **result}

    def failure(self, error):
        return {'line': self.line, 'ok': False, 'error': error.code, 'field': error.field}


def frames(source):
    line = 0
    while raw := source.readline(MAX_LINE + 2):
        line += 1
        if len(raw.removesuffix(b'\n')) > MAX_LINE:
            while raw and not raw.endswith(b'\n'):
                raw = source.readline(MAX_LINE + 2)
            yield Frame(line, Reject('oversize', 'line'))
        elif raw.strip():
            try:
                value = decode(raw)
            except Reject as exc:
                value = exc
            yield Frame(line, value)


def serve(source, sink, session):
    for frame in frames(source):
        try:
            if isinstance(frame.body, Reject):
                raise frame.body
            result = frame.reply(session.handle(frame.body))
        except Reject as exc:
            result = frame.failure(exc)
        sink.write(encode(result))
        sink.flush()
