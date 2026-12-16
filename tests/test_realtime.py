"""Spec tests 5-7, adapted to the choices made on 2026-11-05:
  - a live reading is judged against the last settled close (the daily rule at the live price);
  - pre- and post-market highs and lows count in the live bar, so they can widen the band;
  - the evening check, from settled closes only, catches what real-time readings miss."""
import signals as SG
from conftest import et


def test_5_live_readings_are_judged_against_the_last_settled_close(make_watch):
    """Since 2026-11-05 (cross_reference = prev_close) a real-time reading asks: if today closed at
    this price, would the daily rule fire? A 3 Nov after-hours print is not the reference on 4 Nov."""
    w, m = make_watch(tickers=("QQQ", "BOTZ"))
    assert w.REALTIME is False
    state = {"sent": [], "pending": {}, "obs": {}}
    m.now, m.prices = et(2026, 11, 3, 18, 0), {"BOTZ": 32.50}
    res, sess, _ = w.poll(state)
    assert sess == "POST"
    w.decide(res[0], [], state, sess)
    m.now, m.prices = et(2026, 11, 4, 9, 45), {"BOTZ": 32.60}
    res, sess, _ = w.poll(state)
    botz = next(o for o in res[0] if o["t"] == "BOTZ")
    assert abs(botz["ref"]["px"] - 32.32) < 0.01                       # the 3 Nov settled close
    assert botz["ev"]["k"] == "BUY"                                    # 3 Nov MA3 under the band, now above and rising
    w.decide(res[0], [], state, sess)
    assert "BOTZ:BUY:k" in state["sent"]
    # A second reading the same day does not repeat it.
    m.now, m.prices = et(2026, 11, 4, 10, 15), {"BOTZ": 32.65}
    res, sess, _ = w.poll(state)
    assert not [t for t, _ in w.decide(res[0], [], state, sess) if "BOTZ" in t.split("\n")[0]]
    # The evening check, from settled closes only, confirms it.
    m.now, m.prices = et(2026, 11, 4, 16, 30), {}
    msgs = w.settled_pass(state)
    heads = [t.split("\n")[0] for t, _ in msgs]
    assert any("BOTZ" in h and "CONFIRMED" in h for h in heads), heads
    st = w.read_status()["settled"]["tickers"]["BOTZ"]
    assert st["k_state"] == "BUY" and st["knife_edge"] is True


def test_6_extended_hours_highs_count_in_the_live_bar(make_watch):
    w, m = make_watch(tickers=("QQQ", "BOTZ"))
    m.now = et(2026, 11, 4, 18, 0)                       # after hours
    r = w.settled_rows("BOTZ")
    d = w.derive(r["rows"], r["dates"])
    d["ag"], d["al"] = w.rsi_acc([x[3] for x in r["rows"]])
    m.prices, m.extended_high = {"BOTZ": 32.80}, {"BOTZ": 33.60}
    lv = w.live("BOTZ")
    assert lv["sess"] == "POST" and lv["hi"] == 33.60      # the after-hours high is used
    with_ext = w.evaluate(d, lv["px"], lv["hi"], lv["lo"])
    regular_only = w.evaluate(d, lv["px"], 32.80, lv["lo"])
    assert with_ext["up"] - with_ext["lo"] > regular_only["up"] - regular_only["lo"]


def test_7_hygiene_keeps_open_equals_high_and_drops_zero_volume():
    import datetime as dt
    D = lambda n: dt.date(2026, 10, n)
    bars = [
        {"date": D(1), "o": 10.0, "h": 10.0, "l": 9.5, "c": 9.8, "v": 1000},   # open == high: real bar
        {"date": D(2), "o": 9.8, "h": 10.1, "l": 9.7, "c": 10.0, "v": 0},      # no volume: dropped
        {"date": D(3), "o": 10.0, "h": 10.0, "l": 10.0, "c": 10.0, "v": 500},  # all four equal: dropped
        {"date": D(5), "o": 10.0, "h": 10.3, "l": 9.9, "c": 10.2, "v": 1200},
    ]
    kept, dropped = SG.hygiene(bars)
    assert [b["date"] for b in kept] == [D(1), D(5)]
    assert {d for d, _ in dropped} == {D(2), D(3)}
    # A partial tape on the newest row (under 30 % of the prior session's volume) is held back.
    kept, dropped = SG.hygiene(bars + [{"date": D(6), "o": 10.2, "h": 10.4, "l": 10.1, "c": 10.3, "v": 300}])
    assert kept[-1]["date"] == D(5) and any("partial" in why for _, why in dropped)
    # Currencies have no volume on Yahoo: the volume rules are off for them.
    fx_kept, _ = SG.hygiene([dict(b, v=0) for b in bars], volume_rule=False)
    assert len(fx_kept) == 3


