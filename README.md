# Shadow Signoff

Shadow Signoff is a local desk process for paired shadow model outcomes. A publisher sends per-slice evidence. A separate release authority owns the policy file and a traffic router consumes claim receipts.

```bash
python3 -B -m signoff --policy examples/contest.json < examples/contest.ndjson
python3 -B -m tools.live --policy examples/contest.json < examples/paired.ndjson
python3 -B -m unittest discover -v
```

The same CLI works with the Python 3.11 container from `Dockerfile`. All commands run from the repository root. `docs/protocol.md` describes the external contract and examples. `tools.pack` aggregates paired booleans into evidence commands. `tools.handover` prepares claims from the authority and a previously seen release. `tools.drive` generates an independent replay and desk policy for repeatable local runs.

```bash
python3 -B -m tools.drive --policy-out /tmp/desk.json > /tmp/desk.ndjson
python3 -B -m tools.live --policy /tmp/desk.json < /tmp/desk.ndjson
```
