# Payments Ledger API

A double-entry payments ledger built with Python, FastAPI and SQLite.
Original educational project — no real money and no real customer data.

## What it does

- Create accounts (`POST /accounts`)
- Post transfers in integer minor units, so there are no float rounding errors
  (`POST /transfers`, `Idempotency-Key` header required)
- Read balances derived from ledger entries, never stored as a mutable number
  (`GET /accounts/{id}/balance`)
- Prove the books balance (`GET /ledger/invariant`): the sum of all balances
  is always zero, because every credit has an equal debit

## Safety rules enforced

- **Idempotency:** replaying the same key and payload returns the original
  entry without double-posting; reusing a key with a different payload is
  rejected with `409`
- **Insufficient funds:** customer accounts cannot go negative (`422`);
  only `system:` funding accounts may
- **Validation:** zero or negative amounts, self-transfers and currency
  mismatches are rejected; unknown accounts return `404`

## Measured results (27 December 2026)

- Tests: **4/4 passed** — double-entry balances, idempotent replay,
  idempotency conflict, insufficient funds and validation
- Load check: 1,000 transfers posted in 3.724 s (**268.5 transfers/second**,
  in-process TestClient, in-memory SQLite)
- After the load check: 1,000 entries, sum of balances **0**,
  `double_entry_balanced: true`

## Honest limits

- In-memory SQLite and a single process lock: this proves ledger logic,
  not production scale, durability or multi-instance safety
- No authentication, authorisation, reversals, fees, FX or settlement
- Throughput is an in-process measurement, not a network benchmark

## Run

```bash
pip install fastapi uvicorn httpx pytest
uvicorn src.ledger:app --reload   # or: PYTHONPATH=src uvicorn ledger:app
pytest tests -q
```