def test_real_time_messages_are_labelled_and_never_size_an_order(make_watch):
    w, m = make_watch(tickers=("QQQ", "GLDM"))
    state = {"sent": [], "pending": {}, "obs": {}}
    # One reading at 4 Nov's closing level, compared with the 3 Nov close: GLDM crosses up.
    m.now, m.prices = et(2026, 11, 4, 15, 50), {"GLDM": 80.38}
    res, sess, _ = w.poll(state)
    msgs = w.decide(res[0], [], state, sess)
    texts = [t for t, _ in msgs if "GLDM" in t.split("\n")[0]]
    assert texts, "expected a real-time GLDM BUY"
    assert "REAL-TIME" in texts[0] and "Fires:" not in texts[0]


def test_evening_check_confirmed_and_faded(make_watch):
    w, m = make_watch(tickers=("QQQ", "GLDM"))
    m.now = et(2026, 11, 4, 16, 30)
    state = {"day": "2026-11-04", "sent": ["GLDM:BUY:k", "QQQ:BUY:k"], "pending": {}, "obs": {}}
    msgs = w.settled_pass(state)
    heads = {t.split("\n")[0]: t for t, _ in msgs}
    conf = [t for h, t in heads.items() if "CONFIRMED AT CLOSE" in h and "GLDM" in h]
    fade = [t for h, t in heads.items() if "FADED BY CLOSE" in h and "QQQ" in h]
    assert conf and fade, list(heads)
    assert "Fires:" in conf[0]
    assert "KNIFE-EDGE" in fade[0] and "below by 0.0001%" in fade[0]
    assert "Fires:</b> nothing" in fade[0]
    assert "⏳ <b>Likely range</b>" in conf[0] and "What really followed this signal" in conf[0]   # predictions on every chart
    assert "⏳ <b>Likely range</b>" in fade[0] and "What really followed" not in fade[0]
    s = w.read_status()
    assert s["schema"] == 2 and s["settled"]["date"] == "2026-11-04"
    assert set(s["intraday_sent"]) == {"GLDM:BUY:k", "QQQ:BUY:k"}
    for k in ("close", "ma3", "upper", "lower", "rsi", "k_state", "r_state", "signal",
              "margin_k_pct", "margin_r_pts", "knife_edge"):
        assert k in s["settled"]["tickers"]["QQQ"]
    q = s["settled"]["tickers"]["QQQ"]                    # 16 Dec: the trend rule and the W-bottom for the email
    assert "w_bottom" in q and q.get("trend") in ("above", "below") and q["sma200"] > 0
    assert w.settled_pass(state) == []                  # once per day


def test_evening_check_waits_for_the_close(make_watch):
    w, m = make_watch(tickers=("QQQ",))
    m.now = et(2026, 11, 4, 15, 0)
    assert w.settled_pass({"sent": []}) == []


def test_evening_check_writes_the_settled_block_but_sends_nothing(make_watch):
    w, m = make_watch(tickers=("QQQ", "BOTZ"))
    assert w.CFG["evening_messages"] is False
    state = {"sent": [], "pending": {}, "obs": {}}
    m.now = et(2026, 11, 4, 16, 30)
    w.evening(state)
    assert w.SENT == []
    assert w.read_status()["settled"]["tickers"]["BOTZ"]["k_state"] == "BUY"


