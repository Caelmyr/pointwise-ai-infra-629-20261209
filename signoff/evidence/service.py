from dataclasses import dataclass
from fractions import Fraction
from math import comb

from signoff.wire.contracts import Reject, rows

from .contracts import Observation, Paired


@dataclass(frozen=True)
class Report:
    slice: str
    pairs: Paired
    probability: Fraction

    def row(self):
        return {'slice': self.slice, 'wins': self.pairs.wins, 'losses': self.pairs.losses,
                'ties': self.pairs.ties, 'p': [self.probability.numerator, self.probability.denominator]}


def probability(pairs):
    # The fair-sign null is defined over independent discordant pairs only;
    # agreement (tie) counts stay in the receipt for auditing but never
    # enlarge the binomial trial count or move the tail probability.
    trials = pairs.discordant
    if trials == 0:
        return Fraction(1, 1)
    return Fraction(sum(comb(trials, k) for k in range(pairs.wins, trials + 1)), 1 << trials)


class Ledger:
    def __init__(self, slices):
        self.values = dict.fromkeys(slices, Paired())

    def receive(self, raw):
        staged = {}
        observations = 0
        for item in rows(raw, 'rows', 1, 128):
            row = Observation.load(item)
            if row.slice not in self.values:
                raise Reject('unknown', 'slice')
            previous = staged.get(row.slice, self.values[row.slice])
            staged[row.slice] = previous.merge(row.pairs).check()
            observations += row.pairs.size
        self.values.update(staged)
        return observations

    def reports(self):
        return tuple(Report(key, pair, probability(pair)) for key, pair in self.values.items())
