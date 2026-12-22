// Vercel function: the dashboard's "دوّر الحين" button → GitHub Actions (.github/workflows/pull.yml).
//
//   GET  /api/pull   → {available, running, step, started_at, finished_at, error}   (no secrets, no data)
//   POST /api/pull   → starts a pull. OWNER ONLY: needs the signed-in owner's Supabase token.
//
// Safety:
//   - The GitHub token lives only in Vercel's environment (GITHUB_TOKEN), never in the page or the repo.
//     Give it the least it needs: a fine-grained token for this one repo with "Actions: read and write".
//   - Owner check: the token must belong to a Supabase user who can read the owner-only settings
//     (the same rule the database already enforces with RLS), so a visitor with the link can't run it.
//   - The choice is rebuilt field by field from a short allow-list; nothing else reaches the workflow,
//     and the workflow receives it as an environment variable, not as part of a command.
//   - One pull at a time, and at most PULLS_PER_DAY a day (default 20), so nobody can drain Apify/Gemini.
//
//   - The repo is public, so run inputs are public: the choice (with your position) is sent ENCRYPTED
//     (AES-256-GCM with PULL_KEY, the same secret in Vercel and GitHub); only the workflow can read it.
//
// Vercel env: GITHUB_TOKEN, GITHUB_REPO ("owner/name"), SUPABASE_URL, SUPABASE_ANON_KEY, PULL_KEY,
//             optional GITHUB_REF (default "main"), PULLS_PER_DAY (default 20).

import { createCipheriv, randomBytes } from "node:crypto";

const GH = "https://api.github.com";
const WORKFLOW = "pull.yml";
const CITIES = new Set(["", "riyadh", "tabuk"]);
const RADII = [1, 3, 5, 10];
const FOODS = new Set(["", "بيتزا", "برقر", "لحم", "شاورما", "بروستد", "قهوة", "حلويات", "سوشي", "مندي", "فطور", "آيس كريم"]);
const FIELDS = new Set(["city", "food", "restaurant", "lat", "lon", "radius_km"]);
const MAX_BODY = 2000;

const env = (k, d = "") => (process.env[k] || d).trim();
const ghHeaders = () => ({
  Authorization: `Bearer ${env("GITHUB_TOKEN")}`,
  Accept: "application/vnd.github+json",
  "X-GitHub-Api-Version": "2022-11-28",
  "User-Agent": "offers-radar",
});

function send(res, code, body) {
  res.setHeader("Content-Type", "application/json; charset=utf-8");
  res.setHeader("Cache-Control", "no-store");
  res.status(code).send(JSON.stringify(body));
}

const configured = () => ["GITHUB_TOKEN", "GITHUB_REPO", "SUPABASE_URL", "SUPABASE_ANON_KEY", "PULL_KEY"].every((k) => env(k));

// base64url(iv[12] + ciphertext + tag[16]); pipeline/pull.py decrypt_choice reads it.
function seal(text) {
  const key = Buffer.from(env("PULL_KEY"), "base64url");
  if (key.length !== 32) throw new Error("PULL_KEY must be 32 bytes");
  const iv = randomBytes(12);
  const c = createCipheriv("aes-256-gcm", key, iv);
  const body = Buffer.concat([c.update(text, "utf8"), c.final()]);
  return Buffer.concat([iv, body, c.getAuthTag()]).toString("base64url");
}

// Letters, digits and spaces only, at most 40 characters (same rule as pipeline/pull.py).
const term = (v) => String(v ?? "").replace(/[^\p{L}\p{N}\s]/gu, " ").replace(/\s+/g, " ").trim().slice(0, 40);

// Don't trust the browser: the reason a choice is refused (→ 400), or null. Same rules as pipeline/pull.py.
function badChoice(b) {
  if (!b || typeof b !== "object" || Array.isArray(b)) return "bad body";
  if (Object.keys(b).some((k) => !FIELDS.has(k))) return "unknown field";
  if (b.city != null && !CITIES.has(b.city)) return "bad city";
  if (b.food != null && !FOODS.has(b.food)) return "bad food";
  if (b.restaurant != null && (typeof b.restaurant !== "string" || b.restaurant.length > 60)) return "bad restaurant";
  if (b.lat != null || b.lon != null) {
    const lat = Number(b.lat), lon = Number(b.lon);
    if (!Number.isFinite(lat) || !Number.isFinite(lon) || Math.abs(lat) > 90 || Math.abs(lon) > 180) return "bad position";
  }
  if (b.radius_km != null && !RADII.includes(b.radius_km)) return "bad radius";
  return null;
}

// Error details only on Preview deployments (for testing); the live site says something general.
const detail = (msg, why) => (env("VERCEL_ENV") === "preview" && why ? `${msg} (${why})` : msg);