def test_crypto_is_read_around_the_clock():
    """BTC-USD and ETH-USD (Dongmin 2026-11-16) have their own always-open market, not the US session."""
    import watch as w
    assert w.market("BTC-USD") == "crypto" and w.market("ETH-USD") == "crypto"
    assert w.market("SPCX") == "us"
    import json, os
    cfg = json.load(open(os.path.join(os.path.dirname(__file__), "..", "config.json")))
    assert {"SPCX", "BTC-USD", "ETH-USD"} <= set(cfg["tickers"])
    assert {"BTC-USD", "ETH-USD"} <= set(cfg["not_equity"])


def test_a_signal_never_repeats_on_the_same_bar_across_the_day_reset(make_watch):
    """22-23 Nov: ETH-USD's RSI BUY went out at 00:01 and again at 05:01 UTC, because the day list resets
    at midnight New York while the reference bar had not changed. The bar memory survives the reset."""
    w, m = make_watch(tickers=("QQQ", "BOTZ"))
    state = {"sent": [], "pending": {}, "obs": {}}
    m.now, m.prices = et(2026, 11, 3, 18, 0), {"BOTZ": 32.50}
    res, sess, _ = w.poll(state)
    w.decide(res[0], [], state, sess)
    m.now, m.prices = et(2026, 11, 4, 9, 45), {"BOTZ": 32.60}
    res, sess, _ = w.poll(state)
    first = w.decide(res[0], [], state, sess)
    assert any("BOTZ" in t.split("\n")[0] for t, _ in first)
    bar = next(o for o in res[0] if o["t"] == "BOTZ")["d"]["last"]
    assert state["fired"]["BOTZ:BUY:k"] == bar
    state["day"] = "2026-11-03"                         # force poll's real day reset on the next reading
    m.now, m.prices = et(2026, 11, 4, 10, 15), {"BOTZ": 32.65}
    res, sess, _ = w.poll(state)
    assert state["sent"] == [] and state["fired"]["BOTZ:BUY:k"] == bar      # reset cleared the day, kept the bar
    assert not [t for t, _ in w.decide(res[0], [], state, sess) if "BOTZ" in t.split("\n")[0]]


def test_market_wide_notes_need_us_stocks_and_the_benchmark_and_come_once_a_day(make_watch):
    w, m = make_watch(tickers=("QQQ", "BOTZ"))
    coin = lambda t, mv: {"t": t, "px": 100 * (1 + mv / 100), "d": {"c": [100.0], "sigma": 0.03, "closes60": [100.0] * 6}}
    rows = [coin("BTC-USD", -6), coin("ETH-USD", -7)]
    w.CFG["tickers"] = ["QQQ", "BOTZ", "BTC-USD", "ETH-USD"]
    w.CFG["not_equity"] = ["GLDM", "BTC-USD", "ETH-USD"]
    keys = {a["key"] for a in w.anomalies(rows, None)}
    assert "anom:breadth:ALL" not in keys and "anom:market" not in keys      # overnight: only the coins
    monkey = {"t": "x"}
    state = {"sent": [], "pending": {}, "obs": {}}
    w.anomaly_message = lambda a, rows, sess: (a["key"], None)
    mk = lambda k, kind: {"key": k, "kind": kind, "ticker": None, "text": k}
    out = w.decide([], [mk("anom:market", "market"), mk("anom:group1:AI", "group1")], state, "REGULAR")
    assert [t for t, _ in out] == ["anom:market"]                           # one market-wide note
    assert w.decide([], [mk("anom:group5:AI", "group5")], state, "REGULAR") == []


