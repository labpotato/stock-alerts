"""Every rule Dongmin has set, tested side by side on his watchlist's long daily history (Dec 2026).

Portfolio view: each strategy runs on every ticker (long or flat, trades at the signal day's close,
0.1% cost per trade), and the tickers are averaged with equal weight each day. Reported: yearly
growth (CAGR), worst fall (max drawdown), return per unit of risk (Sharpe, no risk-free rate) and the
share of time invested. Event view: what happened 20 sessions after each buy or sell signal.

Strategies
  hold        buy and hold
  range       ① Range: in on its BUY, out on its SELL
  momentum    ② Momentum: in on its BUY, out on its SELL
  either      the alerts as sent: in on any BUY (① or ②), out on any SELL
  strong      in only when ① and ② both said BUY within 3 sessions, out on any SELL
  w_3R        ③ W-bottom: in at its entry, stop at the second bottom, target 3x the risk, 60 sessions max
  w_sells     ③ W-bottom in, out on any SELL (① ② or the M-top)
  hold_mtop   hold, but step out on an M-top (the W-bottom upside down), back in on any BUY or W
  clearout    hold; the clear-out rule sells when even the top of the range or RSI 70 is under the cost; back in on any BUY
  trend200    benchmark idea, not a rule of yours: in while the close is above its 200-day average
  trend200_w  trend200, plus the ③ W-bottom trades (stop / 3R target) while below the 200-day average
Usage: python3 tools/rules_eval.py [start_year]   (network; GitHub Actions)"""
import json
import sys

import numpy as np

sys.path.insert(0, ".")
sys.path.insert(0, "tools")
import signals as SG  # noqa: E402
from wbottom_test import bear_engulf, bollinger, bull_engulf, chart, wbottom_entries  # noqa: E402

START = (sys.argv[1] if len(sys.argv) > 1 else "2006") + "-01-01"
cfg = json.load(open("config.json"))
TICKERS = [t for t in cfg["tickers"] + (cfg.get("info_tickers") or []) if t not in (cfg.get("fx") or {})]
COST = 0.001
H = 20


def green(rows, i):
    return rows[i][3] > rows[i][0]


def mtop_entries(rows, up_band, rs, max_wait=30):
    """The W-bottom upside down: RSI > 70 and a push closing above the upper band, a bearish
    engulfing candle, then a second top inside the band and another bearish engulfing -> SELL."""
    out, i, n = [], 25, len(rows)
    while i < n:
        c = rows[i][3]
        push = bull_engulf(rows, i) or (green(rows, i) and green(rows, i - 1) and green(rows, i - 2))
        if not (rs[i] is not None and rs[i] > 70 and up_band[i] is not None and c > up_band[i] and push):
            i += 1
            continue
        first, j = None, i + 1
        while j < min(n, i + max_wait):
            if first is None:
                if bear_engulf(rows, j):
                    first = j
            elif bear_engulf(rows, j) and j > first + 1:
                k = max(range(first + 1, j + 1), key=lambda x: rows[x][1])
                if up_band[k] is not None and rows[k][3] <= up_band[k] and rows[j][3] <= up_band[j]:
                    out.append(j)
                    break
            j += 1
        i = j + 1
    return out


def rsi70_price(c_prev, ag, al):
    g = 13 * (7 / 3 * al - ag)
    return c_prev + max(g, 0.0)


