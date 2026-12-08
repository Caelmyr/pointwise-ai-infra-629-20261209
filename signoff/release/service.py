from signoff.evidence.service import Ledger
from signoff.portfolio.service import choose
from signoff.wire.contracts import Reject, fields, integer, name

from .tickets import Registry


class Session:
    def __init__(self, policy, planner=choose):
        self.policy = policy
        self.planner = planner
        self.campaign = None
        self.sequence = 0
        self.registry = Registry()
        self.final = False

    def handle(self, message):
        if not isinstance(message, dict):
            raise Reject('fields', 'object')
        op = message.get('op')
        if op == 'open':
            return self.open(message)
        if self.campaign is None:
            raise Reject('inactive', 'campaign')
        handlers = {'evidence': self.receive, 'release': self.release, 'claim': self.claim,
                    'inspect': self.inspect, 'close': self.close}
        if not isinstance(op, str) or op not in handlers:
            raise Reject('unknown', 'op')
        return handlers[op](message)

    def open(self, message):
        fields(message, 'op campaign')
        if self.campaign is not None:
            raise Reject('active', 'campaign')
        self.campaign = name(message['campaign'], 'campaign')
        self.sequence = 0
        self.ledger = Ledger(self.policy.slices)
        self.final = False
        return dict(op='open', campaign=self.campaign, policy=self.policy.key)

    def receive(self, message):
        fields(message, 'op seq rows')
        if self.final:
            raise Reject('sealed', 'campaign')
        seq = integer(message['seq'], 'seq', 1)
        if seq != self.sequence + 1:
            raise Reject('sequence', 'seq')
        size = self.ledger.receive(message['rows'])
        self.sequence = seq
        return dict(op='evidence', seq=seq, pairs=size)

    def release(self, message):
        fields(message, 'op')
        if self.final:
            raise Reject('sealed', 'campaign')
        reports = self.ledger.reports()
        plan = self.planner(self.policy, reports)
        revision = self.registry.replace(plan)
        self.final = True
        return dict(op='release', campaign=self.campaign, revision=revision, seq=self.sequence,
                    evidence=[item.row() for item in reports], **plan.row())

    def claim(self, message):
        fields(message, 'op revision slice profile requests')
        if not self.final:
            raise Reject('unreleased', 'revision')
        rev = integer(message['revision'], 'revision', 1)
        key = name(message['slice'], 'slice')
        profile = name(message['profile'], 'profile')
        request = integer(message['requests'], 'requests', 1, 1_000_000)
        remaining = self.registry.claim(rev, key, profile, request)
        return dict(op='claim', revision=rev, slice=key, profile=profile, remaining=remaining)

    def inspect(self, message):
        fields(message, 'op')
        return dict(op='inspect', campaign=self.campaign, seq=self.sequence, sealed=self.final,
                    grants=self.registry.snapshot() if self.final else {})

    def close(self, message):
        fields(message, 'op')
        key, self.campaign = self.campaign, None
        self.registry.grants.clear()
        return dict(op='close', campaign=key)
