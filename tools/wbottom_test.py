"""Test of the video's 'RSI double bottom' (W-bottom) entry against Dongmin's Rule A (Dec 2026).

Daily bars from Yahoo (split- and dividend-adjusted OHLC), long side only, no costs:
  base      every day                                   -> 20 sessions later
  naive     the first close with RSI14 < 30              -> 20 sessions later
  ruleA     a Rule A BUY (either measure, signals.py)    -> 20 sessions later
  ruleA_w   Rule A BUYs that had a W-bottom in the 15 sessions before (and ruleA_no: those without)
  wbottom   the video's entry:
            1. a close under the lower Bollinger band (20, 2) with RSI14 < 30 after a bearish
               engulfing candle or three red candles in a row       -> armed (first low)
            2. a bullish engulfing candle                          -> first reversal
            3. a later bullish engulfing whose pullback low (the second bottom) closed inside
               the band                                            -> buy at that close
            stop at the second bottom's low, target 3x the risk, at most 60 sessions.
Also the same video entry on BTC-USD hourly bars (the time frame the video uses; Yahoo keeps ~2 years).

Usage: python3 tools/wbottom_test.py [out.json]   (needs network; run in GitHub Actions)
"""
import json
import sys
import time
import urllib.request

import numpy as np

sys.path.insert(0, ".")
import signals as SG  # noqa: E402

TICKERS = ["SPY", "VOO", "QQQ", "IQQ", "SOXX", "NVDA", "GOOGL", "TSLA", "PLTR", "BE", "AIPO", "BOTZ",
           "XLV", "XLF", "XLB", "XLP", "ITA", "GLDM", "SGOV", "BTC-USD", "ETH-USD",
           "005930.KS", "000660.KS", "ES3.SI"]
H = 20


def chart(t, rng="max", iv="1d"):
    # range=max silently returns MONTHLY bars for long histories: ask for daily bars by date instead.
    span = f"period1=0&period2={int(time.time())}" if rng == "max" else f"range={rng}"
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{t}?{span}&interval={iv}"
           "&events=split,div&includeAdjustedClose=true")
    for i in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            r = json.load(urllib.request.urlopen(req, timeout=40))["chart"]["result"][0]
            q = r["indicators"]["quote"][0]
            adj = (r["indicators"].get("adjclose") or [{}])[0].get("adjclose")
            rows, dates = [], []
            for k, ts in enumerate(r["timestamp"]):
                o, h, l, c = q["open"][k], q["high"][k], q["low"][k], q["close"][k]
                if None in (o, h, l, c) or c <= 0:
                    continue
                f = (adj[k] / c) if adj and adj[k] else 1.0
                rows.append((o * f, h * f, l * f, c * f))
                dates.append(time.strftime("%Y-%m-%d %H:%M", time.gmtime(ts)))
            return rows, dates
        except Exception as e:
            print(f"{t}: {e}", file=sys.stderr)
            time.sleep(3 + 3 * i)
    return [], []


def bollinger(c, n=20, k=2.0):
    lo, up = [None] * len(c), [None] * len(c)
    for i in range(n - 1, len(c)):
        w = np.array(c[i - n + 1:i + 1])
        m, s = w.mean(), w.std()
        lo[i], up[i] = m - k * s, m + k * s
    return lo, up


def bull_engulf(rows, i):
    po, _, _, pc = rows[i - 1]
    o, _, _, c = rows[i]
    return pc < po and c > o and c >= po and o <= pc


def bear_engulf(rows, i):
    po, _, _, pc = rows[i - 1]
    o, _, _, c = rows[i]
    return pc > po and c < o and c <= po and o >= pc


def red(rows, i):
    return rows[i][3] < rows[i][0]


def wbottom_entries(rows, lo_band, rs, max_wait=30):
    """Indices of the video's long entries, each with the second-bottom low (the stop)."""
    out, i, n = [], 25, len(rows)
    while i < n:
        c = rows[i][3]
        push = bear_engulf(rows, i) or (red(rows, i) and red(rows, i - 1) and red(rows, i - 2))
        if not (rs[i] is not None and rs[i] < 30 and lo_band[i] is not None and c < lo_band[i] and push):
            i += 1
            continue
        first = None
        j = i + 1
        while j < min(n, i + max_wait):
            if first is None:
                if bull_engulf(rows, j):
                    first = j
            elif bull_engulf(rows, j) and j > first + 1:
                k = min(range(first + 1, j + 1), key=lambda x: rows[x][2])      # the second bottom
                if lo_band[k] is not None and rows[k][3] >= lo_band[k] and rows[j][3] >= lo_band[j]:
                    out.append((j, rows[k][2]))
                    break
            j += 1
        i = j + 1
    return out


