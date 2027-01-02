/* SendRate transfer cost model. One place that turns a quote into "what the recipient gets".
   Rule: an unknown cost is never treated as zero. It makes the result incomplete instead. */
(function (root) {
  "use strict";

  function num(v) { return typeof v === "number" && isFinite(v); }
  function known(v) { return num(v) && v >= 0; }
  function round(v) { return Math.round(v * 100) / 100; }

  /*
   * q.amount            what the sender wants to send, in sending currency
   * q.rate              provider's exchange rate (standard rate)
   * q.fee               transfer fee, or null when the provider does not publish it
   * q.feeOnTop          true when the fee is added to the amount instead of taken from it
   * q.feeIsMaximum      true when the published fee is an upper limit
   * q.surcharge         payment-method surcharge, or null when it applies but is not known (default 0)
   * q.discount          first-transfer fee discount, limited to the fee (default 0)
   * q.promoRate         promotional rate, with q.promoLimit = amount it applies to (optional)
   * q.recipientFee      fee taken from the recipient's money, in receiving currency (default 0)
   * q.referenceRate     market reference, only used to express the exchange-rate margin
   */
  function compute(q) {
    if (!q || !num(q.amount) || q.amount <= 0 || !num(q.rate) || q.rate <= 0) return null;
    var unknown = [];
    function part(key, label, fallback) {
      var v = q[key];
      if (v === undefined) v = fallback;
      if (known(v)) return v;
      unknown.push(label);
      return null;
    }
    var fee = part("fee", "transfer fee", null);
    var surcharge = part("surcharge", "payment-method surcharge", 0);
    var recipientFee = part("recipientFee", "recipient fee", 0);
    var discount = known(q.discount) ? q.discount : 0;
    var cost = (fee === null ? 0 : Math.max(0, fee - discount)) + (surcharge || 0);
    var converted = q.feeOnTop ? q.amount : q.amount - cost;
    var out = {
      complete: unknown.length === 0, unknown: unknown, feeIsMaximum: !!q.feeIsMaximum,
      fee: fee === null ? null : round(Math.max(0, fee - discount)), surcharge: surcharge,
      totalPaid: unknown.length ? null : round(q.feeOnTop ? q.amount + cost : q.amount),
      payout: null, payoutBeforeFees: null, effectiveRate: null, marginPercent: null, totalCostPercent: null
    };
    function convert(a) {
      if (!num(q.promoRate) || q.promoRate <= 0) return a * q.rate;
      var limit = known(q.promoLimit) ? Math.min(a, q.promoLimit) : a;
      return limit * q.promoRate + (a - limit) * q.rate;
    }
    out.payoutBeforeFees = round(convert(q.amount));
    if (num(q.referenceRate) && q.referenceRate > 0) out.marginPercent = (1 - q.rate / q.referenceRate) * 100;
    if (unknown.length) return out;
    if (converted <= 0) { out.payout = 0; return out; }
    out.payout = round(Math.max(0, convert(converted) - recipientFee));
    out.effectiveRate = out.payout / out.totalPaid;
    if (num(q.referenceRate) && q.referenceRate > 0) out.totalCostPercent = (1 - out.effectiveRate / q.referenceRate) * 100;
    return out;
  }

  /* Complete results first by payout; incomplete ones after them, never mixed in. */
  function rank(list) {
    return list.slice().sort(function (a, b) {
      if (a.complete !== b.complete) return a.complete ? -1 : 1;
      return a.complete ? b.payout - a.payout : b.payoutBeforeFees - a.payoutBeforeFees;
    });
  }

  /* Amount to send so the recipient gets about `target`. feeAt(amount) may return null. */
  function amountFor(target, rate, feeAt) {
    if (!num(target) || target <= 0 || !num(rate) || rate <= 0) return null;
    var base = target / rate, amount = base;
    for (var i = 0; i < 8; i++) {
      var fee = feeAt ? feeAt(amount) : 0;
      if (!known(fee)) return null;
      amount = base + fee;
    }
    return Math.ceil(amount * 100 - 1e-7) / 100;
  }

  var api = { compute: compute, rank: rank, amountFor: amountFor };
  root.SRCost = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
