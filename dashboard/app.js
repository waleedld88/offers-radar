import { createClient } from "https://esm.sh/@supabase/supabase-js@2";

const CFG = window.RADAR_CONFIG || {};
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
// Static SVG icons from the sprite in index.html (never user data).
const ic = (name) => `<svg class="i" aria-hidden="true"><use href="#i-${name}"/></svg>`;
const money = (x) => (x == null ? "" : Number(x).toLocaleString("en-US", { maximumFractionDigits: 2 }));

if (!CFG.supabaseUrl || !CFG.supabaseAnonKey) {
  document.querySelector("main").innerHTML =
    '<div class="empty"><b>الإعداد ناقص</b>شغّل scripts/build_dashboard.py عشان ينكتب ملف config.js</div>';
  throw new Error("missing config.js");
}
const sb = createClient(CFG.supabaseUrl, CFG.supabaseAnonKey);

// Visitor counts (PostHog, EU servers). Cookieless: nothing is stored on the visitor's device and no
// one is identified, so it needs no consent banner. If it fails to load, the page carries on.
if (CFG.posthogKey) {
  import("https://esm.sh/posthog-js@1").then(({ default: ph }) => ph.init(CFG.posthogKey, {
    api_host: "https://eu.i.posthog.com", ui_host: "https://eu.posthog.com",
    cookieless_mode: "always", person_profiles: "identified_only",
    autocapture: false, capture_pageview: true, capture_pageleave: true,
    disable_session_recording: true, disable_surveys: true, advanced_disable_decide: false,
  })).catch(() => {});
}

// A one-time note on what we store (shown once; remembered on this device only).
if (!localStorage.getItem("privacy_seen")) {
  const n = document.querySelector("#privacyNote");
  if (n) {
    n.hidden = false;
    n.querySelector("button").addEventListener("click", () => { localStorage.setItem("privacy_seen", "1"); n.hidden = true; });
  }
}

const FOODS = [
  ["بيتزا", "🍕"], ["برقر", "🍔"], ["لحم", "🥩"], ["شاورما", "🌯"], ["بروستد", "🍗"], ["قهوة", "☕"],
  ["حلويات", "🍩"], ["سوشي", "🍣"], ["مندي", "🍚"], ["فطور", "🥞"], ["آيس كريم", "🍦"],
];
// What an offer is for: same ids and words as pipeline/categories.py.
const CATS = [
  ["restaurants", "مطاعم", "🍽️", ["مطعم", "مطاعم", "اكل", "وجبه", "وجبات"]],
  ["cafes", "كافيهات وحلا", "☕", ["كافيه", "كافيهات", "كوفي", "قهوه", "حلا", "حلويات", "مخبز", "مخابز", "كيك", "دونات"]],
  ["delivery", "تطبيقات التوصيل", "🛵", ["توصيل", "جاهز", "هنقرستيشن", "كيتا", "مرسول", "تويو", "ذا شفز"]],
  ["groceries", "سوبرماركت وأسواق", "🛒", ["سوبرماركت", "هايبر", "اسواق", "سوق", "بقاله", "مقاضي", "تموينات", "بنده", "العثيم", "الدانوب", "كارفور", "التميمي", "لولو", "نستو"]],
  ["cinema", "سينما وأفلام", "🎬", ["سينما", "سينمات", "فيلم", "افلام", "فلم", "موفي", "فوكس", "ڤوكس", "امباير", "تذاكر سينما", "cinema", "movie", "movies", "film"]],
  ["streaming", "مسلسلات واشتراكات", "📺", ["مسلسل", "مسلسلات", "اشتراك", "اشتراكات", "نتفلكس", "شاهد", "ستارزبلاي", "ديزني", "يوتيوب", "سبوتيفاي", "netflix", "shahid", "spotify"]],
  ["events", "فعاليات وترفيه", "🎟️", ["فعاليه", "فعاليات", "حفله", "حفلات", "مهرجان", "موسم الرياض", "ملاهي", "ترفيه", "تذاكر", "مسرحيه", "معرض", "بوليفارد", "events"]],
  ["electronics", "جوالات وإلكترونيات", "📱", ["جوال", "جوالات", "ايفون", "سامسونج", "لابتوب", "الكترونيات", "شاشه", "سماعه", "سماعات", "بلايستيشن", "جرير", "اكسترا", "iphone", "laptop"]],
  ["fashion", "أزياء وعطور وتجميل", "👗", ["ملابس", "ازياء", "موضه", "عطر", "عطور", "تجميل", "مكياج", "احذيه", "ساعات", "شنط", "عبايات"]],
  ["home", "بيت وأثاث", "🛋️", ["اثاث", "مفروشات", "اواني", "اجهزه منزليه", "سجاد", "مطبخ", "ديكور"]],
  ["travel", "سفر وفنادق", "✈️", ["سفر", "طيران", "فندق", "فنادق", "منتجع", "رحلات", "تذاكر طيران", "حجز"]],
  ["telecom", "اتصالات وإنترنت", "📶", ["باقه", "باقات", "انترنت", "شريحه", "stc", "موبايلي", "زين", "سلام"]],
  ["cars", "سيارات وخدمات", "🚗", ["سياره", "سيارات", "كفرات", "صيانه سيارات", "زيت", "غسيل سيارات"]],
  ["health", "صحة ولياقة", "💪", ["نادي", "اندية", "جيم", "لياقه", "عياده", "عيادات", "بصريات", "اسنان", "صيدليه"]],
  ["kids", "أطفال وألعاب", "🧸", ["اطفال", "العاب اطفال", "العاب", "دمى", "قرطاسيه"]],
  ["other", "أخرى", "🏷️", []],
];
const CAT = Object.fromEntries(CATS.map(([id, label, emoji]) => [id, { label, emoji }]));
const FOOD_CATS = new Set(["restaurants", "cafes", "delivery"]);
const catOf = (o) => o.category || "restaurants";
// «افلام», «سوبرماركت»: a whole category, so search by its words (never as one shop's name)
const isCategoryWord = (q) => { const k = normAr(q); return CATS.some(([, l, , w]) => normAr(l) === k || w.some((x) => normAr(x) === k && !NAMES.has(k))); };
const NAMES = new Set(["جاهز", "هنقرستيشن", "كيتا", "مرسول", "تويو", "ذا شفز", "بنده", "العثيم", "الدانوب", "كارفور", "التميمي", "لولو", "نستو",
  "موفي", "فوكس", "ڤوكس", "امباير", "نتفلكس", "شاهد", "ستارزبلاي", "ديزني", "يوتيوب", "سبوتيفاي", "netflix", "shahid", "spotify", "موسم الرياض",
  "بوليفارد", "ايفون", "سامسونج", "بلايستيشن", "جرير", "اكسترا", "iphone", "stc", "موبايلي", "زين", "سلام"]);   // same as pipeline/categories.py
const wordCategory = (q) => { const k = normAr(q); return NAMES.has(k) ? undefined : (k && CATS.find(([, l, , w]) => normAr(l) === k || w.some((x) => normAr(x) === k)) || [])[0]; };
const CARDS = { alrajhi: "الراجحي", snb: "الأهلي", riyad_bank: "بنك الرياض", sab: "ساب", anb: "العربي",
  bsf: "الفرنسي BSF", meem: "ميم", enbd: "الإمارات دبي الوطني", fab: "أبوظبي الأول", barq: "برق",
  alinma: "الإنماء", albilad: "البلاد", stc_bank: "STC Bank", urpay: "urpay", mokafaa: "مكافأة",
  qitaf: "قطاف", tamara: "تمارا", tabby: "تابي", mada: "مدى", visa: "فيزا", mastercard: "ماستركارد", apple_pay: "Apple Pay" };
const PLATFORM = { google_news: "أخبار", google_alerts: "تنبيهات قوقل", web_search: "ويب", instagram: "انستقرام",
  tiktok: "تيك توك", x: "إكس", telegram: "تيليقرام", snapchat: "سناب", manual: "يدوي", other: "أخرى" };
const CITY = { riyadh: "الرياض", tabuk: "تبوك" };

const ALL_BUDGET = 100000;
const state = {
  budget: null,
  query: "", city: "", near: null, onlyFav: false, cat: "",
  owner: false, settings: {}, offers: [], unclear: [],
  pulling: false,   // a search is running now: an empty list means "not yet", not "nothing"
};

