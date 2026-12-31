"""The F&O pages: day-by-day movers (Nifty 50 and all F&O) and the consistency heatmap.
Ports of apps/fno_movers_dashboard.py and apps/fno_heatmap_dashboard.py.

Visualisation only - they place no orders and generate no signals.
"""

import io

import pandas as pd

from market.fno_consistency import (
    METRIC_CONSISTENCY,
    METRIC_NET_CHANGE,
    METRIC_UP_DAYS,
    METRICS,
    consistency_rows,
    leaders,
    rank,
)
from market.fno_movers import (
    CLOSE_COLUMNS,
    UPDATE_SCRIPT,
    closes_available,
    closes_stamp,
    daily_changes,
    drop_suspected_moves,
    drop_suspected_periods,
    live_moves,
    load_universe,
    period_changes,
    previous_stored_day,
    quote_session,
    top_movers,
    top_period_movers,
)
from market.market_hours import (
    SESSION_OPEN,
    SESSION_PRE_MARKET,
    now_ist,
    session_state,
)
from ui.fno_heatmap import build_heatmap, colour_limit, rows_frame
from ui.shading import shade_change
from web.builder import Page, Stop, num, spark
from web.cache import ttl_cache
from web.common import NO_TOOLBAR, allow_refresh, dhan_provider, history, nifty50

LIVE_TTL_SECONDS = 30

# -- movers: data ----------------------------------------------------------------


@ttl_cache(600)
def _stored_moves(stamp: float):
    """Per-day moves of the stored closes. ``stamp`` renews the cache when the database changes."""
    return daily_changes(history(stamp)[0])


@ttl_cache(LIVE_TTL_SECONDS)
def live_quotes(symbols: tuple):
    """One bulk Dhan ``/marketfeed/quote`` for every F&O stock. Returns (quotes, error, fetched_at)."""
    try:
        provider = dhan_provider()
        refs, _missing = provider.resolve_instruments(list(symbols))
        quotes = provider.get_quotes(list(refs.values()), strict=True)
    except Exception as exc:  # noqa: BLE001 - shown on the page
        return {}, f"Dhan quote failed: {exc}", None
    if not quotes:
        return {}, "Dhan returned no prices.", None
    return quotes, "", now_ist()


# -- movers: tables --------------------------------------------------------------

MOVER_COLUMNS = {"Close": num("%.2f"), "Prev close": num("%.2f")}
PERIODS = {"3D": 3, "5D": 5, "10D": 10, "20D": 20, "30D": 30, "50D": 50, "100D": 100}
PERIOD_COLUMNS = {
    "Change %": num("%+.2f%%"),
    "From close": num("%.2f"),
    "To close": num("%.2f"),
    "Trend": spark("Daily closes over the period"),
}


def _shaded(frame: pd.DataFrame):
    if frame.empty:
        return frame
    return frame.style.apply(shade_change, subset=["Change %"]).format({"Change %": "{:+.2f}%"})


def _movers_frame(moves) -> pd.DataFrame:
    return pd.DataFrame(
        [{"Symbol": m.symbol, "Change %": m.change_pct, "Close": m.close,
          "Prev close": m.previous_close} for m in moves]
    )


def _period_frame(moves) -> pd.DataFrame:
    return pd.DataFrame(
        [{"Symbol": m.symbol, "Change %": m.change_pct, "Up days": f"{m.up_days}/{m.days}",
          "Trend": m.history, "From close": m.start_close, "To close": m.end_close} for m in moves]
    )


def _day_card(p: Page, day: str, moves, symbols: set, limit: int, live: bool) -> None:
    pool = [m for m in moves if m.symbol in symbols]
    gainers, losers = top_movers(pool, limit)
    up = sum(1 for m in pool if m.change_pct > 0)
    down = sum(1 for m in pool if m.change_pct < 0)
    with p.card():
        with p.row(align="center"):
            p.subheader(pd.Timestamp(day).strftime("%a %d %b %Y"))
            if live:
                p.badge("Live", "green")
            p.caption(f"{len(pool)} stocks · {up} up · {down} down")
        left, right = p.columns(2)
        with left:
            p.markdown(":green[**Top gainers**]")
            p.table(_shaded(_movers_frame(gainers)), MOVER_COLUMNS, key=f"fno_day_{day}_up")
        with right:
            p.markdown(":red[**Top losers**]")
            p.table(_shaded(_movers_frame(losers)), MOVER_COLUMNS, key=f"fno_day_{day}_down")


