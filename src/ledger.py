"""Payments Ledger API: double-entry ledger with idempotency.

Original educational project. No real money, no real customer data.
Amounts are integer minor units (paise/cents) to avoid float errors.
"""
import sqlite3, threading, uuid
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(title="Payments Ledger API", version="1.0.0")
_lock = threading.Lock()
_conn = sqlite3.connect(":memory:", check_same_thread=False)
_conn.row_factory = sqlite3.Row
_conn.executescript("""
CREATE TABLE accounts(id TEXT PRIMARY KEY, name TEXT, currency TEXT);
CREATE TABLE entries(id TEXT PRIMARY KEY, idempotency_key TEXT UNIQUE,
  debit TEXT, credit TEXT, amount INTEGER, currency TEXT, memo TEXT);
""")

class AccountIn(BaseModel):
    name: str
    currency: str = "INR"

class TransferIn(BaseModel):
    debit_account: str
    credit_account: str
    amount_minor: int = Field(gt=0)
    currency: str = "INR"
    memo: str = ""

def balance(account_id: str) -> int:
    row = _conn.execute(
        "SELECT COALESCE(SUM(CASE WHEN credit=? THEN amount ELSE -amount END),0) b "
        "FROM entries WHERE credit=? OR debit=?",
        (account_id, account_id, account_id)).fetchone()
    return int(row["b"])

@app.post("/accounts", status_code=201)
def create_account(body: AccountIn):
    aid = uuid.uuid4().hex[:12]
    with _lock:
        _conn.execute("INSERT INTO accounts VALUES (?,?,?)", (aid, body.name, body.currency))
        _conn.commit()
    return {"id": aid, "name": body.name, "currency": body.currency, "balance_minor": 0}

@app.get("/accounts/{account_id}/balance")
def get_balance(account_id: str):
    if not _conn.execute("SELECT 1 FROM accounts WHERE id=?", (account_id,)).fetchone():
        raise HTTPException(404, "account not found")
    return {"account_id": account_id, "balance_minor": balance(account_id)}

@app.post("/transfers", status_code=201)
def transfer(body: TransferIn, idempotency_key: str = Header(...)):
    if body.debit_account == body.credit_account:
        raise HTTPException(422, "debit and credit accounts must differ")
    with _lock:
        existing = _conn.execute(
            "SELECT * FROM entries WHERE idempotency_key=?", (idempotency_key,)).fetchone()
        if existing:
            if (existing["debit"], existing["credit"], existing["amount"]) != (
                    body.debit_account, body.credit_account, body.amount_minor):
                raise HTTPException(409, "idempotency key reused with different payload")
            return {"id": existing["id"], "status": "replayed",
                    "amount_minor": existing["amount"]}
        for aid in (body.debit_account, body.credit_account):
            acct = _conn.execute("SELECT * FROM accounts WHERE id=?", (aid,)).fetchone()
            if not acct:
                raise HTTPException(404, f"account not found: {aid}")
            if acct["currency"] != body.currency:
                raise HTTPException(422, "currency mismatch")
        # System/funding accounts may go negative; named customer accounts may not.
        debit_acct = _conn.execute(
            "SELECT name FROM accounts WHERE id=?", (body.debit_account,)).fetchone()
        if not debit_acct["name"].startswith("system:") and \
                balance(body.debit_account) < body.amount_minor:
            raise HTTPException(422, "insufficient funds")
        eid = uuid.uuid4().hex[:12]
        _conn.execute("INSERT INTO entries VALUES (?,?,?,?,?,?,?)",
                      (eid, idempotency_key, body.debit_account, body.credit_account,
                       body.amount_minor, body.currency, body.memo))
        _conn.commit()
    return {"id": eid, "status": "posted", "amount_minor": body.amount_minor,
            "debit_balance_minor": balance(body.debit_account),
            "credit_balance_minor": balance(body.credit_account)}

@app.get("/ledger/invariant")
def invariant():
    row = _conn.execute("SELECT COALESCE(SUM(amount),0) s, COUNT(*) c FROM entries").fetchone()
    total = sum(balance(r["id"]) for r in _conn.execute("SELECT id FROM accounts"))
    return {"entries": row["c"], "sum_of_balances_minor": total,
            "double_entry_balanced": total == 0}
