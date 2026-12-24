import { createClient } from "https://esm.sh/@supabase/supabase-js@2";
import { normAr, payOf, savingOf, payForOrder, trustOf, hostOf, daysLeft, isStale, foldShops, SORTS, WEEK, weekday, waitDays, daysText } from "./logic.js";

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
const SHORT = { cafes: "كافيهات", delivery: "توصيل", groceries: "مقاضي", cinema: "سينما", streaming: "اشتراكات", events: "فعاليات", electronics: "إلكترونيات",
  fashion: "أزياء وعطور", home: "أثاث", travel: "سفر", telecom: "اتصالات", cars: "سيارات", health: "صحة", kids: "أطفال" };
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
const CITY = { riyadh: "الرياض", tabuk: "تبوك" };

const ALL_BUDGET = 100000;
const store = {   // small things kept on this device only
  get(k, d) { try { return JSON.parse(localStorage.getItem(`radar:${k}`)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(`radar:${k}`, JSON.stringify(v)); } catch { /* private mode */ } },
};
const state = {
  view: "home",     // home | saved | codes
  budget: null, query: "", city: store.get("city", ""), near: null, onlyFav: false, cat: "",
  official: false, noBank: false, priced: false, sort: "best", shown: 20,
  owner: false, settings: {}, all: [], offers: [], byId: new Map(), km: new Map(), found: null, loaded: false,
  saved: new Set(store.get("saved", [])), gone: new Set(store.get("gone", [])), uses: store.get("uses", []),
  pulling: false,   // a search is running now: an empty list means "not yet", not "nothing"
};
const myCards = () => (state.owner ? state.settings.my_cards : store.get("cards", [])) || [];

// ───────────────────────── helpers ─────────────────────────
function toast(msg, undo) {
  const t = $("#toast");
  t.textContent = msg; t.hidden = false;
  if (undo) { const b = document.createElement("button"); b.type = "button"; b.textContent = "تراجع"; b.onclick = () => { t.hidden = true; undo(); }; t.append(b); }
  (document.querySelector("dialog[open]") || document.body).append(t);   // an open sheet covers everything else
  clearTimeout(toast.t); toast.t = setTimeout(() => (t.hidden = true), undo ? 6000 : 2600);
}
function debounce(fn, ms) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; }
function ago(iso) {
  const m = Math.round((Date.now() - new Date(iso)) / 60000);
  if (m < 1) return "الحين"; if (m < 60) return `قبل ${m} دقيقة`;
  const h = Math.round(m / 60); if (h < 24) return `قبل ${h} ساعة`;
  const d = Math.round(h / 24); return d === 1 ? "أمس" : d === 2 ? "قبل يومين" : `قبل ${d} ${d <= 10 ? "أيام" : "يوم"}`;
}
function openSheet(id) { const d = $(id); if (!d.open) d.showModal(); }
document.querySelectorAll("dialog").forEach((d) => {
  d.addEventListener("click", (e) => { if (e.target === d || e.target.closest("[data-close]")) d.close(); });
});

// ───────────────────────── one offer ─────────────────────────
const DELIVERY = {
  jahez: ["جاهز", "https://www.jahez.net/"], hungerstation: ["هنقرستيشن", "https://hungerstation.com/"],
  keeta: ["كيتا", "https://www.keeta-global.com/"], mrsool: ["مرسول", "https://mrsool.co/"],
  toyou: ["تويو", "https://www.toyou.io/"], careem: ["كريم", "https://www.careem.com/"],
  thechefz: ["ذا شفز", "https://thechefz.co/"],
};
const isHttp = (u) => /^https?:\/\//i.test(u || "");
const OS = /iphone|ipad|ipod/i.test(navigator.userAgent) ? "ios" : /android/i.test(navigator.userAgent) ? "android" : "";
const CATICON = (id) => ic(`c-${CAT[id] ? id : "other"}`);

// A delivery-app-wide offer ("50% off on Keeta") has no single restaurant: name it after the app.
function titleFor(o) {
  const n = (o.restaurant_name || "").trim();
  const app = DELIVERY[o.channel];
  const unknown = !n || /غير معروف|unknown/i.test(n);
  if (app && (unknown || normAr(n) === normAr(app[0]))) return `كل المطاعم على ${app[0]}`;
  return unknown ? (FOOD_CATS.has(catOf(o)) ? "مطعم" : CAT[catOf(o)]?.label || "عرض") : n;
}

// The price tag. Yellow = a price you can count on; outlined = only a discount, the price depends on what you buy.
const upTo = (o) => /حتى|تصل|يصل/.test(o.description_ar || "");
function priceTag(o) {
  const { pay, from } = payOf(o);
  if (pay === 0) return `<div class="tagp"><b class="word">مجاني</b></div>`;
  if (pay != null) {
    const s = savingOf(o);
    return `<div class="tagp">${from ? "<small>من</small>" : ""}<b>${money(pay)}</b><small>ريال</small>${s ? `<s>${money(o.price_before)}</s>` : ""}</div>`;
  }
  if (o.discount_percent != null) return `<div class="tagp off"><small>${upTo(o) ? "خصم حتى" : "خصم"}</small><b dir="ltr">${money(o.discount_percent)}%</b></div>`;
  if (o.discount_amount != null) return `<div class="tagp off"><small>خصم</small><b>${money(o.discount_amount)}</b><small>ريال</small></div>`;
  if (o.offer_type === "bogo") return `<div class="tagp off"><b dir="ltr">1+1</b></div>`;
  if (o.offer_type === "free_item") return `<div class="tagp off"><b class="word">هدية</b></div>`;
  return `<div class="tagp off"><b class="word">عرض</b></div>`;
}
const TRUST = { official: ["رسمي", "shield"], several: ["أكثر من مصدر", "check"], single: ["مصدر واحد", "alert"] };
const trustBadge = (o) => { const t = trustOf(o); return `<span class="trust ${t}">${ic(TRUST[t][1])}${TRUST[t][0]}</span>`; };
function endsText(o) {
  const d = daysLeft(o);
  if (d == null) return "";
  return d <= 0 ? "ينتهي اليوم" : d === 1 ? "ينتهي بكرة" : d <= 10 ? `باقي ${d === 2 ? "يومين" : `${d} أيام`}` : "";
}
const dayNote = (o) => { const d = daysText(o); return !d ? "" : waitDays(o) ? `<span class="soon">${ic("clock")}${d}، مو اليوم</span>` : `<span>${ic("clock")}${d}</span>`; };
const heart = (o) => { const on = state.saved.has(o.id);
  return `<button class="heart ${on ? "on" : ""}" type="button" data-save="${o.id}" aria-pressed="${on}" aria-label="${on ? "شيل من المحفوظة" : "احفظ العرض"}">${ic("heart")}</button>`; };