// ───────────────────────── helpers ─────────────────────────
function toast(msg) {
  const t = $("#toast");
  t.textContent = msg; t.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(() => (t.hidden = true), 2600);
}
const normAr = (s) => String(s || "").toLowerCase().replace(/[أإآ]/g, "ا").replace(/ة/g, "ه").replace(/ى/g, "ي")
  .replace(/[\u064B-\u0652\u0640]/g, "").replace(/\s+/g, " ").trim();
function debounce(fn, ms) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; }
function ago(iso) {
  const m = Math.round((Date.now() - new Date(iso)) / 60000);
  if (m < 1) return "الحين"; if (m < 60) return `قبل ${m} دقيقة`;
  const h = Math.round(m / 60); if (h < 24) return `قبل ${h} ساعة`;
  return `قبل ${Math.round(h / 24)} يوم`;
}
function openSheet(id) { const d = $(id); if (!d.open) d.showModal(); }
document.querySelectorAll("dialog").forEach((d) => {
  d.addEventListener("click", (e) => { if (e.target === d || e.target.closest("[data-close]")) d.close(); });
});

// ───────────────────────── offers ─────────────────────────
function tagsFor(o) {
  // Printed like the notes at the foot of a receipt: one icon + short label, no boxes.
  const t = [];
  if (o.new_today) t.push(["جديد اليوم", "", "new"]);
  if (!state.cat && !FOOD_CATS.has(catOf(o)) && CAT[catOf(o)]) t.push([`${CAT[catOf(o)].emoji} ${CAT[catOf(o)].label}`, "", "cat"]);
  if (o.new_users_only) t.push(["لأول طلب فقط", "user"]);
  if (!DELIVERY[o.channel] && (o.app_only || o.channel === "restaurant_app")) t.push([FOOD_CATS.has(catOf(o)) ? "من تطبيق المطعم" : "من تطبيقهم", "phone"]);
  else if (o.channel === "in_store") t.push(["في الفرع فقط", "bag"]);
  // delivery apps (jahez, keeta…) are named on the order button, so no label here
  if (o.payment_method) t.push([`بطاقة ${CARDS[o.payment_method] || o.payment_method}`, "card"]);
  if (o.birthday_reward) t.push(["هدية يوم الميلاد", "gift"]);
  if (o.min_order) t.push([`الحد الأدنى ${money(o.min_order)} ريال`, "bag"]);
  if (o.possible_duplicate) t.push(["ممكن مكرر", "alert", "warn"]);
  return t.map(([x, i, c]) => `<span class="tag ${c || ""}">${i ? ic(i) : ""}${esc(x)}</span>`).join("");
}

// Receipt lines: what you order, what comes off, and the total you pay (highlighted), plus a savings stamp.
const line = (label, value, cls = "") => `<div class="ln ${cls}"><span>${label}</span><i></i><span class="num">${value}</span></div>`;
const minus = (x) => `<bdi dir="ltr">−${money(x)}</bdi> <small>ريال</small>`;
const stamp = (save) => save > 0
  ? `<span class="save" aria-label="توفّر ${money(save)} ريال"><small>توفّر</small><b>${money(save)}</b><small>ريال</small></span>` : "";
function priceFor(o, row) {
  if (state.budget == null) {
    if (o.offer_type === "percent" && o.discount_percent != null) {
      const cap = o.max_discount != null ? `<div class="lines">${line("بحد أقصى للخصم", `${money(o.max_discount)} <small>ريال</small>`)}</div>` : "";
      return `<div class="price">${cap}
        <div class="total"><span class="pay-label">الخصم</span><div class="big"><b>${money(o.discount_percent)}%</b></div></div></div>`;
    }
    if (o.offer_type === "amount_off" && o.discount_amount != null) {
      return `<div class="price">
        <div class="total"><span class="pay-label">الخصم</span><div class="big"><b>${money(o.discount_amount)}</b><span>ريال</span></div></div></div>`;
    }
  }
  let maxOrder = Number(row?.max_order_value), save = Number(row?.you_save || 0);
  if (state.budget != null && ["percent", "amount_off"].includes(o.offer_type) && maxOrder) {
    // Show a whole-riyal order (33, not 33.33): nobody orders 33.33. Recompute the discount for it.
    if (o.offer_type === "percent" && o.discount_percent && !Number.isInteger(maxOrder)) {
      maxOrder = Math.floor(maxOrder);
      save = Math.min(maxOrder * Number(o.discount_percent) / 100, o.max_discount != null ? Number(o.max_discount) : Infinity);
    }
    const pay = maxOrder - save;
    return `<div class="price">
      <div class="lines">${line("وتطلب بقيمة", `${money(maxOrder)} <small>ريال</small>`)}
        ${save > 0 ? line("الخصم", minus(save), "minus") : ""}</div>
      <div class="total"><span class="pay-label">تدفع</span><div class="big"><b>${money(pay)}</b><span>ريال</span></div>${stamp(save)}</div></div>`;
  }
  if (o.price_after != null) {
    const save = o.price_before ? Number(o.price_before) - Number(o.price_after) : 0;
    return `<div class="price">
      ${o.price_before ? `<div class="lines">${line("السعر قبل", `<s>${money(o.price_before)}</s> <small>ريال</small>`)}</div>` : ""}
      <div class="total"><span class="pay-label">تدفع</span><div class="big"><b>${money(o.price_after)}</b><span>ريال</span></div>${stamp(save)}</div></div>`;
  }
  return "";
}

// Where to order. Main sites only: on a phone with the app installed, most of these open the app.
const DELIVERY = {
  jahez: ["جاهز", "https://www.jahez.net/"], hungerstation: ["هنقرستيشن", "https://hungerstation.com/"],
  keeta: ["كيتا", "https://www.keeta-global.com/"], mrsool: ["مرسول", "https://mrsool.co/"],
  toyou: ["تويو", "https://www.toyou.io/"], careem: ["كريم", "https://www.careem.com/"],
  thechefz: ["ذا شفز", "https://thechefz.co/"],
};
const isHttp = (u) => /^https?:\/\//i.test(u || "");
const hostOf = (u) => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return ""; } };
const OS = /iphone|ipad|ipod/i.test(navigator.userAgent) ? "ios" : /android/i.test(navigator.userAgent) ? "android" : "";

// A delivery-app-wide offer ("50% off on Keeta") has no single restaurant: name it after the app.
function titleFor(o) {
  const n = (o.restaurant_name || "").trim();
  const app = DELIVERY[o.channel];
  const unknown = !n || /غير معروف|unknown/i.test(n);
  if (app && (unknown || normAr(n) === normAr(app[0]))) return `كل المطاعم على ${app[0]}`;
  return unknown ? (FOOD_CATS.has(catOf(o)) ? "مطعم" : CAT[catOf(o)]?.label || "عرض") : n;
}

function orderAction(o) {
  const name = titleFor(o).startsWith("كل المطاعم") ? "المطعم" : titleFor(o);
  const delivery = DELIVERY[o.channel];
  const viaApp = o.app_only || o.channel === "restaurant_app";
  // A delivery-app offer whose link is only a tweet/article: the app itself is the better button.
  const linkIsElsewhere = delivery && isHttp(o.order_url) && !o.order_url.includes(new URL(delivery[1]).hostname.replace(/^www\./, ""));
  if (isHttp(o.order_url) && !linkIsElsewhere) {
    // Name the place only when the link really goes there (a news article is just "the offer's link").
    const host = (() => { try { return new URL(o.order_url).hostname.replace(/^www\./, ""); } catch { return ""; } })();
    const sameHost = (u) => { try { return !!host && new URL(u).hostname.replace(/^www\./, "") === host; } catch { return false; } };
    if (delivery && sameHost(delivery[1])) return { url: o.order_url, label: `اطلب من ${delivery[0]}` };
    if (viaApp && /^(apps\.apple\.com|play\.google\.com)$/.test(host)) {
      return { url: o.order_url, label: `افتح تطبيق ${name}` };
    }
    if (o.restaurant_website && sameHost(o.restaurant_website)) return { url: o.order_url, label: `اطلب من موقع ${name}`, dest: host };
    return { url: o.order_url, label: "افتح رابط العرض", dest: host };   // a scraped link: show where it really goes
  }
  if (delivery) return { url: delivery[1], label: `اطلب من ${delivery[0]}`, hint: name === "المطعم" ? "" : `ابحث عن ${name} داخل التطبيق` };
  if (viaApp) {
    const store = OS === "ios" ? o.restaurant_app_ios : OS === "android" ? o.restaurant_app_android
      : o.restaurant_app_ios || o.restaurant_app_android;
    if (isHttp(store)) return { url: store, label: `حمّل تطبيق ${name}` };
    if (isHttp(o.restaurant_website)) return { url: o.restaurant_website, label: `موقع ${name}`, dest: hostOf(o.restaurant_website) };
    return { url: `https://www.google.com/search?q=${encodeURIComponent(`تطبيق ${name}`)}`, label: `دوّر على تطبيق ${name}` };
  }
  if (isHttp(o.restaurant_website)) return { url: o.restaurant_website, label: `اطلب من موقع ${name}`, dest: hostOf(o.restaurant_website) };
  const post = (o.sources || []).find((s) => isHttp(s.url));
  if (post) return { url: post.url, label: `شوف الإعلان على ${PLATFORM[post.platform] || "المصدر"}` };
  return null;
}