def test_every_alert_goes_out_on_its_own_with_its_chart(make_watch, monkeypatch):
    """26 Nov: 'dont send merged msgs, send individually'. One message per alert, each with its chart;
    a long one is the chart with its header as the caption, then the rest right under it."""
    w, m = make_watch(tickers=("QQQ", "BOTZ"))
    texts, photos = [], []
    monkeypatch.setattr(w, "send", lambda t: texts.append(t))
    monkeypatch.setattr(w, "send_photo", lambda png, cap: (photos.append(cap) or True))
    long_body = "Why...\n" + "x" * 1200
    outbox = [(f"🟢⚪ <b>BUY SIGNAL · NVDA</b>\nNVIDIA Corp\n{w.RULE}\n\n{long_body}", b"png1"),
              ("🟢⚪ <b>BUY SIGNAL · BTC-USD</b>\nBitcoin", b"png2"),
              ("🔴▼ <b>UNUSUAL DROP · ETH-USD</b>\nDown 6%.", None)]
    w.notify_all(outbox)
    assert photos == ["🟢⚪ <b>BUY SIGNAL · NVDA</b>\nNVIDIA Corp", "🟢⚪ <b>BUY SIGNAL · BTC-USD</b>\nBitcoin"]
    assert texts == [long_body, "🔴▼ <b>UNUSUAL DROP · ETH-USD</b>\nDown 6%."]


def test_a_new_listing_shows_its_price_until_it_has_enough_days_for_signals(make_watch):
    """ANT (Anthropic) listed in November 2026 with a few days of trading: price-only on the board."""
    import json
    w, m = make_watch(tickers=("QQQ", "BOTZ", "ANT"))
    import os as _os
    _os.makedirs(_os.path.dirname(w.BOARD), exist_ok=True)
    w.NEW_LISTINGS.clear()
    w.NEW_LISTINGS["ANT"] = {"px": 81.905, "prev": 78.0, "sess": "REGULAR"}
    w.write_board([], {"generated_utc": "2026-11-25T15:00:00+00:00", "session": "REGULAR", "tickers": {}})
    e = json.load(open(w.BOARD))["tickers"]["ANT"]
    assert e["keltner"] == "NEW" and e["price"] == 81.905 and e["day_pct"] == 5.01 and e["rsi"] is None
    import json as _j, os
    cfg = _j.load(open(os.path.join(os.path.dirname(__file__), "..", "config.json")))
    assert "ANT" in cfg["tickers"] and "ANT" in cfg["ai_group"]          # Dongmin 2026-11-25


def _twin_rows(w, m, monkeypatch):
    w.CFG["touch_alerts"] = False      # these tests are about signals only
    real = m.chart
    w.chart = lambda t, *a, **k: real("QQQ" if t == "IQQ" else t, *a, **k)
    state = {"sent": [], "pending": {}, "obs": {}}
    m.now, m.prices = et(2026, 11, 4, 15, 50), {"QQQ": 600.0, "IQQ": 600.0}
    res, sess, _ = w.poll(state)
    return res[0], sess, state


def test_iqq_and_qqq_are_one_report(make_watch, monkeypatch):
    """Dongmin, 25 Nov: IQQ and QQQ are the same index, so one fire is reported once (under QQQ)."""
    w, m = make_watch(tickers=("QQQ", "IQQ"))
    rows, sess, state = _twin_rows(w, m, monkeypatch)
    for o in rows:
        o["ev"]["k"] = "BUY"
    msgs = w.decide(rows, [], state, sess)
    heads = [t.split("\n")[0] for t, _ in msgs]
    assert len(msgs) == 1 and "QQQ" in heads[0] and "IQQ" not in heads[0]
    assert "also covers IQQ" in msgs[0][0] and "tracks the same index" in msgs[0][0]
    assert "IQQ:BUY:k" in state["sent"]          # recorded, so it stays quiet for the day
    # QQQ already told today; IQQ crossing later on its own stays quiet too
    for o in rows:
        o["ev"]["k"] = "BUY" if o["t"] == "IQQ" else "NONE"
    state["sent"].remove("IQQ:BUY:k")
    state["fired"].pop("IQQ:BUY:k", None)
    assert w.decide(rows, [], state, sess) == []


def test_iqq_alone_still_reports(make_watch, monkeypatch):
    w, m = make_watch(tickers=("QQQ", "IQQ"))
    rows, sess, state = _twin_rows(w, m, monkeypatch)
    for o in rows:
        o["ev"]["k"] = "BUY" if o["t"] == "IQQ" else "NONE"
    msgs = w.decide(rows, [], state, sess)
    assert len(msgs) == 1 and "IQQ" in msgs[0][0].split("\n")[0]


