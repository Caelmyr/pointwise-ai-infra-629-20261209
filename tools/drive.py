import argparse
from pathlib import Path
import random
import sys

from signoff.wire.contracts import encode


def release_policy(seed, slices):
    rng = random.Random(seed)
    lanes = []
    for i in range(slices):
        key = f'slice-{i:02}'
        base = rng.randrange(10, 56)
        for profile, risk, slots, cap in (
            ('pilot', rng.randrange(40, 90), 1, base),
            ('ramp', rng.randrange(52, 104), rng.randrange(2, 5), base + rng.randrange(20, 110)),
        ):
            lanes.append(dict(slice=key, profile=profile, risk_bps=risk, slots=slots, capacity=cap, min_pairs=7))
    return dict(policy='exercise-desk', risk_limit_bps=580, slot_limit=12, lanes=lanes)


def events(seed, campaigns, slices):
    rng = random.Random(seed)
    for index in range(campaigns):
        yield dict(op='open', campaign=f'shadow-{index}')
        keys = [f'slice-{i:02}' for i in range(slices)]
        rng.shuffle(keys)
        first = []
        second = []
        for key in keys:
            support = rng.randrange(10, 16)
            loss = rng.randrange(2)
            left = rng.randrange(1, support)
            first.append([key, left, 0, rng.randrange(200, 1200)])
            second.append([key, support - left, loss, rng.randrange(200, 1200)])
        yield dict(op='evidence', seq=1, rows=first)
        yield dict(op='evidence', seq=2, rows=second[::-1])
        yield dict(op='release')
        yield dict(op='inspect')
        yield dict(op='close')


def main():
    parser = argparse.ArgumentParser(description='Build a local canary desk replay')
    parser.add_argument('--policy-out', type=Path, required=True)
    parser.add_argument('--seed', type=int, default=60523)
    parser.add_argument('--campaigns', type=int, default=32)
    parser.add_argument('--slices', type=int, default=16)
    args = parser.parse_args()
    if not 1 <= args.slices <= 16 or not 1 <= args.campaigns <= 4096:
        parser.error('require 1–16 slices and 1–4096 campaigns')
    args.policy_out.write_bytes(encode(release_policy(args.seed, args.slices)))
    for event in events(args.seed, args.campaigns, args.slices):
        sys.stdout.buffer.write(encode(event))


if __name__ == '__main__':
    main()
