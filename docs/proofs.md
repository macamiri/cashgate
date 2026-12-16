# Proofs

## 1. Adaptive conformal inference with delayed feedback

**Setting.** Decisions are indexed t = 1, 2, .... At decision t the forecaster reports a lower bound L_t(α_t) for the realised margin Y_t, where α_t is the working miscoverage level. The miss indicator is err_t = 1{Y_t < L_t(α_t)}. Gibbs and Candès (2021, Section 4.1) set the quantile to −∞ below 0 and +∞ above 1; written for the lower bound, L_t(a) = −∞ for a < 0 and L_t(a) = +∞ for a > 1. So err_t = 0 whenever α_t < 0, and err_t = 1 whenever α_t > 1. The proof uses only this. The code also sends the endpoints a = 0 and a = 1 to −∞ and +∞, which changes nothing below.

The outcome Y_t is observed only D decisions later. The update is

  α_{t+1} = α_t                                for t ≤ D,
  α_{t+1} = α_t + γ (α − err_{t−D})            for t > D,

with target α ∈ (0, 1), step size γ > 0, and α_1 ∈ [0, 1]. With D = 0 this is equation (2) of Gibbs and Candès.

**Lemma 1.** For every t, −(D+1) γ (1 − α) ≤ α_t ≤ 1 + (D+1) γ α.

*Proof.* Each update changes α by either +γα (when the error used is 0) or −γ(1 − α) (when it is 1).

Upper bound. Suppose, for contradiction, that some α_t exceeds U = 1 + (D+1)γα, and let t+1 be the first index with α_{t+1} > U.
- Since α_1 ≤ 1 < U, we have t ≥ 1 and α_t ≤ U < α_{t+1}. So the update at t was an increase. That needs t > D and err_{t−D} = 0.
- Every update raises α by at most γα. Going back k steps from t+1 therefore gives, for k = 0, ..., D:

    α_{t−k} ≥ α_{t+1} − (k+1)γα > 1 + (D−k)γα ≥ 1.

- With k = D this gives α_{t−D} > 1. Because t − D ≥ 1, the convention then forces err_{t−D} = 1, which contradicts err_{t−D} = 0.

Lower bound. The argument is symmetric. Use the lower level −(D+1)γ(1 − α), the per-step decrease bound γ(1 − α), and the convention err = 0 when α < 0. ∎

**Proposition 1 (long-run coverage under delay).** For every sequence of outcomes and every T ≥ 1,

  | (1/T) Σ_{s=1}^{T} err_s − α |  ≤  ( max{α_1, 1 − α_1} + (D+1) γ ) / (γ T).

*Proof.* Unroll the recursion up to index T + D + 1. The updates at t = D+1, ..., T+D use err_1, ..., err_T, so

  α_{T+D+1} = α_1 + γ Σ_{s=1}^{T} (α − err_s).

Hence

  (1/T) Σ_{s=1}^{T} err_s − α = (α_1 − α_{T+D+1}) / (γT).

By Lemma 1, α_{T+D+1} lies in [−(D+1)γ(1−α), 1 + (D+1)γα]. So α_1 − α_{T+D+1} lies between −(1 − α_1) − (D+1)γα and α_1 + (D+1)γ(1−α). Its absolute value is therefore at most max{α_1, 1 − α_1} + (D+1)γ. ∎

**Remarks.**
1. With D = 0 the bound is exactly Proposition 4.1 of Gibbs and Candès (2021, eq. 5). The delay costs an extra D γ / (γ T) = D / T.
2. The guarantee is pathwise and holds for every finite T; it becomes informative only over long horizons. It says nothing about any single decision. The guard uses the quantile tracker of Section 1b; ACI appears only in the calibration study. Neither result, nor the certificate of Section 2, says anything about a single decision.
3. The numbers. In one business-year there are about T = 240 decisions, and here D = 14. With α = α_1 = 0.1, that gives a bound of 0.14 at γ = 0.05, against an empirical gap that is much smaller (see `reports/calibration.md`). The bound is loose by design because it holds for every possible sequence.
4. Checked numerically in `tests/test_conformal.py`. The test drives ACI with adversarial sequences and asserts the bound for D ∈ {0, 1, 14} and γ ∈ {0.01, 0.05, 0.2}, and the Lemma 1 interval for D ∈ {0, 14} at γ = 0.05.

