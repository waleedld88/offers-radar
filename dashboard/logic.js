// Pure rules about offers (no page, no network), so tests can run them: node tests/logic.test.mjs
// Same price rules as pipeline/prices.py.

export const normAr = (s) => String(s || "").toLowerCase().replace(/[أإآ]/g, "ا").replace(/ة/g, "ه").replace(/ى/g, "ي")
  .replace(/[\u064B-\u0652\u0640]/g, "").replace(/\s+/g, " ").trim();

// «الثاني بـ 5 ريال», «أضف بيتزا بـ 5»: 5 is the price of the extra piece, not what you pay.
const ADDON = /(الثاني|الثانيه|الثالث|الثالثه|الحبه الثانيه)[^.،]{0,14} ب ?\d|(^| )و?(اضف|اضافه) [^.،]{0,40} ب ?\d|\d ?ريال (فقط )?عند شراء/;
const NEEDS_PURCHASE = /(^| )(و?عند|مع|اشتر|اشتري|اطلب|بشراء|شراء|علي كل|لكل)( |$)/;
const STARTS_AT = /(^| )(تبدا|يبدا|ابتداء|بدايه|بدءا|اسعار) ?(من|ب)|(?<!بدلا|بدل|عوضا|اكثر|اقل|اعلي|عن)(^| )من \d+([.,]\d+)? ?(ريال|ر\.س)/;
const num = (x) => (x == null || x === "" || Number.isNaN(Number(x)) ? null : Number(x));

/** What you really pay, only when the offer says so.
 *  pay: SAR or null (unknown) · from: it is the least you can pay, not a fixed price. */
export function payOf(o) {
  const text = normAr(o.description_ar), after = num(o.price_after), min = num(o.min_order);
  if (after != null && after > 0) {
    if (ADDON.test(text)) return { pay: null, from: false };
    return { pay: after, from: STARTS_AT.test(text) || /شهري/.test(text) };
  }
  if (o.offer_type === "free_item" && after === 0 && !NEEDS_PURCHASE.test(text)) return { pay: 0, from: false };
  if (min) {   // a discount on orders of at least `min`: you can't pay less than this
    const pct = num(o.discount_percent), amt = num(o.discount_amount), cap = num(o.max_discount);
    if (o.offer_type === "percent" && pct) return { pay: round(min - Math.min(min * pct / 100, cap ?? Infinity)), from: true };
    if (o.offer_type === "amount_off" && amt) return { pay: round(Math.max(min - amt, 0)), from: true };
  }
  return { pay: null, from: false };
}
const round = (x) => Math.round(x * 100) / 100;

/** Saving in SAR and percent from the shop's own before/after prices, or null. */
export function savingOf(o) {
  const before = num(o.price_before), { pay } = payOf(o);
  if (before == null || pay == null || pay <= 0 || before <= pay) return null;
  return { sar: round(before - pay), pct: Math.round((1 - pay / before) * 100) };
}

/** Pay for an order of `total` with this discount; null when the order is too small or the rule is unknown. */
export function payForOrder(o, total) {
  const pct = num(o.discount_percent), amt = num(o.discount_amount), cap = num(o.max_discount), min = num(o.min_order);
  if (!(total > 0) || (min && total < min)) return null;
  if (o.offer_type === "percent" && pct) return round(total - Math.min(total * pct / 100, cap ?? Infinity));
  if (o.offer_type === "amount_off" && amt) return round(Math.max(total - amt, 0));
  return null;
}

// ── can we trust it? ──
const SOCIAL = new Set(["instagram.com", "x.com", "twitter.com", "tiktok.com", "facebook.com", "t.me", "snapchat.com", "youtube.com",
  "linktr.ee", "wa.me", "linkin.bio", "bit.ly", "google.com", "maps.google.com", "goo.gl"]);
// Shops' own sites that our readers open (collectors/chain_sites.py, live_search.py).
const OFFICIAL = new Set(["burgerking.com.sa", "shawarmer.com", "kudu.com.sa", "dominos.sa", "muvicinemas.com", "maestropizza.com",
  "ksa.kfc.me", "baskinrobbins.com", "burgerfuel.com", "elixirbunn.com"]);
export const hostOf = (u) => { try { return new URL(u).hostname.toLowerCase().replace(/^(www|m)\./, ""); } catch { return ""; } };
/** Who is speaking: a site, or one account on a social network. */
export function voiceOf(url) {
  const h = hostOf(url);
  if (!SOCIAL.has(h)) return h;
  const p = new URL(url).pathname.split("/").filter((x) => x && x !== "s");
  const who = /^(p|reel|tv|i|status|video)$/i.test(p[0] || "") ? p.slice(0, 2).join("/") : p[0];
  return `${h}/${(who || "").toLowerCase()}`;
}
const DAY = 864e5;
export const daysLeft = (o, now = Date.now()) =>
  (o.ends_on ? Math.round((Date.parse(o.ends_on) - Date.parse(new Date(now + 3 * 36e5).toISOString().slice(0, 10))) / DAY) : null);
const unseenDays = (o, now) => (now - Date.parse(o.last_seen_at || o.first_seen_at)) / DAY;
/** No end date and nobody mentioned it for a month: most likely over. */
export const isStale = (o, now = Date.now()) => !o.ends_on && unseenDays(o, now) > 30;