function card(o, more = 0) {
  const km = state.km.get(o.id), ends = endsText(o);
  const notes = [
    dayNote(o),
    trustBadge(o),
    ends ? `<span class="soon">${ic("clock")}${ends}</span>` : "",
    km != null ? `<span>${ic("pin")}${km.toFixed(1)} كم</span>` : "",
    o.promo_code ? `<span>${ic("ticket")}كود</span>` : "",
    o.payment_method ? `<span>${ic("card")}${esc(CARDS[o.payment_method] || o.payment_method)}</span>` : "",
    o.new_users_only ? `<span>${ic("user")}أول طلب</span>` : "",
  ].join("");
  return `<article class="card" id="card-${o.id}">
    <span class="tile" data-cat="${esc(catOf(o))}">${CATICON(catOf(o))}</span>
    <div class="body">
      <h3><button class="hit" type="button" data-open="${o.id}">${esc(titleFor(o))}</button></h3>
      <p class="desc">${esc(o.description_ar)}</p>
      <div class="notes">${notes}</div>
    </div>
    <div class="side">${priceTag(o)}${heart(o)}</div>
    ${more ? `<button class="more-shop" type="button" data-shop="${esc(o.restaurant_name)}">وعنده بعد ${countLabel(more)}: شوف كل عروض ${esc(titleFor(o))}${ic("chev")}</button>` : ""}
  </article>`;
}

// Where to order. Main sites only: on a phone with the app installed, most of these open the app.
function orderAction(o) {
  const name = titleFor(o).startsWith("كل المطاعم") ? "المطعم" : titleFor(o);
  const delivery = DELIVERY[o.channel];
  const viaApp = o.app_only || o.channel === "restaurant_app";
  const go = FOOD_CATS.has(catOf(o)) ? "اطلب من" : "افتح";
  // A delivery-app offer whose link is only a tweet/article: the app itself is the better button.
  const linkIsElsewhere = delivery && isHttp(o.order_url) && !o.order_url.includes(hostOf(delivery[1]));
  if (isHttp(o.order_url) && !linkIsElsewhere) {
    // Name the place only when the link really goes there (a news article is just "the offer's link").
    const host = hostOf(o.order_url);
    const sameHost = (u) => !!host && hostOf(u) === host;
    if (delivery && sameHost(delivery[1])) return { url: o.order_url, label: `اطلب من ${delivery[0]}` };
    if (viaApp && /^(apps\.apple\.com|play\.google\.com)$/.test(host)) return { url: o.order_url, label: `افتح تطبيق ${name}` };
    if (o.restaurant_website && sameHost(o.restaurant_website)) return { url: o.order_url, label: `${go} موقع ${name}`, dest: host };
    return { url: o.order_url, label: "افتح رابط العرض", dest: host };   // a scraped link: show where it really goes
  }
  if (delivery) return { url: delivery[1], label: `اطلب من ${delivery[0]}`, hint: name === "المطعم" ? "" : `ابحث عن ${name} داخل التطبيق` };
  if (viaApp) {
    const app = OS === "ios" ? o.restaurant_app_ios : OS === "android" ? o.restaurant_app_android
      : o.restaurant_app_ios || o.restaurant_app_android;
    if (isHttp(app)) return { url: app, label: `حمّل تطبيق ${name}` };
    if (isHttp(o.restaurant_website)) return { url: o.restaurant_website, label: `موقع ${name}`, dest: hostOf(o.restaurant_website) };
    return { url: `https://www.google.com/search?q=${encodeURIComponent(`تطبيق ${name}`)}`, label: `دوّر على تطبيق ${name}` };
  }
  if (isHttp(o.restaurant_website)) return { url: o.restaurant_website, label: `${go} موقع ${name}`, dest: hostOf(o.restaurant_website) };
  const post = (o.sources || []).find((s) => isHttp(s.url));
  if (post) return { url: post.url, label: "شوف الإعلان الأصلي", dest: hostOf(post.url) };
  return null;
}

