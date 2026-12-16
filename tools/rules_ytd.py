"""This year's result of each rule on the watchlist (Dongmin, 16 Dec 2026). Long only, no costs.

  hold      buy on the first 2026 close, hold to the last close
  range     ① Range check (Keltner on the 3-day average): buy at the close of a BUY, sell at the close of a SELL
  momentum  ② Momentum check (RSI 30/70 recross): the same with RSI BUY / SELL
  either    the alerts as sent: buy on any BUY (① or ②), sell on any SELL
  wbottom   ③ the video's W-bottom: buy at its entry, stop at the second bottom, target 3x the risk, 60 sessions max
A position still open at the end is valued at the last close. Prints one JSON object.
Usage: python3 tools/rules_ytd.py [YEAR]   (needs network; runs in GitHub Actions)"""
import json
import sys
import time

sys.path.insert(0, ".")
sys.path.insert(0, "tools")
import signals as SG  # noqa: E402
from wbottom_test import bollinger, bracket, chart, wbottom_entries  # noqa: E402

YEAR = sys.argv[1] if len(sys.argv) > 1 else time.strftime("%Y")
cfg = json.load(open("config.json"))
TICKERS = [t for t in cfg["tickers"] + (cfg.get("info_tickers") or []) if t not in (cfg.get("fx") or {})]


def run_pairs(sig, c, start):
    """Compounded return of long trades: enter at a BUY close, exit at the next SELL close."""
    eq, entry, n = 1.0, None, 0
    for i in range(start, len(c)):
        if entry is None and sig[i] == "BUY":
            entry, n = c[i], n + 1
        elif entry is not None and sig[i] == "SELL":
            eq *= c[i] / entry
            entry = None
    if entry is not None:
        eq *= c[-1] / entry
    return round((eq - 1) * 100, 2), n


def main():
    out = {}
    for t in TICKERS:
        # period1 two years back: enough warm-up for the bands before this year
        rows, dates = chart(t, "730d" if not t.endswith("-USD") else "730d", "1d")
        if len(rows) < 60:
            print(f"{t}: too few bars", file=sys.stderr)
            continue
        idx = [i for i, d in enumerate(dates) if d.startswith(YEAR)]
        if len(idx) < 20 or idx[0] < 25:
            out[t] = {"note": "too little history this year"}
            continue
        start = idx[0]
        c = [r[3] for r in rows]
        s = SG.series(rows)
        k, r = ["NONE"] * len(c), ["NONE"] * len(c)
        for i in range(21, len(c)):
            p, q = s[i - 1], s[i]
            if None in (p["ma3"], p["lo"], p["rsi"], q["ma3"], q["lo"], q["rsi"]):
                continue
            k[i], r[i] = SG.states(p["c"], p["ma3"], p["up"], p["lo"], p["rsi"], q["c"], q["ma3"], q["up"], q["lo"], q["rsi"])
        either = ["BUY" if "BUY" in (a, b) else "SELL" if "SELL" in (a, b) else "NONE" for a, b in zip(k, r)]
        lo_b, _ = bollinger(c)
        eq, nw = 1.0, 0
        for j, stop in wbottom_entries(rows, lo_b, SG.rsi(c)):
            if j < start:
                continue
            R = bracket(rows, j, stop)
            if R is None:
                continue
            risk = (c[j] - stop) / c[j]
            eq *= 1 + R * risk
            nw += 1
        out[t] = {"from": dates[start][:10], "to": dates[-1][:10],
                  "hold": round((c[-1] / c[start - 1] - 1) * 100, 2),
                  "range": run_pairs(k, c, start), "momentum": run_pairs(r, c, start),
                  "either": run_pairs(either, c, start), "wbottom": [round((eq - 1) * 100, 2), nw]}
    print("RESULT " + json.dumps(out))


if __name__ == "__main__":
    main()
