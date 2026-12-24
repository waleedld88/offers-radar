import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
const src = readFileSync(new URL("../dashboard/logic.js", import.meta.url), "utf8");
const { payOf, savingOf, payForOrder, trustOf, voiceOf, foldShops, isStale, daysLeft, daysOf, daysText, waitDays } =
  await import("data:text/javascript;base64," + Buffer.from(src).toString("base64"));
const o = (x) => ({ offer_type: "percent", description_ar: "", ...x });
const dayCases = JSON.parse(readFileSync(new URL("./day_cases.json", import.meta.url), "utf8"));
for (const [text, want] of dayCases) assert.deepEqual(daysOf(o({ description_ar: text }))?.sort() ?? null, want, text);
const thu = Date.parse("2026-12-24T11:00:00Z");
assert.equal(waitDays(o({ description_ar: "بـ 16 ريال يوم الأحد" }), thu), 3);
assert.equal(waitDays(o({ description_ar: "خصم من الأحد إلى الخميس" }), thu), 0);
assert.equal(waitDays(o({ description_ar: "خصم يوم الخميس" }), Date.parse("2026-12-24T22:00:00Z")), 6);   // already Friday in Riyadh
assert.equal(daysText(o({ description_ar: "من السبت إلى الخميس" })), "السبت إلى الخميس");
const cases = [
  [{ discount_percent: 50, description_ar: "خصم 50% على جميع الكنب" }, null],
  [{ discount_percent: 33, price_after: 3.99, description_ar: "خصم 33% على بصل أحمر" }, 3.99],
  [{ offer_type: "bogo", price_after: 5, description_ar: "اطلب واحد والثاني بـ 5 ريال فقط." }, null],
  [{ offer_type: "combo", price_after: 5, description_ar: "اطلب بيتزا جراند وأضف بيتزا وسط بـ 5 ريال" }, null],
  [{ offer_type: "fixed_price", price_after: 5, description_ar: "مشروب صغير بـ 5 ريال" }, 5],
  [{ offer_type: "amount_off", discount_amount: 200, description_ar: "خصم 200 ريال على ساعة" }, null],
  [{ offer_type: "amount_off", discount_amount: 30, min_order: 60 }, 30],
  [{ discount_percent: 50, min_order: 100, max_discount: 20 }, 80],
  [{ offer_type: "free_item", price_after: 0, description_ar: "مشروب مجاني عند شراء وجبة" }, null],
  [{ offer_type: "free_item", price_after: 0, description_ar: "3 أشهر مجاناً من بريميوم" }, 0],
];
for (const [x, want] of cases) assert.equal(payOf(o(x)).pay, want, JSON.stringify(x));
assert.equal(payOf(o({ price_after: 61, description_ar: "بـ 61 ريال بدلاً من 300 ريال" })).from, false);
assert.equal(payOf(o({ price_after: 61, description_ar: "عطور من 61 ريال" })).from, true);
assert.deepEqual(savingOf(o({ price_before: 100, price_after: 60 })), { sar: 40, pct: 40 });
assert.equal(payForOrder(o({ discount_percent: 50, max_discount: 20 }), 100), 80);
assert.equal(payForOrder(o({ discount_percent: 50, min_order: 60 }), 40), null);
const src2 = (...u) => ({ sources: u.map((url) => ({ url })) });
assert.equal(trustOf(src2("https://www.burgerking.com.sa/ar/offers")), "official");
assert.equal(trustOf({ ...src2("https://foo.sa/x"), restaurant_website: "https://www.foo.sa" }), "official");
assert.equal(trustOf({ ...src2("https://instagram.com/p/1"), restaurant_website: "https://instagram.com/shop" }), "single");
assert.equal(trustOf(src2("https://t.me/a/1", "https://t.me/a/2")), "single");
assert.equal(trustOf(src2("https://t.me/a/1", "https://x.com/b/status/2")), "several");
assert.equal(voiceOf("https://t.me/s/chan/12"), "t.me/chan");
const now = Date.parse("2026-12-24T22:30:00Z");   // 01:30 on the 25th in Riyadh
assert.equal(daysLeft({ ends_on: "2026-12-25" }, now), 0);
assert.equal(isStale({ last_seen_at: "2026-11-01T00:00:00Z" }, now), true);
assert.equal(isStale({ last_seen_at: "2026-11-01T00:00:00Z", ends_on: "2027-01-01" }, now), false);
const f = foldShops(["أ", "أ", "أ", "ب", "أ"].map((restaurant_name) => ({ restaurant_name })));
assert.deepEqual(f.map((x) => x.more), [0, 2, 0]);
console.log("ok");