function card(o, row = null) {
  const dist = row?.distance_km;
  const sources = (o.sources || []).filter((s, i, all) => /^https?:\/\//i.test(s.url || "")
      && all.findIndex((x) => x.url === s.url) === i)   // one link per page (coupon sites repeat it)
    .map((s) => `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(PLATFORM[s.platform] || s.platform)}</a>`).join(" · ");
  const meta = [
    CITY[o.city] ? `${ic("pin")}${CITY[o.city]}${dist != null ? ` · ${dist.toFixed(1)} كم` : ""}` : "",
    o.ends_on ? `${ic("clock")}ينتهي ${esc(o.ends_on)}` : "",
    sources ? `المصدر: ${sources}` : "",
  ].filter(Boolean).map((x) => `<span>${x}</span>`).join("");
  const code = o.promo_code
    ? `<button class="code" data-copy="${esc(o.promo_code)}" aria-label="انسخ الكود ${esc(o.promo_code)}">
        <span class="code-k">الكود</span><b dir="ltr">${esc(o.promo_code)}</b><span class="code-a">${ic("copy")}انسخ</span></button>` : "";
  const star = o.restaurant_id
    ? `<button class="star ${o.is_favorite ? "on" : ""}" data-fav="${o.restaurant_id}" aria-pressed="${!!o.is_favorite}"
         aria-label="${o.is_favorite ? "شيل من المفضلة" : "أضف للمفضلة"}">${ic("star")}</button>` : "";
  const tags = tagsFor(o);
  const act = orderAction(o);
  const order = act
    ? `<a class="order" href="${esc(act.url)}" target="_blank" rel="noopener">
        <span>${ic("bag")}${esc(act.label)}</span><span class="order-go" aria-hidden="true">←</span></a>
       ${act.hint ? `<p class="order-hint">${esc(act.hint)}</p>` : ""}
       ${act.dest ? `<p class="order-hint">يفتح: <bdi dir="ltr">${esc(act.dest)}</bdi></p>` : ""}` : "";
  return `<article class="card ${o.is_favorite ? "fav" : ""}" id="offer-${o.id}" data-i="${Math.min(card.i++, 8)}">
    ${o.is_favorite ? `<span class="ribbon">${ic("star")}من مفضلتك</span>` : ""}
    <div class="paper">
      <div class="card-top"><div><h3 class="rest">${esc(titleFor(o))}</h3>
        <p class="desc">${esc(o.description_ar)}</p></div>${star}</div>
      ${priceFor(o, row)}
      ${tags ? `<div class="tags">${tags}</div>` : ""}
      ${code}
      ${order}
      ${meta ? `<div class="meta">${meta}</div>` : ""}
    </div>
  </article>`;
}

card.i = 0;
// Arabic counting: عرض واحد، عرضين، 3 عروض، 11 عرض
function countLabel(n) {
  if (n === 1) return '<span class="hl">عرض واحد</span>';
  if (n === 2) return '<span class="hl">عرضين</span>';
  return `<span class="hl">${n}</span> ${n <= 10 ? "عروض" : "عرض"}`;
}
// A chain-wide offer (city unknown) runs in every city, so a city filter keeps it.
const keep = (o) => !o.expired && (!state.city || o.city === state.city || !o.city || o.city === "unknown")
  && (!state.onlyFav || o.is_favorite) && (!state.cat || catOf(o) === state.cat);

// Spelling-proof restaurant key (same idea as pipeline/textnorm.skeleton): "برجر كينج" = "برقر كنج".
const SKEL = { "ا": "", "و": "", "ي": "", "ى": "", "ء": "", "ئ": "", "ؤ": "", "ق": "ج", "غ": "ج", "گ": "ج", "ة": "ه" };
function skel(s) {
  const k = normAr(s).replace(/مطعم|مطاعم|كافيه|كوفي|restaurant|cafe|coffee/g, "").replace(/[^\p{L}\p{N}]/gu, "");
  return /^[\x00-\x7f]*$/.test(k) ? k.replace(/[aeiouy]/g, "") : [...k].map((c) => SKEL[c] ?? c).join("");
}
// The search names a restaurant (not a food)? → the offers of that restaurant only.
function restaurantHits(q, offers) {
  const k = skel(q);
  if (k.length < 3 || FOODS.some(([w]) => w === q) || isCategoryWord(q)) return null;
  const hit = (o) => {
    const n = skel(o.restaurant_name);
    return n && (n.includes(k) || (k.includes(n) && n.length >= 3)) || (k.length >= 5 && !NAMES.has(normAr(q)) && skel(o.search_text).includes(k));   // search_text also lists its category's brands
  };
  const ids = new Set(offers.filter(hit).map((o) => o.id));
  return ids.size ? ids : null;
}

// «ايفون 17» must name an iPhone and a 17: every word of the search, spelling-proof, in the offer's own text.
const SAME = { iphone: "ايفون", samsung: "سامسونج", netflix: "نتفلكس", shahid: "شاهد", playstation: "بلايستيشن", ps5: "بلايستيشن", airpods: "ايربودز" };
const skelWords = (s) => ` ${normAr(s).replace(/[a-z0-9]+/g, (w) => (SAME[w] ? `${w} ${SAME[w]}` : w)).split(/\s+/).map((w) => skel(w) || w).join(" ")} `;
const SKIP = new Set(["عروض", "عرض", "خصم", "خصومات", "كود", "كوبون", "في", "من", "على", "ابي", "ابغى", "فيلم", "فلم", "مسلسل", "مطعم", "مطاعم", "الرياض", "بالرياض", "تبوك", "بتبوك"].map((w) => normAr(w)));
function exactWords(q) {
  const ws = normAr(q).split(/\s+/).filter((w) => w && !SKIP.has(w));
  if (!ws.length || ws.some((w) => FOODS.some(([f]) => normAr(f) === w) || FOOD_WORDS.has(w))) return [];   // foods match by dish, not by name
  return ws.map((w) => skel(SAME[w] || w) || w);
}
const FOOD_WORDS = new Set(["مشاوي", "مشويات", "رز", "ارز", "دجاج", "بحري", "سمك", "كبسه", "برجر", "حلا", "بخاري", "مظبي", "حنيذ", "كباب", "ستيك", "كيك", "دونات", "عصير", "باستا", "فلافل", "ساندويتش"]);

const EATS = new Set(["restaurants", "cafes", "delivery", "groceries"]);
const isFood = (q) => normAr(q).split(" ").some((w) => FOOD_WORDS.has(w)) || FOODS.some(([f]) => normAr(q).includes(normAr(f)));

