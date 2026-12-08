import argparse
from pathlib import Path
import sys

from .portfolio.contracts import Policy
from .release.service import Session
from .wire.contracts import MAX_LINE, Reject, decode
from .wire.service import serve


def main(session_type=Session):
    parser = argparse.ArgumentParser(description='Audit paired shadow runs and reserve approved canary traffic')
    parser.add_argument('--policy', type=Path, required=True)
    args = parser.parse_args()
    try:
        with args.policy.open('rb') as source:
            raw = source.read(MAX_LINE + 1)
        if len(raw) > MAX_LINE:
            raise Reject('oversize', 'policy')
        policy = Policy.decode(decode(raw))
    except (OSError, Reject) as exc:
        print(f'signoff: policy: {exc}', file=sys.stderr)
        return 2
    serve(sys.stdin.buffer, sys.stdout.buffer, session_type(policy))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
