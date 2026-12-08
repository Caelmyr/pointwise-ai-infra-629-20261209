from dataclasses import dataclass
from fractions import Fraction

from signoff.wire.contracts import Reject, fields, integer, name, rows

ALPHA_SCALE = 10_000


@dataclass(frozen=True)
class Lane:
    slice: str
    profile: str
    risk: int
    slots: int
    capacity: int
    min_pairs: int

    @classmethod
    def decode(cls, data):
        fields(data, 'slice profile risk_bps slots capacity min_pairs')
        return cls(name(data['slice'], 'slice'), name(data['profile'], 'profile'),
                   integer(data['risk_bps'], 'risk_bps', 1, 1000), integer(data['slots'], 'slots', 1, 12),
                   integer(data['capacity'], 'capacity', 1, 1_000_000), integer(data['min_pairs'], 'min_pairs', 1, 128))

    def admits(self, report):
        return (report.pairs.discordant >= self.min_pairs and
                report.probability <= Fraction(self.risk, ALPHA_SCALE))

    def row(self):
        return dict(slice=self.slice, profile=self.profile, risk_bps=self.risk, slots=self.slots, capacity=self.capacity)


@dataclass(frozen=True)
class Policy:
    key: str
    risk_limit: int
    slot_limit: int
    lanes: tuple

    @classmethod
    def decode(cls, data):
        fields(data, 'policy risk_limit_bps slot_limit lanes')
        key = name(data['policy'], 'policy')
        risk = integer(data['risk_limit_bps'], 'risk_limit_bps', 0, 1000)
        slots = integer(data['slot_limit'], 'slot_limit', 0, 12)
        lanes = tuple(Lane.decode(row) for row in rows(data['lanes'], 'lanes', 1, 40))
        if len({(lane.slice, lane.profile) for lane in lanes}) != len(lanes):
            raise Reject('duplicate', 'profile')
        slices = {lane.slice for lane in lanes}
        if len(slices) > 16 or any(sum(lane.slice == s for lane in lanes) > 4 for s in slices):
            raise Reject('work_limit', 'lanes')
        return cls(key, risk, slots, tuple(sorted(lanes, key=lambda x: (x.slice, x.profile))))

    @property
    def slices(self):
        return tuple(sorted({lane.slice for lane in self.lanes}))

    def eligible(self, reports):
        available = {report.slice: report for report in reports}
        return tuple(lane for lane in self.lanes if lane.admits(available[lane.slice]))


@dataclass(frozen=True)
class Plan:
    lanes: tuple = ()
    risk: int = 0
    slots: int = 0
    capacity: int = 0

    @property
    def coverage(self):
        return len(self.lanes)

    def add(self, lane):
        return Plan(self.lanes + (lane,), self.risk + lane.risk, self.slots + lane.slots, self.capacity + lane.capacity)

    def fits(self, policy):
        return self.risk <= policy.risk_limit and self.slots <= policy.slot_limit

    def row(self):
        return dict(coverage=self.coverage, capacity=self.capacity, risk_bps=self.risk, slots=self.slots,
                    assignments=[lane.row() for lane in self.lanes])
