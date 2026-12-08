"""Choose the single release allocation a desk may install.

The authority permits at most one lane per slice and caps the summed risk
charge and rollback slots.  A release must be *actionable*: no other
feasible allocation may cover at least as many slices and admit at least as
much traffic while improving one of the two.  The desk issues the
lexicographic optimum -- maximum covered slices first, then maximum admitted
capacity -- which is always Pareto-actionable; exact ``(coverage, capacity)``
ties are resolved by the canonical ``(slice, profile)`` assignment order.

The dynamic program walks slices in canonical order.  Its state is the exact
``(risk_used, slots_used)`` charge; for each state it retains the best
``(coverage, capacity, lanes)`` prefix.  At equal budgets a lexicographically
worse prefix can never become the global winner after adding the same
remaining slices, so the state space stays bounded by the policy caps.
"""
from .contracts import Plan


def lanes_key(lanes):
    return tuple((lane.slice, lane.profile) for lane in lanes)


def assignment_key(plan):
    return lanes_key(plan.lanes)


def is_dominated(plan, others):
    """True when some candidate is at least as good on both metrics."""
    return any(
        other.coverage >= plan.coverage and other.capacity >= plan.capacity and
        (other.coverage > plan.coverage or other.capacity > plan.capacity)
        for other in others
    )


def pareto_frontier(plans):
    """Nondominated plans of ``(coverage, capacity)`` among feasible plans.

    Only the best capacity at each coverage can matter; walking coverage in
    descending order keeps a point exactly when its capacity beats every
    higher-coverage alternative.
    """
    best = {}
    for plan in plans:
        incumbent = best.get(plan.coverage)
        if incumbent is None or plan.capacity > incumbent.capacity or (
                plan.capacity == incumbent.capacity and
                assignment_key(plan) < assignment_key(incumbent)):
            best[plan.coverage] = plan
    frontier = []
    best_capacity_above = -1
    for coverage in sorted(best, reverse=True):
        plan = best[coverage]
        if plan.capacity > best_capacity_above:
            frontier.append(plan)
            best_capacity_above = plan.capacity
    return tuple(frontier)


def choose(policy, reports):
    groups = {}
    for lane in policy.eligible(reports):
        groups.setdefault(lane.slice, []).append(lane)

    # state[(risk, slots)] = (coverage, capacity, lanes)
    states = {(0, 0): (0, 0, ())}
    for slice_name in policy.slices:
        choices = groups.get(slice_name)
        if not choices:
            continue  # this slice can only be left uncovered
        next_states = dict(states)  # leave the slice uncovered
        for (risk, slots), (coverage, capacity, lanes) in states.items():
            for lane in choices:
                new_risk = risk + lane.risk
                new_slots = slots + lane.slots
                if new_risk > policy.risk_limit or new_slots > policy.slot_limit:
                    continue
                key = (new_risk, new_slots)
                candidate = (coverage + 1, capacity + lane.capacity, lanes + (lane,))
                incumbent = next_states.get(key)
                if incumbent is None or (candidate[0], candidate[1]) > (incumbent[0], incumbent[1]) or (
                        candidate[0] == incumbent[0] and candidate[1] == incumbent[1] and
                        lanes_key(candidate[2]) < lanes_key(incumbent[2])):
                    next_states[key] = candidate
        states = next_states

    _, (coverage, capacity, lanes) = min(
        states.items(),
        key=lambda item: (-item[1][0], -item[1][1], lanes_key(item[1][2])))
    return Plan(lanes=lanes,
                risk=sum(lane.risk for lane in lanes),
                slots=sum(lane.slots for lane in lanes),
                capacity=capacity)