def bracket(rows, j, stop, mult=3.0, hold=60):
    """Result in R of a long at the close of bar j: stop first if both are hit on one bar."""
    e = rows[j][3]
    risk = e - stop
    if risk <= 0:
        return None
    tgt = e + mult * risk
    for x in range(j + 1, min(len(rows), j + 1 + hold)):
        _, h, l, c = rows[x]
        if l <= stop:
            return -1.0
        if h >= tgt:
            return mult
    last = rows[min(len(rows) - 1, j + hold)][3]
    return (last - e) / risk


def summ(x):
    if not x:
        return {"n": 0}
    x = np.array(x)
    return {"n": int(len(x)), "higher_pct": round(100 * float((x > 0).mean()), 1),
            "median_pct": round(100 * float(np.median(x)), 2), "mean_pct": round(100 * float(x.mean()), 2),
            "p10_pct": round(100 * float(np.percentile(x, 10)), 2)}


def rsumm(r):
    r = [v for v in r if v is not None]
    if not r:
        return {"n": 0}
    r = np.array(r)
    return {"n": int(len(r)), "win_pct": round(100 * float((r > 0).mean()), 1),
            "target_hit_pct": round(100 * float((r >= 3).mean()), 1),
            "stopped_pct": round(100 * float((r <= -1).mean()), 1), "avg_R": round(float(r.mean()), 2)}


def main():
    pool = {k: [] for k in ("base", "naive", "ruleA", "ruleA_w", "ruleA_no", "wbottom")}
    wR, per, span = [], {}, {}
    for t in TICKERS:
        rows, dates = chart(t)
        if len(rows) < 300 or (len(rows) > 1 and dates[1][:7] != dates[0][:7] and dates[2][:7] != dates[1][:7]):
            print(f"{t}: too few bars ({len(rows)})", file=sys.stderr)
            continue
        span[t] = [dates[0][:10], dates[-1][:10], len(rows)]
        c = [r[3] for r in rows]
        lo_b, _ = bollinger(c)
        rs = SG.rsi(c)
        s = SG.series(rows)
        fwd = lambda i: c[i + H] / c[i] - 1
        w = wbottom_entries(rows, lo_b, rs)
        wset = {j for j, _ in w}
        for i in range(30, len(rows) - H):
            pool["base"].append(fwd(i))
            if rs[i] is not None and rs[i - 1] is not None and rs[i] < 30 <= rs[i - 1]:
                pool["naive"].append(fwd(i))
            p, q = s[i - 1], s[i]
            if None in (p["ma3"], p["lo"], p["rsi"], q["ma3"], q["lo"], q["rsi"]):
                continue
            k, r = SG.states(p["c"], p["ma3"], p["up"], p["lo"], p["rsi"], q["c"], q["ma3"], q["up"], q["lo"], q["rsi"])
            if "BUY" in (k, r):
                pool["ruleA"].append(fwd(i))
                had = any(j in wset for j in range(i - 15, i + 1))
                pool["ruleA_w" if had else "ruleA_no"].append(fwd(i))
        tr = []
        for j, stop in w:
            if j + H < len(rows):
                pool["wbottom"].append(fwd(j))
            tr.append(bracket(rows, j, stop))
        wR += tr
        per[t] = {"wbottom_trades": rsumm(tr)}
    out = {"horizon_sessions": H, "data": span,
           "forward_20d": {k: summ(v) for k, v in pool.items()},
           "wbottom_stop_target_3R": rsumm(wR), "per_ticker": per}
    # The video's own setting: BTC-USD hourly
    rows, dates = chart("BTC-USD", "730d", "1h")
    if len(rows) > 500:
        c = [r[3] for r in rows]
        lo_b, _ = bollinger(c)
        w = wbottom_entries(rows, lo_b, SG.rsi(c))
        rs = SG.rsi(c)
        naive = [c[i + 20] / c[i] - 1 for i in range(20, len(c) - 20)
                 if rs[i] is not None and rs[i - 1] is not None and rs[i] < 30 <= rs[i - 1]]
        out["btc_hourly"] = {"from": dates[0], "to": dates[-1], "bars": len(rows),
                             "wbottom_3R": rsumm([bracket(rows, j, st) for j, st in w]),
                             "wbottom_fwd_20h": summ([c[j + 20] / c[j] - 1 for j, _ in w if j + 20 < len(c)]),
                             "naive_rsi30_fwd_20h": summ(naive),
                             "all_hours_fwd_20h": summ([c[i + 20] / c[i] - 1 for i in range(20, len(c) - 20)])}
    path = sys.argv[1] if len(sys.argv) > 1 else "wbottom_result.json"
    json.dump(out, open(path, "w"), indent=1)
    print(json.dumps({k: v for k, v in out.items() if k != "per_ticker"}, indent=1))


if __name__ == "__main__":
    main()
