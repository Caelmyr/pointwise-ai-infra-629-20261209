"""Verify that a normally issued allocation matches the desk's published authority."""
from .contracts import Plan
from signoff.wire.contracts import Reject, fields, integer, name, rows


def recover(policy, reply):
    if (not isinstance(reply, dict) or reply.get('op') != 'release' or reply.get('ok') is not True):
        raise Reject('not_released', 'op')
    authorized = {(lane.slice, lane.profile): lane for lane in policy.lanes}
    seen = set()
    plan = Plan()
    for item in rows(reply.get('assignments'), 'assignments', 0, len(policy.slices)):
        fields(item, 'slice profile slots risk_bps capacity')
        key = name(item['slice'], 'slice'), name(item['profile'], 'profile')
        integer(item['risk_bps'], 'risk_bps', 1, 1000)
        integer(item['slots'], 'slots', 1, 12)
        integer(item['capacity'], 'capacity', 1, 1_000_000)
        lane = authorized.get(key)
        if lane is None or lane.row() != item:
            raise Reject('authority', 'profile')
        if lane.slice in seen:
            raise Reject('duplicate', 'slice')
        seen.add(lane.slice)
        plan = plan.add(lane)
    if not plan.fits(policy):
        raise Reject('budget', 'assignments')
    for key, expected in plan.row().items():
        if key == 'assignments':
            continue
        value = reply.get(key)
        if type(value) is not int or value != expected:
            raise Reject('summary', key)
    return plan