async function loadOffers(quiet) {
  if (quiet !== true) $("#offers").innerHTML = '<div class="skeleton" aria-hidden="true"><i></i><i></i><i></i></div>'.repeat(2);
  const s = state.settings;
  const args = {
    p_budget: state.budget ?? ALL_BUDGET, p_query: state.query.replace(/ڤ/g, "ف") || null,
    p_cards: state.owner && s.my_cards?.length ? s.my_cards : null,
    p_lat: state.near?.lat ?? null, p_lon: state.near?.lon ?? null,
    p_max_km: state.near && s.max_distance_km ? s.max_distance_km : null,
  };
  const [main, unclear] = await Promise.all([
    sb.rpc("offers_within_budget", args),
    sb.rpc("unclear_offers", { p_query: state.query.replace(/ڤ/g, "ف") || null }),
  ]);
  if (main.error) {
    $("#offers").innerHTML = `<div class="empty">${ic("alert")}<b>ما قدرت أجيب العروض</b>${esc(main.error.message)}</div>`;
    return;
  }
  let rows = (main.data || []).filter((r) => keep(r.offer));
  let u = (unclear.data || []).filter(keep);
  const hits = state.query ? restaurantHits(state.query, [...rows.map((r) => r.offer), ...u]) : null;
  state.restaurantSearch = !!hits;
  if (hits) {   // searching a restaurant: all its offers here, even the ones without a clear price
    rows = [...rows.filter((r) => hits.has(r.offer.id)), ...u.filter((o) => hits.has(o.id)).map((o) => ({ offer: o }))];
    u = u.filter((o) => !hits.has(o.id));
  }
  if (isFood(state.query)) {   // «بيتزا» looks like «بيت» to the fuzzy search: a dish is never a sofa
    const q = normAr(state.query);
    const eats = (o) => EATS.has(o.category || "restaurants") || normAr(`${o.description_ar} ${(o.items || []).join(" ")}`).includes(q);
    rows = rows.filter((r) => eats(r.offer)); u = u.filter(eats);
  }
  const wc = wordCategory(state.query);   // «سينما», «افلام»: that category, not look-alike words
  let related = [];
  const words = exactWords(state.query);
  if (words.length && !wc) {   // a product, film or shop by name: the ones that really name it first, look-alikes after
    const named = (o) => { const t = skelWords(`${o.restaurant_name} ${o.restaurant_label} ${o.description_ar} ${(o.items || []).join(" ")}`); return words.every((w) => t.includes(w)); };
    const all = [...rows, ...(state.budget == null ? u.map((o) => ({ offer: o })) : [])];
    const exact = all.filter((r) => named(r.offer) || hits?.has(r.offer.id));
    related = all.filter((r) => !exact.includes(r)).slice(0, 8);
    rows = exact; if (state.budget == null) u = [];
  }
  if (wc) { const about = (o) => o.category === wc || normAr(`${o.restaurant_name} ${o.description_ar}`).includes(normAr(state.query)); rows = rows.filter((r) => about(r.offer)); u = u.filter(about); }
  if (state.budget == null && (state.query || state.cat)) {   // looking for something: every deal counts (1+1, cashback…)
    rows = [...rows, ...u.map((o) => ({ offer: o }))]; u = [];
  }
  if (state.near) rows.sort((a, b) => (a.distance_km ?? 1e9) - (b.distance_km ?? 1e9));
  else if (state.budget == null) rows.sort((a, b) => new Date(b.offer.first_seen_at) - new Date(a.offer.first_seen_at));
  if (wc) {   // «عطر», «تذاكر»: offers that say the word itself first, then the rest of its category
    const says = (r) => normAr(`${r.offer.restaurant_name} ${r.offer.description_ar} ${(r.offer.items || []).join(" ")}`).includes(normAr(state.query));
    rows = [...rows.filter(says), ...rows.filter((r) => !says(r))];
  }
  state.offers = rows;
  $("#countTitle").innerHTML = rows.length
    ? (state.budget != null ? `${countLabel(rows.length)} بميزانية ${money(state.budget)} ريال` : countLabel(rows.length))
    : "العروض";
  card.i = 0;
  $("#offers").innerHTML = rows.length ? rows.map((r) => card(r.offer, r.max_order_value !== undefined ? r : null)).join("") : emptyHtml();
  if (related.length) $("#offers").insertAdjacentHTML("beforeend",
    `<h3 class="near-title">قريب من اللي تبيه</h3>${related.map((r) => card(r.offer, r.max_order_value !== undefined ? r : null)).join("")}`);
  $("#unclearCount").textContent = u.length ? `(${u.length})` : "";
  $("#unclear").innerHTML = u.length ? u.map((o) => card(o)).join("") : '<p class="hint">ما فيه شي هنا الحين.</p>';
  document.querySelectorAll(".card[data-i]").forEach((el) => el.style.setProperty("--i", el.dataset.i));   // CSP: no inline style=""
  $("#updated").textContent = `آخر تحديث ${new Date().toLocaleTimeString("ar-SA-u-nu-latn", { hour: "numeric", minute: "2-digit" })}`;
  focusHash();
}

function emptyHtml() {
  const box = (title, body) => `<div class="empty">${ic("receipt")}<b>${title}</b>${body}</div>`;
  if (state.pulling) return `<div class="empty searching">${ic("refresh")}<b>${state.query ? `أدوّر على "${esc(state.query)}" الحين…` : "أدوّر لك الحين…"}</b>أول ما أخلص تطلع النتايج هنا. ممكن ياخذ دقيقتين.</div>`;
  const hasB = state.budget != null;
  if (state.query) return box(
    hasB ? `ما لقيت "${esc(state.query)}" بهالميزانية` : `ما لقيت "${esc(state.query)}" الحين`,
    (hasB ? "جرّب ترفع الميزانية أو تشيل الفلتر." : "مو موجود عندنا للحين، بس أقدر أدوّره لك في النت.")
    + (seekWord() ? `<button class="btn primary" type="button" data-seek>${ic("search")}دوّر على «${esc(seekWord())}» في النت</button>` : ""));
  if (state.onlyFav) return box("ما فيه عروض من مفضلتك الحين", "أول ما ينزل عرض يوصلك تنبيه.");
  if (state.cat) return box(`ما فيه عروض في ${CAT[state.cat].label} الحين`,
    hasB ? "جرّب ترفع الميزانية، أو اضغط «دوّر الحين» وأدوّر لك فيها." : "اضغط «دوّر الحين» وأدوّر لك فيها الحين.");
  return box(
    hasB ? "ما فيه عروض بهالميزانية الحين" : "ما فيه عروض الحين",
    hasB ? "الأداة تدوّر كل ربع ساعة. ارفع الميزانية أو ارجع بعدين." : "الأداة تدوّر كل ربع ساعة. ارجع بعدين.");
}