// ───────────────────────── the offer's own sheet ─────────────────────────
let openId = null;
function openOffer(id, again = false) {
  const o = state.byId.get(Number(id)); if (!o) return toast("هالعرض ما عاد موجود");
  openId = o.id;
  const act = orderAction(o), s = savingOf(o), { pay } = payOf(o), t = trustOf(o);
  const links = (o.sources || []).filter((x, i, a) => isHttp(x.url) && a.findIndex((y) => y.url === x.url) === i);
  const canCalc = ["percent", "amount_off"].includes(o.offer_type) && (o.discount_percent || o.discount_amount) && !(Number(o.price_after) > 0) && !upTo(o);
  const rules = [
    o.min_order ? `الحد الأدنى للطلب ${money(o.min_order)} ريال` : "",
    o.max_discount ? `أقصى خصم ${money(o.max_discount)} ريال` : "",
    o.payment_method ? `لازم تدفع بـ${CARDS[o.payment_method] || o.payment_method}` : "",
    o.new_users_only ? "لأول طلب فقط" : "",
    o.channel === "in_store" ? "في الفرع فقط" : o.app_only || o.channel === "restaurant_app" ? "من التطبيق فقط" : "",
    o.birthday_reward ? "هدية يوم الميلاد" : "",
    CITY[o.city] ? `في ${CITY[o.city]}` : "",
  ].filter(Boolean);
  const why = {
    official: ["قريناه من موقعهم الرسمي", "ومع كذا شيّك على الشروط قبل ما تدفع."],
    several: ["ذكره أكثر من مصدر", "بس ما شفناه في موقعهم الرسمي."],
    single: ["مصدر واحد بس", "وما قدرنا نأكده من موقعهم الرسمي. اسأل المحل قبل ما تروح."],
  }[t];
  $("#offerBody").innerHTML = `
    <div class="o-top"><span class="tile" data-cat="${esc(catOf(o))}">${CATICON(catOf(o))}</span>
      <div><h2 id="offerTitle">${esc(titleFor(o))}</h2><p class="muted">${esc(CAT[catOf(o)]?.label || "")}</p></div>
      <button class="icon-btn" type="button" data-close aria-label="إغلاق">${ic("x")}</button></div>
    <p class="o-desc">${esc(o.description_ar)}</p>
    ${waitDays(o) ? `<p class="notday">${ic("clock")}<span><b>مو اليوم.</b> العرض ${daysText(o)}، واليوم ${WEEK[weekday()]}. تأكد من المحل إنه يتكرر.</span></p>` : ""}
    <div class="o-price">${priceTag(o)}${s ? `<p><b>توفّر ${money(s.sar)} ريال</b><span class="muted">${s.pct}% أقل، حسب كلام المحل</span></p>`
      : pay == null ? `<p class="muted">السعر النهائي يعتمد على اللي تشتريه</p>` : ""}</div>
    ${canCalc ? `<div class="calc"><label for="calcIn">كم قيمة طلبك؟</label><div class="calc-row"><input type="number" id="calcIn" inputmode="decimal" min="1" placeholder="100"><output id="calcOut" for="calcIn">اكتب المبلغ وأحسب لك</output></div></div>` : ""}
    ${o.promo_code ? `<button class="code" type="button" data-copy="${esc(o.promo_code)}" aria-label="انسخ الكود ${esc(o.promo_code)}"><span>الكود</span><b dir="ltr">${esc(o.promo_code)}</b><span class="code-a">${ic("copy")}انسخ</span></button>` : ""}
    ${rules.length ? `<ul class="rules">${rules.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>` : ""}
    ${act ? `<a class="btn wide" href="${esc(act.url)}" target="_blank" rel="noopener noreferrer">${esc(act.label)}</a>
      ${act.hint || act.dest ? `<p class="hint center">${act.hint ? esc(act.hint) : `يفتح <bdi dir="ltr">${esc(act.dest)}</bdi>`}</p>` : ""}` : ""}
    <div class="o-acts">
      ${again ? `<button type="button" data-pick>${ic("shuffle")}غيره</button>` : ""}
      <button type="button" data-save="${o.id}" aria-pressed="${state.saved.has(o.id)}" class="${state.saved.has(o.id) ? "on" : ""}">${ic("heart")}<span>${state.saved.has(o.id) ? "محفوظ" : "احفظ"}</span></button>
      <button type="button" data-share="${o.id}">${ic("share")}شارك</button>
      <button type="button" data-used="${o.id}">${ic("check")}استخدمته</button>
      <button type="button" data-ended="${o.id}">${ic("x")}انتهى</button>
    </div>
    <section class="why ${t}"><h3>${ic(TRUST[t][1])}${why[0]}</h3><p>${why[1]}</p>
      <dl><div><dt>ينتهي</dt><dd>${o.ends_on ? `${esc(o.ends_on)}${endsText(o) ? ` (${endsText(o)})` : ""}` : "ما ذكروا تاريخ"}</dd></div>
        <div><dt>آخر مرة شفناه</dt><dd>${ago(o.last_seen_at || o.first_seen_at)}</dd></div>
        ${links.length ? `<div><dt>المصدر</dt><dd>${links.map((x) => `<a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer" dir="ltr">${esc(hostOf(x.url))}</a>`).join("، ")}</dd></div>` : ""}</dl></section>
    ${o.restaurant_id && state.owner ? `<button class="btn ghost wide" type="button" data-fav="${o.restaurant_id}" aria-pressed="${!!o.is_favorite}">${ic("star")}${o.is_favorite ? "شيل المطعم من مفضلتي" : "نبّهني بعروض هالمطعم"}</button>` : ""}`;
  const d = $("#offerPanel");
  if (!d.open) { history.pushState({ offer: o.id }, "", `#offer-${o.id}`); d.showModal(); }   // the phone's back button closes it
  else history.replaceState({ offer: o.id }, "", `#offer-${o.id}`);
  d.scrollTop = 0;
}
$("#offerPanel").addEventListener("close", () => {
  openId = null;
  if (history.state?.offer) history.back(); else if (location.hash) history.replaceState(null, "", location.pathname + location.search);
});
window.addEventListener("popstate", () => { if ($("#offerPanel").open && !history.state?.offer) $("#offerPanel").close(); });
$("#offerBody").addEventListener("input", (e) => {
  if (e.target.id !== "calcIn") return;
  const o = state.byId.get(openId), total = Number(e.target.value), out = $("#calcOut");
  if (!o || !(total > 0)) { out.textContent = "اكتب المبلغ وأحسب لك"; return; }
  const pay = payForOrder(o, total);
  out.innerHTML = pay == null ? `أقل من الحد الأدنى (${money(o.min_order)} ريال)` : `تدفع <b>${money(pay)}</b> ريال وتوفّر ${money(total - pay)}`;
});

function toggleSaved(id) {
  const on = !state.saved.has(id);
  on ? state.saved.add(id) : state.saved.delete(id);
  store.set("saved", [...state.saved]);
  document.querySelectorAll(`[data-save="${id}"]`).forEach((b) => {
    b.classList.toggle("on", on); b.setAttribute("aria-pressed", on);
    const t = b.querySelector("span"); if (t) t.textContent = on ? "محفوظ" : "احفظ";
  });
  if (state.view === "saved") render();
  toast(on ? "انحفظ العرض" : "انشال من المحفوظة");
}
async function share(id) {
  const o = state.byId.get(id); if (!o) return;
  const url = `${location.origin}${location.pathname}#offer-${id}`;
  const text = `${titleFor(o)}: ${o.description_ar}${o.promo_code ? `\nالكود: ${o.promo_code}` : ""}`;
  if (navigator.share) { try { await navigator.share({ title: titleFor(o), text, url }); } catch { /* closed the share sheet */ } return; }
  try { await navigator.clipboard.writeText(`${text}\n${url}`); toast("نسخت العرض، الصقه وين ما تبي"); } catch { toast("ما قدرت أنسخ"); }
}
function markUsed(id) {
  const o = state.byId.get(id); if (!o) return;
  const total = Number($("#calcIn")?.value) || 0, pay = total ? payForOrder(o, total) : null;
  const sar = pay != null ? total - pay : savingOf(o)?.sar || 0;
  if (!sar && $("#calcIn")) { $("#calcIn").focus(); return toast("اكتب قيمة طلبك أول عشان أحسب توفيرك"); }
  const use = { id, name: titleFor(o), sar: Math.round(sar * 100) / 100, at: new Date().toISOString() };
  state.uses.push(use); store.set("uses", state.uses);
  toast(sar ? `ألف عافية، وفّرت ${money(use.sar)} ريال` : "سجّلته", () => { state.uses = state.uses.filter((u) => u !== use); store.set("uses", state.uses); render(); });
  if (state.view === "saved") render();
}
// "It's over": hidden on this device; when the owner says it, hidden for everyone (never deleted).
async function markEnded(id) {
  state.gone.add(id); store.set("gone", [...state.gone]);
  $("#offerPanel").close(); render();
  const owner = state.owner;
  if (owner) { const { error } = await sb.from("offers").update({ hidden: true }).eq("id", id); if (error) toast("انخفى عندك بس، ما انحفظ للكل"); }
  toast("شكرًا، أخفيته", async () => {
    state.gone.delete(id); store.set("gone", [...state.gone]);
    if (owner) await sb.from("offers").update({ hidden: false }).eq("id", id);
    render();
  });
}
// "اختر لي": one food offer with a real price, within the budget.
function pickForMe() {
  const pool = state.all.filter((o) => { const { pay, from } = payOf(o); return FOOD_CATS.has(catOf(o)) && pay > 0 && !from && pay <= (state.budget ?? 40) && o.id !== openId && visible(o) && !waitDays(o); });
  if (!pool.length) return toast("ما لقيت أكل بسعر واضح بهالميزانية");
  openOffer(pool[Math.floor(Math.random() * pool.length)].id, true);
}

// ───────────────────────── finding ─────────────────────────
// Arabic counting: عرض واحد، عرضين، 3 عروض، 11 عرض
const countLabel = (n) => (n === 1 ? "عرض واحد" : n === 2 ? "عرضين" : `${n} ${n % 100 >= 3 && n % 100 <= 10 ? "عروض" : "عرض"}`);
const visible = (o) => !state.gone.has(o.id) && !isStale(o) && !((daysLeft(o) ?? 0) < waitDays(o) && o.ends_on);   // over, or over before its next day comes
// A chain-wide offer (city unknown) runs in every city, so a city filter keeps it.
function keep(o) {
  const cards = myCards();
  return visible(o) && (!state.city || o.city === state.city || !o.city || o.city === "unknown")
    && (!state.onlyFav || o.is_favorite) && (!state.cat || catOf(o) === state.cat)
    && (!state.official || trustOf(o) === "official") && (!state.noBank || !o.payment_method)
    && (!state.priced || payOf(o).pay != null)
    && (!o.payment_method || !cards.length || cards.includes(o.payment_method));
}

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

// Everything live is loaded once; budget, categories, filters and sorting then answer instantly, without the network.
const COLS = "id,restaurant_id,restaurant_name,restaurant_label,city,description_ar,items,food_tags,search_text,price_before,price_after,"
  + "discount_percent,discount_amount,max_discount,min_order,promo_code,new_users_only,app_only,channel,offer_type,starts_on,ends_on,"
  + "first_seen_at,last_seen_at,payment_method,birthday_reward,order_url,category,sources,is_favorite,"
  + "restaurant_app_ios,restaurant_app_android,restaurant_website";
async function pages(query) {   // the database answers 1000 rows at a time
  const out = [];
  for (let i = 0; ; i += 1000) {
    const { data, error } = await query().range(i, i + 999);
    if (error) throw error;
    out.push(...data);
    if (data.length < 1000) return out;
  }
}
async function loadOffers(quiet) {
  if (quiet !== true && !state.loaded) $("#offers").innerHTML = '<div class="skeleton" aria-hidden="true"><i></i><i></i><i></i></div>'.repeat(5);
  try {
    state.all = await pages(() => sb.from("offers_view").select(COLS).eq("expired", false).order("id"));
  } catch (err) {
    if (state.loaded) return toast("ما قدرت أحدّث العروض");
    $("#offers").innerHTML = `<div class="empty">${ic("alert")}<b>ما قدرت أجيب العروض</b>تأكد من النت وجرّب مرة ثانية.<button class="btn" type="button" data-retry>جرّب مرة ثانية</button></div>`;
    return;
  }
  state.loaded = true;
  state.byId = new Map(state.all.map((o) => [o.id, o]));
  counts();
  await refresh();
  focusHash();
}
// The typed words (fuzzy, in the database) and distances from you.
let asked = 0;
async function refresh() {
  const q = state.query.replace(/ڤ/g, "ف"), me = ++asked;
  if (!q && !state.near) { state.found = null; state.km = new Map(); render(); return; }
  const args = { p_budget: ALL_BUDGET, p_query: q || null, p_cards: null,
    p_lat: state.near?.lat ?? null, p_lon: state.near?.lon ?? null, p_max_km: null };
  try {
    const [main, unclear] = await Promise.all([
      pages(() => sb.rpc("offers_within_budget", args).select("id:offer->id,distance_km")),
      q ? pages(() => sb.rpc("unclear_offers", { p_query: q }).select("id")) : [],
    ]);
    if (me !== asked) return;                       // you typed something newer meanwhile
    state.km = new Map(main.filter((r) => r.distance_km != null).map((r) => [r.id, r.distance_km]));
    state.found = q ? new Set([...main, ...unclear].map((r) => r.id)) : null;
    render();
  } catch { if (me === asked) toast("البحث ما اشتغل، جرّب مرة ثانية"); }
}
const refreshSoon = debounce(refresh, 300);

const waitDays0 = (o) => waitDays(o) > 0;   // runs on other days, not today
/** The offers for what's on screen now: {list, related, unpriced, later}. */
function choose() {
  const q = state.query, wc = wordCategory(q);
  let list = state.all.filter((o) => keep(o) && (!state.found || state.found.has(o.id))), related = [];
  if (state.near) {
    const max = state.owner && state.settings.max_distance_km;
    list = list.filter((o) => state.km.has(o.id) && (!max || state.km.get(o.id) <= max));
  }
  const text = (o) => normAr(`${o.restaurant_name} ${o.description_ar} ${(o.items || []).join(" ")}`);
  let first = null;                                  // what must come before the rest, whatever the sort
  if (q) {
    const hits = restaurantHits(q, list);
    if (hits) list = list.filter((o) => hits.has(o.id));
    if (isFood(q)) list = list.filter((o) => EATS.has(catOf(o)) || text(o).includes(normAr(q)));   // «بيتزا» looks like «بيت» to the fuzzy search
    const words = exactWords(q);
    if (words.length && !wc) {   // a product, film or shop by name: the ones that really name it, look-alikes after
      const named = (o) => { const t = skelWords(`${o.restaurant_name} ${o.restaurant_label} ${o.description_ar} ${(o.items || []).join(" ")}`); return words.every((w) => t.includes(w)); };
      const exact = new Set(list.filter((o) => named(o) || hits?.has(o.id)));
      related = list.filter((o) => !exact.has(o)); list = [...exact];
    }
    if (wc) { list = list.filter((o) => o.category === wc || text(o).includes(normAr(q))); first = (o) => text(o).includes(normAr(q)); }
  }
  if (state.view === "codes") {
    const seen = new Set();
    const one = (o) => { const k = `${normAr(o.restaurant_name)}|${o.promo_code}`; return o.promo_code && !seen.has(k) && seen.add(k); };
    list = list.sort(SORTS.best).filter(one); related = [];
  }
  let unpriced = [], later = [];
  if (state.budget != null) {
    const fits = (o) => { const { pay } = payOf(o); return pay != null && pay <= state.budget; };
    unpriced = list.filter((o) => payOf(o).pay == null);
    list = list.filter(fits); related = related.filter(fits);
  }
  const by = state.near && state.sort === "best" ? (a, b) => state.km.get(a.id) - state.km.get(b.id) : SORTS[state.sort] || SORTS.best;
  if (!q && state.view === "home") { later = list.filter(waitDays0); list = list.filter((o) => !waitDays0(o)); }
  const sort = (x) => x.sort((a, b) => waitDays0(a) - waitDays0(b) || (first ? first(b) - first(a) : 0) || by(a, b));
  return { list: sort(list), related: sort(related).slice(0, 8), unpriced: sort(unpriced), later: later.sort((a, b) => waitDays(a) - waitDays(b) || by(a, b)) };
}

const filterCount = () => [state.city, state.near, state.onlyFav, state.official, state.noBank, state.priced].filter(Boolean).length;
const isHome = () => state.view === "home" && !state.query && !state.cat && state.budget == null && !filterCount() && state.sort === "best";

// Home rails: at most one offer per shop, and a rail with fewer than 3 offers isn't worth a heading.
const RAILS = [
  ["أكل بأقل من 25 ريال", (o) => { const { pay, from } = payOf(o); return FOOD_CATS.has(catOf(o)) && pay > 0 && pay <= 25 && !from; }, SORTS.best, () => { setCat("restaurants"); setBudget(25); }],
  ["ينتهي قريب", (o) => { const d = daysLeft(o); return d != null && d >= 0 && d <= 3; }, (a, b) => daysLeft(a) - daysLeft(b) || SORTS.best(a, b), () => setSort("ending")],
  ["أكبر توفير", (o) => { const s = savingOf(o); return s && s.pct >= 30 && s.sar >= 10; }, (a, b) => savingOf(b).pct - savingOf(a).pct, () => setSort("saving")],
  ["من المواقع الرسمية", (o) => trustOf(o) === "official", SORTS.best, () => { state.official = true; syncFilters(); }],
];
function rails() {
  const pool = state.all.filter((o) => keep(o) && !waitDays(o));
  return RAILS.map(([title, test, by], i) => {
    const list = foldShops(pool.filter(test).sort(by), 1).slice(0, 8);
    return list.length < 3 ? "" : `<section class="rail"><div class="rail-head"><h2>${title}</h2><button type="button" class="link" data-rail="${i}">الكل</button></div>
      <div class="rail-row">${list.map(({ o }) => `<article class="mini">
        <div class="mini-top">${priceTag(o)}${heart(o)}</div>
        <h3><button class="hit" type="button" data-open="${o.id}">${esc(titleFor(o))}</button></h3>
        <p class="desc">${esc(o.description_ar)}</p>
        <div class="notes">${endsText(o) ? `<span class="soon">${ic("clock")}${endsText(o)}</span>` : trustBadge(o)}</div></article>`).join("")}</div></section>`;
  }).join("");
}

function render() {
  if (!state.loaded) return;
  document.body.dataset.view = state.view;
  document.querySelectorAll("[data-tab]").forEach((b) => (b.dataset.tab === state.view ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current")));
  if (state.view === "saved") return renderSaved();
  const { list, related, unpriced, later } = choose();
  state.offers = list;
  const home = isHome();
  $("#rails").innerHTML = home ? rails() : "";
  $("#countTitle").textContent = !list.length ? (state.view === "codes" ? "الأكواد" : "العروض")
    : home ? `كل العروض (${list.length})` : state.view === "codes" ? `${list.length} كود خصم`
      : state.budget != null ? `${countLabel(list.length)} بـ${money(state.budget)} ريال أو أقل` : countLabel(list.length);
  const folded = state.view === "codes" ? list.map((o) => ({ o })) : foldShops(list, state.query ? 6 : 2);
  const draw = state.view === "codes" ? ({ o }) => codeRow(o) : ({ o, more }) => card(o, more);
  $("#offers").innerHTML = folded.length ? folded.slice(0, state.shown).map(draw).join("") : emptyHtml();
  $("#moreBtn").hidden = folded.length <= state.shown;
  $("#related").innerHTML = related.length ? `<h2>قريب من اللي تبيه</h2><div class="offers">${related.map((o) => card(o)).join("")}</div>` : "";
  $("#laterBox").hidden = !later.length;
  if (later.length && !list.length) $("#laterBox").open = true;
  $("#laterCount").textContent = `(${later.length})`;
  $("#later").innerHTML = later.map((o) => card(o)).join("");
  $("#unpricedBox").hidden = !unpriced.length;
  $("#unpricedCount").textContent = `(${unpriced.length})`;
  $("#unpriced").innerHTML = foldShops(unpriced, 1).slice(0, 30).map(({ o, more }) => card(o, more)).join("");
  showSeek();
}
const codeRow = (o) => `<article class="card coderow" id="card-${o.id}">
    <span class="tile" data-cat="${esc(catOf(o))}">${CATICON(catOf(o))}</span>
    <div class="body"><h3><button class="hit" type="button" data-open="${o.id}">${esc(titleFor(o))}</button></h3>
      <p class="desc">${esc(o.description_ar)}</p></div>
    <button class="code" type="button" data-copy="${esc(o.promo_code)}" aria-label="انسخ كود ${esc(titleFor(o))}: ${esc(o.promo_code)}"><b dir="ltr">${esc(o.promo_code)}</b>${ic("copy")}</button>
  </article>`;
function renderSaved() {
  const list = [...state.saved].reverse().map((id) => state.byId.get(id)).filter((o) => o && !state.gone.has(o.id));
  const over = state.saved.size - list.length;
  const month = new Date().toISOString().slice(0, 7);
  const sum = (u) => u.reduce((n, x) => n + x.sar, 0);
  $("#rails").innerHTML = `<section class="sum"><div><b>${money(sum(state.uses.filter((u) => u.at.startsWith(month))))}</b><span>ريال وفّرتها هالشهر</span></div>
    <p class="muted">${state.uses.length ? `استخدمت ${countLabel(state.uses.length)}، ومجموع توفيرك ${money(sum(state.uses))} ريال.` : "إذا استخدمت عرض، افتحه واضغط «استخدمته» وأحسب لك كم وفّرت."}</p></section>`;
  $("#countTitle").textContent = list.length ? `المحفوظة (${list.length})` : "المحفوظة";
  $("#offers").innerHTML = list.length ? list.map((o) => card(o)).join("")
    : `<div class="empty">${ic("heart")}<b>ما حفظت شي للحين</b>اضغط القلب على أي عرض وتلقاه هنا.</div>`;
  if (over > 0) $("#offers").insertAdjacentHTML("beforeend", `<p class="hint">${countLabel(over)} من المحفوظة انتهى. <button class="link" type="button" data-clean>شيلها</button></p>`);
  $("#related").innerHTML = ""; $("#moreBtn").hidden = $("#laterBox").hidden = $("#unpricedBox").hidden = $("#seekBar").hidden = true;
}

function emptyHtml() {
  const box = (title, body) => `<div class="empty">${ic("search")}<b>${title}</b>${body}</div>`;
  if (state.pulling) return `<div class="empty searching">${ic("refresh")}<b>${state.query ? `أدوّر على «${esc(state.query)}» الحين…` : "أدوّر لك الحين…"}</b>أول ما ألقى شي يطلع هنا. ممكن ياخذ دقيقتين.</div>`;
  const clear = filterCount() || state.budget != null ? '<button class="btn ghost" type="button" data-clear>شيل الفلاتر والميزانية</button>' : "";
  if (state.query) return box(state.budget != null ? `ما لقيت «${esc(state.query)}» بـ${money(state.budget)} ريال` : `ما لقيت «${esc(state.query)}»`,
    (seekWord() ? `أقدر أدوّره لك في النت.<button class="btn" type="button" data-seek>${ic("search")}دوّر على «${esc(seekWord())}» في النت</button>` : "جرّب كلمة ثانية.") + clear);
  if (state.onlyFav) return box("ما فيه عروض من مفضلتك الحين", `أول ما ينزل عرض يوصلك تنبيه.${clear}`);
  if (state.budget != null) return box(`ما فيه سعر واضح بـ${money(state.budget)} ريال أو أقل`, `ارفع الميزانية شوي.${clear}`);
  return box("ما فيه عروض هنا الحين", clear || "الأداة تدوّر كل ساعة. ارجع بعدين.");
}

function focusHash() {
  const m = location.hash.match(/^#offer-(\d+)$/);
  if (!m || openId === Number(m[1])) return;
  if (state.byId.has(Number(m[1]))) { history.replaceState(null, "", location.pathname + location.search); openOffer(Number(m[1])); }
  else if (state.loaded) { history.replaceState(null, "", location.pathname + location.search); toast("هالعرض انتهى أو انشال"); }
}

// ───────────────────────── controls ─────────────────────────
const changed = () => { state.shown = 20; render(); };
const BUDGETS = [["", "الكل"], [10, "10"], [25, "25"], [50, "50"], [100, "100"], [200, "200"]];
$("#budgets").innerHTML = BUDGETS.map(([v, l]) => `<button type="button" data-budget="${v}">${l}</button>`).join("");
function setBudget(v) {
  v = v === null || v === "" || !(Number(v) > 0) ? null : Math.min(ALL_BUDGET, Math.round(Number(v) * 100) / 100);
  state.budget = v;
  const preset = BUDGETS.some(([b]) => b === v) || v == null;
  $("#budget").value = preset ? "" : v;
  $("#budget").parentElement.classList.toggle("on", !preset);
  document.querySelectorAll("[data-budget]").forEach((b) => { const on = preset && b.dataset.budget === String(v ?? ""); b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); });
  changed();
}
$("#budgets").addEventListener("click", (e) => { const b = e.target.closest("[data-budget]"); if (b) setBudget(b.dataset.budget); });
$("#budget").addEventListener("input", debounce((e) => { const typed = $("#budget").value; setBudget(typed); if (typed && document.activeElement === $("#budget")) $("#budget").value = typed; }, 350));
$("#pickBtn").addEventListener("click", pickForMe);

$("#cats").innerHTML = [["", "الكل"], ...CATS]
  .map(([id, label]) => `<button type="button" class="cat" data-cat="${id}" aria-pressed="${!id}"><span class="tile" data-cat="${id}">${ic(id ? `c-${id}` : "grid")}</span><span>${SHORT[id] || label}</span></button>`).join("");
function counts() {   // a category with nothing in it now isn't offered
  const n = {}; for (const o of state.all) if (visible(o)) n[catOf(o)] = (n[catOf(o)] || 0) + 1;
  document.querySelectorAll("#cats .cat").forEach((b) => { if (b.dataset.cat) b.hidden = !n[b.dataset.cat]; });
}
$("#cats").addEventListener("click", (e) => { const b = e.target.closest(".cat"); if (b) { setCat(b.dataset.cat); changed(); } });
function setCat(id) {
  state.cat = id;
  document.querySelectorAll("#cats .cat").forEach((c) => c.setAttribute("aria-pressed", c.dataset.cat === id));
  const food = FOOD_CATS.has(id);
  $("#chips").hidden = !food;
  if (!food && FOODS.some(([w]) => w === state.query)) setQuery("");
  $("#query").placeholder = id ? `دوّر في ${CAT[id].label}` : "مطعم، منتج، فيلم، محل…";
}
function setQuery(text) {
  $("#query").value = text; state.query = text; state.shown = 20;
  document.querySelectorAll("#chips .chip").forEach((c) => { const on = c.dataset.food === text; c.classList.toggle("on", on); c.setAttribute("aria-pressed", on); });
}
$("#chips").innerHTML = FOODS.map(([w]) => `<button type="button" class="chip" data-food="${w}" aria-pressed="false">${w}</button>`).join("");
$("#chips").addEventListener("click", (e) => {
  const b = e.target.closest("[data-food]"); if (!b) return;
  setQuery(state.query === b.dataset.food ? "" : b.dataset.food); refresh();
});
$("#query").addEventListener("input", (e) => {
  const v = e.target.value; setQuery(v.trim()); e.target.value = v;
  if (state.view === "saved") state.view = "home";
  refreshSoon();
});
function setSort(v) { state.sort = v; $("#sort").value = v; }
$("#sort").addEventListener("change", (e) => { state.sort = e.target.value; changed(); });
$("#moreBtn").addEventListener("click", () => { state.shown += 20; render(); });

// Filters sheet
function syncFilters() {
  document.querySelectorAll("#filterPanel [data-city]").forEach((x) => { const on = x.dataset.city === state.city; x.classList.toggle("on", on); x.setAttribute("aria-pressed", on); });
  for (const [id, key] of [["#fOfficial", "official"], ["#fPriced", "priced"], ["#fNoBank", "noBank"], ["#fNear", "near"], ["#fFav", "onlyFav"]]) $(id).checked = !!state[key];
  $("#fFavRow").hidden = !state.owner;
  const cards = new Set(myCards());
  $("#fCards").innerHTML = Object.entries(CARDS).map(([k, v]) => `<button type="button" class="chip ${cards.has(k) ? "on" : ""}" data-mycard="${k}" aria-pressed="${cards.has(k)}">${v}</button>`).join("");
  const n = filterCount(); $("#filterCount").hidden = !n; $("#filterCount").textContent = n;
}
$("#btnFilter").addEventListener("click", () => { syncFilters(); openSheet("#filterPanel"); });
$("#filterPanel").addEventListener("click", async (e) => {
  const c = e.target.closest("[data-city]");
  if (c) { state.city = c.dataset.city; store.set("city", state.city); syncFilters(); changed(); }
  const k = e.target.closest("[data-mycard]");
  if (k) {
    const cards = new Set(myCards()); cards.has(k.dataset.mycard) ? cards.delete(k.dataset.mycard) : cards.add(k.dataset.mycard);
    if (state.owner) {
      state.settings.my_cards = [...cards];
      const { error } = await sb.from("settings").upsert([{ key: "my_cards", value: [...cards] }], { onConflict: "key" });
      if (error) toast("ما انحفظت بطاقاتك");
    } else store.set("cards", [...cards]);
    syncFilters(); changed();
  }
});
for (const [id, key] of [["#fOfficial", "official"], ["#fPriced", "priced"], ["#fNoBank", "noBank"], ["#fFav", "onlyFav"]]) {
  $(id).addEventListener("change", (e) => { state[key] = e.target.checked; syncFilters(); changed(); });
}
$("#fNear").addEventListener("change", async (e) => {
  if (!e.target.checked) state.near = null;
  else {
    toast("أحدد موقعك…");
    state.near = await whereAmI();
    if (!state.near) toast("ما قدرت أحدد موقعك. اسمح للموقع من إعدادات المتصفح");
  }
  syncFilters(); refresh();
});
function clearFilters() {
  Object.assign(state, { city: "", near: null, onlyFav: false, official: false, noBank: false, priced: false });
  store.set("city", ""); setSort("best"); syncFilters(); setBudget(null); refresh();
}
$("#fClear").addEventListener("click", clearFilters);

function goTo(view) {
  state.view = view; state.shown = 20; render();
  scrollTo({ top: 0 });
}
document.querySelector(".tabs").addEventListener("click", (e) => {
  const b = e.target.closest("[data-tab]"); if (!b) return;
  if (b.dataset.tab === "home" && state.view === "home") { setCat(""); setQuery(""); clearFilters(); scrollTo({ top: 0, behavior: "smooth" }); return; }
  goTo(b.dataset.tab);
});

document.addEventListener("click", async (e) => {
  const at = (s) => e.target.closest(s);
  let b;
  if ((b = at("[data-copy]"))) {
    try { await navigator.clipboard.writeText(b.dataset.copy); toast("نسخت الكود"); }
    catch { toast(`ما قدرت أنسخ، الكود: ${b.dataset.copy}`); }
  } else if ((b = at("[data-save]"))) toggleSaved(Number(b.dataset.save));
  else if ((b = at("[data-share]"))) share(Number(b.dataset.share));
  else if ((b = at("[data-used]"))) markUsed(Number(b.dataset.used));
  else if ((b = at("[data-ended]"))) markEnded(Number(b.dataset.ended));
  else if (at("[data-pick]")) pickForMe();
  else if ((b = at("[data-shop]"))) { setCat(""); setQuery(b.dataset.shop); state.view = "home"; scrollTo({ top: 0 }); refresh(); }
  else if ((b = at("[data-rail]"))) { RAILS[b.dataset.rail][3](); changed(); scrollTo({ top: 0 }); }
  else if (at("[data-clear]")) clearFilters();
  else if (at("[data-retry]")) loadOffers();
  else if (at("[data-clean]")) { state.saved = new Set([...state.saved].filter((id) => state.byId.has(id) && !state.gone.has(id))); store.set("saved", [...state.saved]); render(); }
  else if ((b = at("[data-fav]"))) toggleFavorite(Number(b.dataset.fav), b.getAttribute("aria-pressed") !== "true");
  else if ((b = at("[data-open]"))) openOffer(Number(b.dataset.open));
});

// ───────────────────────── favorites ─────────────────────────
let restaurants = null;
async function toggleFavorite(id, on) {
  if (!state.owner) { toast("سجّل دخول عشان تحفظ مفضلتك"); openMenu(); return; }
  const { error } = await sb.from("restaurants").update({ favorite: on }).eq("id", id);
  if (error) return toast("ما انحفظ: " + error.message);
  if (restaurants) { const r = restaurants.find((x) => x.id === id); if (r) r.favorite = on; renderFavs(); }
  toast(on ? "انضاف للمفضلة" : "انشال من المفضلة");
  await loadOffers(true);
  if (openId) openOffer(openId);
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
$("#btnFavs").addEventListener("click", () => { $("#menuPanel").close(); state.owner ? openFavs() : (toast("سجّل دخول عشان تتابع مطاعمك"), openMenu()); });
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
$("#notifs").addEventListener("click", (e) => { if (e.target.closest("[data-goto]")) { $("#bellPanel").close(); setTimeout(focusHash, 80); } });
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
  toast("انحفظت الإعدادات ✓"); $("#menuPanel").close(); syncFilters(); render();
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
  live_search: "صفحات العروض المجمّعة", chain_sites: "مواقع المطاعم الرسمية", link_check: "فحص الروابط اليومي", process: "قراءة العروض (Gemini)", alerts: "التنبيهات", apify: "انستقرام وتيك توك وإكس", snapchat: "سناب" };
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
  if (state.loaded && state.view !== "saved" && !state.offers.length) $("#offers").innerHTML = emptyHtml();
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
  canPull = show; refreshBtn.disabled = !show || state.pulling; $("#shotBtn").hidden = !(show && LOCAL);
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
$("#shotBtn").addEventListener("click", () => { $("#menuPanel").close(); openSheet("#shotPanel"); });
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
  state.city = city; state.near = near; state.view = "home";
  if (text) setCat("");
  setQuery(text); syncFilters();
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
  refresh();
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
  $("#seekBar").hidden = !q || state.pulling || !state.offers.length || state.view === "saved";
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
  if (!q || state.pulling || refreshBtn.disabled || state.offers.length || state.budget != null || state.city || state.near || filterCount()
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
  if (event === "SIGNED_IN" || event === "SIGNED_OUT") { await loadSettings(); syncFilters(); loadOffers(true); loadNotifs(); }
});
window.addEventListener("hashchange", focusHash);
document.addEventListener("visibilitychange", () => { if (!document.hidden && state.owner) { loadNotifs(); } });
setInterval(() => !document.hidden && state.owner && loadNotifs(), 60000);

(async () => {
  setBudget(null); setCat(""); syncFilters();
  await Promise.all([loadSettings(), loadOffers()]);
  syncFilters(); render();
  loadNotifs();
})();
