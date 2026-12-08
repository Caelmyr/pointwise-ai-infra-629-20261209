import argparse
import sys

from signoff.evidence.pairing import Packetizer, PairOutcome
from signoff.wire.contracts import Reject, encode
from signoff.wire.service import frames


def pack(source, sink, packet_pairs):
    packets = Packetizer(packet_pairs)
    for frame in frames(source):
        try:
            if isinstance(frame.body, Reject):
                raise frame.body
            chunk = packets.accept(PairOutcome.decode(frame.body))
        except Reject as exc:
            raise ValueError(f'line {frame.line}: {exc.code} {exc.field}') from exc
        if chunk:
            sink.write(encode(chunk))
    chunk = packets.drain()
    if chunk:
        sink.write(encode(chunk))


def main():
    parser = argparse.ArgumentParser(description='Convert paired boolean inference results to evidence packets')
    parser.add_argument('--packet-pairs', type=int, default=256)
    options = parser.parse_args()
    try:
        pack(sys.stdin.buffer, sys.stdout.buffer, options.packet_pairs)
    except ValueError as exc:
        print(f'pack: {exc}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