## 1b. Quantile tracking with delayed feedback (the version the guard uses)

ACI moves the quantile level. When a realised margin falls below every simulated path, the level can only fall. Once it passes zero, the bound is minus infinity. In the simulation this happened for a minority of businesses whose forecasts were too narrow in the tails. So the guard asked the owner on most nights. The guard therefore uses the additive form from Angelopoulos, Candès and Tibshirani (2023, arXiv:2307.16895, eq. 7). There, ACI is a special case (their Section 2.1).

**Setting.** The bound is L_t = Q_τ(samples_t) − q_t. The score is s_t = Q_τ(samples_t) − Y_t, and err_t = 1{s_t > q_t} = 1{Y_t < L_t}. The update is q_{t+1} = q_t for t ≤ D and q_{t+1} = q_t + η (err_{t−D} − τ) for t > D, with target miss rate τ ∈ (0, 1), η > 0 and q_1 = 0. (τ is written α in Section 1; here α is kept for the harm limit of Section 2.)

**Lemma 2.** If every score lies in [−b, b], then −b − (D+1)ητ ≤ q_t ≤ b + (D+1)η(1−τ) for every t.

*Proof.*
- Each update changes q by +η(1−τ) (an error of 1) or by −ητ (an error of 0).
- If q_t > b, then s_t ≤ b < q_t, so err_t = 0.
- Let t+1 be the first index with q_{t+1} > U = b + (D+1)η(1−τ). Then q_1 = 0 ≤ U gives t ≥ 1. The step at t was an increase, so t > D and err_{t−D} = 1.
- Going back k ≤ D steps, q_{t−k} ≥ q_{t+1} − (k+1)η(1−τ) > b + (D−k)η(1−τ) ≥ b.
- So q_{t−D} > b and err_{t−D} = 0. That is a contradiction.
- The lower bound follows in the same way, using q_t < −b ⇒ err_t = 1. ∎

**Proposition 2.** Under Lemma 2's condition, for every score sequence and every T ≥ 1,

  | (1/T) Σ_{s=1}^{T} err_s − τ | ≤ ( b + (D+1) η ) / (η T).

*Proof.*
- Unrolling gives q_{T+D+1} = η Σ_{s=1}^{T} (err_s − τ).
- So |mean err − τ| = |q_{T+D+1}| / (ηT).
- By Lemma 2, |q_{T+D+1}| ≤ b + (D+1)η·max(τ, 1−τ) ≤ b + (D+1)η. ∎

With D = 0 this is their Proposition 1, (b + η)/(ηT). The bound is pathwise, and like ACI it says nothing about a single decision. `tests/test_conformal.py` checks the bound and the Lemma 2 interval against adversarial score sequences for D ∈ {0, 1, 14} and η ∈ {0.02, 0.1, 0.5}.

## 2. Risk certification with Learn-then-Test

**Setting.** Calibration businesses B_1, ..., B_n are i.i.d. draws from a population, which is the assumption of Angelopoulos et al. (2021, Section 1.1). For a threshold λ on the grid λ_1 > λ_2 > ... > λ_N, ordered from most to least cautious and fixed before seeing data, each business has a loss ℓ_i(λ) ∈ [0, 1]: the share of the nights on which the guard moved money on its own that were harmful (Section 3 defines harm and the risk unit). The population risk is R(λ) = E[ℓ(λ)].

**Procedure.**
1. Compute R̂_j = (1/n) Σ_i ℓ_i(λ_j).
2. For each null H_j : R(λ_j) > α, compute the Hoeffding Bentkus p-value

     p_j = min( exp{−n h_1(R̂_j ∧ α, α)}, e · P(Bin(n, α) ≤ ⌈n R̂_j⌉) ),  where h_1(a, b) = a log(a/b) + (1−a) log((1−a)/(1−b)).

   This is Angelopoulos et al. 2021, Proposition 1, eq. (1), which builds on Bates et al. 2021, Propositions 3 and 4.
3. Walk j = 1, 2, ... and certify λ_j while p_j ≤ δ. Stop at the first p_j > δ. This is fixed sequence testing, their Algorithm 1 with a single start.
4. Pick λ̂ from the certified set, as the one with the smallest cost of safety.