function focusHash() {
  const m = location.hash.match(/^#offer-(\d+)$/);
  const el = m && document.getElementById(`offer-${m[1]}`);
  if (el) { el.scrollIntoView({ behavior: "smooth", block: "center" }); el.classList.add("flash"); }
}

// ───────────────────────── controls ─────────────────────────
function setBudget(v, reload = true) {
  const r = $("#budgetRange");
  if (v === null || v === "" || Number(v) <= 0 || Number.isNaN(Number(v))) {
    state.budget = null;
    $("#budget").value = "";
    $("#budgetUnit").hidden = true;
    $("#budgetClear").hidden = true;
    $("#budgetHint").textContent = "كل العروض ظاهرة — حرّك الشريط أو اكتب مبلغ إذا تبي تحدد ميزانية";
    r.value = 0; r.style.setProperty("--p", "0%");
    if (reload) reloadSoon();
    return;
  }
  v = Math.max(1, Math.min(100000, Math.round(Number(v))));
  state.budget = v;
  $("#budget").value = v;
  $("#budgetUnit").hidden = false;
  $("#budgetClear").hidden = false;
  $("#budgetHint").textContent = "المبلغ اللي يطلع من جيبك بعد الخصم";
  r.value = Math.min(v, 150);
  r.style.setProperty("--p", `${((r.value - r.min) / (r.max - r.min)) * 100}%`);
  if (reload) reloadSoon();
}
const reloadSoon = debounce(loadOffers, 350);
$("#budgetRange").addEventListener("input", (e) => {
  const v = Number(e.target.value);
  setBudget(v > 0 ? v : null);
});
$("#budget").addEventListener("change", (e) => setBudget(e.target.value === "" ? null : e.target.value));
$("#budgetClear").addEventListener("click", () => { setBudget(null, false); loadOffers(); });

// Categories: الكل, مطاعم, سينما… The food chips only make sense for food.
$("#cats").innerHTML = [["", "الكل", "✨"], ...CATS.filter(([id]) => id !== "other")]
  .map(([id, label, emoji]) => `<button class="chip cat ${id ? "" : "on"}" data-cat="${id}" aria-pressed="${!id}"><span aria-hidden="true">${emoji}</span>${label}</button>`).join("");
$("#cats").addEventListener("click", (e) => {
  const b = e.target.closest("[data-cat]"); if (!b) return;
  setCat(b.dataset.cat);
  loadOffers();
});
function setCat(id) {
  state.cat = id;
  document.querySelectorAll("#cats .chip").forEach((c) => { const on = c.dataset.cat === id; c.classList.toggle("on", on); c.setAttribute("aria-pressed", on); });
  const food = !id || FOOD_CATS.has(id);
  $("#chips").hidden = !food;
  if (!food && FOODS.some(([w]) => w === state.query)) { $("#query").value = ""; state.query = ""; document.querySelectorAll("#chips .chip").forEach((c) => c.classList.remove("on")); }
  $("#query").placeholder = id ? `دوّر في ${CAT[id].label}…` : "وش تدوّر عليه؟ بيتزا، أفلام، ايفون، سوبرماركت…";
}

$("#chips").innerHTML = FOODS.map(([w]) => `<button class="chip" data-food="${w}">${w}</button>`).join("");
$("#chips").addEventListener("click", (e) => {
  const b = e.target.closest("[data-food]"); if (!b) return;
  const on = !b.classList.contains("on");
  document.querySelectorAll("#chips .chip").forEach((c) => c.classList.remove("on"));
  b.classList.toggle("on", on);
  $("#query").value = on ? b.dataset.food : "";
  state.query = $("#query").value; loadOffers();
});
$("#query").addEventListener("input", (e) => {
  state.query = e.target.value.trim();
  document.querySelectorAll(".chip").forEach((c) => c.classList.toggle("on", c.dataset.food === state.query));
  reloadSoon();
});
document.querySelector(".seg").addEventListener("click", (e) => {
  const b = e.target.closest("[data-city]"); if (!b) return;
  document.querySelectorAll(".seg button").forEach((x) => x.classList.toggle("on", x === b));
  state.city = b.dataset.city; loadOffers();
});
$("#btnOnlyFav").addEventListener("click", (e) => {
  state.onlyFav = !state.onlyFav; e.currentTarget.setAttribute("aria-pressed", state.onlyFav); loadOffers();
});
$("#btnNear").addEventListener("click", (e) => {
  const btn = e.currentTarget;
  if (state.near) { state.near = null; btn.setAttribute("aria-pressed", false); loadOffers(); return; }
  if (!navigator.geolocation) return toast("جهازك ما يدعم تحديد الموقع");
  const label = btn.querySelector("span");
  label.textContent = "أحدد موقعك…";
  navigator.geolocation.getCurrentPosition(
    (p) => { state.near = { lat: p.coords.latitude, lon: p.coords.longitude }; label.textContent = "قريب مني";
             btn.setAttribute("aria-pressed", true); loadOffers(); },
    () => { label.textContent = "قريب مني"; toast("ما قدرت أحدد موقعك. اسمح للموقع من إعدادات المتصفح"); },
    { enableHighAccuracy: false, timeout: 10000, maximumAge: 600000 });
});

document.addEventListener("click", async (e) => {
  const copy = e.target.closest("[data-copy]");
  if (copy) {
    try { await navigator.clipboard.writeText(copy.dataset.copy); toast("نسخت الكود ✓"); }
    catch { toast(`ما قدرت أنسخ، الكود: ${copy.dataset.copy}`); }
    return;
  }
  const fav = e.target.closest("[data-fav]");
  if (fav) toggleFavorite(Number(fav.dataset.fav), fav.getAttribute("aria-pressed") !== "true");
});

// ───────────────────────── favorites ─────────────────────────
let restaurants = null;
async function toggleFavorite(id, on) {
  if (!state.owner) { toast("سجّل دخول عشان تحفظ مفضلتك"); openMenu(); return; }
  const { error } = await sb.from("restaurants").update({ favorite: on }).eq("id", id);
  if (error) return toast("ما انحفظ: " + error.message);
  if (restaurants) { const r = restaurants.find((x) => x.id === id); if (r) r.favorite = on; renderFavs(); }
  toast(on ? "انضاف للمفضلة" : "انشال من المفضلة");
  loadOffers();
}
async function openFavs() {
  openSheet("#favPanel");
  if (!restaurants) {
    $("#favList").innerHTML = '<div class="skeleton" aria-hidden="true"><i></i><i></i></div>';
    const { data } = await sb.from("restaurants").select("id,name_ar,name_en,favorite").order("name_ar").limit(5000);
    restaurants = data || [];
  }
  renderFavs();
}
const KNOWN_CHAINS_MAX_ID = 44;   // scripts/seed_restaurants.py adds 44 big chains before the map import
const cleanName = (s) => String(s || "").replace(/^[\s.\-_%*#]+/, "").trim();
const noEmoji = (s) => String(s || "").replace(/[\p{Extended_Pictographic}\uFE0F\u200D]/gu, "").replace(/[ \t]{2,}/g, " ").replace(/^ +/gm, "");
function renderFavs() {
  const q = normAr($("#favSearch").value);
  let list = restaurants.filter((r) => !q || normAr(`${r.name_ar} ${r.name_en || ""}`).includes(q));
  // Favorites first, then the well-known chains (seeded first, so lowest ids), then names that start
  // with an Arabic letter, then the rest (map data has names like "23M" or "% Arabica").
  const rank = (r) => (r.favorite ? 0 : r.id <= KNOWN_CHAINS_MAX_ID ? 1 : /^[\u0621-\u064A]/.test(cleanName(r.name_ar)) ? 2 : 3);
  list.sort((a, b) => rank(a) - rank(b) || cleanName(a.name_ar).localeCompare(cleanName(b.name_ar), "ar"));
  const favCount = restaurants.filter((r) => r.favorite).length;
  $("#favList").innerHTML = `<p class="hint">${favCount} مطعم في مفضلتك من ${restaurants.length}</p>` +
    list.slice(0, 80).map((r) => {
      const ar = cleanName(r.name_ar), en = cleanName(r.name_en);
      const showEn = en && !normAr(ar).includes(normAr(en)) && !normAr(en).includes(normAr(ar));
      return `<div class="fav-row"><span>${esc(ar)}${showEn ? ` <span class="muted">${esc(en)}</span>` : ""}</span>
      <button class="star ${r.favorite ? "on" : ""}" data-fav="${r.id}" aria-pressed="${!!r.favorite}" aria-label="مفضلة: ${esc(r.name_ar)}">${ic("star")}</button></div>`;
    }).join("") +
    (list.length > 80 ? `<p class="hint">اكتب اسم المطعم عشان تشوف الباقي (${list.length - 80})</p>` : "");
}
$("#btnFavs").addEventListener("click", openFavs);
$("#favSearch").addEventListener("input", debounce(renderFavs, 150));

// ───────────────────────── notifications ─────────────────────────
async function loadNotifs() {
  if (!state.owner) {   // notifications are the owner's only (the database returns nothing to others)
    $("#bellCount").hidden = true;
    $("#notifs").innerHTML = `<div class="empty">${ic("bell")}<b>التنبيهات لصاحب الأداة</b>سجّل دخول عشان تشوفها.</div>`;
    return;
  }
  const { data, error } = await sb.from("notifications").select("*").order("created_at", { ascending: false }).limit(40);
  const list = error ? [] : data || [];
  const unread = list.filter((n) => !n.read_at).length;
  $("#bellCount").hidden = !unread; $("#bellCount").textContent = unread > 9 ? "9+" : unread;
  $("#notifs").innerHTML = list.length ? list.map((n) => `<div class="notif ${n.read_at ? "" : "unread"}">
      <div class="notif-title">${esc(noEmoji(n.title))}</div><div class="notif-body">${esc(noEmoji(n.body))}</div>
      <div class="muted">${ago(n.created_at)}${n.offer_id ? ` · <a href="#offer-${n.offer_id}" data-goto>شوف العرض</a>` : ""}</div></div>`).join("")
    : `<div class="empty">${ic("bell")}<b>ما فيه تنبيهات للحين</b>أول ما يطلع عرض يهمك بيوصلك هنا وعلى جوالك.</div>`;
}
$("#btnBell").addEventListener("click", () => { openSheet("#bellPanel"); loadNotifs(); renderPushBox(); });
$("#notifs").addEventListener("click", (e) => { if (e.target.closest("[data-goto]")) { $("#bellPanel").close(); setTimeout(focusHash, 50); } });
$("#markRead").addEventListener("click", async () => {
  if (!state.owner) return;
  await sb.from("notifications").update({ read_at: new Date().toISOString() }).is("read_at", null);
  loadNotifs();
});

// Web Push
const pushSupported = () => "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
const isIOS = /iphone|ipad|ipod/i.test(navigator.userAgent);
const standalone = matchMedia("(display-mode: standalone)").matches || navigator.standalone;
function b64ToBytes(b64) {
  const pad = "=".repeat((4 - (b64.length % 4)) % 4);
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}
async function renderPushBox() {
  const box = $("#pushBox");
  if (!pushSupported()) {
    box.innerHTML = isIOS && !standalone
      ? `${ic("phone")}<span><b>عشان توصلك الإشعارات على الآيفون:</b> اضغط زر المشاركة ثم "إضافة إلى الشاشة الرئيسية"، وافتح الأداة من الأيقونة.</span>`
      : `${ic("bell")}<span>متصفحك ما يدعم الإشعارات. التنبيهات بتظهر هنا في الجرس.</span>`;
    return;
  }
  if (!CFG.vapidPublicKey) { box.innerHTML = ""; return; }
  if (!state.owner) {
    box.innerHTML = `<span class="push-text">إشعارات الجوال لصاحب الأداة بس. سجّل دخول أول.</span><button class="btn" id="btnPushLogin">${ic("user")}سجّل دخول</button>`;
    $("#btnPushLogin").addEventListener("click", () => { $("#bellPanel").close(); openMenu(); });
    return;
  }
  const reg = await navigator.serviceWorker.ready;
  const sub = await reg.pushManager.getSubscription();
  if (sub && Notification.permission === "granted") { box.innerHTML = `${ic("check")}<span>إشعارات الجوال مفعّلة على هالجهاز</span>`; return; }
  if (Notification.permission === "denied") {
    box.innerHTML = `${ic("alert")}<span>الإشعارات مقفلة لهالموقع. فعّلها من إعدادات المتصفح، بعدين ارجع هنا.</span>`; return;
  }
  box.innerHTML = `<span class="push-text">خلّ العروض توصلك على جوالك حتى لو الصفحة مقفلة.</span><button class="btn" id="btnPush">${ic("bell")}فعّل إشعارات الجوال</button>`;
  $("#btnPush").addEventListener("click", enablePush);
}
async function enablePush() {
  if (!state.owner) { toast("سجّل دخول أول عشان تفعّل الإشعارات"); openMenu(); return; }
  try {
    if (await Notification.requestPermission() !== "granted") return renderPushBox();
    const reg = await navigator.serviceWorker.ready;
    const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(CFG.vapidPublicKey) });
    const j = sub.toJSON();
    const { error } = await sb.from("push_subscriptions")
      .upsert({ endpoint: j.endpoint, p256dh: j.keys.p256dh, auth: j.keys.auth, user_agent: navigator.userAgent.slice(0, 200) },
        { onConflict: "endpoint" });
    if (error) throw error;
    toast("تمام! بتوصلك الإشعارات ✓");
  } catch (err) {
    toast("ما قدرت أفعّل الإشعارات: " + (err.message || err));
  }
  renderPushBox();
}

// ───────────────────────── settings & login ─────────────────────────
function openMenu() { openSheet("#menuPanel"); renderMenu(); }
$("#btnMenu").addEventListener("click", openMenu);

async function renderMenu() {
  const body = $("#menuBody");
  const { data: { session } } = await sb.auth.getSession();
  if (!session) {
    body.innerHTML = `<p>تقدر تتصفح العروض بدون دخول. الدخول بس عشان تحفظ مفضلتك وإعداداتك.</p>
      <label class="field">إيميلك<input type="email" id="email" autocomplete="email" inputmode="email" dir="ltr"></label>
      <button class="btn" id="btnLogin">أرسل لي رابط الدخول</button>
      <p class="hint">بيوصلك إيميل فيه رابط، اضغطه وبتدخل مباشرة.</p>
      <p class="hint">تدخل مرة وحدة بس في كل جهاز. من الجوال: اضغط مطوّل على الرابط واختر «فتح في Chrome» (أو Safari)، لا تفتحه داخل تطبيق الإيميل، عشان يتذكرك.</p>
      <div class="pw-box" id="pwBox" hidden>
        <label class="field">كلمة المرور<input type="password" id="pw" autocomplete="current-password" dir="ltr"></label>
        <button class="btn ghost" id="btnPw">ادخل بكلمة المرور</button></div>`;
    // The password box shows only for the owner's email. The page holds a SHA-256 of it, never the email itself.
    const showPw = async () => {
      const mine = await isOwnerEmail($("#email").value);
      $("#pwBox").hidden = !mine;
      if (!mine) $("#pw").value = "";
    };
    $("#email").addEventListener("input", showPw);
    $("#email").addEventListener("change", showPw);
    setTimeout(showPw, 300);   // the browser may autofill the email
    const pwLogin = async () => {
      const email = $("#email").value.trim(), password = $("#pw").value;
      if (!email || !password) return toast("اكتب إيميلك وكلمة المرور");
      $("#btnPw").disabled = true;
      const { error } = await sb.auth.signInWithPassword({ email, password });
      $("#btnPw").disabled = false;
      if (error) return toast(/rate|many/i.test(error.message) ? "محاولات كثيرة، استنى شوي وجرّب" : "الإيميل أو كلمة المرور غلط");
      $("#menuPanel").close(); toast("أهلًا 👋 دخلت");
    };
    $("#btnPw").addEventListener("click", pwLogin);
    $("#pw").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); pwLogin(); } });
    $("#btnLogin").addEventListener("click", async () => {
      const email = $("#email").value.trim(); if (!email) return;
      const { error } = await sb.auth.signInWithOtp({ email, options: { emailRedirectTo: location.origin + location.pathname } });
      toast(error ? "صار خطأ: " + error.message : "شيّك إيميلك، أرسلنا لك الرابط");
    });
    return;
  }
  if (!state.owner) {
    body.innerHTML = `<p>دخلت بـ <b dir="ltr">${esc(session.user.email)}</b>، بس حسابك للحين مو مضاف كصاحب الأداة.</p>
      <p class="hint">اطلب من Claude يضيف إيميلك.</p><button class="btn ghost" id="btnOut">تسجيل خروج</button>`;
    $("#btnOut").addEventListener("click", logout);
    return;
  }
  const s = state.settings;
  const cards = new Set(s.my_cards || []);
  body.innerHTML = `
    <label class="field">الميزانية الافتراضية للتنبيهات (ريال)<input type="number" id="sBudget" value="${esc(s.budget ?? 20)}" min="1"></label>
    <div class="field">التنبيه الفوري
      <div class="seg" id="sMode">
        <button data-v="smart" class="${s.alert_mode !== "all" ? "on" : ""}">الذكي</button>
        <button data-v="all" class="${s.alert_mode === "all" ? "on" : ""}">كل عرض</button>
      </div>
      <span class="hint">الذكي: المفضلة والعروض القوية فورًا، والباقي في رسالة يومية.</span></div>
    <label class="field">ساعة الرسالة اليومية<input type="number" id="sDigest" value="${esc(s.digest_hour ?? 12)}" min="0" max="23"></label>
    <label class="field">العرض القوي = توفير أكثر من (%)<input type="number" id="sBig" value="${esc(s.big_deal_percent ?? 40)}" min="5" max="95"></label>
    <label class="field">أقصى مسافة لـ "قريب مني" (كم)<input type="number" id="sKm" value="${esc(s.max_distance_km ?? "")}" min="1" placeholder="بدون حد"></label>
    <div class="field">بطاقاتك <span class="hint">عروض البطاقات اللي ما عندك تختفي. ما تختار شي = تشوف الكل.</span>
      <div class="chips wrap">${Object.entries(CARDS).map(([k, v]) =>
        `<button class="chip ${cards.has(k) ? "on" : ""}" data-card="${k}">${v}</button>`).join("")}</div></div>
    <details class="field pw-box"><summary>كلمة المرور <span class="hint">(اختياري: عشان تدخل بدون رابط الإيميل)</span></summary>
      <input type="email" autocomplete="username" value="${esc(session.user.email)}" hidden>
      <label class="field">كلمة مرور جديدة<input type="password" id="pwNew" autocomplete="new-password" minlength="10" dir="ltr"></label>
      <label class="field">اكتبها مرة ثانية<input type="password" id="pwNew2" autocomplete="new-password" minlength="10" dir="ltr"></label>
      <span class="hint">10 حروف على الأقل. خلّها طويلة وما تستخدمها في مكان ثاني.</span>
      <button class="btn ghost" id="btnPwSave">احفظ كلمة المرور</button></details>
    <div class="sheet-foot"><button class="btn" id="btnSave">احفظ</button>
      <button class="btn ghost" id="btnOut">تسجيل خروج</button></div>`;
  $("#sMode").addEventListener("click", (e) => {
    const b = e.target.closest("[data-v]"); if (!b) return;
    $("#sMode").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
  });
  body.querySelectorAll("[data-card]").forEach((b) => b.addEventListener("click", () => b.classList.toggle("on")));
  $("#btnOut").addEventListener("click", logout);
  $("#btnSave").addEventListener("click", saveSettings);
  $("#btnPwSave").addEventListener("click", savePassword);
}

