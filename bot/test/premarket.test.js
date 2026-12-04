import { test } from "node:test";
import assert from "node:assert/strict";
import { premarketDue, runPremarket } from "../src/premarket.js";

test("09:20 New York on a trading day, in both winter and summer time", () => {
  assert.equal(premarketDue(Date.parse("2026-11-27T14:20:00Z")), "2026-11-27");   // EST, Friday
  assert.equal(premarketDue(Date.parse("2026-06-15T13:20:00Z")), "2026-06-15");   // EDT, Monday
  assert.equal(premarketDue(Date.parse("2026-11-27T13:20:00Z")), null);           // 08:20 EST
});

test("weekends and NYSE holidays are skipped", () => {
  assert.equal(premarketDue(Date.parse("2026-11-28T14:20:00Z")), null);           // Saturday
  assert.equal(premarketDue(Date.parse("2026-11-26T14:20:00Z")), null);           // Thanksgiving
});

test("sends the list and the panel once a day", async () => {
  const kv = new Map();
  const env = { TG_TOKEN: "x", TG_CHAT: "1", CONFIG_URL: "c", BOARD_URL: "b", SNAP_URL: "s",
    NEWS_KV: { get: async (k) => kv.get(k) ?? null, put: async (k, v) => { kv.set(k, v); } } };
  const sent = [];
  const fetch = async (u, o) => {
    if (String(u).includes("api.telegram.org")) { sent.push(JSON.parse(o.body).text); return { ok: true, status: 200 }; }
    const body = u === "c" ? { tickers: ["NVDA"], names: {} } : u === "b" ? { tickers: { NVDA: { price: 180, keltner: "NONE", momentum: "NONE", rsi: 50 } } } : { stocks: {} };
    return { ok: true, json: async () => body };
  };
  const deps = { fetch, holdingsFor: async () => null, now: () => Date.parse("2026-11-27T14:20:00Z") };
  const r = await runPremarket(env, deps);
  assert.equal(r.sent, true);
  assert.equal(sent.length, 2);
  assert.match(sent[0], /opens in 10 minutes/);
  assert.match(sent[0], /NVDA/);
  assert.match(sent[1], /Investor panel/);
  assert.equal((await runPremarket(env, deps)).sent, false);
  assert.equal(sent.length, 2);
});

test("alerts and news: every 20 minutes while the US market is open, otherwise hourly", async () => {
  const { cadenceDue } = await import("../src/premarket.js");
  const day = (iso) => Array.from({ length: 1440 }, (_, i) => Date.parse(iso) + i * 60000).filter(cadenceDue);
  const fri = day("2026-12-04T00:00:00Z");                     // a trading Friday, New York on EST (UTC-5)
  const hm = (t) => new Date(t).toISOString().slice(11, 16);
  assert.ok(fri.map(hm).includes("14:30") && fri.map(hm).includes("14:40") && fri.map(hm).includes("21:00"));
  assert.ok(!fri.map(hm).includes("14:20") && !fri.map(hm).includes("21:20"));   // 09:20 and 16:20 New York
  assert.equal(fri.length, 24 + 14);                           // 24 hourly + 09:30, 09:40 and the :20/:40s to 15:40
  assert.equal(day("2026-12-05T00:00:00Z").length, 24);        // Saturday: hourly only
  assert.equal(day("2026-11-26T00:00:00Z").length, 24);        // Thanksgiving: hourly only
});
