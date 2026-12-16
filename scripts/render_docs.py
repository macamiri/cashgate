"""Fill docs/README.template.md and docs/writeup.template.html from the JSON reports, so no number
in the README or the write-up is typed by hand.

Fails if any placeholder is left unfilled.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np

from cashgate.ltt import hb_pvalue, max_certifiable_risk

ALPHA_MAIN = 0.005


def pct(x: float, digits: int = 1) -> str:
    return f"{100 * x:.{digits}f}%"


def f18(faults: dict, k: int) -> dict:
    return next(x for x in faults["by_fault"] if x["fault"].startswith("f18") and x["severity"] == k)


def gate_recall(faults: dict) -> float:
    """Share of faulty ledgers that close the gate, over the faults that target a gate-closing check
    (the advisory payer check C8 is reported on its own)."""
    return faults["gate_recall_excl_c8"]


def asks_spread(r: Path, certify: dict, main_res: dict) -> dict:
    """Owner asks per business in the scored year at the selected threshold, from the per-business cache."""
    z = np.load(r / "certify.npz")
    j = certify["lambdas_days_of_spend"].index(main_res["lambda_hat"])
    asks = z["test/ask"][:, j] * z["test/n"]
    return {"guard_test_asks_median": f"{np.median(asks):.0f}", "guard_test_asks_p90": f"{np.percentile(asks, 90):.0f}"}


def sensitivity_values(r: Path, static_test_decl: str, alpha: str, guard_let: str, guard_ask: str) -> dict:
    """The point forecast and owner draw checks from scripts/sensitivity.py."""
    arms = json.loads((r / "sensitivity.json").read_text())["arms"]
    b0, dth = arms["point_forecast"], arms["draw_takes_held"]
    v = {"b0_lambda": b0["lambda_hat"]}
    if b0["lambda_hat"] is not None:
        bt, bs = b0["test"], b0["shift"]
        v.update({"b0_test_decl": f"{bt['declines_per_business_year']:.2f}", "b0_test_any": pct(bt["share_businesses_with_a_decline"], 0),
                  "b0_test_harm": pct(bt["harm_rate"], 2), "b0_test_ucb": pct(bt["harm_rate_ucb95"], 2),
                  "b0_test_let": pct(bt["let_through_share"], 0), "b0_test_ask": pct(bt["ask_rate"], 1),
                  "b0_shift_decl": f"{bs['declines_per_business_year']:.2f}", "b0_shift_harm": pct(bs["harm_rate"], 2)})
    s = dth["at_shipped_lambda"]
    setup = ("On day 15 of each simulated month the owner draws operating cash above a buffer. In the main run the draw leaves "
             "money the guard holds alone, as if the guard also gated the owner's draw rule. A real owner who pays themselves "
             "by hand could take held money, so we also ran that case, with a guard whose forecast counts money held on earlier "
             "nights only until the next draw")
    shipped = (f"Keeping the shipped threshold ({s['lambda']}) without certifying again would give "
               f"{s['test']['declines_per_business_year']:.2f} declines and a harm rate of {pct(s['test']['harm_rate'], 2)}.")
    c = dth["confirmation"]
    confirmed = c["lambda_hat"] is not None
    conf = ("This guard was designed after the first version certified nothing on the same 600 calibration businesses, "
            "so we certified it again on 600 fresh ones: " +
            (f"the threshold there is {c['lambda_hat']}, with a held out harm rate of {pct(c['test']['harm_rate'], 2)} "
             f"(95% upper bound {pct(c['test']['harm_rate_ucb95'], 2)}) and {pct(c['test']['let_through_share'], 0)} sent on time"
             + (f", and {dth['lambda_hat']} is also certified there." if dth["lambda_hat"] is not None and dth["lambda_hat"] >= c["lambda_hat"] else ".")
             if confirmed else "nothing certified there, so the certificate above is not confirmed."))
    pr = dth["plain_rule"]
    plain = (f"Under this engine the plain rule's harm rate is {pct(pr['test']['harm_rate'], 2)} held out "
             f"({pct(pr['shift']['harm_rate'], 2)} shifted); its declines do not change.")
    if dth["lambda_hat"] is not None:
        t, sh = dth["test"], dth["shift"]
        res = (f"A threshold still certifies, at {dth['lambda_hat']} days of spending against {s['lambda']}. Held out, declines fall from "
               f"{static_test_decl} to {t['declines_per_business_year']:.2f} per business per year with a harm rate of "
               f"{pct(t['harm_rate'], 2)} (95% upper bound {pct(t['harm_rate_ucb95'], 2)}), but only "
               f"{pct(t['let_through_share'], 0)} of each split goes out on time and the owner is asked on "
               f"{pct(t['ask_rate'], 0)} of nights")
        v["draw_readme"] = f"The result leans on one simulator assumption. {setup}. {res}. {conf} {shipped}"
        v["draw_writeup"] = (f"{setup}. {res} ({sh['declines_per_business_year']:.2f} declines on the shifted population). {conf} {plain} {shipped} "
                             "Each certified threshold keeps its guarantee; what the draw costs is share sent on time and asks to the owner.")
        v["draw_short"] = (f"If the owner's monthly draw takes held money, a guard that counts held money only until the draw still certifies "
                           f"at {alpha}, at a cost: {pct(t['let_through_share'], 0)} of each split goes out on time instead of {guard_let}, "
                           f"and the owner is asked on {pct(t['ask_rate'], 0)} of nights instead of {guard_ask}"
                           + ("; a second certification on 600 fresh businesses confirms it" if confirmed else "; a fresh calibration pool did not confirm that threshold"))
        v["draw_memo"] = (f"If the owner draw takes held money, a guard that allows for it still certifies: declines fall to "
                          f"{t['declines_per_business_year']:.2f}, with {pct(t['let_through_share'], 0)} of each split on time and asks on {pct(t['ask_rate'], 0)} of nights"
                          + (", confirmed on a fresh calibration pool." if confirmed else "; a fresh calibration pool did not confirm it."))
    else:
        res = (f"The lowest harm rate any threshold reaches on the calibration businesses is {pct(dth['min_calibration_risk'], 2)}, "
               f"above the {pct(dth['max_certifiable_risk'], 3)} that 600 businesses can certify, so nothing certifies at {alpha}")
        v["draw_readme"] = f"The result leans on one simulator assumption. {setup}. {res}. {shipped}"
        v["draw_writeup"] = f"{setup}. {res}. {shipped}"
        v["draw_short"] = f"The result assumes the owner's monthly draw leaves held money alone; without that, nothing certifies at {alpha}"
        v["draw_memo"] = (f"If the owner draw takes held money, declines still fall from {static_test_decl} to "
                          f"{s['test']['declines_per_business_year']:.2f} at the same threshold, but nothing certifies.")
    return v


def build_values() -> dict:
    r = Path("reports")
    certify = json.loads((r / "certify.json").read_text())
    faults = json.loads((r / "fault_suite.json").read_text())
    cal = json.loads((r / "calibration.json").read_text())
    parity = json.loads((r / "parity.json").read_text())
    main_res = next(x for x in certify["results"] if x["alpha"] == ALPHA_MAIN)
    t, s = main_res["test"], main_res["shift"]
    st, ss = certify["static_test"], certify["static_shift"]
    values = {
        "certify.pools.test": f"{certify['pools']['test']:,}",
        "certify.pools.shift": certify["pools"]["shift"],
        "alpha_main_pct": pct(ALPHA_MAIN),
        "static_test_decl": f"{st['declines_per_business_year']:.2f}",
        "guard_test_decl": f"{t['declines_per_business_year']:.2f}",
        "static_test_any": pct(st["share_businesses_with_a_decline"], 0),
        "guard_test_any": pct(t["share_businesses_with_a_decline"], 0),
        "static_test_harm": pct(st["harm_rate"], 2),
        "guard_test_harm": pct(t["harm_rate"], 2),
        "guard_test_ucb": pct(t["harm_rate_ucb95"], 2),
        "guard_test_let": pct(t["let_through_share"], 0),
        "guard_test_ask": pct(t["ask_rate"], 1),
        # decision nights per business in the scored year, from the per-business cache certify.py writes
        "guard_test_asks_year": f"{t['ask_rate'] * float(np.load(r / 'certify.npz')['test/n'].mean()):.0f}",
        **asks_spread(r, certify, main_res),
        "guard_test_owed": f"{t['owed_days_mean']:.1f}",
        "static_shift_decl": f"{ss['declines_per_business_year']:.2f}",
        "guard_shift_decl": f"{s['declines_per_business_year']:.2f}",
        "guard_shift_harm": pct(s["harm_rate"], 2),
        "faults.businesses_used": faults["businesses_used"],
        "faults_recall": pct(gate_recall(faults)),
        "f18_k1": pct(f18(faults, 1)["intended_check_fired"], 0),
        "f18_k10": pct(f18(faults, 10)["intended_check_fired"], 0),
        "f18_strict_k3": pct(f18(faults, 3)["gate_closed_strict"], 0),
        "c8_benign_flag": pct(faults["advisory_flag_rate_on_benign"]["b01_large_invoice"], 0),
        "faults_benign_max": pct(max(faults["false_alarm_rate"].values()), 0),
        "faults_benign_text": "never closed the gate" if max(faults["false_alarm_rate"].values()) == 0
            else f"closed the gate at most {pct(max(faults['false_alarm_rate'].values()), 0)} of the time",
        # zero alarms in n ledgers: one sided 95% Clopper-Pearson bound 1 - 0.05^(1/n)
        "faults_benign_bound": (f" on any of the {faults['businesses_used']} ledgers, which bounds each one's false alarm rate"
                                f" at about {pct(1 - 0.05 ** (1 / faults['businesses_used']), 0)} with 95% confidence")
            if max(faults["false_alarm_rate"].values()) == 0 else "",
        "faults_canary": pct(faults["canary_always_pass_recall"], 0),
        "cal_raw_A": pct(cal["miss_rate"]["A"]["raw_B1_miss"]["mean"]),
        "cal_aci_A": pct(cal["miss_rate"]["A"]["aci_0.05_miss"]["mean"]),
        "cal_aci_B": pct(cal["miss_rate"]["B"]["aci_0.05_miss"]["mean"]),
        "parity": f"{parity['identical']} of {parity['total']}",
        "demo_url": "https://macamiri.github.io/cashgate/ (owner view: owner.html, write-up: writeup.html)",
    }
    values.update(writeup_values(certify, faults, cal, main_res))
    values.update(sensitivity_values(r, values["static_test_decl"], values["alpha_main_pct"], values["guard_test_let"],
                                     pct(main_res["test"]["ask_rate"], 0)))
    # The text says both held out upper bounds sit below the limit; refuse to render if that changed.
    ml_main = next(x for x in json.loads((r / "certify_learned.json").read_text())["results"] if x["alpha"] == ALPHA_MAIN)
    assert main_res["test"]["harm_rate_ucb95"] < ALPHA_MAIN, "held out bound above the limit: update the results text"
    tt = main_res["test"]
    assert tt["harm_rate_ucb975"] < ALPHA_MAIN and tt["unseen"]["harm_rate_ucb95"] < ALPHA_MAIN, "two-look bound above the limit: update text"
    values.update({"guard_test_ucb2": pct(tt["harm_rate_ucb975"], 2), "guard_unseen_n": f"{tt['unseen']['businesses']:,}",
                   "guard_unseen_harm": pct(tt["unseen"]["harm_rate"], 3), "guard_unseen_ucb": pct(tt["unseen"]["harm_rate_ucb95"], 2)})
    assert ml_main["test"]["harm_rate_ucb95"] < ALPHA_MAIN, "learned held out bound above the limit: update Table 2 caption"
    rt = json.loads((Path("reports") / "runtime.json").read_text())
    values.update({"rt_machine": rt["machine"], "rt_g1": f"{rt['g1_all_checks_ms_median']:.0f}",
                   "rt_sim": f"{rt['forecast_sim_ms_median']:.0f}", "rt_learned": f"{rt['learned_ms_median']:.1f}",
                   "rt_core_hours": f"{rt['core_hours_per_night_for_150k_businesses']:.1f}"})
    return values


def main() -> int:
    values = build_values()
    for src, dst in (("docs/README.template.md", "README.md"), ("docs/writeup.template.html", "site/writeup.html"),
                     ("docs/design.template.md", "docs/design.md")):
        text = Path(src).read_text()
        for k, v in values.items():
            text = text.replace("{{" + k + "}}", str(v))
        left = re.findall(r"\{\{[^}]+\}\}", text)
        if left:
            print(f"unfilled in {src}:", left)
            return 1
        Path(dst).write_text(text)
        print(f"{dst} rendered")
    return 0


def monitor_text(e: dict, days: int) -> str:
    if e["alarm_day_into_year"] is None:
        return "did not fire within the year"
    d = e["alarm_day_into_year"]
    out = f"fired on day {d} of {days}"
    if "per_business_harm_rate_with_fallback" in e:
        before, after = e["per_business_harm_rate"], e["per_business_harm_rate_with_fallback"]
        if round(before * 100, 2) == round(after * 100, 2):
            out += ", too late to change that year's harm rate"
        else:
            out += (f"; switching to the fallback threshold for the remaining days moved the per business harm rate "
                    f"from {pct(before, 2)} to {pct(after, 2)}")
    return out


def power_text(v: dict) -> str:
    share = v["share_fired_within_a_year"]
    if v["median_days_to_alarm"] is None:
        return "did not fire within a year"
    return f"fired within a year in {pct(share, 0)} of runs, after a median of {v['median_days_to_alarm']:.0f} days"


def ml_values(r: Path) -> dict:
    tr = json.loads((r / "learned_forecaster.json").read_text())
    sim = json.loads((r / "certify.json").read_text())
    ml = json.loads((r / "certify_learned.json").read_text())
    s_ = next(x for x in sim["results"] if x["alpha"] == ALPHA_MAIN)
    m_ = next(x for x in ml["results"] if x["alpha"] == ALPHA_MAIN)
    st, mt = s_["test"], m_["test"]
    cmp = json.loads((r / "learned_vs_sim.json").read_text())
    ct, cs = cmp["test"], cmp["shift"]
    ci = lambda x: f"{x['ci975'][0] * 100:+.2f} to {x['ci975'][1] * 100:+.2f}"  # noqa: E731
    disclosure = ("We fixed the criterion before certifying the learned model; we chose the paired intervals "
                  "used to judge it after seeing the point estimates, so read them with that in mind. Two outcomes "
                  "are judged, so each interval is 97.5% (Bonferroni), and all of them are conditional on the one "
                  "calibration draw behind each certified threshold.")
    if m_["lambda_hat"] is None:
        verdict = "The learned forecaster certified no threshold at this limit, so the criterion is not met."
    elif cmp["criterion_met"]:
        shift_larger = abs(cs["ask"]["mean_diff"]) > abs(ct["ask"]["mean_diff"])
        verdict = (f"The criterion is met, by a small margin. Its held out harm rate is {pct(cmp['learned_test_harm_rate'], 2)}, "
                   f"within the {pct(ALPHA_MAIN)} limit. Paired over the same held out businesses, it asks the owner on "
                   f"{abs(ct['ask']['mean_diff']) * 100:.2f} percentage points fewer nights ({ci(ct['ask'])}) and sends "
                   f"{ct['let']['mean_diff'] * 100:.2f} points more of each split on time ({ci(ct['let'])}). That is about "
                   f"{abs(ct['asks_per_business_year_diff']):.1f} fewer interruptions per business per year. "
                   + (f"On the shifted population the reduction is larger, {abs(cs['ask']['mean_diff']) * 100:.2f} points "
                      f"or about {abs(cs['asks_per_business_year_diff']):.1f} per business per year. " if shift_larger else "")
                   + "Before correction the learned bound misses closer to its target, yet its pinball loss is higher, "
                   "so on the proper score it is the weaker raw forecast; behind the tracker the difference that remains "
                   "is the small gain above. " + disclosure)
    else:
        verdict = (f"The criterion is not met. Paired over the same held out businesses, the change in nights asked is "
                   f"{ci(ct['ask'])} percentage points and in share sent on time {ci(ct['let'])}. " + disclosure)
    h = tr["held_out"]
    return {"ml_n": tr["businesses"], "ml_n_held": tr["held_out_businesses"],
            "ml_n_fit": tr["businesses"] - tr["held_out_businesses"], "ml_sim_miss": pct(h["simulation_q10"]["miss_rate"]),
            "ml_learned_miss": pct(h["learned"]["miss_rate"]), "ml_sim_pinball": f"{h['simulation_q10']['pinball']:.3f}",
            "ml_learned_pinball": f"{h['learned']['pinball']:.3f}", "ml_lambda": m_["lambda_hat"],
            "ml_test_harm": pct(mt["harm_rate"], 2), "ml_test_ucb": pct(mt["harm_rate_ucb95"], 2), "ml_test_let": pct(mt["let_through_share"], 0),
            "ml_test_ask": pct(mt["ask_rate"], 1), "ml_test_decl": f"{mt['declines_per_business_year']:.2f}",
            "ml_shift_decl": f"{m_['shift']['declines_per_business_year']:.2f}", "ml_verdict": verdict,
            "ml_asks_test": f"{abs(ct['asks_per_business_year_diff']):.1f}",
            "ml_asks_shift": f"{abs(cs['asks_per_business_year_diff']):.1f}"}


def writeup_values(certify: dict, faults: dict, cal: dict, main_res: dict) -> dict:
    r = Path("reports")
    toy = json.loads((r / "ltt_toy.json").read_text())
    mon = json.loads((r / "monitor.json").read_text())
    story = json.loads(Path("site/data/A0001/story.json").read_text())["summary"]
    toy2 = next(x for x in toy["results"] if x["alpha"] == 0.02)
    a01 = next(x for x in certify["results"] if x["alpha"] == 0.01)
    n_cal = certify["pools"]["calibration"]
    t, s = main_res["test"], main_res["shift"]
    st, ss = certify["static_test"], certify["static_shift"]
    by_probe = {(x["fault"], x["severity"]): x["gate_closed"] for x in faults["blind_spot_probes"]}
    f16 = [by_probe[k] for k in sorted(k for k in by_probe if k[0].startswith("f16"))]
    mA, mB = cal["miss_rate"]["A"], cal["miss_rate"]["B"]
    cal_risk = main_res["calibration_risk_at_lambda_hat"]
    fails = faults["excluded_clean_ledger_failed_g1"]
    total = faults["clean_ledgers_total"]
    seg = json.loads((r / "segments.json").read_text())
    mc = seg["max_certifiable_risk_at_alpha_by_n"]
    feas = seg["min_businesses_to_certify"][str(ALPHA_MAIN)]
    xg, xs = seg["exploratory"]["test"]["global"], seg["exploratory"]["test"]["segmented"]
    # The write-up states that no segment certified at the headline limit; refuse to render if that changed.
    assert all(x["fallback"] for x in seg["preregistered"]["segments"]), "a segment certified: update the scale section"
    ml = ml_values(r)
    return ml | {
        "seg_min_n": feas["min_n_delta"], "seg_min_n4": feas["min_n_delta_over_4"],
        "scale_let_600": pct(seg["same_curve_more_businesses"]["600"]["test_let_through"], 1),
        "scale_let_5k": pct(seg["same_curve_more_businesses"]["5000"]["test_let_through"], 1),
        "scale_let_50k": pct(seg["same_curve_more_businesses"]["50000"]["test_let_through"], 1),
        "seg_cert_600": pct(mc["600"], 3), "seg_cert_5k": pct(mc["5000"], 2), "seg_cert_50k": pct(mc["50000"], 2),
        "seg_x_global_decl": f"{xg['declines_per_business_year']:.2f}", "seg_x_seg_decl": f"{xs['declines_per_business_year']:.2f}",
        "seg_x_global_let": pct(xg["let_through_share"], 0), "seg_x_seg_let": pct(xs["let_through_share"], 0),
        "n_cal": n_cal, "delta": certify["delta"], "delta_conf": pct(1 - certify["delta"], 0), "lambda_hat": main_res["lambda_hat"],
        "scored_days": story["stop_day"] - story["start_day"],
        "static_test_harm2": pct(st["harm_rate"], 2), "static_shift_harm": pct(ss["harm_rate"], 2),
        "guard_shift_ucb": pct(s["harm_rate_ucb95"], 2), "guard_test_held": pct(1 - t["let_through_share"], 0),
        "static_test_any2": pct(st["share_businesses_with_a_decline"], 0),
        "static_shift_any": pct(ss["share_businesses_with_a_decline"], 0),
        "guard_shift_any": pct(s["share_businesses_with_a_decline"], 0),
        "guard_shift_let": pct(s["let_through_share"], 0), "guard_shift_ask": pct(s["ask_rate"], 1),
        "guard_shift_owed": f"{s['owed_days_mean']:.1f}",
        "g1_off_test_decl": f"{t['g1_off_declines_per_business_year']:.2f}",
        "shift_a01_harm": pct(a01["shift"]["harm_rate"], 2), "shift_a01_ucb": pct(a01["shift"]["harm_rate_ucb95"], 2),
        "max_cert_risk": pct(max_certifiable_risk(n_cal, ALPHA_MAIN, certify["delta"]), 3),
        "cal_risk": pct(cal_risk, 3), "cal_p": f"{hb_pvalue(cal_risk, n_cal, ALPHA_MAIN):.3f}",
        "faults_clean_total": total, "faults_clean_failed": fails, "faults_clean_failed_pct": pct(fails / total, 0),
        "faults_clean_detail": "; ".join(d.split(": ", 1)[1] for d in faults.get("clean_fail_details", [])),
        "faults_clean_fail_checks": ", ".join(f"{v} on {k[:2].upper()}, the {k[3:]} check" for k, v in sorted(faults["clean_fail_by_check"].items())),
        "f16_lo": pct(min(f16), 0), "f16_hi": pct(max(f16), 0),
        "cal_n_per_family": cal["businesses_per_family"], "cal_decisions": f"{cal['decisions']['A']:,}",
        "cal_b0_A": pct(mA["B0_point_miss"]["mean"], 0), "cal_raw_B": pct(mB["raw_B1_miss"]["mean"]),
        "cal_trk_A": pct(mA["tracker_miss"]["mean"]), "cal_trk_B": pct(mB["tracker_miss"]["mean"]),
        "cal_trk_A_p10": pct(mA["tracker_miss"]["p10"]), "cal_trk_A_p90": pct(mA["tracker_miss"]["p90"]),
        "cal_aci_B2": pct(mB["aci_0.05_miss"]["mean"]), "tracker_eta": cal["tracker_eta"],
        "toy_violations": f"{round(toy2['violation_rate'] * toy2['repeats'])} of {toy2['repeats']:,}",
        "toy_let": pct(toy2["median_let_through_share"], 0), "toy_oracle_let": pct(toy2["oracle_let_through_share"], 0),
        "toy_naive": pct(toy2["naive_control_violation_rate"]),
        "mon_alpha": pct(mon["alpha"], 1), "mon_delta": mon["delta"], "mon_delta1": f"{mon['delta_year1']:.3f}",
        "mon_period": mon["period_days"], "mon_n_periods": mon["n_periods"],
        "mon_shift_pb": pct(mon["shift_B"]["per_business_harm_rate"], 2),
        "mon_shift_ratio": f"{mon['shift_B']['per_business_harm_rate'] / mon['alpha']:.1f}",
        "mon_shift_n": mon["shift_B"]["businesses"],
        "mon_shift_label": pct(mon["shift_B"]["mean_label"], 2),
        "mon_shift_label_ratio": f"{mon['shift_B']['mean_label'] / ALPHA_MAIN:.1f}",
        "mon_test_n": mon["test_A"]["businesses"],
        "mon_15x_10k_share": pct(mon["power"]["10000"]["1.5"]["share_fired_within_a_year"], 0),
        "mon_15x_1k_share": pct(mon["power"]["1000"]["1.5"]["share_fired_within_a_year"], 0),
        "mon_shift_text": monitor_text(mon["shift_B"], story["stop_day"] - story["start_day"]),
        "mon_test_text": monitor_text(mon["test_A"], story["stop_day"] - story["start_day"]),
        "mon_null_1k": pct(mon["power"]["1000"]["1.0"]["share_fired_within_a_year"], 1),
        "mon_null_10k": pct(mon["power"]["10000"]["1.0"]["share_fired_within_a_year"], 1),
        "mon_null_100k": pct(mon["power"]["100000"]["1.0"]["share_fired_within_a_year"], 1),
        "mon_15x_1k": power_text(mon["power"]["1000"]["1.5"]), "mon_15x_10k": power_text(mon["power"]["10000"]["1.5"]),
        "mon_15x_100k": power_text(mon["power"]["100000"]["1.5"]),
        "mon_2x_10k": power_text(mon["power"]["10000"]["2.0"]), "mon_2x_100k": power_text(mon["power"]["100000"]["2.0"]),
    }


if __name__ == "__main__":
    sys.exit(main())