async function isOwnerEmail(raw) {
  const hashes = CFG.ownerEmailHashes || [];
  const email = String(raw || "").trim().toLowerCase();
  if (!hashes.length || !email.includes("@") || !crypto.subtle) return false;
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(email));
  const hex = [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
  return hashes.includes(hex);
}

// Only the owner sees this box. Everyone else signs in with the email link only.
async function savePassword() {
  const a = $("#pwNew").value, b = $("#pwNew2").value;
  if (a.length < 10) return toast("كلمة المرور لازم 10 حروف على الأقل");
  if (a !== b) return toast("الكلمتين مو نفس بعض");
  $("#btnPwSave").disabled = true;
  const { error } = await sb.auth.updateUser({ password: a });
  $("#btnPwSave").disabled = false;
  if (error) return toast(/same|different/i.test(error.message) ? "هذي نفس كلمة المرور القديمة"
    : /reauth|recent/i.test(error.message) ? "سجّل خروج وادخل من جديد، بعدين غيّرها" : "ما انحفظت، جرّب بعد شوي");
  $("#pwNew").value = $("#pwNew2").value = "";
  toast("انحفظت كلمة المرور ✓ تقدر تدخل فيها من أي جهاز");
}

async function saveSettings() {
  const num = (id) => { const v = $(id).value; return v === "" ? null : Number(v); };
  const values = {
    budget: num("#sBudget") ?? 20,
    alert_mode: $("#sMode .on")?.dataset.v || "smart",
    digest_hour: num("#sDigest") ?? 12,
    big_deal_percent: num("#sBig") ?? 40,
    max_distance_km: num("#sKm"),
    my_cards: [...document.querySelectorAll("[data-card].on")].map((b) => b.dataset.card),
  };
  const rows = Object.entries(values).map(([key, value]) => ({ key, value }));
  const { error } = await sb.from("settings").upsert(rows, { onConflict: "key" });
  if (error) return toast("ما انحفظ: " + error.message);
  Object.assign(state.settings, values);
  toast("انحفظت الإعدادات ✓"); $("#menuPanel").close(); loadOffers();
}
async function logout() { await sb.auth.signOut(); state.owner = false; $("#menuPanel").close(); loadNotifs(); toast("سجّلت خروج"); }

