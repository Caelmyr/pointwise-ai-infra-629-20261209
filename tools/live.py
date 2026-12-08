"""Drive a release stream and exercise an authorized claim at each release."""
import argparse
from pathlib import Path
import subprocess
import sys

from signoff.portfolio.checks import recover
from signoff.portfolio.contracts import Policy
from signoff.wire.client import Client, ClientError
from signoff.wire.contracts import MAX_LINE, Reject, decode, encode, integer
from signoff.wire.service import frames


def read_policy(path):
    with path.open('rb') as source:
        raw = source.read(MAX_LINE + 1)
    if len(raw) > MAX_LINE:
        raise Reject('oversize', 'policy')
    return Policy.decode(decode(raw))


def exercise(client, policy, incoming, batch_limit):
    for frame in frames(incoming):
        message = frame.body
        if isinstance(message, Reject):
            raise message
        reply = client.request(message)
        yield reply
        if not reply['ok'] or reply.get('op') != 'release':
            continue
        plan = recover(policy, reply)
        revision = integer(reply.get('revision'), 'revision', 1)
        for lane in plan.lanes:
            count = min(lane.capacity, batch_limit)
            result = client.request(dict(op='claim', revision=revision, slice=lane.slice,
                                         profile=lane.profile, requests=count))
            if (not result['ok'] or result.get('op') != 'claim' or
                    result.get('revision') != revision or result.get('slice') != lane.slice or
                    result.get('profile') != lane.profile or result.get('remaining') != lane.capacity - count):
                raise ClientError('release claim did not match the authority')
            yield result


def run(path, incoming, outgoing, batch_limit):
    policy = read_policy(path)
    command = [sys.executable, '-B', '-m', 'signoff', '--policy', str(path)]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
        try:
            client = Client(child.stdout, child.stdin)
            for reply in exercise(client, policy, incoming, batch_limit):
                outgoing.write(encode(reply))
            child.stdin.close()
            code = child.wait()
        except BaseException:
            child.terminate()
            raise
    if code:
        raise ClientError(f'signoff exited with status {code}')


def main():
    parser = argparse.ArgumentParser(description='Replay desk commands and claim from every issued allocation')
    parser.add_argument('--policy', required=True, type=Path)
    parser.add_argument('--batch-limit', default=100, type=int)
    args = parser.parse_args()
    try:
        count = integer(args.batch_limit, 'batch-limit', 1, 1_000_000)
        run(args.policy, sys.stdin.buffer, sys.stdout.buffer, count)
    except (OSError, Reject, ClientError) as exc:
        print(f'live: {exc}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