**Guarantee.**
- Fixed sequence testing controls the family-wise error rate at δ (Angelopoulos et al. 2021, Proposition 3).
- The HB p-values are valid for losses bounded in [0, 1] (Proposition 1, introduced for "the bounded case where L(T(X), Y) ∈ [0, 1]").
- So by their Theorem 1, P( sup over certified λ of R(λ) ≤ α ) ≥ 1 − δ.
- The guarantee holds for any rule that picks λ̂ from the certified set, including the cost-minimising one.

**What the guarantee covers.** It concerns a new business drawn from the same population as the calibration businesses. Two consequences:
- It is marginal over businesses. It says nothing about a particular business, and nothing about a particular day.
- On simulated data, the "population" is the simulator. That is why this project presents LTT as a validated procedure, never as a measured harm rate.

The procedure is checked two ways:
- On a toy world whose risk curve is computed to high precision by Monte Carlo, the certified λ̂ exceeds α in at most δ of repeated calibration draws. The naive rule ("the most permissive λ whose empirical risk is ≤ α") exceeds it far more often. See `scripts/ltt_toy.py` and `tests/test_ltt.py`.
- Feasibility is stated up front. With n = 600, α = 0.02 and δ = 0.1, integer counts certify up to 5 harmful out of 600. Per-business losses are fractions, so the exact limit is the continuous crossing point, 0.90% (`ltt.max_certifiable_risk`); at the headline α = 0.5% it is 0.031%.

**Held out check.** The certified λ̂ depends only on the calibration businesses. A separate pool of n_test businesses, drawn from the same population and independent of them, gives losses that, given λ̂, are i.i.d. in [0, 1] with mean R(λ̂). The 95% upper confidence bound sup{R : g_HB(R̂_test; R) ≥ 0.05}, with g_HB the Hoeffding–Bentkus tail bound, is then valid for R(λ̂) (Bates et al. 2021, Propositions 2, 3 and 4 and eq. (7); `ltt.hb_upper_bound`). It checks the certificate from outside and plays no part in it. The test pool size, 2,000, was fixed before the run, so that the bound could fall below 0.5% if the held-out harm rate was at most about 0.18%. It was not the first look at this pool: the first 400 of these businesses had been scored before, under an earlier harm label, with a bound above the limit, and the pool was enlarged after that look. Counting both looks, a Bonferroni bound at level 97.5% on all 2,000 keeps 95% overall: the first look, at 95% on a label that is never below the current one, did not clear the limit, so it would not have cleared it at 97.5% either, and the union bound covers both, and the 1,600 businesses never looked at before give a second, clean bound; `reports/certify.md` reports both.

## 3. What counts as harm

**Definition (one-step harm).** Fix a decision night d on which the guard moved m > 0 cents to the targets (the split it let through plus any catch-up it swept). Let t be the first day in [d, d+H) on which a scheduled payment was declined. Form the counterfactual run: it starts from the actual state at the start of day d, night d moves nothing, and on every later night the guard's outputs (the share of the split let through and the catch-up requested) are the recorded ones. The rule engine applies its own caps, debit order, borrow-backs and owner draw in both runs. The decision is harmful if t exists and the counterfactual run has no declined scheduled payment on day t.

This is a one-step deviation from the logged run. It judges one night at a time: if two moves together caused a decline that neither causes alone, both nights are harmless under this definition, so the certificate does not bound harm caused jointly by several moves. The comparison is between this night's action and full deferral, with the guard's later outputs fixed.

**Identification.** Both runs share every deposit and every debit, under three conditions:
1. Deposits and bills do not respond to the guard.
2. The owner does not react.
3. The rule engine is known.

Under these conditions the counterfactual is a deterministic function of the logged flows, the state at the start of night d and the recorded outputs. The code computes it exactly, for every decision of every threshold, by replaying the engine from a copy of that state (`policysim.replay_harm`). So the label is the definition itself, with no bound or approximation in between, and Learn-then-Test certifies the risk of exactly this loss. A whole policy at another threshold is evaluated the same way, by replaying it in full from the logged flows; that is what `scripts/certify.py` does, and what shadow mode would do on real logs. In the sensitivity run where the owner draw also takes held money (`engine.DRAW_SPARES_HELD = False`), both runs use that engine.