async function loadSettings() {
  const { data } = await sb.from("settings").select("key,value");
  state.settings = Object.fromEntries((data || []).map((r) => [r.key, r.value]));
  // Anonymous visitors can only read "budget"; the owner reads every setting.
  state.owner = "alert_mode" in state.settings;
  if (pullReady) updatePullUI();   // on Vercel the pull button is the owner's only
}

// ───────────────────────── status ─────────────────────────
const COLLECTOR_AR = { rss: "أخبار قوقل وبينق", search: "بحث المواقع", telegram: "تيليقرام (حساب)",
  telegram_web: "قنوات تيليقرام العامة", coupons: "مواقع الكوبونات",
  process: "قراءة العروض (Gemini)", alerts: "التنبيهات", apify: "انستقرام وتيك توك وإكس", snapchat: "سناب" };
async function loadStatus() {
  const [st, usage] = await Promise.all([
    sb.from("collector_status").select("*"),
    sb.from("api_usage").select("*").eq("day", new Date().toISOString().slice(0, 10)),
  ]);
  const rows = (st.data || []).map((r) => `<div class="status-row"><span>${esc(COLLECTOR_AR[r.collector] || r.collector)}</span>
      <span class="${r.ok ? "ok" : "bad"}">${r.ok ? "✓" : "✕"} ${ago(r.started_at)}${r.items_new ? ` · ${r.items_new} جديد` : ""}</span></div>`);
  const use = (usage.data || []).map((u) => `<div class="status-row"><span>استهلاك ${esc(u.service)} اليوم</span><span>${u.units}</span></div>`);
  $("#status").innerHTML = rows.concat(use).join("") || '<p class="hint">ما اشتغلت الأداة للحين.</p>';
}
$("#statusBox").addEventListener("toggle", (e) => e.target.open && loadStatus());

// ───────────────────────── pull offers now ─────────────────────────
// Works when the page is served by scripts/serve.py on this PC; on a static host the button stays hidden.
// Where pulls run: this PC (scripts/serve.py → /api/refresh) or GitHub Actions via Vercel (/api/pull, owner only).
let REFRESH = "/api/refresh", LOCAL = true, pullReady = false;
const refreshBtn = $("#refreshBtn"), refreshStatus = $("#refreshStatus");
function setPulling(on) {
  if (state.pulling === on) return;
  state.pulling = on;
  if (!state.offers.length && !$("#offers .skeleton")) $("#offers").innerHTML = emptyHtml();
}
function showRefresh(s) {
  setPulling(!!s.running);
  refreshBtn.disabled = !!s.running;
  refreshBtn.classList.toggle("busy", !!s.running);
  refreshBtn.querySelector("span").textContent = s.running ? "يدوّر…" : "دوّر الحين";
  refreshStatus.hidden = !s.running && !refreshStatus.dataset.done;
  if (!s.running && typeof showSeek === "function") showSeek();
  if (s.running) refreshStatus.textContent = `الحين: ${s.step || "يبدأ"}…` + (s.followed ? ` · أدوّر على «${s.followed}»` : "") + (s.nearby
    ? ` · لقيت ${s.nearby.places} مطعم حولك${s.nearby.added ? `، منها ${s.nearby.added} جديدة أضفتها` : ""}` : "");
}
async function refreshState() {
  try {
    const r = await fetch(REFRESH, { cache: "no-store" });
    return r.ok && (r.headers.get("content-type") || "").includes("json") ? await r.json() : null;
  } catch { return null; }
}
async function watchRefresh() {
  let s = await refreshState();
  let step = s?.step;
  while (s?.running) {
    if (s.step !== step) { step = s.step; loadOffers(true); }   // results show up as they are found
    showRefresh(s); await new Promise((ok) => setTimeout(ok, LOCAL ? 3000 : 6000)); s = await refreshState(); }
  if (!s) { setPulling(false); return; }
  refreshStatus.dataset.done = "1";
  showRefresh(s);
  if (LOCAL) {
    refreshStatus.textContent = (s.error ? `خلص، بس ${s.error}`
      : s.new_items ? `خلص ✓ جاب ${s.new_items} منشور جديد وقرأها` : "خلص ✓ ما فيه جديد الحين")
      + (s.followed ? ` · وصار «${s.followed}» في قائمة المتابعة، أدوّر عليه كل مرة` : "");
  } else {   // GitHub writes what it found as a 🔔 notification: show that
    const { data } = await sb.from("notifications").select("body").eq("kind", "system")
      .order("created_at", { ascending: false }).limit(1);
    refreshStatus.textContent = (s.error ? `خلص، بس ${s.error}. ` : "") + (data?.[0]?.body || "خلص ✓");
  }
  await loadOffers();
  loadNotifs();
}
function updatePullUI() {
  const show = pullReady;   // always visible; on Vercel pressing it asks you to sign in (the server checks the owner)
  canPull = show; refreshBtn.hidden = !show; $("#shotBtn").hidden = !(show && LOCAL);
  showSeek();
}
// The button opens "what and where"; the choices become the page's filters AND the pull's focus.
const pull = { where: "near", food: "", radius: 3 };
$("#pullRadius").addEventListener("click", (e) => {
  const b = e.target.closest("[data-km]"); if (!b) return;
  pull.radius = Number(b.dataset.km);
  document.querySelectorAll("[data-km]").forEach((x) => x.classList.toggle("on", x === b));
});
$("#pullFoods").innerHTML = FOODS.map(([w]) => `<button class="chip" data-pfood="${w}">${w}</button>`).join("");
$("#pullFoods").addEventListener("click", (e) => {
  const b = e.target.closest("[data-pfood]"); if (!b) return;
  pull.food = pull.food === b.dataset.pfood ? "" : b.dataset.pfood;
  document.querySelectorAll("[data-pfood]").forEach((c) => c.classList.toggle("on", c.dataset.pfood === pull.food));
});
document.querySelector(".pull-where").addEventListener("click", (e) => {
  const b = e.target.closest("[data-where]"); if (!b) return;
  pull.where = b.dataset.where;
  document.querySelectorAll("[data-where]").forEach((x) => x.classList.toggle("on", x === b));
  $("#pullRadiusBox").hidden = pull.where !== "near";
});
refreshBtn.addEventListener("click", async () => {
  if (!LOCAL) {   // on the website only the owner can pull: sign in first, then choose
    const { data: { session } } = await sb.auth.getSession();
    if (!session) { toast("سجّل دخول أول عشان تدوّر"); openMenu(); return; }
  }
  // looking at a category (سينما وأفلام…): search that, unless you typed something yourself
  if (state.cat && !FOOD_CATS.has(state.cat) && !$("#pullRest").value.trim()) $("#pullRest").value = state.query || CAT[state.cat].label;
  openSheet("#pullPanel");
});

