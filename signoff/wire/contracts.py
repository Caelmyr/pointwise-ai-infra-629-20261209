import json
import re

MAX_LINE = 262_144
NAME = re.compile(r'[A-Za-z][A-Za-z0-9_-]{0,31}\Z')


class Reject(ValueError):
    def __init__(self, code, field):
        super().__init__(code, field)
        self.code = code
        self.field = field


def fields(value, keys):
    if not isinstance(value, dict) or value.keys() != set(keys.split()):
        raise Reject('fields', 'object')
    return value


def name(value, field):
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise Reject('name', field)
    return value


def integer(value, field, lower=0, upper=1_000_000_000):
    if type(value) is not int or not lower <= value <= upper:
        raise Reject('range', field)
    return value


def rows(value, field, low, high):
    if not isinstance(value, list) or not low <= len(value) <= high:
        raise Reject('length', field)
    return value


def decode(raw):
    def object_of(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise Reject('duplicate', 'json')
        return result

    def invalid(_):
        raise Reject('json', 'number')

    try:
        return json.loads(raw.decode('utf-8'), object_pairs_hook=object_of, parse_constant=invalid)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError, ValueError) as exc:
        if isinstance(exc, Reject):
            raise
        raise Reject('json', 'body') from exc


def encode(row):
    return (json.dumps(row, separators=(',', ':'), sort_keys=True) + '\n').encode()
