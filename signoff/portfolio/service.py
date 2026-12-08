from .contracts import Plan


def choose(policy, reports):
    options = sorted(policy.eligible(reports), key=lambda lane: (-lane.capacity, lane.slice, lane.profile))
    plan = Plan()
    covered = set()
    for lane in options:
        combined = plan.add(lane)
        if lane.slice not in covered and combined.fits(policy):
            plan = combined
            covered.add(lane.slice)
    return plan