/** official: read on the shop's own site · several: 2+ separate places say it · single: one place only. */
export function trustOf(o) {
  const urls = (o.sources || []).map((s) => s.url).filter((u) => /^https?:/i.test(u || ""));
  const site = hostOf(o.restaurant_website);
  if (urls.some((u) => { const h = hostOf(u); return OFFICIAL.has(h) || (site && !SOCIAL.has(site) && h === site); })) return "official";
  return new Set(urls.map(voiceOf)).size >= 2 ? "several" : "single";
}

// ── days of the week (same rules as pipeline/days.py) ──
export const WEEK = ["الأحد", "الإثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت"];   // 0 = Sunday
const NAMES = ["احد", "اثنين", "ثلاثاء", "اربعاء", "خميس", "جمعه", "سبت"];
const D = `(${NAMES.join("|")})(?![ء-ي])`;
const EXCEPT = new RegExp(`(عدا|باستثناء|ما ?عدا) (يوم |ايام |يومي )?ال${D}`);
const RANGE = new RegExp(`ال${D} ?(?:(?:الي|حتي|لغايه|-) ?(?:يوم )?ال|لل)${D}`, "g");
const UNTIL = new RegExp(`(حتي|لغايه|ينتهي|تنتهي|الي) (يوم )?ال${D}`, "g");
const ONE = new RegExp(`(?:(?:^| )[بلو]?(?:يوم|يومي|ايام|عرض|عروض|كل) ?ال|(?<=[ء-ي]) ?و ?ال)${D}`, "g");
/** Weekdays the offer is limited to (0 = Sunday), sorted from the first one; null = no such limit. */
export function daysOf(o) {
  let t = normAr(o.description_ar).replace(/الجمعه (البيضاء|السوداء|الصفراء)/g, " ");
  if (EXCEPT.test(t)) return null;
  const days = new Set();
  t = t.replace(RANGE, (_, a, b) => {
    const i = NAMES.indexOf(a), n = (NAMES.indexOf(b) - i + 7) % 7;
    for (let k = 0; k <= n; k++) days.add((i + k) % 7);
    return " ";
  }).replace(UNTIL, " ");
  for (const m of t.matchAll(ONE)) days.add(NAMES.indexOf(m[1]));
  return days.size && days.size < 7 ? [...days] : null;
}
export const weekday = (now = Date.now()) => new Date(now + 3 * 36e5).getUTCDay();   // in Riyadh
/** Days until it next runs: 0 = today (or no day limit). */
export function waitDays(o, now = Date.now()) {
  const days = daysOf(o), today = weekday(now);
  return days ? Math.min(...days.map((d) => (d - today + 7) % 7)) : 0;
}
/** "يوم الأحد", "الأحد والإثنين", "الأحد إلى الخميس" */
export function daysText(o) {
  const d = daysOf(o); if (!d) return "";
  const run = d.length > 2 && d.every((x, i) => !i || x === (d[i - 1] + 1) % 7);
  return d.length === 1 ? `يوم ${WEEK[d[0]]}` : run ? `${WEEK[d[0]]} إلى ${WEEK[d.at(-1)]}` : d.map((x) => WEEK[x]).join(" و");
}

// ── order ──
export const SORTS = {
  best: (a, b) => score(b) - score(a),
  cheap: (a, b) => (payOf(a).pay ?? Infinity) - (payOf(b).pay ?? Infinity) || score(b) - score(a),
  ending: (a, b) => (daysLeft(a) ?? 1e6) - (daysLeft(b) ?? 1e6),
  saving: (a, b) => (savingOf(b)?.pct ?? -1) - (savingOf(a)?.pct ?? -1) || score(b) - score(a),
  newest: (a, b) => Date.parse(b.first_seen_at) - Date.parse(a.first_seen_at),
};
/** "الأفضل": a clear price, a real saving, a source we can stand behind, fresh. */
export function score(o, now = Date.now()) {
  const s = savingOf(o), t = trustOf(o), { pay } = payOf(o);
  return (pay != null ? 25 : 0) + (s ? Math.min(s.pct, 70) * 0.5 : Math.min(num(o.discount_percent) || 0, 60) * 0.25)
    + (t === "official" ? 18 : t === "several" ? 12 : 0) + (o.ends_on ? 6 : 0) + (o.is_favorite ? 30 : 0)
    + (["restaurants", "cafes", "delivery"].includes(o.category || "restaurants") ? 10 : 0)
    + Math.max(0, 10 - (now - Date.parse(o.first_seen_at)) / DAY);
}

/** One shop with 40 products must not fill the page: its first `max` stay, the rest are counted on the last one. */
export function foldShops(list, max = 2, keyOf = (o) => normAr(o.restaurant_name)) {
  const seen = new Map(), out = [];
  for (const o of list) {
    const k = keyOf(o);
    if (!k || /غير معروف|^مطعم$/.test(k)) { out.push({ o, more: 0 }); continue; }
    const g = seen.get(k) || { n: 0, last: null };
    if (g.n < max) { g.last = { o, more: 0 }; out.push(g.last); } else g.last.more++;
    g.n++; seen.set(k, g);
  }
  return out;
}