def _period_view(p: Page, rows, today_moves, symbols: set, window: int, limit: int, actions,
                 hide_suspected: bool) -> None:
    moves = period_changes(rows, window, today_moves)
    if not moves:
        p.info(f"Not enough stored history for a {window}-day change. Run 'python {UPDATE_SCRIPT}'.")
        return
    if hide_suspected:
        moves = drop_suspected_periods(moves, actions)
    pool = [m for m in moves if m.symbol in symbols]
    gainers, losers = top_period_movers(pool, limit)
    ranked = sorted(m.change_pct for m in pool)
    median = ranked[len(ranked) // 2] if ranked else 0.0
    up = sum(1 for m in pool if m.change_pct > 0)
    down = sum(1 for m in pool if m.change_pct < 0)
    start, end = moves[0].start_date, moves[0].end_date
    live_end = bool(today_moves) and end == today_moves[0].date

    with p.row():
        p.metric("Window", f"{window} trading days")
        p.metric("Advancing", f"{up}/{len(pool)}")
        p.metric("Declining", f"{down}/{len(pool)}")
        p.metric("Median move", f"{median:+.2f}%")
    p.caption(
        f"{pd.Timestamp(start):%a %d %b} close to {pd.Timestamp(end):%a %d %b}"
        f"{' (live price)' if live_end else ' close'}. "
        "Up days = days in the window that closed above the day before."
    )
    left, right = p.columns(2)
    with left:
        p.markdown(":green[**Top gainers**]")
        p.table(_shaded(_period_frame(gainers)), PERIOD_COLUMNS, key="fno_period_up")
    with right:
        p.markdown(":red[**Top losers**]")
        p.table(_shaded(_period_frame(losers)), PERIOD_COLUMNS, key="fno_period_down")


def _corporate_actions_panel(p: Page, actions, symbols: set, hidden: bool) -> None:
    """Suspected splits/bonuses among this page's stocks, and how to settle them."""
    shown = [a for a in actions if a.symbol in symbols]
    if not shown:
        return
    with p.expander(f"Suspected splits / bonuses ({len(shown)})", key="fno_actions"):
        p.caption(
            "A fall this size that matches a split or bonus ratio is probably a corporate action, not a "
            "market move. "
            + ("These stocks are left out of the rankings." if hidden
               else "They are included in the rankings; turn on the sidebar switch to hide them.")
            + f" Run `python {UPDATE_SCRIPT} --fix-splits` to re-fetch them: if Kite's adjusted candles "
              "remove the jump it was a corporate action, otherwise it stays as a real move."
        )
        p.table(
            pd.DataFrame([{"Symbol": a.symbol, "Date": a.date, "Prior close": a.previous_close,
                           "Close": a.close, "Move %": a.change_pct, "Looks like": a.label} for a in shown]),
            {"Prior close": num("%.2f"), "Close": num("%.2f"), "Move %": num("%+.2f%%")},
            key="fno_actions_table",
        )


# -- movers: page ----------------------------------------------------------------

VIEW_NIFTY50 = "nifty50"
VIEW_ALL = "all"


def movers(p: Page, view: str = VIEW_ALL) -> None:
    """One F&O movers page: the Nifty 50 or every F&O stock."""
    p.title("F&O movers: " + ("Nifty 50" if view == VIEW_NIFTY50 else "All F&O stocks"))
    mode = p.segmented("View", ["By day", "Over a period"], "By day", key="fno_view_mode", hide_label=True)
    if mode == "By day":
        p.caption("Top gainers and losers by day. Each move is that day's close against the previous "
                  "trading day's close.")
    else:
        p.caption("Top gainers and losers over the last few trading days: the latest close against the close "
                  "that many trading days earlier.")

    universe = load_universe()
    if not universe.is_usable:
        p.error(universe.error)
        raise Stop
    if not closes_available():
        p.error(f"No close history stored. Run 'python {UPDATE_SCRIPT}'.")
        raise Stop

    days_to_show, period = 3, "5D"
    with p.sidebar():
        if mode == "By day":
            days_to_show = p.segmented("Days", [1, 3, 5, 7], 3, key="fno_days")
        else:
            period = p.segmented("Period", list(PERIODS), "5D", key="fno_period",
                                 help="Trading days stored, so weekends and holidays are skipped.")
        limit = p.segmented("Rows per table", [5, 10, 15, 20], 10, key="fno_rows")
        hide_suspected = p.toggle("Hide suspected splits/bonuses", True, key="fno_hide",
                                  help="Leave stocks whose close fell by a split-like ratio out of the rankings.")
        show_live = p.toggle("Include latest session (live)", True, key="fno_live",
                             help="One bulk Dhan quote for all F&O stocks, refreshed at most every 30 s. Shows "
                                  "the latest session until its daily candle is stored.")
        if p.button("Refresh live prices", "refresh") and allow_refresh(p, "fno_movers"):
            live_quotes.clear()

    stamp = closes_stamp()
    rows, actions = history(stamp)
    moves_by_day = dict(_stored_moves(stamp))
    today = now_ist().date().isoformat()
    state = session_state()

    live_note, live_day = "", None
    if show_live:
        quotes, error, fetched_at = live_quotes(tuple(sorted(universe.tokens)))
        session, quotes = quote_session(quotes)
        if error:
            live_note = f"Latest session not shown: {error}"
        elif session and session not in moves_by_day:
            # The quote's own close is the previous close only during the session (verified);
            # otherwise live_moves takes the closes of the previous stored day, named in the note.
            in_session = session == today and state in (SESSION_OPEN, SESSION_PRE_MARKET)
            latest = live_moves(quotes, session, rows, in_session)
            against = ("the previous close in Dhan's quote" if in_session else
                       f"the stored close of {pd.Timestamp(previous_stored_day(rows, session)):%a %d %b}"
                       if previous_stored_day(rows, session) else "no stored close")
            if latest:
                moves_by_day[session], live_day = latest, session
                live_note = (f"{pd.Timestamp(session):%a %d %b}: {len(latest)} stocks from a Dhan quote at "
                             f"{fetched_at:%H:%M:%S} IST ({state.lower()}), against {against}; "
                             "not yet in the stored closes.")

    days = sorted(moves_by_day, reverse=True)[:days_to_show] if mode == "By day" else []
    stored_days = sorted({d for d, _ in rows})

    with p.row():
        p.metric("F&O stocks", len(universe.tokens))
        p.metric("Stored days", len(stored_days),
                 help=f"{stored_days[0]} to {stored_days[-1]}" if stored_days else None)
        p.metric("Last stored day", stored_days[-1] if stored_days else "-")
    p.caption(
        "Data source: Dhan. Past days come from the stored daily closes (Dhan's daily candles, "
        "fetched after the close and again the next morning); the latest session, until it is stored, "
        "comes from one Dhan quote. This page does not use the sidebar data-provider setting of the "
        "heatmap pages."
    )
    if live_note:
        p.caption(live_note)
    if stored_days and (pd.Timestamp(today) - pd.Timestamp(stored_days[-1])).days > 4:
        p.warning(f"The history ends on {stored_days[-1]}. Run 'python scripts/daily.py dhan-daily' to catch up.")

    nifty = set(nifty50(p).symbols) & set(universe.tokens)
    all_fno = set(universe.tokens)

    symbols = nifty if view == VIEW_NIFTY50 else all_fno
    p.caption(f"{len(symbols)} stocks")
    _corporate_actions_panel(p, actions, symbols, hide_suspected)
    if mode == "By day":
        for day in days:
            moves = moves_by_day[day]
            if hide_suspected:
                moves = drop_suspected_moves(moves, actions)
            _day_card(p, day, moves, symbols, limit, live=(day == live_day))
    else:
        _period_view(p, rows, moves_by_day.get(live_day) if live_day else None,
                     symbols, PERIODS[period], limit, actions, hide_suspected)

    def shown_days_csv() -> str:
        export = io.StringIO()
        pd.DataFrame(
            [{"date": m.date, "symbol": m.symbol, "change_pct": round(m.change_pct, 4),
              "close": m.close, "prev_close": m.previous_close,
              "nifty50": m.symbol in nifty}
             for day in days for m in moves_by_day[day]]
        ).to_csv(export, index=False)
        return export.getvalue()

    def history_csv() -> str:
        export = io.StringIO()
        pd.DataFrame(list(rows.values()), columns=list(CLOSE_COLUMNS)).sort_values(["date", "symbol"]).to_csv(
            export, index=False)
        return export.getvalue()

    with p.sidebar():
        p.divider()
        p.download("Download shown days (CSV)", "shown", "fno_movers.csv", shown_days_csv)
        p.download("Download full close history", "history", "fno_daily_closes.csv", history_csv)


def movers_nifty50(p: Page) -> None:
    movers(p, VIEW_NIFTY50)


def movers_all(p: Page) -> None:
    movers(p, VIEW_ALL)


# -- consistency heatmap ---------------------------------------------------------

HEATMAP_WINDOWS = [3, 5, 7, 10, 15, 20]
HEATMAP_LIMITS = [10, 15, 20, 25, 30]

METRIC_HELP = {
    METRIC_CONSISTENCY: "Net move ÷ total distance moved, −100 to +100. +100 = closed higher every day, "
                        "whatever the size; one big day among down days scores low.",
    METRIC_UP_DAYS: "Up days minus down days; ties broken by net change.",
    METRIC_NET_CHANGE: "First close to last close, the plain biggest-move ranking.",
}


def _heatmap_card(p: Page, rows, title: str, caption: str, limit: float, key: str) -> None:
    with p.card():
        p.subheader(title)
        p.caption(caption)
        if not rows:
            p.info("No stock qualifies over this window.")
            return
        p.plotly(build_heatmap(rows, limit), key=key, config=NO_TOOLBAR)
        with p.expander("As a table", key=f"{key}_table_box"):
            p.table(rows_frame(rows), {"Net change %": num("%+.2f%%")}, key=f"{key}_table")


def heatmap(p: Page) -> None:
    p.title("F&O consistency heatmap")
    p.caption(
        "Which F&O stocks moved steadily in one direction over the last few trading days. "
        "Each row is a stock and each cell one day's close-to-close % change, so a consistent "
        "performer is a solid green (or red) row, not just the stock with the biggest single move."
    )

    universe = load_universe()
    if not universe.is_usable:
        p.error(universe.error)
        raise Stop
    if not closes_available():
        p.error(f"No close history stored. Run 'python {UPDATE_SCRIPT}'.")
        raise Stop

    with p.sidebar():
        window = p.segmented("Trading days", HEATMAP_WINDOWS, 5, key="fno_hm_window",
                             help="Trading days stored, so weekends and holidays are skipped.")
        metric = p.radio("Rank by", METRICS, key="fno_hm_metric", captions=[METRIC_HELP[m] for m in METRICS])
        limit = p.segmented("Stocks per Other F&O heatmap", HEATMAP_LIMITS, 15, key="fno_hm_limit")
        hide_suspected = p.toggle("Hide suspected splits/bonuses", True, key="fno_hm_hide",
                                  help="Leave out stocks with a split-like fall inside the window.")

    rows, actions = history(closes_stamp())
    exclude = {(a.symbol, a.date) for a in actions} if hide_suspected else None
    all_fno = set(universe.tokens)
    nifty = set(nifty50(p).symbols) & all_fno

    every, left_out = consistency_rows(rows, window, all_fno, exclude)
    if not every:
        p.info(f"Not enough stored history for {window} trading days. Run 'python {UPDATE_SCRIPT}'.")
        raise Stop

    nifty_rows = rank([r for r in every if r.symbol in nifty], metric)
    gainers, losers = leaders([r for r in every if r.symbol not in nifty], metric, limit)
    # One colour scale for all three heatmaps, so the same shade means the same move everywhere.
    scale = colour_limit(every)

    dates = every[0].dates
    with p.row():
        p.metric("Window", f"{window} trading days",
                 help=f"{pd.Timestamp(dates[0]):%a %d %b} to {pd.Timestamp(dates[-1]):%a %d %b %Y}")
        p.metric("Up every day", sum(1 for r in every if r.up_days == r.days),
                 help="F&O stocks that closed higher on every day of the window.")
        p.metric("Down every day", sum(1 for r in every if r.down_days == r.days),
                 help="F&O stocks that closed lower on every day of the window.")
        p.metric("F&O stocks ranked", f"{len(every)}/{len(all_fno)}",
                 help="Stocks missing a close on any day of the window, or with a suspected split in it, "
                      "are left out.")
    p.caption(
        f"{pd.Timestamp(dates[0]):%a %d %b} to {pd.Timestamp(dates[-1]):%a %d %b %Y}, ranked by "
        f"**{metric.lower()}**: {METRIC_HELP[metric]} Colour scale ±{scale:.1f}%. "
        f"Data source: the stored closes in data/market.db only (no live prices, no API call)."
    )
    last_day = dates[-1]
    if (pd.Timestamp(now_ist().date()) - pd.Timestamp(last_day)).days > 4:
        p.warning(f"The history ends on {last_day}. Run 'python {UPDATE_SCRIPT}' to catch up.")
    if left_out:
        p.caption(f"Left out for a missing day in the window: {', '.join(left_out)}.")

    tab_nifty, tab_up, tab_down = p.tabs([
        f"Nifty 50 ({len(nifty_rows)})",
        f"Other F&O: consistent gainers ({len(gainers)})",
        f"Other F&O: consistent losers ({len(losers)})",
    ], key="fno_hm_tabs")
    with tab_nifty:
        _heatmap_card(p, nifty_rows, "Nifty 50",
                      "Every Nifty 50 stock, most consistent at the top and weakest at the bottom.",
                      scale, "fno_hm_nifty")
    with tab_up:
        _heatmap_card(p, gainers, "Consistent gainers: F&O stocks outside the Nifty 50",
                      f"The top {limit} that rose over the window, strongest first.", scale, "fno_hm_up")
    with tab_down:
        _heatmap_card(p, losers, "Consistent losers: F&O stocks outside the Nifty 50",
                      f"The top {limit} that fell over the window, weakest first.", scale, "fno_hm_down")

    def ranked_csv() -> str:
        frame = rows_frame(rank(every, metric))
        frame.insert(1, "Nifty 50", frame["Symbol"].isin(nifty))
        return frame.to_csv(index=False)

    with p.sidebar():
        p.divider()
        p.download("Download all ranked stocks (CSV)", "ranked", f"fno_consistency_{window}d.csv", ranked_csv)
