import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "src"))
from fastapi.testclient import TestClient
from ledger import app

c = TestClient(app)

def acct(name):
    return c.post("/accounts", json={"name": name}).json()["id"]

def test_double_entry_and_balances():
    sys_a, alice, bob = acct("system:funding"), acct("Alice"), acct("Bob")
    r = c.post("/transfers", headers={"Idempotency-Key": "k1"},
               json={"debit_account": sys_a, "credit_account": alice, "amount_minor": 10000})
    assert r.status_code == 201 and r.json()["credit_balance_minor"] == 10000
    r = c.post("/transfers", headers={"Idempotency-Key": "k2"},
               json={"debit_account": alice, "credit_account": bob, "amount_minor": 3750})
    assert r.json()["debit_balance_minor"] == 6250
    assert c.get(f"/accounts/{bob}/balance").json()["balance_minor"] == 3750
    inv = c.get("/ledger/invariant").json()
    assert inv["double_entry_balanced"] and inv["sum_of_balances_minor"] == 0

def test_idempotent_replay_no_double_post():
    sys_a, alice = acct("system:funding"), acct("Carol")
    body = {"debit_account": sys_a, "credit_account": alice, "amount_minor": 5000}
    first = c.post("/transfers", headers={"Idempotency-Key": "dup1"}, json=body).json()
    replay = c.post("/transfers", headers={"Idempotency-Key": "dup1"}, json=body).json()
    assert replay["status"] == "replayed" and replay["id"] == first["id"]
    assert c.get(f"/accounts/{alice}/balance").json()["balance_minor"] == 5000

def test_idempotency_conflict_rejected():
    sys_a, alice = acct("system:funding"), acct("Dan")
    c.post("/transfers", headers={"Idempotency-Key": "conf1"},
           json={"debit_account": sys_a, "credit_account": alice, "amount_minor": 100})
    r = c.post("/transfers", headers={"Idempotency-Key": "conf1"},
               json={"debit_account": sys_a, "credit_account": alice, "amount_minor": 200})
    assert r.status_code == 409

def test_insufficient_funds_and_validation():
    alice, bob = acct("Eve"), acct("Frank")
    r = c.post("/transfers", headers={"Idempotency-Key": "nsf1"},
               json={"debit_account": alice, "credit_account": bob, "amount_minor": 1})
    assert r.status_code == 422
    r = c.post("/transfers", headers={"Idempotency-Key": "zero1"},
               json={"debit_account": alice, "credit_account": bob, "amount_minor": 0})
    assert r.status_code == 422
    r = c.post("/transfers", headers={"Idempotency-Key": "self1"},
               json={"debit_account": alice, "credit_account": alice, "amount_minor": 1})
    assert r.status_code == 422
    r = c.post("/transfers", headers={"Idempotency-Key": "ghost1"},
               json={"debit_account": "nope", "credit_account": bob, "amount_minor": 1})
    assert r.status_code == 404
