import argparse
from pathlib import Path
import sys

from signoff.portfolio.checks import recover
from signoff.portfolio.contracts import Policy
from signoff.wire.contracts import MAX_LINE, Reject, decode, encode, integer
from signoff.wire.service import frames


def claims(policy, replies, batch_limit):
    for frame in frames(replies):
        body = frame.body
        if isinstance(body, Reject):
            raise body
        if not isinstance(body, dict):
            raise Reject('fields', 'reply')
        if body.get('op') != 'release' or body.get('ok') is not True:
            continue
        plan = recover(policy, body)
        rev = integer(body.get('revision'), 'revision', 1)
        for lane in plan.lanes:
            yield dict(op='claim', revision=rev, slice=lane.slice, profile=lane.profile,
                       requests=min(batch_limit, lane.capacity))


def main():
    parser = argparse.ArgumentParser(description='Prepare first claim requests from authorized release receipts')
    parser.add_argument('--policy', type=Path, required=True)
    parser.add_argument('--batch-limit', type=int, default=100)
    args = parser.parse_args()
    try:
        amount = integer(args.batch_limit, 'batch-limit', 1, 1_000_000)
        with args.policy.open('rb') as source:
            raw = source.read(MAX_LINE + 1)
        if len(raw) > MAX_LINE:
            raise Reject('oversize', 'policy')
        policy = Policy.decode(decode(raw))
        for claim in claims(policy, sys.stdin.buffer, amount):
            sys.stdout.buffer.write(encode(claim))
    except (OSError, Reject) as exc:
        print(f'handover: {exc}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