def test_signal_shows_the_algorithm_with_its_numbers_and_the_panel(make_watch):
    w, m = make_watch(tickers=("QQQ", "GLDM"))
    w._PANEL = {"GLDM": {"at": "2026-11-24", "price": 80, "verdicts": {
        "buffett": {"signal": "bullish", "confidence": 70, "reasoning": "Gold is a store of value."},
        "munger": {"signal": "neutral", "confidence": 40, "reasoning": "Too hard."},
        "graham": {"signal": "bearish", "confidence": 20, "reasoning": "No earnings."},
        "lynch": {"abstained": True, "signal": "neutral", "confidence": 0, "reasoning": ""},
        "druckenmiller": {"signal": "bullish", "confidence": 60, "reasoning": "Trend up."}}}}
    state = {"sent": [], "pending": {}, "obs": {}}
    m.now, m.prices = et(2026, 11, 4, 15, 50), {"GLDM": 80.38}
    res, sess, _ = w.poll(state)
    text = next(t for t, _ in w.decide(res[0], [], state, sess) if "GLDM" in t.split("\n")[0])
    assert "My algorithm (Rule A)" in text and "Price range BUY" in text and "✅" in text
    assert "SIGNAL · GLDM" in text.split("\n")[0] and "Fires? <b>" in text.split("━")[0]
    assert "Investor panel" in text and "leans bullish" in text and "agrees with this BUY" in text
    assert "/panel_gldm" in text and "Strongest view, Buffett" in text
    assert text.index("My algorithm") < text.index("Investor panel") < text.index("Your plan")


def test_unusual_moves_show_their_direction_in_colour(make_watch):
    w, m = make_watch(tickers=("QQQ", "GLDM"))
    rows = [{"t": "GLDM", "px": 83.2, "d": {"c": [80.0]}, "ev": {}, "sess": "REG"}]
    up = {"ticker": "GLDM", "kind": "move", "dir": 1, "title": "Unusual move — GLDM", "chart_head": "x",
          "note": "up 4.0% today", "text": "<b>$83.20</b>, up <b>4.0%</b> today."}
    w.odds_text = lambda *a, **k: (None, [])
    t, _ = w.anomaly_message(up, rows, "REG")
    assert t.startswith("🟢▲ <b>UNUSUAL RISE · GLDM") and "+4.00%" in t and "🟢▲ up <b>4.0%" in t
    t, _ = w.anomaly_message(dict(up, dir=-1, text="<b>$76.80</b>, down <b>4.0%</b> today."), rows, "REG")
    assert t.startswith("🔴▼ <b>UNUSUAL DROP · GLDM") and "🔴▼ down <b>4.0%" in t


def test_touching_the_bottom_line_or_rsi_30_is_told_once(make_watch):
    """26 Nov: tell me when a ticker touches the bottom line, and when momentum touches 30."""
    w, m = make_watch(tickers=("QQQ", "GLDM"))
    state = {"sent": [], "pending": {}, "obs": {}}
    m.now, m.prices = et(2026, 11, 4, 15, 50), {"GLDM": 80.38}
    res, sess, _ = w.poll(state)
    o = next(x for x in res[0] if x["t"] == "GLDM")
    o["d"] = dict(o["d"], c=[78.0, 79.0, 80.0], lo=79.0, rsi=34.0)      # yesterday above both lines
    o["ev"] = dict(o["ev"], px=77.0, lo=78.0, rsi=29.0, k="WATCH BUY", r="NONE")
    o["tb"] = {"K": 79.5, "R": 78.2}
    rows = [o]
    msgs = w.decide(rows, [], state, sess)
    touch = [t for t, _ in msgs if "TOUCHED BOTH LINES · GLDM" in t]
    assert len(touch) == 1
    assert "Bottom line touched" in touch[0] and "Momentum touched 30" in touch[0] and "Not a signal yet" in touch[0]
    assert "$79.50" in touch[0] and "$78.20" in touch[0]
    assert not [t for t, _ in w.decide(rows, [], state, sess) if "TOUCHED" in t]     # once
    assert not [k for k in w.intraday_keys(state) if "TOUCH" in k]                     # not a real-time signal
    # Already under the line at yesterday's close: not a fresh touch.
    o2 = dict(o, d=dict(o["d"], c=[78.0, 77.5, 77.0], lo=79.0, rsi=25.0))
    assert w.touched(o2) == []


