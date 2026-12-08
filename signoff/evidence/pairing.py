"""Compress already paired shadow outcomes into receipt rows before transmission."""
from dataclasses import dataclass

from signoff.wire.contracts import Reject, fields, name

from .contracts import MAX_DISCORDANT, MAX_TIES, Paired


@dataclass(frozen=True)
class PairOutcome:
    slice: str
    control: bool
    candidate: bool

    @classmethod
    def decode(cls, body):
        fields(body, 'slice control candidate')
        if type(body['control']) is not bool or type(body['candidate']) is not bool:
            raise Reject('boolean', 'outcome')
        return cls(name(body['slice'], 'slice'), body['control'], body['candidate'])

    @property
    def counts(self):
        return Paired(int(self.candidate and not self.control), int(self.control and not self.candidate),
                      int(self.control == self.candidate))


class Packetizer:
    def __init__(self, packet_pairs=256):
        if type(packet_pairs) is not int or packet_pairs < 1:
            raise ValueError('packet_pairs must be positive')
        self.packet_pairs = packet_pairs
        self.pending = {}
        self.count = 0
        self.sequence = 0

    def accept(self, pair):
        current = self.pending.get(pair.slice, Paired())
        added = current.merge(pair.counts)
        packet = None
        if added.discordant > MAX_DISCORDANT or added.ties > MAX_TIES or len(self.pending) == 128 and pair.slice not in self.pending:
            packet = self.drain()
            added = pair.counts
        self.pending[pair.slice] = added
        self.count += 1
        if packet is None and self.count >= self.packet_pairs:
            packet = self.drain()
        return packet

    def drain(self):
        if not self.pending:
            return None
        payload = [[key, value.wins, value.losses, value.ties] for key, value in sorted(self.pending.items())]
        self.sequence += 1
        self.pending.clear()
        self.count = 0
        return dict(op='evidence', seq=self.sequence, rows=payload)