def positions(rows, s, k, r, wset, wstop, mset, start):
    """Daily position (0/1) of each strategy, decided at the close of day i, held over day i+1."""
    n = len(rows)
    c = [x[3] for x in rows]
    buy = [k[i] == "BUY" or r[i] == "BUY" for i in range(n)]
    sell = [k[i] == "SELL" or r[i] == "SELL" for i in range(n)]
    lastk = lastr = -99
    strong = [False] * n
    for i in range(n):
        if k[i] == "BUY":
            lastk = i
        if r[i] == "BUY":
            lastr = i
        strong[i] = buy[i] and i - lastk <= 3 and i - lastr <= 3
    sma200 = [None] * n
    cs = np.cumsum([0.0] + c)
    for i in range(199, n):
        sma200[i] = (cs[i + 1] - cs[i - 199]) / 200
    # RSI averages for the clear-out rule
    g = [0.0] + [max(c[i] - c[i - 1], 0) for i in range(1, n)]
    l_ = [0.0] + [max(c[i - 1] - c[i], 0) for i in range(1, n)]
    ag, al = [None] * n, [None] * n
    if n > 15:
        ag[14], al[14] = sum(g[1:15]) / 14, sum(l_[1:15]) / 14
        for i in range(15, n):
            ag[i] = (ag[i - 1] * 13 + g[i]) / 14
            al[i] = (al[i - 1] * 13 + l_[i]) / 14
    P = {key: [0] * n for key in ("hold", "range", "momentum", "either", "strong", "w_3R", "w_sells",
                                   "hold_mtop", "clearout", "trend200", "trend200_w")}
    st = {key: 0 for key in P}
    w_trade = None
    cost_basis = None
    for i in range(start, n):
        st["hold"] = 1
        if k[i] == "BUY": st["range"] = 1
        elif k[i] == "SELL": st["range"] = 0
        if r[i] == "BUY": st["momentum"] = 1
        elif r[i] == "SELL": st["momentum"] = 0
        if buy[i]: st["either"] = 1
        elif sell[i]: st["either"] = 0
        if strong[i]: st["strong"] = 1
        elif sell[i]: st["strong"] = 0
        # W 3R bracket
        if w_trade:
            e, stop, tgt, t0 = w_trade
            if rows[i][2] <= stop or rows[i][1] >= tgt or i - t0 >= 60:
                st["w_3R"], w_trade = 0, None
        if i in wset and not w_trade:
            risk = c[i] - wstop[i]
            if risk > 0:
                st["w_3R"], w_trade = 1, (c[i], wstop[i], c[i] + 3 * risk, i)
        if i in wset: st["w_sells"] = 1
        elif sell[i] or i in mset: st["w_sells"] = 0
        if i == start: st["hold_mtop"] = 1
        if i in mset: st["hold_mtop"] = 0
        elif buy[i] or i in wset: st["hold_mtop"] = 1
        # clear-out: held since start at cost = first close; out when the best rebound is under the cost
        if i == start:
            st["clearout"], cost_basis = 1, c[i]
        if st["clearout"] == 1 and s[i]["up"] is not None and ag[i] is not None:
            ceiling = max(s[i]["up"], rsi70_price(c[i], ag[i], al[i]))
            if ceiling < cost_basis:
                st["clearout"] = 0
        elif st["clearout"] == 0 and buy[i]:
            st["clearout"], cost_basis = 1, c[i]
        st["trend200"] = 1 if sma200[i] is not None and c[i] > sma200[i] else 0
        st["trend200_w"] = 1 if (st["trend200"] or st["w_3R"]) else 0
        for key in P:
            P[key][i] = st[key]
    return P


def daily_returns(rows, P, start):
    c = np.array([x[3] for x in rows])
    r = np.zeros(len(c))
    r[1:] = c[1:] / c[:-1] - 1
    out = {}
    for key, pos in P.items():
        pos = np.array(pos)
        held = np.zeros(len(c))
        held[1:] = pos[:-1]                              # decided at yesterday's close
        trades = np.abs(np.diff(np.concatenate([[0], pos])))
        out[key] = (held * r - trades * COST)[start:]
    return out


def stats(ret):
    ret = np.asarray(ret)
    eq = np.cumprod(1 + ret)
    yrs = len(ret) / 252
    cagr = eq[-1] ** (1 / yrs) - 1 if yrs > 0 and eq[-1] > 0 else -1
    dd = (eq / np.maximum.accumulate(eq) - 1).min()
    sh = ret.mean() / ret.std() * np.sqrt(252) if ret.std() > 0 else 0
    return {"cagr_pct": round(100 * cagr, 2), "max_dd_pct": round(100 * dd, 1), "sharpe": round(float(sh), 2)}


