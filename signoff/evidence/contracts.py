from dataclasses import dataclass

from signoff.wire.contracts import Reject, integer, name, rows

MAX_DISCORDANT = 128
MAX_TIES = 1_000_000_000


@dataclass(frozen=True)
class Paired:
    wins: int = 0
    losses: int = 0
    ties: int = 0

    @property
    def discordant(self):
        return self.wins + self.losses

    @property
    def size(self):
        return self.discordant + self.ties

    def merge(self, other):
        return Paired(self.wins + other.wins, self.losses + other.losses, self.ties + other.ties)

    def check(self):
        if self.discordant > MAX_DISCORDANT or self.ties > MAX_TIES:
            raise Reject('work_limit', 'counts')
        return self


@dataclass(frozen=True)
class Observation:
    slice: str
    pairs: Paired

    @classmethod
    def load(cls, value):
        key, w, l, t = rows(value, 'row', 4, 4)
        key = name(key, 'slice')
        counts = Paired(integer(w, 'wins', 0, MAX_DISCORDANT), integer(l, 'losses', 0, MAX_DISCORDANT),
                        integer(t, 'ties', 0, MAX_TIES)).check()
        if not counts.size:
            raise Reject('empty', 'row')
        return cls(key, counts)