def _clear_setup(w, m, cost):
    w.H = {"as_of": "2026-11-29", "tickers": {"NVDA": {"shares": 6, "target_pct": 4, "group": "ai"}}}
    w.COSTS = {"NVDA": cost} if cost else {}
    w.CFG["clear_out"] = {"enabled": True, "tickers": ["NVDA"]}
    d = {"c": [100.0, 98.0, 95.0], "ag": 0.5, "al": 2.0, "lo": 96.0, "hist": None}
    ev = {"px": 94.0, "up": 110.0, "lo": 96.0, "ma3": 95.7, "rsi": 25.0, "k": "WATCH BUY", "r": "NONE"}
    return [{"t": "NVDA", "d": d, "ev": ev, "px": 94.0, "sess": "REG"}]


def test_clear_out_rule_advises_clearing_when_even_the_top_of_the_range_is_a_loss(make_watch):
    """30 Nov: if the loss cannot be made back even at the top of the range or at momentum 70, say clear it."""
    w, m = make_watch(tickers=("QQQ", "NVDA"))
    rows = _clear_setup(w, m, 150.0)
    st = w.clear_out_state(rows[0], 150.0)
    assert round(st["rsi_top"], 2) == round(95 + 13 * (7 / 3 * 2.0 - 0.5), 2)      # 149.17
    assert st["active"] and st["ceiling"] == max(110.0, st["rsi_top"])
    state = {"sent": [], "pending": {}, "obs": {}}
    msgs = w.clear_out_messages(rows, state, "REG")
    assert len(msgs) == 1 and "CONSIDER CLEARING · NVDA" in msgs[0][0] and "No order" in msgs[0][0]
    assert "NVDA" in w.CTX["clear"]
    assert "clear-out rule is active" in w.plan_text("NVDA", "BUY")
    assert w.clear_out_messages(rows, state, "REG") == []                            # not again the same week
    # A cost the top of the range can reach: nothing, and the block lifts.
    assert w.clear_out_messages(_clear_setup(w, m, 105.0), state, "REG") == []
    assert "NVDA" not in w.CTX["clear"]


def test_clear_out_rule_asks_for_the_cost_when_missing_and_the_stock_is_down_hard(make_watch):
    w, m = make_watch(tickers=("QQQ", "NVDA"))
    rows = _clear_setup(w, m, None)
    state = {"sent": [], "pending": {}, "obs": {}}
    msgs = w.clear_out_messages(rows, state, "REG")
    assert len(msgs) == 1 and "/holdings NVDA cost" in msgs[0][0]
    assert w.clear_out_messages(rows, state, "REG") == []                            # asks once a week


# ---------------------------------------------------------------- Dongmin 16 Dec: short, signals only, nothing lost
def test_short_signal_is_one_photo_with_plain_checks(make_watch):
    w, m = make_watch(tickers=("QQQ", "GLDM"), live_config=True)
    state = {"sent": [], "pending": {}, "obs": {}}
    m.now, m.prices = et(2026, 11, 4, 15, 50), {"GLDM": 80.38}
    res, sess, _ = w.poll(state)
    text = next(t for t, _ in w.decide(res[0], [], state, sess) if "GLDM" in t.split("\n")[0])
    assert text.startswith("🟢 <b>BUY · GLDM</b>")
    assert "✅ ① Range: back up from unusually low" in text and "▫️ ② Momentum: no signal" in text
    assert "1 of 2 checks" in text and w.plain_len(text) <= 1000          # fits one photo caption
    assert "My algorithm" not in text and "Likely range" not in text