// "صوّر عرض": a screenshot of an offer inside any app → the AI reads it → it's on the list.
const SHOT = "/api/screenshot";
let shotBlob = null;
function shrink(file) {            // phone screenshots are big: send a JPEG at most 1600px tall
  return new Promise((ok, fail) => {
    const img = new Image();
    img.onload = () => {
      const k = Math.min(1, 1600 / Math.max(img.width, img.height));
      const c = document.createElement("canvas");
      c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
      c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
      URL.revokeObjectURL(img.src);
      c.toBlob((b) => (b ? ok(b) : fail(new Error("no blob"))), "image/jpeg", 0.85);
    };
    img.onerror = fail;
    img.src = URL.createObjectURL(file);
  });
}
function shotSay(msg) { const s = $("#shotStatus"); s.hidden = !msg; s.textContent = msg || ""; }
$("#shotBtn").addEventListener("click", () => openSheet("#shotPanel"));
$("#shotFile").addEventListener("change", async (e) => {
  const f = e.target.files[0]; if (!f) return;
  shotSay("");
  try { shotBlob = await shrink(f); } catch { shotBlob = null; shotSay("هذي مو صورة أقدر أقرأها"); return; }
  const prev = $("#shotPreview");
  prev.src = URL.createObjectURL(shotBlob); prev.hidden = false;
  $("#shotPick").lastChild.textContent = "غيّر الصورة";
  $("#shotGo").disabled = false;
});
$("#shotGo").addEventListener("click", async () => {
  if (!shotBlob) return;
  const go = $("#shotGo"); go.disabled = true;
  shotSay("أقرأ الصورة… (ثواني)");
  const r = await fetch(SHOT, { method: "POST", body: shotBlob, headers: { "X-Radar": "1", "Content-Type": "image/jpeg",
    "X-Note": encodeURIComponent($("#shotNote").value.trim().slice(0, 120)) } }).catch(() => null);
  const res = r && (r.headers.get("content-type") || "").includes("json") ? await r.json() : null;
  go.disabled = false;
  if (!r || !r.ok || !res) { shotSay(res?.error || "ما قدرت أرفعها، تأكد إن الأداة شغالة على جهازك"); return; }
  if (res.offers?.length) {
    shotSay(`أضفت ✓ ${res.offers.join(" · ")}`);
    shotBlob = null; $("#shotFile").value = ""; $("#shotNote").value = ""; go.disabled = true;
    $("#shotPreview").hidden = true; $("#shotPick").lastChild.textContent = "صورة ثانية؟";
    loadOffers(); loadNotifs();
  } else {
    shotSay(res.reason === "expired" ? "العرض اللي في الصورة منتهي" : "ما لقيت عرض واضح في الصورة، جرّب صورة فيها اسم المطعم والسعر");
  }
});

const whereAmI = () => new Promise((ok) => {
  if (!navigator.geolocation) return ok(null);
  navigator.geolocation.getCurrentPosition((p) => ok({ lat: p.coords.latitude, lon: p.coords.longitude }),
    () => ok(null), { enableHighAccuracy: false, timeout: 10000, maximumAge: 600000 });
});
const cityOf = (pos) => (pos && pos.lat > 27 ? "tabuk" : "riyadh");   // Tabuk is far north of Riyadh

function applyFilters(city, near, text) {
  state.city = city; state.near = near;
  document.querySelectorAll(".seg [data-city]").forEach((x) => x.classList.toggle("on", x.dataset.city === city));
  $("#btnNear").setAttribute("aria-pressed", !!near);
  $("#query").value = text; state.query = text;
  document.querySelectorAll("#chips .chip").forEach((c) => c.classList.toggle("on", c.dataset.food === text));
}

$("#pullGo").addEventListener("click", async () => {
  const go = $("#pullGo"); go.disabled = true;
  const restaurant = $("#pullRest").value.trim().slice(0, 40);
  let near = null, city = pull.where === "near" ? "" : pull.where;
  if (pull.where === "near") {
    go.lastChild.textContent = "أحدد موقعك…";
    near = await whereAmI();
    if (near) city = cityOf(near); else toast("ما قدرت أحدد موقعك، بدوّر في المدينتين");
  }
  go.disabled = false; go.lastChild.textContent = "دوّر الحين";
  $("#pullPanel").close();
  state.pulling = true;
  applyFilters(city, near, restaurant || pull.food);
  loadOffers();
  startPull({ city, food: pull.food, restaurant, ...(near ? { ...near, radius_km: pull.radius } : {}) });
});
async function startPull(body) {
  refreshBtn.disabled = true; $("#seekBar").hidden = true;
  setPulling(true);
  const headers = { "Content-Type": "application/json" };
  if (LOCAL) headers["X-Radar"] = "1";
  else {
    const { data: { session } } = await sb.auth.getSession();
    if (!session) { refreshBtn.disabled = false; setPulling(false); toast("سجّل دخول عشان تدوّر"); openMenu(); return; }
    headers.Authorization = `Bearer ${session.access_token}`;
  }
  const r = await fetch(REFRESH, { method: "POST", headers, body: JSON.stringify(body) }).catch(() => null);
  if (!r || (r.status !== 202 && r.status !== 409)) {
    refreshBtn.disabled = false; setPulling(false);
    const why = r && (r.headers.get("content-type") || "").includes("json") ? (await r.json()).error : null;
    toast(why || "ما قدرت أبدأ التدوير"); return;
  }
  if (r.status === 409) toast("فيه تدوير شغال الحين، استنى يخلص وجرّب");
  delete refreshStatus.dataset.done;
  watchRefresh();
}

// Searching a restaurant by name: one tap (or the keyboard's search key) looks for it everywhere now
// and adds it to the list the radar follows on every pull.
let canPull = false;
function seekWord() {
  const q = (state.query || "").trim();
  return canPull && q.length >= 3 && !FOODS.some(([w]) => w === q) ? q.slice(0, 40) : "";
}
function showSeek() {
  const q = seekWord();
  $("#seekBar").hidden = !q || refreshBtn.disabled;
  if (q) $("#seekWhat").textContent = q;
}
function seek() {
  const q = seekWord(); if (!q || state.pulling) return;
  remember(q);
  startPull({ city: state.city || "", restaurant: q });
}
// Typed something we have nothing on? After a short pause the radar goes and looks by itself, once per word a day.
const SOUGHT = "radar:sought", today = () => new Date().toDateString();
const sought = () => { try { const s = JSON.parse(localStorage.getItem(SOUGHT)); return s?.day === today() ? s.words : []; } catch { return []; } };
function remember(q) { try { localStorage.setItem(SOUGHT, JSON.stringify({ day: today(), words: [...sought(), normAr(q)].slice(-30) })); } catch { /* private mode */ } }
const autoSeek = debounce(async () => {
  const q = seekWord();
  if (!q || state.pulling || refreshBtn.disabled || state.offers.length || state.budget != null || state.city || state.near
      || !$("#offers .empty") || sought().includes(normAr(q))) return;
  if (!LOCAL && !(await sb.auth.getSession()).data.session) return;   // visitors: only the button, which asks to sign in
  if (q === seekWord()) seek();
}, 3500);
$("#query").addEventListener("input", autoSeek);
$("#offers").addEventListener("click", (e) => { if (e.target.closest("[data-seek]")) seek(); });
$("#seekGo").addEventListener("click", seek);
$("#query").addEventListener("input", showSeek);
$("#query").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); $("#query").blur(); seek(); } });
(async () => {
  let s = await refreshState();                 // this PC?
  if (!s) {                                     // no: the hosted dashboard → GitHub via Vercel
    REFRESH = "/api/pull"; LOCAL = false;
    s = await refreshState();
    if (!s?.available) return;
  }
  pullReady = true; updatePullUI();
  if (s.running) watchRefresh();
})();

// ───────────────────────── start ─────────────────────────
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
sb.auth.onAuthStateChange(async (event) => {
  if (event === "SIGNED_IN" || event === "SIGNED_OUT") { await loadSettings(); loadOffers(); loadNotifs(); }
});
window.addEventListener("hashchange", focusHash);
document.addEventListener("visibilitychange", () => { if (!document.hidden && state.owner) { loadNotifs(); } });
setInterval(() => !document.hidden && state.owner && loadNotifs(), 60000);

(async () => {
  localStorage.removeItem("budget");
  await loadSettings();
  setBudget(null, false);
  await loadOffers();
  loadNotifs();
})();
