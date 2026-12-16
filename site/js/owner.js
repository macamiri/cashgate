// The owner's view of one simulated week, built from the same story.json as the demo.
const $ = (id) => document.getElementById(id);
const usd = (v) => (v < 0 ? "-$" : "$") + Math.abs(v).toLocaleString("en-US", { maximumFractionDigits: 0 });
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const LONG = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

const [story, fleet] = await Promise.all([fetch("data/A0001/story.json").then((r) => r.json()),
  fetch("data/fleet.json").then((r) => r.json())]);
const { summary: S, daily: D, nights } = story;

// The first declined payment under the plain rule that cashgate avoided on its own: an autonomous hold
// (no owner ask) in the five days before, no ask that week, cashgate above the owner's floor that day,
// no owner draw in the 14 days before (the draw spares held money, so a decline right after one
// would show the simulator's assumption more than the guard), and a single decline with no retry from
// the day before, so the declined bill can be read off the day's bills in the engine's order.
const nightOf = (i) => nights.find((n) => n.day === D.day[i]);
const autoHold = (i) => i >= 0 && D.guard_let[i] !== null && D.guard_let[i] < 1 && nightOf(i)?.bound && !nightOf(i).asked;
const asked = (i) => i >= 0 && nightOf(i)?.asked;
const drawNear = (i) => [...Array(14).keys()].some((k) => (D.day[i] - 1 - k) % 30 === 15);
const hit = D.plain_declines.findIndex((v, i) => v > 0 && D.guard_declines[i] === 0 && D.bills[i].length
  && [...Array(6).keys()].some((k) => autoHold(i - k)) && ![...Array(6).keys()].some((k) => asked(i - k))
  && D.guard_operating[i] >= S.floor && !drawNear(i) && D.plain_declines[i - 1] === 0 && v === 1);
const holdIdx = [...Array(6).keys()].map((k) => hit - k).find(autoHold);
const start = Math.max(0, hit - 5);
const week = [...Array(7).keys()].map((k) => start + k);
const wd = (i) => D.day[i] % 7;
// Scheduled bills that day, in the engine's order (payroll, rent, vendor), and the one the plain rule
// declined: the first that exceeds the balance left after the 02:00 split and the bills before it.
const NAME = { payroll: "payroll", rent: "rent payment", vendor: "vendor bill" };
const due = D.bills[hit].filter((b) => b.what !== "card");
let left = D.plain_operating[hit - 1] - D.split[hit];
const bill = due.find((b) => { if (b.amount > left) return true; left -= b.amount; return false; }) || due[0];
const billName = NAME[bill.what] || "bill";
const dueTotal = due.reduce((a, b) => a + b.amount, 0);
const dueText = due.length > 1 ? `${due.map((b) => NAME[b.what] || "bill").join(" and ")} (${usd(dueTotal)})` : `${billName} of ${usd(bill.amount)}`;
const night = nights.find((n) => n.day === D.day[holdIdx]);
const held = D.split[holdIdx] * (1 - D.guard_let[holdIdx]);

$("o-title").innerHTML = `${usd(dueTotal)} of bills. <span>Due ${LONG[wd(hit)]}.</span>`;
$("o-lede").textContent = `A simulated ${S.industry} with ${S.buffer_days} days of cash runs a split rule that moves ${Math.round(S.split_share * 100)}% of every deposit to tax, profit and owner pay. `
  + `${LONG[wd(hit)]} brings the ${dueText}. Under the plain rule the ${billName} is declined and the owner moves ${usd(D.plain_borrow[hit])} back out of tax and profit by hand. Behind cashgate it clears, because money held on earlier nights is still in the account.`;

// The week grid.
const grid = $("o-week");
const cell = (html, cls = "") => { const d = document.createElement("div"); d.className = cls; d.innerHTML = html; grid.appendChild(d); };
cell("", "corner");
week.forEach((i) => cell(DAYS[wd(i)], "colhead"));
const row = (label, f) => { cell(label, "rowhead"); week.forEach((i) => cell(f(i))); };
row("deposits", (i) => `<span class="num">${usd(D.deposits[i])}</span>`);
row("bills due", (i) => D.bills[i].map((b) => `${b.what} <span class="num">${usd(b.amount)}</span>`).join("<br>") || "");
row("plain rule: split moved", (i) => `<span class="num">${usd(D.split[i])}</span>`);
row("plain rule: end of day balance", (i) => `<span class="num">${usd(D.plain_operating[i])}</span>`);
row("plain rule: outcome", (i) => D.plain_declines[i] ? `<span class="bad">declined</span><br>${usd(D.plain_borrow[i])} borrowed back`
  : (D.bills[i].length ? `<span class="ok">paid</span>` : ""));
row("cashgate: split moved", (i) => {
  const let_ = D.guard_let[i];
  if (let_ === null) return "";
  const moved = D.split[i] * let_ + D.guard_sweep[i];
  const h = D.split[i] * (1 - let_);
  return `<span class="num">${usd(moved)}</span>` + (h > 0.5 ? `<br><span class="hold">${usd(h)} held</span>` : "");
});
row("cashgate: end of day balance", (i) => `<span class="num">${usd(D.guard_operating[i])}</span>`);
row("cashgate: held, owed to targets", (i) => `<span class="num">${usd(D.guard_owed[i])}</span>`);
row("cashgate: outcome", (i) => (D.bills[i].length ? (D.guard_declines[i] ? `<span class="bad">declined</span>` : `<span class="ok">paid</span>`) : ""));

// The notice on the owner's phone.
$("o-phone").innerHTML = `
  <div class="app"><span>Banking app</span><span>${DAYS[wd(holdIdx)]} 02:00</span></div>
  <h3>We held ${usd(held)} of tonight's split</h3>
  <p>Your ${dueText} ${due.length > 1 ? "are" : "is"} due ${LONG[wd(hit)]}, and the forecast says the account could fall short before then. The held amount is owed to Tax, Profit and Owner Pay and goes out as soon as the forecast clears.</p>
  <div class="actions"><span class="primary">Why?</span><span>Release now</span></div>`;

const low = (b) => usd(S.floor + b * S.daily_spend);  // a bound in days of spending, as dollars
$("o-why").innerHTML = [
  `Your data passed every check that night, so the forecast could run.`,
  `If the whole split went out, the cautious forecast had your balance falling to about ${low(night.bound[0])} before the bill. The guard lets money go only while that forecast stays above ${low(S.lambda_hat)}, two days of spending below the ${usd(S.floor)} cushion you keep, because the forecast is already a cautious one. So it took the first option that stayed above: ${night.let === 0.5 ? `letting half through (${usd(D.split[holdIdx] * 0.5)})` : "holding the split"}, which kept the cautious forecast at about ${low(night.bound[night.let === 0.5 ? 1 : 2])}.`,
  `That level was tested on ${fleet.pools.calibration} other simulated businesses, which kept the average harm rate under ${S.alpha * 100}% with 90% confidence.`,
  `Nothing left your accounts: the held money stayed in the bill account and is recorded as owed.`,
  `Without the holds of the past weeks (the owed row above), the plain rule declined the ${billName} and ${usd(D.plain_borrow[hit])} came back out of tax and profit.`,
].map((x) => `<li>${x}</li>`).join("");
