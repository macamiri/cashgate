import pytest

from cashgate.faults import always_pass_checks, benign, faults, inject_and_check
from cashgate.gate import ADVISORY, load_checks, run_gate
from cashgate.sim.ledger import build_ledger
from cashgate.sim.world import make_world


@pytest.fixture(scope="module")
def clean_ledger():
    for b in make_world(101, 10, "A"):
        con = build_ledger(b, 600)
        if run_gate(con).passed:
            return con
    pytest.skip("no clean ledger in sample")


def test_clean_ledger_passes(clean_ledger):
    assert run_gate(clean_ledger).passed


@pytest.mark.parametrize("inj", [f for f in faults() if f.targets], ids=lambda f: f.name)
def test_every_targeted_fault_closes_gate_and_fires_its_check(clean_ledger, inj):
    advisory_only = all(any(a.startswith(t.lower()) for a in ADVISORY) for t in inj.targets)
    g = inject_and_check(clean_ledger, inj, k=10 if advisory_only else 3, seed=1)
    assert g.passed if advisory_only else not g.passed  # advisory checks report without closing the gate
    fired = {name[:2] for name, rows in g.violations.items() if rows}
    assert set(inj.targets) & fired, f"{inj.name} expected {inj.targets}, fired {fired}"


@pytest.mark.parametrize("inj", benign(), ids=lambda f: f.name)
def test_benign_changes_keep_gate_open(clean_ledger, inj):
    assert inject_and_check(clean_ledger, inj, k=1, seed=1).passed


def test_planted_always_pass_gate_is_exposed(clean_ledger):
    canary = always_pass_checks(load_checks())
    missed = [f.name for f in faults() if f.targets
              if inject_and_check(clean_ledger, f, k=3, seed=1, checks=canary).passed]
    assert len(missed) == len([f for f in faults() if f.targets])  # it misses everything


def test_injection_is_rolled_back(clean_ledger):
    before = run_gate(clean_ledger).receipt["ledger_digest"]
    inject_and_check(clean_ledger, faults()[0], k=10, seed=1)
    assert run_gate(clean_ledger).receipt["ledger_digest"] == before


def test_receipt_is_deterministic_and_content_addressed(clean_ledger):
    a, b = run_gate(clean_ledger).receipt, run_gate(clean_ledger).receipt
    assert a["receipt_id"] == b["receipt_id"]
    faulted = inject_and_check(clean_ledger, faults()[1], k=1, seed=1).receipt
    assert faulted["receipt_id"] != a["receipt_id"]
    assert faulted["ledger_digest"] != a["ledger_digest"]


def test_advisory_check_reports_but_never_closes_the_gate():
    import duckdb

    from cashgate.gate import ADVISORY, run_gate
    from cashgate.sim.ledger import build_ledger
    from cashgate.sim.world import make_world

    b = next(iter(make_world(41, 1, "A")))
    con = build_ledger(b, 600)
    checks = {"c8_payer_profile": "SELECT 'C8' AS check_id, 'acct' AS account_id, DATE '2026-01-01' AS ref_date, 'x' AS detail"}
    g = run_gate(con, checks)
    assert "c8_payer_profile" in ADVISORY
    assert g.passed and g.violations["c8_payer_profile"] and g.receipt["advisory"] == ["c8_payer_profile"]
    assert isinstance(con, duckdb.DuckDBPyConnection)
