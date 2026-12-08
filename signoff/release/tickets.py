from dataclasses import dataclass

from signoff.wire.contracts import Reject


@dataclass
class Grant:
    profile: str
    capacity: int
    used: int = 0

    def claim(self, profile, requests):
        if profile != self.profile:
            raise Reject('unassigned', 'profile')
        if requests > self.capacity - self.used:
            raise Reject('budget', 'requests')
        self.used += requests
        return self.remaining

    @property
    def remaining(self):
        return self.capacity - self.used


class Registry:
    def __init__(self):
        self.revision = 0
        self.grants = {}

    def replace(self, plan):
        self.revision += 1
        self.grants = {lane.slice: Grant(lane.profile, lane.capacity) for lane in plan.lanes}
        return self.revision

    def claim(self, revision, key, profile, amount):
        if revision != self.revision or revision == 0:
            raise Reject('stale', 'revision')
        grant = self.grants.get(key)
        if grant is None:
            raise Reject('unassigned', 'slice')
        return grant.claim(profile, amount)

    def snapshot(self):
        return {key: {'profile': value.profile, 'remaining': value.remaining}
                for key, value in sorted(self.grants.items())}
