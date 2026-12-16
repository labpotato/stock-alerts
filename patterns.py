"""③ W-bottom (buy) and M-top (sell) on daily candles (Dongmin, Dec 2026). Pure functions.

W-bottom (from the RSI double-bottom video):
  1. a close under the lower Bollinger band (20, 2) with RSI14 < 30, after a bearish engulfing
     candle or three red candles in a row: the first, deep bottom;
  2. a bullish engulfing candle: the first bounce;
  3. a second dip whose low bar closes INSIDE the band, then another bullish engulfing candle whose
     close is inside the band: BUY at that close. Stop: the second bottom's low; target 3x the risk.
M-top is the same upside down (RSI > 70, the upper band, bearish engulfing candles): SELL.
"""
from signals import rsi

WAIT = 30          # sessions the pattern may take after the first bottom


def bollinger(c, n=20, k=2.0):
    lo, up = [None] * len(c), [None] * len(c)
    for i in range(n - 1, len(c)):
        w = c[i - n + 1:i + 1]
        m = sum(w) / n
        sd = (sum((x - m) ** 2 for x in w) / n) ** 0.5
        lo[i], up[i] = m - k * sd, m + k * sd
    return lo, up


def bull_engulf(rows, i):
    po, _, _, pc = rows[i - 1]
    o, _, _, c = rows[i]
    return pc < po and c > o and c >= po and o <= pc


def bear_engulf(rows, i):
    po, _, _, pc = rows[i - 1]
    o, _, _, c = rows[i]
    return pc > po and c < o and c <= po and o >= pc


def _red(rows, i):
    return rows[i][3] < rows[i][0]


def _green(rows, i):
    return rows[i][3] > rows[i][0]


def w_entries(rows, lo_band=None, rs=None):
    """[(index of the buy candle, second-bottom low = stop, index of the first bottom)]."""
    c = [r[3] for r in rows]
    lo_band = lo_band or bollinger(c)[0]
    rs = rs or rsi(c)
    out, i, n = [], 25, len(rows)
    while i < n:
        push = bear_engulf(rows, i) or (_red(rows, i) and _red(rows, i - 1) and _red(rows, i - 2))
        if not (rs[i] is not None and rs[i] < 30 and lo_band[i] is not None and c[i] < lo_band[i] and push):
            i += 1
            continue
        first, j = None, i + 1
        while j < min(n, i + WAIT):
            if first is None:
                if bull_engulf(rows, j):
                    first = j
            elif bull_engulf(rows, j) and j > first + 1:
                k = min(range(first + 1, j + 1), key=lambda x: rows[x][2])
                if lo_band[k] is not None and c[k] >= lo_band[k] and c[j] >= lo_band[j]:
                    out.append((j, rows[k][2], i))
                    break
            j += 1
        i = j + 1
    return out


def m_entries(rows, up_band=None, rs=None):
    """[(index of the sell candle, second-top high, index of the first top)]."""
    c = [r[3] for r in rows]
    up_band = up_band or bollinger(c)[1]
    rs = rs or rsi(c)
    out, i, n = [], 25, len(rows)
    while i < n:
        push = bull_engulf(rows, i) or (_green(rows, i) and _green(rows, i - 1) and _green(rows, i - 2))
        if not (rs[i] is not None and rs[i] > 70 and up_band[i] is not None and c[i] > up_band[i] and push):
            i += 1
            continue
        first, j = None, i + 1
        while j < min(n, i + WAIT):
            if first is None:
                if bear_engulf(rows, j):
                    first = j
            elif bear_engulf(rows, j) and j > first + 1:
                k = max(range(first + 1, j + 1), key=lambda x: rows[x][1])
                if up_band[k] is not None and c[k] <= up_band[k] and c[j] <= up_band[j]:
                    out.append((j, rows[k][1], i))
                    break
            j += 1
        i = j + 1
    return out


def latest(rows, dates):
    """The W-bottom BUY or M-top SELL printed on the newest settled bar, if any."""
    if len(rows) < 60:
        return {}
    c = [r[3] for r in rows]
    lo_b, up_b = bollinger(c)
    rs = rsi(c)
    out, last = {}, len(rows) - 1
    w = [e for e in w_entries(rows, lo_b, rs) if e[0] == last]
    if w:
        j, stop, first = w[-1]
        out["w"] = {"date": dates[j][:10], "close": c[j], "stop": stop, "first_date": dates[first][:10],
                    "first_low": rows[first][2], "target": c[j] + 3 * (c[j] - stop)}
    m = [e for e in m_entries(rows, up_b, rs) if e[0] == last]
    if m:
        j, top, first = m[-1]
        out["m"] = {"date": dates[j][:10], "close": c[j], "top": top, "first_date": dates[first][:10]}
    return out