Two checks in `tests/test_harm.py`:
- Replaying from a night's saved state with nothing changed reproduces the actual run exactly (balances, declines and amounts owed), so the saved state and the recorded outputs carry everything the engine uses.
- On a sample of decisions, the label equals a separate replay of the whole year (same engine, so it checks that the saved state is complete) from day 0 with that night's move undone. The sample contains both harmful and harmless nights, so a label stuck at either value fails.

**Risk unit.** A business's loss is harmful transfers divided by nights on which the guard moved money on its own. Nights when it paused (G1 failed) or asked the owner do not enter the denominator. So caution earned by asking cannot dilute the measured risk. Asking is reported separately, as a cost.

## 4. The online harm monitor

**Statement.** Let X_1, X_2, ... ∈ [0, 1] be outcomes in the order they are revealed, and F_{s−1} the information in X_1, ..., X_{s−1}. For a grid of bets 0 < κ_g < 1/α, g = 1, ..., G, fixed in advance, let K_t = (1/G) Σ_g Π_{s≤t} (1 + κ_g (X_s − α)). If E[X_s | F_{s−1}] ≤ α for every s, then P(sup_t K_t ≥ 1/δ_mon) ≤ δ_mon.

*Proof.* Each factor is at least 1 − κ_g α > 0. Its conditional mean is 1 + κ_g (E[X_s | F_{s−1}] − α) ≤ 1, so each product is a nonnegative supermartingale with initial value 1, and so is their average. Ville's inequality gives the bound. The construction is the capital process of Waudby-Smith and Ramdas (2024; arXiv:2010.09686v7, Section 4, eq. (23)). Their Proposition 2 gives the martingale property when the conditional mean equals the tested value; the supermartingale form used here, with nonnegative bets and conditional mean at most α, is the direct computation above (it is also the "≤ 0" clause of their Proposition 3 with Z_s = X_s − α). Averaging constant bets over a grid is their Appendix B.6 (grid Kelly betting). ∎

**Which outcomes.** Harm labels of one business's nights cluster: every harmful night before a declined payment points to the same decline. Given its neighbour was harmful, a night is far more likely to be harmful, so E[X_s | F_{s−1}] ≤ α fails for labels of individual nights even when the average rate is below α. `tests/test_monitor.py` shows the effect: with harm just under the limit on average, fed night by night, the test alarms in about a third of runs against a nominal 5%.

The monitor therefore uses one outcome per business. Before any data, each business is assigned, by its index, to one 30-day period of the year. Its outcome is its share of harmful moves in that period (0 if it moved no money then, as in the certified loss), revealed 14 days after the period ends. Businesses are drawn independently, so given the earlier outcomes (all from other businesses) a business's outcome has mean equal to the population mean for its period. The condition holds whenever, for every period, the mean per-business harm share is at most α. The order of arrival is fixed by the assignment, never by the outcomes. Outcomes revealed on the same day are fed as one batch in business order; the product does not depend on the order inside a batch, and Ville's inequality holds on the batch ends, which are a subsequence of the process. In the same test, fed one outcome per business in 11 batches, the monitor alarmed in under 1% of runs.

**Over the years.** Each business gives one outcome a year. Year y uses a fresh monitor at level δ_y = 6δ_mon / (π² y²); since Σ_y 1/y² = π²/6, the chance of any false alarm over all years is at most δ_mon by the union bound. The scored year of the simulation is year 1.

**What it does not cover.**
- The null concerns each period's mean per-business harm share. The certificate concerns each business's harm share over the year. The two are different averages and need not agree: a business that moves money on few nights in its period gets a coarse share (0 or a large fraction), and harm concentrated in some months counts differently. `reports/monitor.md` reports both for each simulated fleet (columns "mean period label" and "harm rate per business"); its power table uses the same scale, the mean period label. An alarm is therefore evidence that the period quantity exceeds α, which is itself a harm rate, and only indirect evidence about the certified one.
- Businesses are assumed independent. A shock that hits many businesses at once raises their harm together; the null then fails, and the monitor is meant to catch that.
- One outcome per business a year is a small sample when few businesses use the guard. `reports/monitor.md` gives the detection delay by fleet size.