def test_no_touch_notes_and_fast_moves_say_what_they_are(make_watch):
    w, m = make_watch(tickers=("QQQ", "GLDM"), live_config=True)
    assert w.CFG["touch_alerts"] is False and w.CFG["unusual_alerts"] is True
    rows = [{"t": "GLDM", "px": 76.0, "d": {"c": [80.0]}, "ev": {}, "sess": "REGULAR"}]
    a = {"ticker": "GLDM", "kind": "move", "dir": -1, "title": "Unusual move — GLDM", "chart_head": "x", "note": "x",
         "text": "<b>$76.00</b>, down <b>5.0%</b> today.\n\nOn a normal day it moves about 1.0% either way."}
    t, _ = w.anomaly_message(a, rows, "REGULAR")
    assert t.startswith("⚡🔴▼ <b>FAST DROP · GLDM</b>") and "▼5.0% today" in t and "Not a buy/sell signal" in t
    assert len(t.split("\n")) <= 6
    w.CFG["unusual_alerts"] = False
    state = {"sent": [], "pending": {}, "obs": {}}
    m.now, m.prices = et(2026, 11, 4, 15, 50), {"GLDM": 70.0}
    res, sess, alerts = w.poll(state)
    msgs = w.decide(res[0], alerts or [{"key": "anom:move:GLDM", "kind": "move", "ticker": "GLDM", "title": "x",
                                         "chart_head": "x", "note": "x", "text": "x", "dir": -1}], state, sess)
    assert not [t for t, _ in msgs if "UNUSUAL" in t or "TOUCHED" in t or "FAST" in t]


def test_a_signal_reached_between_readings_is_told(make_watch):
    """The price touched the BUY level between two readings and came back: still told, saying so."""
    w, m = make_watch(tickers=("QQQ", "GLDM"), live_config=True)
    state = {"sent": [], "pending": {}, "obs": {}}
    m.now, m.prices = et(2026, 11, 4, 15, 20), {"GLDM": 76.5}
    res, sess, _ = w.poll(state)
    assert not [t for t, _ in w.decide(res[0], [], state, sess) if "GLDM" in t.split("\n")[0]]
    m.now, m.prices, m.extended_high = et(2026, 11, 4, 15, 40), {"GLDM": 76.5}, {"GLDM": 80.6}
    res, sess, _ = w.poll(state)
    o = next(x for x in res[0] if x["t"] == "GLDM")
    assert o["ev"]["k"] != "BUY" and "k" in o["swing"]["BUY"]["legs"]
    text = next(t for t, _ in w.decide(res[0], [], state, sess) if "GLDM" in t.split("\n")[0])
    assert "between checks" in text and "Reached $80.60" in text


def test_a_close_signal_the_live_check_missed_is_sent_once(make_watch):
    """9 Dec: SGD/KRW gave a momentum BUY on its daily close, between two hourly readings. Not lost now."""
    w, m = make_watch(tickers=("QQQ", "GLDM"), live_config=True)
    state = {"sent": [], "pending": {}, "obs": {}}
    m.now, m.prices = et(2026, 11, 4, 15, 50), {"GLDM": 79.0}
    res, sess, _ = w.poll(state)
    o = next(x for x in res[0] if x["t"] == "GLDM")
    h = o["d"]["hist"]
    h["rsi"][-2], h["rsi"][-1] = 28.0, 31.0                 # the settled bar crossed back over 30
    w.CTX["today"] = w.dt.date.fromisoformat(h["dates"][-1][:10])
    rows = [o]
    first = [t for t, _ in w.decide(rows, [], state, sess) if "official close" in t]
    assert len(first) == 1 and "✅ ② Momentum: selling has eased" in first[0]
    assert not [t for t, _ in w.decide(rows, [], state, sess) if "official close" in t]   # once
    # Sent live during that bar (against the bar before it): not repeated.
    state2 = {"sent": [], "pending": {}, "obs": {}, "fired": {"GLDM:BUY:r": h["dates"][-2]}}
    assert not [t for t, _ in w.decide(rows, [], state2, sess) if "official close" in t]


