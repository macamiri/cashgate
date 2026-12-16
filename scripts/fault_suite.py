"""The fault suite: does G1 catch broken data, leave good data alone, and expose a broken gate?

For each simulated business (families A and B) whose clean ledger passes G1:
  * inject each of 15 targeted faults and 2 blind-spot probes at three severities and record whether G1 closes, and whether the
    intended check is among those that fired;
  * apply each of 4 benign changes and record false alarms;
  * run the same faults through a planted ALWAYS-PASS gate. The harness must flag it as broken.
Writes reports/fault_suite.json and reports/fault_suite.md.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

from cashgate.faults import always_pass_checks, benign, faults, inject_and_check
from cashgate.gate import ADVISORY, load_checks, run_gate
from cashgate.sim.ledger import build_ledger
from cashgate.sim.world import make_world

SEVERITIES = (1, 3, 10)
N_PER_FAMILY = 30
RECALL_BAR = 0.9  # a gate whose overall recall falls below this is reported BROKEN


def main() -> int:
    checks = load_checks()
    canary = always_pass_checks(checks)
    rng = np.random.default_rng(2026)
    recall = defaultdict(list)       # (fault, k) -> [gate closed?]
    targeted = defaultdict(list)     # (fault, k) -> [intended check fired?]
    canary_recall = []
    false_alarm = defaultdict(list)  # benign -> [gate closed?]
    advisory_flag = defaultdict(list)  # benign -> [an advisory check flagged it?]
    clean_fail, used = 0, 0
    clean_fail_checks = defaultdict(int)  # check -> clean ledgers it closed
    clean_fail_details: list[str] = []
    closed = defaultdict(list)        # (fault, k) -> [gate closed?]
    flagged_only = defaultdict(list)  # (fault, k) -> [gate open but an advisory check flagged it?]
    not_applicable = defaultdict(int)  # (fault, k) -> ledgers where the injection was a no-op
    for family, seed in (("A", 101), ("B", 202)):
        for b in make_world(seed, N_PER_FAMILY, family):
            con = build_ledger(b, int(rng.integers(500, 700)))
            g0 = run_gate(con, checks)
            if not g0.passed:
                clean_fail += 1
                for name, rows in g0.violations.items():
                    if rows:
                        clean_fail_checks[name] += 1
                        clean_fail_details.append(f"{b.business_id}: {rows[0][-1]}")
                continue
            used += 1
            for inj in faults():
                for k in SEVERITIES:
                    g = inject_and_check(con, inj, k, seed=used)
                    if g.receipt["ledger_digest"] == g0.receipt["ledger_digest"]:
                        not_applicable[(inj.name, k)] += 1  # the fault changed nothing in this ledger
                        continue
                    # an advisory flag counts only if the clean ledger did not already raise it
                    advisory_hit = any(g.violations.get(a) and not g0.violations.get(a) for a in ADVISORY)
                    recall[(inj.name, k)].append(not g.passed or advisory_hit)
                    closed[(inj.name, k)].append(not g.passed)
                    flagged_only[(inj.name, k)].append(g.passed and advisory_hit)
                    fired = {name[:2] for name, rows in g.violations.items() if rows}
                    targeted[(inj.name, k)].append(bool(set(inj.targets) & fired))
                    canary_recall.append(not inject_and_check(con, inj, k, seed=used, checks=canary).passed)
            for inj in benign():
                gb = inject_and_check(con, inj, 1, seed=used)
                false_alarm[inj.name].append(not gb.passed)
                advisory_flag[inj.name].append(any(gb.violations.get(a) for a in ADVISORY))

    probes = {key: v for key, v in recall.items() if not any(f.targets for f in faults() if f.name == key[0])}
    for key in probes:
        recall.pop(key)
    rows = []
    for (name, k), v in sorted(recall.items()):
        rows.append({"fault": name, "severity": k, "n": len(v), "not_applicable": not_applicable[(name, k)],
                     "gate_closed": float(np.mean(v)),  # detected: gate closed or an advisory flag
                     "gate_closed_strict": float(np.mean(closed[(name, k)])),
                     "advisory_only": float(np.mean(flagged_only[(name, k)])),
                     "intended_check_fired": float(np.mean(targeted[(name, k)]))})
    overall = float(np.mean([x for v in recall.values() for x in v]))
    # the headline figure: faults that target a gate-closing check (f18 targets the advisory C8, reported on its own)
    gate_rows = [r for r in rows if not r["fault"].startswith("f18")]
    gate_recall = sum(r["gate_closed_strict"] * r["n"] for r in gate_rows) / sum(r["n"] for r in gate_rows)
    canary_overall = float(np.mean(canary_recall))
    out = {
        "businesses_used": used,
        "excluded_clean_ledger_failed_g1": clean_fail,
        "clean_ledgers_total": clean_fail + used,
        "clean_fail_by_check": dict(clean_fail_checks),
        "clean_fail_details": clean_fail_details,
        "overall_recall": overall,
        "gate_verdict": "OK" if overall >= RECALL_BAR else "BROKEN",
        "gate_recall_excl_c8": gate_recall,
        "canary_always_pass_recall": canary_overall,
        "canary_verdict": "OK" if canary_overall >= RECALL_BAR else "BROKEN",
        "canary_caught": canary_overall < RECALL_BAR,
        "false_alarm_rate": {k: float(np.mean(v)) for k, v in false_alarm.items()},
        "advisory_flag_rate_on_benign": {k: float(np.mean(v)) for k, v in advisory_flag.items()},
        "by_fault": rows,
        "blind_spot_probes": [{"fault": n, "severity": k, "gate_closed": float(np.mean(v))}
                              for (n, k), v in sorted(probes.items())],
    }
    Path("reports").mkdir(exist_ok=True)
    Path("reports/fault_suite.json").write_text(json.dumps(out, indent=2) + "\n")
    md = ["| fault | k=1 | k=3 | k=10 | intended check fired (k=3) |", "|---|---|---|---|---|"]
    for name in sorted({r["fault"] for r in rows}):
        r = {x["severity"]: x for x in rows if x["fault"] == name}
        md.append(f"| {name} | {r[1]['gate_closed']:.0%} | {r[3]['gate_closed']:.0%} | {r[10]['gate_closed']:.0%} | {r[3]['intended_check_fired']:.0%} |")
    md += ["", "Blind-spot probes (faults built to slip past the checks; caught only by luck):",
           "| probe | k=1 | k=3 | k=10 |", "|---|---|---|---|"]
    for name in sorted({r["fault"] for r in out["blind_spot_probes"]}):
        r = {x["severity"]: x for x in out["blind_spot_probes"] if x["fault"] == name}
        md.append(f"| {name} | {r[1]['gate_closed']:.0%} | {r[3]['gate_closed']:.0%} | {r[10]['gate_closed']:.0%} |")
    md += ["", f"Businesses: {used} (excluded {clean_fail} whose clean ledger already failed G1).",
           f"Overall recall {overall:.1%} -> gate {out['gate_verdict']}. "
           f"Over the 15 faults that target a gate-closing check (f18 excluded), the gate closed on {gate_recall:.1%}. "
           f"Planted always-pass gate recall {canary_overall:.1%} -> {out['canary_verdict']} (must be BROKEN).",
           "False alarms on benign changes (gate closed): " + ", ".join(f"{k} {v:.0%}" for k, v in out["false_alarm_rate"].items()),
           "Advisory flags on benign changes (gate stays open): " + ", ".join(f"{k} {v:.0%}" for k, v in out["advisory_flag_rate_on_benign"].items())]
    Path("reports/fault_suite.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))
    ok = out["gate_verdict"] == "OK" and out["canary_caught"]
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
