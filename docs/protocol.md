# Desk protocol

The process holds one active campaign at a time. It reads UTF-8 newline-delimited JSON, flushes one reply for each nonblank physical line, and includes the physical line number. Rejections include `ok=false`, `error` and `field`. A rejected command leaves the desk unchanged. A bad authority file prevents startup. Commands accept the fields listed here. The line limit is 262,144 bytes excluding LF. Keys are case-sensitive. Accepted identifiers have 1–32 characters, begin with an ASCII letter, and may contain ASCII letters, digits, `_` and `-`.

| Operation | Additional fields | Reply fields besides `line`, `ok` and `op` |
|---|---|---|
| `open` | `campaign` | `campaign`, `policy` |
| `evidence` | `seq`, `rows` | `seq`, `pairs` |
| `release` | | `campaign`, `revision`, `seq`, `evidence`, `coverage`, `capacity`, `risk_bps`, `slots`, `assignments` |
| `claim` | `revision`, `slice`, `profile`, `requests` | `revision`, `slice`, `profile`, `remaining` |
| `inspect` | | `campaign`, `seq`, `sealed`, `grants` |
| `close` | | `campaign` |

An evidence row is `[slice, candidate_only, control_only, agreement]`. The publisher supplies already aligned, distinct requests from the same slice. One packet holds 1–128 rows, starting at sequence 1. A slice can hold up to 128 discordant and 1,000,000,000 tied pairs across the campaign. Accepted packet counts include all three categories. Failed packets can be retried at the same sequence. A first `release` seals the campaign even when no allocation qualifies. It installs a fresh revision valid until `close`. The issued per-slice profile and its remaining traffic allowance are enforced on every claim.

## Evidence and authority

Each usable pair contains one outcome for each model. On a discordant pair the winning side contributes one directional result. Under the desk's fair-sign null for independent discordant pairs, each directional assignment is equally likely. The release reports `p` as a reduced `[numerator,denominator]` for the one-sided probability of at least the observed candidate wins. With no directional pairs the probability is 1. Agreement counts remain visible for auditing.

The publication authority is an independent JSON file with fields `policy`, `risk_limit_bps`, `slot_limit` and `lanes`. Each lane lists `slice`, `profile`, `risk_bps`, `slots`, `capacity` and `min_pairs`. The desk supports up to sixteen slices, four lanes per slice and forty lanes altogether. `risk_bps` is in units of 1/10,000 and serves as both a cap on the exact probability and the allocation charge against the campaign risk allowance. `min_pairs` is the minimum discordant count. Reaching either eligibility threshold exactly satisfies it.

At most one eligible lane per slice can be installed. The campaign's risk and rollback slot limits are inclusive and apply to the sum of installed charges. `coverage` is the count of covered slices. `capacity` is the number of requests the installed lanes admit in total. A release is actionable when a feasible alternative cannot improve one of those two values while preserving the other. The desk leaves the choice among such releases to the operator's implementation. `assignments` reports the exact authority values, and crossing the threshold never changes an authorized allowance.

`contest.ndjson` contains directional evidence. `paired.ndjson` repeats the same directional totals with agreement counts and different packet formation. `tradeoff.ndjson` demonstrates two authorities competing for rollback slots from the main desk in `desk.json`. The authority `contest.json` allocates those slots and traffic differently.
