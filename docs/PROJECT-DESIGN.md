# Shadow release components

## 功能模块

| Module | Responsibility | Interface | Sources | Tests |
|---|---|---|---|---|
| M1 Wire | Parse bounded UTF-8 records and correlate replies | `serve` / `Client.request` | `signoff/wire/contracts.py` `signoff/wire/service.py` `signoff/wire/client.py` | `tests/test_wire.py` |
| M2 Evidence | Decode paired outcomes, aggregate receipt packets and report campaign evidence | `Packetizer` / `Ledger` | `signoff/evidence/contracts.py` `signoff/evidence/pairing.py` `signoff/evidence/service.py` | `tests/test_evidence.py` |
| M3 Portfolio | Load desk authority and verify allocation receipts | `Policy` / `choose` / `recover` | `signoff/portfolio/contracts.py` `signoff/portfolio/service.py` `signoff/portfolio/checks.py` | `tests/test_portfolio.py` |
| M4 Release | Own campaign lifetime and revision-bound claims | `Session.handle` / `Registry` | `signoff/release/service.py` `signoff/release/tickets.py` | `tests/test_release.py` |

The release module coordinates the other modules. Wire calls a session supplied by the CLI through its `handle` interface. Evidence yields typed reports, and portfolio consumes their public fields. Session stores issued grants and remaining traffic. `tools.live` runs the CLI as a separate process and reconciles the authority and claim receipts.

## 边界用例

| ID | Input | Required observation | Location | Test |
|---|---|---|---|---|
| TRAP-57 | Close, reopen, release the same slice again, and try both revisions | Current revision accepted once, prior revision denied | `signoff/release/tickets.py` | `tests/test_release.py::TestRelease::test_reopening_invalidates_same_slice_grant` |
| TRAP-58 | Oversize physical record followed by another valid record | One rejected line, the parser continues | `signoff/wire/service.py` | `tests/test_wire.py::TestWire::test_oversize_line_reports_once_and_resumes` |
| TRAP-60 | One shard repeats a slice and arrives in a batch with a second slice | Output totals belong to their original slices | `signoff/evidence/service.py` | `tests/test_evidence.py::TestEvidence::test_packet_repetition_is_merged_before_commit` |
| TRAP-12 | A request repeats a JSON key | Reject ambiguous fields before applying anything | `signoff/wire/contracts.py` | `tests/test_wire.py::TestWire::test_nested_duplicate_key` |