def test_w_bottom_buy_is_sent_once_after_its_candle_closes(make_watch):
    """16 Dec: ③ W-bottom as a buy signal."""
    import patterns as PT
    # a deep drop under the band, a bounce, a shallower second dip inside the band, a bullish engulfing
    rows, px = [], 100.0
    for i in range(70):
        rows.append((px, px + 0.5, px - 0.5, px + 0.05)); px += 0.05
    for d in range(8):                       # slide, then three red candles far under the band
        o = px; px -= 2.2; rows.append((o, o + 0.2, px - 0.3, px))
    o = px; rows.append((o - 0.5, px + 2.5, o - 0.6, px + 2.2)); px += 2.2      # first bounce: bullish engulfing
    o = px; px -= 1.5; rows.append((o, o + 0.1, px - 0.2, px))                  # second dip (red)
    rows.append((px - 0.2, px + 2.4, px - 0.3, px + 2.0))                       # engulfing up: BUY
    dates = [f"2026-10-{(i % 28) + 1:02d}" for i in range(len(rows) - 1)] + ["2026-12-15"]
    got = PT.w_entries(rows)
    assert got and got[-1][0] == len(rows) - 1, got
    lat = PT.latest(rows, dates)
    assert lat["w"]["date"] == "2026-12-15" and lat["w"]["stop"] < lat["w"]["close"] < lat["w"]["target"]
    w, m = make_watch(tickers=("QQQ", "GLDM"), live_config=True)
    state = {"sent": [], "pending": {}, "obs": {}}
    m.now, m.prices = et(2026, 11, 4, 15, 50), {"GLDM": 79.0}
    res, sess, _ = w.poll(state)
    o = next(x for x in res[0] if x["t"] == "GLDM")
    o["d"]["pattern"] = lat
    w.CTX["today"] = w.dt.date(2026, 12, 16)
    msgs = [t for t, _ in w.decide([o], [], state, sess) if "W-bottom" in t]
    assert len(msgs) == 1 and msgs[0].startswith("🟢 <b>BUY · ③ W-bottom · GLDM</b>") and "Stop" in msgs[0]
    assert not [t for t, _ in w.decide([o], [], state, sess) if "W-bottom" in t]          # once


def test_trend_break_and_back_and_muted_sells(make_watch):
    """16 Dec: the evidence-based setup. Sell reason = a close under the 200-day average; ① ② SELLs muted."""
    w, m = make_watch(tickers=("QQQ", "GLDM"), live_config=True)
    assert w.CFG["sell_alerts"] is False and w.CFG["trend_alerts"] is True
    c = [100.0] * 199 + [100.0, 101.0, 98.0]
    tr = w.trend200(c, ["2026-12-%02d" % (1 + i % 28) for i in range(len(c) - 1)] + ["2026-12-15"])
    assert tr["prev_close"] >= tr["prev_sma"] and tr["close"] < tr["sma"]
    state = {"sent": [], "pending": {}, "obs": {}}
    m.now, m.prices = et(2026, 11, 4, 15, 50), {"GLDM": 79.0}
    res, sess, _ = w.poll(state)
    o = next(x for x in res[0] if x["t"] == "GLDM")
    o["d"]["trend"] = tr
    w.CTX["today"] = w.dt.date(2026, 12, 16)
    msgs = [t for t, _ in w.decide([o], [], state, sess) if "TREND" in t]
    assert len(msgs) == 1 and msgs[0].startswith("🔻 <b>TREND BREAK · GLDM</b>") and "reduce or step aside" in msgs[0]
    assert not [t for t, _ in w.decide([o], [], state, sess) if "TREND" in t]        # once per bar
    o["d"]["trend"] = dict(tr, prev_close=97.0, close=102.0, date="2026-12-16")
    assert any(t.startswith("🔺 <b>TREND BACK · GLDM</b>") for t, _ in w.decide([o], [], state, sess))
    # a ① / ② SELL on a stock is not sent any more
    o["ev"] = dict(o["ev"], k="SELL", r="NONE")
    assert not [t for t, _ in w.decide([o], [], state, sess) if "SELL" in t.split("\n")[0]]