def fwd_stats(x):
    if not x:
        return {"n": 0}
    x = np.array(x)
    return {"n": int(len(x)), "higher_pct": round(100 * float((x > 0).mean()), 1),
            "median_pct": round(100 * float(np.median(x)), 2), "p10_pct": round(100 * float(np.percentile(x, 10)), 2),
            "p90_pct": round(100 * float(np.percentile(x, 90)), 2)}


def main():
    cal, series_by, expo, ev = {}, {}, {}, {key: [] for key in
                                           ("any_day", "range_BUY", "momentum_BUY", "strong_BUY", "w_BUY",
                                            "range_SELL", "momentum_SELL", "m_SELL")}
    span = {}
    for t in TICKERS:
        rows, dates = chart(t)
        if len(rows) < 300:
            continue
        dates = [d[:10] for d in dates]
        start = next((i for i, d in enumerate(dates) if d >= START and i >= 220), None)
        if start is None or len(rows) - start < 250:
            continue
        span[t] = [dates[start], dates[-1]]
        c = [x[3] for x in rows]
        s = SG.series(rows)
        k, r = ["NONE"] * len(c), ["NONE"] * len(c)
        for i in range(21, len(c)):
            p, q = s[i - 1], s[i]
            if None in (p["ma3"], p["lo"], p["rsi"], q["ma3"], q["lo"], q["rsi"]):
                continue
            k[i], r[i] = SG.states(p["c"], p["ma3"], p["up"], p["lo"], p["rsi"], q["c"], q["ma3"], q["up"], q["lo"], q["rsi"])
        lo_b, up_b = bollinger(c)
        rs = SG.rsi(c)
        wl = wbottom_entries(rows, lo_b, rs)
        wset, wstop = {j for j, _ in wl}, {j: st for j, st in wl}
        mset = set(mtop_entries(rows, up_b, rs))
        P = positions(rows, s, k, r, wset, wstop, mset, start)
        R = daily_returns(rows, P, start)
        for key, ret in R.items():
            series_by.setdefault(key, {})[t] = dict(zip(dates[start:], ret))
            expo.setdefault(key, []).append(float(np.mean(P[key][start:])))
        for i in range(start, len(c) - H):
            f = c[i + H] / c[i] - 1
            ev["any_day"].append(f)
            if k[i] == "BUY": ev["range_BUY"].append(f)
            if r[i] == "BUY": ev["momentum_BUY"].append(f)
            if k[i] == "SELL": ev["range_SELL"].append(f)
            if r[i] == "SELL": ev["momentum_SELL"].append(f)
            if i in wset: ev["w_BUY"].append(f)
            if i in mset: ev["m_SELL"].append(f)
            if P["strong"][i] and not P["strong"][i - 1]: ev["strong_BUY"].append(f)
    # equal-weight portfolio of each strategy: the average of the tickers trading that day
    allday = sorted({d for m in series_by["hold"].values() for d in m})
    port, per_year = {}, {}
    for key, by_t in series_by.items():
        daily = [np.mean([m[d] for m in by_t.values() if d in m]) for d in allday]
        port[key] = dict(stats(daily), time_invested_pct=round(100 * float(np.mean(expo[key])), 1))
        yr = {}
        for d, x in zip(allday, daily):
            yr.setdefault(d[:4], []).append(x)
        per_year[key] = {y: round(100 * (float(np.prod(1 + np.array(v))) - 1), 1) for y, v in yr.items()}
    out = {"tickers": span, "from": allday[0], "to": allday[-1], "cost_per_trade_pct": 100 * COST,
           "portfolio": port, "per_year": per_year, "after_signal_20d": {k: fwd_stats(v) for k, v in ev.items()}}
    print("RESULT " + json.dumps(out))


if __name__ == "__main__":
    main()
