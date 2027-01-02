import { createRequire } from "node:module";
import assert from "node:assert/strict";
const C = createRequire(import.meta.url)("../web/cost-model.js");
let n = 0;
const t = (name, fn) => { fn(); n++; console.log("PASS " + name); };
const q = (o) => C.compute({ amount: 1000, rate: 40, ...o });

t("fee is taken from the amount before conversion", () => assert.equal(q({ fee: 15 }).payout, 39400));
t("unknown fee is never zero", () => {
  for (const fee of [null, undefined, NaN, -1, "0"]) {
    const r = q({ fee });
    assert.equal(r.payout, null); assert.equal(r.complete, false); assert.equal(r.totalPaid, null);
    assert.deepEqual(r.unknown, ["transfer fee"]); assert.equal(r.payoutBeforeFees, 40000);
  }
});
t("a real zero fee is complete", () => assert.deepEqual([q({ fee: 0 }).payout, q({ fee: 0 }).complete], [40000, true]));
t("fee on top keeps the converted amount and raises the total paid", () => {
  const r = q({ fee: 15, feeOnTop: true });
  assert.deepEqual([r.payout, r.totalPaid], [40000, 1015]);
  assert.ok(r.effectiveRate < 40);
});
t("payment surcharge, including an unknown one", () => {
  assert.equal(q({ fee: 10, surcharge: 20 }).payout, 38800);
  assert.deepEqual(q({ fee: 10, surcharge: null }).unknown, ["payment-method surcharge"]);
});
t("recipient-side fee", () => assert.equal(q({ fee: 0, recipientFee: 250 }).payout, 39750));
t("first-transfer discount cannot make a fee negative", () => assert.equal(q({ fee: 10, discount: 50 }).payout, 40000));
t("promotional rate applies only up to its limit", () => assert.equal(q({ fee: 0, promoRate: 42, promoLimit: 500 }).payout, 41000));
t("exchange-rate margin and total cost", () => {
  const r = q({ fee: 10, referenceRate: 41 });
  assert.ok(Math.abs(r.marginPercent - 2.439) < 0.001); assert.ok(r.totalCostPercent > r.marginPercent);
});
t("fee above the amount pays out nothing", () => assert.equal(q({ fee: 1200 }).payout, 0));
t("invalid input", () => { assert.equal(C.compute({ amount: 0, rate: 1, fee: 0 }), null); assert.equal(C.compute({ amount: 1, rate: 0, fee: 0 }), null); });
t("ranking keeps incomplete results last", () => {
  const r = C.rank([q({ fee: null, rate: 99 }), q({ fee: 5 }), q({ fee: 1 })]);
  assert.deepEqual(r.map((x) => x.payout), [39960, 39800, null]);
});
t("target amount round trip with fee bands", () => {
  const fee = (a) => (a <= 500 ? 5 : 20);
  const a = C.amountFor(40000, 40, fee);
  assert.equal(a, 1020); assert.equal(C.compute({ amount: a, rate: 40, fee: fee(a) }).payout, 40000);
  assert.equal(C.amountFor(40000, 40, () => null), null);
});
console.log(n + " cost model tests passed");