function cleanChoice(b) {
  const out = {};
  const city = String(b?.city ?? "");
  if (CITIES.has(city) && city) out.city = city;
  if (term(b?.food)) out.food = term(b.food);
  if (term(b?.restaurant)) out.restaurant = term(b.restaurant);
  const lat = Number(b?.lat), lon = Number(b?.lon);
  if (Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180) {
    out.lat = Math.round(lat * 1e4) / 1e4;   // ~11 m: enough for "near me", no more precise than needed
    out.lon = Math.round(lon * 1e4) / 1e4;
    const r = Number(b?.radius_km);
    out.radius_km = RADII.includes(r) ? r : 3;
  }
  return out;
}

async function isOwner(req) {
  const auth = String(req.headers.authorization || "");
  if (!/^Bearer [\w.-]{20,}$/.test(auth)) return false;
  const r = await fetch(`${env("SUPABASE_URL")}/rest/v1/settings?select=key&key=eq.alert_mode`, {
    headers: { apikey: env("SUPABASE_ANON_KEY"), Authorization: auth },
  }).catch(() => null);
  if (!r || !r.ok) return false;
  const rows = await r.json().catch(() => []);
  return Array.isArray(rows) && rows.length > 0;   // only the owner may read this setting (RLS)
}

async function runs(query = "") {
  const r = await fetch(`${GH}/repos/${env("GITHUB_REPO")}/actions/workflows/${WORKFLOW}/runs?per_page=20${query}`,
    { headers: ghHeaders() });
  if (!r.ok) throw new Error(`github ${r.status}`);
  return (await r.json()).workflow_runs || [];
}

async function status() {
  const [last] = await runs();
  if (!last) return { available: true, running: false };
  const running = last.status !== "completed";
  let step = null;
  if (running) {
    const j = await fetch(last.jobs_url, { headers: ghHeaders() }).then((r) => r.json()).catch(() => ({}));
    const steps = j.jobs?.[0]?.steps || [];
    step = (steps.find((s) => s.status === "in_progress") || {}).name
      || (last.status === "queued" ? "ينتظر دوره في GitHub" : "يبدأ");
  }
  return {
    available: true, running, step,
    started_at: last.run_started_at || last.created_at,
    finished_at: running ? null : last.updated_at,
    error: !running && last.conclusion && last.conclusion !== "success" ? "تعثّر جزء من التدوير" : null,
  };
}

export default async function handler(req, res) {
  if (!configured()) return send(res, 200, { available: false });
  try {
    if (req.method === "GET") return send(res, 200, await status());
    if (req.method !== "POST") return send(res, 405, { error: "method" });
    if (!(await isOwner(req))) return send(res, 401, { error: "سجّل دخول كمالك عشان تدوّر" });

    const recent = await runs();
    if (recent.some((r) => r.status !== "completed")) return send(res, 409, await status());
    const today = new Date(Date.now() + 3 * 3600e3).toISOString().slice(0, 10);   // Riyadh day
    const cap = Number(env("PULLS_PER_DAY", "20")) || 20;
    const todays = recent.filter((r) => new Date(Date.parse(r.created_at) + 3 * 3600e3).toISOString().slice(0, 10) === today);
    if (todays.length >= cap) return send(res, 429, { error: `وصلت حد التدوير اليوم (${cap} مرات). التدوير التلقائي شغال.` });

    let body = req.body ?? {};
    if (typeof body === "string") {
      if (body.length > MAX_BODY) return send(res, 400, { error: "طلب غير صالح" });
      try { body = JSON.parse(body || "{}"); } catch { return send(res, 400, { error: "طلب غير صالح" }); }
    }
    if (JSON.stringify(body).length > MAX_BODY) return send(res, 400, { error: "طلب غير صالح" });
    const why = badChoice(body);
    if (why) return send(res, 400, { error: detail("طلب غير صالح", why) });
    const choice = seal(JSON.stringify(cleanChoice(body)));
    const r = await fetch(`${GH}/repos/${env("GITHUB_REPO")}/actions/workflows/${WORKFLOW}/dispatches`, {
      method: "POST", headers: { ...ghHeaders(), "Content-Type": "application/json" },
      body: JSON.stringify({ ref: env("GITHUB_REF", "main"), inputs: { choice } }),
    });
    if (r.status !== 204) return send(res, 502, { error: detail("ما قدرت أكلّم GitHub", `github ${r.status}`) });
    return send(res, 202, { available: true, running: true, step: "ينتظر دوره في GitHub" });
  } catch (e) {
    console.error("pull failed:", e?.message);   // goes to Vercel's logs, never to the visitor
    return send(res, 500, { error: detail("صار خطأ، جرّب بعد شوي", e?.message) });
  }
}
