"""Dhan market movers: stocks, futures build-up, options open interest and the stored history.
A port of apps/dhan_movers_dashboard.py (its Altair charts are drawn with Plotly here).

The live screens rank today against the previous close. Visualisation only.
"""

import logging

import pandas as pd
import plotly.graph_objects as go

from market import dhan_movers as dm
from market import dhan_movers_store as store
from market import intraday_store
from market.market_hours import SESSION_OPEN, now_ist, session_state
from ui.shading import shade_change
from web.builder import Page, num
from web.cache import ttl_cache
from web.common import allow_refresh, dhan_provider

logger = logging.getLogger(__name__)

#: Auto-refresh period while the market is open. The cache expires a little sooner, so a
#: refresh always reaches Dhan rather than being served the previous answer.
REFRESH_SECONDS = 30
CACHE_SECONDS = 20
CRORE = 1e7

GREEN, RED, BLUE, ORANGE = "#2e9e5b", "#d9534f", "#3b82c4", "#e08a2c"
BUILDUP_COLOURS = {dm.LONG_BUILDUP: GREEN, dm.SHORT_BUILDUP: RED,
                   dm.SHORT_COVERING: BLUE, dm.LONG_UNWINDING: ORANGE}

VIEW_STOCKS, VIEW_FUTURES, VIEW_OPTIONS, VIEW_HISTORY = "Stocks", "Futures", "Options", "History"
UNIVERSE_LABELS = {key: label for label, key in dm.UNIVERSES.items()}
UNIVERSE_ORDER = {key: i for i, key in enumerate(dm.UNIVERSES.values())}
ROW_CHOICES = [5, 10, 15, 20, 30, 50]

# -- data ------------------------------------------------------------------------


@ttl_cache(CACHE_SECONDS)
def ranking(kind: str, category: str, universe: str, limit: int):
    """One Dhan ranking. Returns (movers, error, fetched_at); the error is shown, not raised."""
    try:
        movers = dm.fetch(dhan_provider(), kind, category, universe=universe, limit=limit)
    except Exception as exc:  # noqa: BLE001 - shown on the page
        logger.warning("Dhan ranking %s/%s failed: %s", kind, category, exc)
        return [], str(exc), None
    return movers, "", now_ist()


def load(kind: str, category: str, universe: str = "", limit: int = dm.MAX_LIMIT):
    return ranking(kind, category, universe, limit)


@ttl_cache(600)
def last_session():
    """The trading day Dhan's prices belong to, or None if that could not be read."""
    try:
        return dm.session_date(dhan_provider())
    except Exception as exc:  # noqa: BLE001 - the page still works without the date
        logger.warning("Could not date Dhan's prices: %s", exc)
        return None


def count_label(movers) -> str:
    """How many rows came back; Dhan caps a ranking at 100, so a full one is "100+"."""
    return f"{dm.MAX_LIMIT}+" if len(movers) >= dm.MAX_LIMIT else str(len(movers))


def history_stamp() -> float:
    """Changes whenever the database does, so the cached reads below refresh after a capture."""
    return intraday_store.store_stamp(store.DB_PATH)


def _dicts(rows) -> list:
    return [dict(r) for r in rows]


@ttl_cache(None, max_entries=16)
def history_index(stamp: float) -> list:
    """Stored session dates, newest first. ``stamp`` is only the cache key."""
    conn = store.connect_readonly()
    if conn is None:
        return []
    try:
        return store.session_dates(conn)
    finally:
        conn.close()


@ttl_cache(None, max_entries=64)
def history_universes(stamp: float, day: str) -> list:
    conn = store.connect_readonly()
    if conn is None:
        return []
    try:
        return store.universes_on(conn, day)
    finally:
        conn.close()


@ttl_cache(None, max_entries=64)
def history_session(stamp: float, day: str, universe: str) -> dict:
    """One session of one universe, with its breadth history and its repeat movers, as plain dicts."""
    conn = store.connect_readonly()
    if conn is None:
        return {"gainers": [], "losers": [], "breadth": [], "repeat_gainers": [], "repeat_losers": []}
    try:
        movers = store.movers_on(conn, day, universe)
        return {
            "gainers": _dicts(movers[store.GAINER]), "losers": _dicts(movers[store.LOSER]),
            "breadth": _dicts(store.breadth_history(conn, universe)),
            "repeat_gainers": _dicts(store.repeat_movers(conn, universe, store.GAINER)),
            "repeat_losers": _dicts(store.repeat_movers(conn, universe, store.LOSER)),
        }
    finally:
        conn.close()


# -- tables and charts -------------------------------------------------------------

PRICE_COLUMNS = {
    "LTP": num("%.2f"),
    "Volume": num("compact"),
    "Traded (₹ Cr)": num("%.1f", help="Value traded so far today"),
    "OI": num("compact", help="Open interest as Dhan reports it. It looks like units rather than lots."),
    "OI change %": num("%+.2f%%", help="Against the previous session"),
    "Basis %": num("%+.2f%%",
                   help="Futures price over the underlying's price: the premium paid to hold the future"),
    "Strike": num("%g"),
    "PCR": num("%.2f", help="Put-call ratio as Dhan reports it; its docs do not say how it is computed"),
}
REPEAT_COLUMNS = {
    "Sessions": num(help="Stored sessions in which it was among the top 10"),
    "Average move": num("%+.2f%%", help="Mean % change on those sessions"),
}


def styled(frame: pd.DataFrame, signed=("Change %",)):
    """Shade the price move green/red, and print the percentage columns with their sign."""
    if frame.empty:
        return frame
    formats = {column: "{:+.2f}%" for column in signed if column in frame}
    return frame.style.format(formats, na_rep="-").apply(shade_change, subset=["Change %"])


def stock_frame(movers) -> pd.DataFrame:
    return pd.DataFrame([{"Symbol": m.symbol, "Name": m.name, "Change %": m.change_pct, "LTP": m.ltp,
                          "Volume": m.volume,
                          "Traded (₹ Cr)": m.traded_value / CRORE} for m in movers])


def contract_frame(movers, with_side: bool = False) -> pd.DataFrame:
    rows = []
    for m in movers:
        row = {"Contract": m.symbol, "Change %": m.change_pct, "LTP": m.ltp, "OI": m.open_interest,
               "OI change %": m.oi_change_pct, "Volume": m.volume, "Traded (₹ Cr)": m.traded_value / CRORE}
        if with_side:
            row.update({"Side": m.side, "Strike": m.strike, "PCR": m.pcr})
        else:
            row["Basis %"] = m.basis_pct
        rows.append(row)
    return pd.DataFrame(rows)


def movers_table(p: Page, title_markdown: str, frame: pd.DataFrame, key: str, signed=("Change %",)) -> None:
    p.markdown(title_markdown)
    if frame.empty:
        p.caption("Nothing in this ranking right now.")
        return
    p.table(styled(frame, signed), PRICE_COLUMNS, key=key)


def _chart(figure: go.Figure, height: int) -> go.Figure:
    figure.update_layout(height=height, margin={"l": 10, "r": 10, "t": 20, "b": 10})
    return figure


def move_vs_money_chart(movers) -> go.Figure:
    """Each stock as a dot: how far it moved against how much money changed hands."""
    shown = [m for m in movers if m.traded_value > 0]
    figure = go.Figure(go.Scatter(
        x=[m.traded_value / CRORE for m in shown],
        y=[m.change_pct for m in shown],
        mode="markers",
        marker={"size": 9, "opacity": 0.75, "color": [GREEN if m.change_pct > 0 else RED for m in shown]},
        customdata=[[m.symbol, m.name] for m in shown],
        hovertemplate=("<b>%{customdata[0]}</b> %{customdata[1]}<br>Change %{y:+.2f}%"
                       "<br>Traded ₹%{x:,.1f} Cr<extra></extra>"),
    ))
    figure.add_hline(y=0, line={"color": "gray", "dash": "dash", "width": 1})
    figure.update_xaxes(type="log", dtick=1, title="Value traded today (₹ crore, log scale)")
    figure.update_yaxes(title="Change against previous close (%)")
    return _chart(figure, 340)


def buildup_chart(frame: pd.DataFrame) -> go.Figure:
    """Futures as dots in four quadrants: price change up/down against open interest up/down."""
    figure = go.Figure()
    for name, colour in BUILDUP_COLOURS.items():
        part = frame[frame["Build-up"] == name]
        figure.add_trace(go.Scatter(
            x=part["OI change %"], y=part["Change %"], mode="markers", name=name,
            marker={"size": 10, "opacity": 0.8, "color": colour},
            customdata=part[["Contract"]].to_numpy(),
            hovertemplate=("<b>%{customdata[0]}</b><br>" + name
                           + "<br>Price %{y:+.2f}%<br>OI change %{x:+.2f}%<extra></extra>"),
        ))
    figure.add_hline(y=0, line={"color": "gray", "dash": "dash", "width": 1})
    figure.add_vline(x=0, line={"color": "gray", "dash": "dash", "width": 1})
    figure.update_xaxes(title="Open interest change (%)")
    figure.update_yaxes(title="Price change (%)")
    figure.update_layout(legend={"title": {"text": "Build-up"}})
    return _chart(figure, 360)


def strike_chart(frame: pd.DataFrame) -> go.Figure:
    """Open interest at each strike, calls beside puts."""
    strikes = sorted(frame["Strike"].unique())
    figure = go.Figure()
    for side, colour in (("CE", BLUE), ("PE", ORANGE)):
        part = frame[frame["Side"] == side]
        figure.add_trace(go.Bar(
            x=[f"{s:g}" for s in part["Strike"]], y=part["OI"], name=side, marker={"color": colour},
            customdata=part[["Contract", "OI change %"]].to_numpy(),
            hovertemplate=("<b>%{customdata[0]}</b><br>OI %{y:,.0f}"
                           "<br>OI change %{customdata[1]:+.2f}%<extra></extra>"),
        ))
    figure.update_xaxes(title="Strike", type="category", categoryorder="array",
                        categoryarray=[f"{s:g}" for s in strikes])
    figure.update_yaxes(title="Open interest")
    figure.update_layout(barmode="group", legend={"title": {"text": "Calls (CE) / puts (PE)"}})
    return _chart(figure, 340)


def basis_chart(frame: pd.DataFrame) -> go.Figure:
    figure = go.Figure(go.Bar(x=frame["Contract"], y=frame["Basis %"], marker={"color": BLUE},
                              hovertemplate="<b>%{x}</b><br>Basis %{y:+.2f}%<extra></extra>"))
    figure.update_xaxes(type="category", title="Contract")
    figure.update_yaxes(title="Basis %")
    return _chart(figure, 320)


def breadth_chart(breadth: list) -> go.Figure:
    days = pd.to_datetime([b["trading_date"] for b in breadth])
    figure = go.Figure()
    figure.add_trace(go.Scatter(x=days, y=[b["advancing"] for b in breadth], mode="lines", name="Advancing",
                                line={"color": GREEN}))
    figure.add_trace(go.Scatter(x=days, y=[b["declining"] for b in breadth], mode="lines", name="Declining",
                                line={"color": RED}))
    figure.update_layout(hovermode="x unified")
    figure.update_xaxes(title="Session")
    return _chart(figure, 320)


# -- screens ---------------------------------------------------------------------


def source_note(p: Page, *fetched) -> None:
    times = [t for t in fetched if t]
    stamp = f"fetched {max(times):%H:%M:%S} IST" if times else "nothing fetched"
    p.caption(f"Source: Dhan `/v2/data/marketmovers`, {stamp}. Each move is against the previous close.")


def stocks_screen(p: Page, universe_label: str, rows: int) -> None:
    universe = dm.UNIVERSES[universe_label]
    gainers, g_error, g_at = load(dm.STOCKS, dm.PRICE_GAINERS, universe)
    losers, l_error, l_at = load(dm.STOCKS, dm.PRICE_LOSERS, universe)
    for error in dict.fromkeys(e for e in (g_error, l_error) if e):
        p.error(f"{error} Press 'Refresh now' to reconnect.")
    if not (gainers or losers):
        if not (g_error or l_error):
            p.info(f"Dhan returned nothing for {universe_label}.")
        return

    pool = gainers + losers
    with p.row():
        p.metric("Advancing", count_label(gainers),
                 help="Stocks up on the day. Dhan returns at most 100 per ranking, so a full list is shown as 100+.")
        p.metric("Declining", count_label(losers))
        if gainers:
            p.metric("Top gainer", gainers[0].symbol, f"{gainers[0].change_pct:+.2f}%")
        if losers:
            p.metric("Top loser", losers[0].symbol, f"{losers[0].change_pct:+.2f}%")
        busiest = max(pool, key=lambda m: m.traded_value)
        p.metric("Most traded mover", busiest.symbol, f"₹{busiest.traded_value / CRORE:,.0f} Cr",
                 delta_color="off")

    left, right = p.columns(2)
    with left:
        movers_table(p, ":green[**Top gainers**]", stock_frame(gainers[:rows]), "dhan_gainers")
    with right:
        movers_table(p, ":red[**Top losers**]", stock_frame(losers[:rows]), "dhan_losers")

    with p.card():
        p.subheader("Move against money traded")
        p.caption(f"The {len(pool)} biggest gainers and losers. A big move far to the right had real money "
                  "behind it; one far to the left moved on little trading.")
        p.plotly(move_vs_money_chart(pool), key="dhan_move_money")
    source_note(p, g_at, l_at)


def futures_screen(p: Page, kind: str, show: str, rows: int) -> None:
    label = "stock" if kind == dm.STOCK_FUTURES else "index"
    if show == "Build-up":
        up, up_error, up_at = load(kind, dm.OI_GAINERS)
        down, down_error, down_at = load(kind, dm.OI_LOSERS)
        error, fetched = up_error or down_error, (up_at, down_at)
        contracts = dm.merge_by_symbol(up, down)
    else:
        contracts, error, at = load(kind, dm.TOP_VOLUME)
        fetched = (at,)
    if error:
        p.error(f"{error} Press 'Refresh now' to reconnect.")
    if not contracts:
        if not error:
            p.info(f"Dhan returned no {label} futures.")
        return
    expiry = contracts[0].expiry or "-"

    if show == "Most traded":
        with p.row():
            p.metric("Expiry", expiry)
            p.metric("Contracts", count_label(contracts))
            p.metric("Most traded", contracts[0].underlying, f"{contracts[0].change_pct:+.2f}%")
            premium = [m for m in contracts if m.basis_pct is not None]
            p.metric("Median basis",
                     f"{sorted(m.basis_pct for m in premium)[len(premium) // 2]:+.2f}%" if premium else "-",
                     help="Futures price over the underlying's price, across the contracts shown")
        movers_table(p, f"**Most traded {label} futures**", contract_frame(contracts[:rows]), "dhan_futures")
        with p.card():
            p.subheader("Basis of the most traded contracts")
            p.caption("How far each future trades above (or below) the underlying. Wide premiums are the cost "
                      "of holding the position.")
            p.plotly(basis_chart(contract_frame(contracts[:rows])), key="dhan_basis")
    else:
        frame = contract_frame(contracts)
        frame["Build-up"] = [dm.buildup(m.change_pct, m.oi_change_pct) for m in contracts]
        frame = frame.dropna(subset=["Build-up"])
        counts = frame["Build-up"].value_counts()
        with p.row():
            p.metric("Expiry", expiry)
            for name in dm.BUILDUPS:
                p.metric(name, int(counts.get(name, 0)))
        p.caption(
            "Read from today's price change and open-interest change. Long build-up: price up, open interest up. "
            "Short build-up: price down, open interest up. Short covering: price up, open interest down. "
            "Long unwinding: price down, open interest down. It describes what happened; it does not predict."
        )
        with p.card():
            p.subheader("Price against open interest")
            p.plotly(buildup_chart(frame), key="dhan_buildup")
        pick = p.segmented("Show", ["All", *dm.BUILDUPS], "All", key="dhan_buildup_pick")
        shown = frame if pick == "All" else frame[frame["Build-up"] == pick]
        shown = shown.reindex(shown["OI change %"].abs().sort_values(ascending=False).index).head(rows)
        movers_table(p, "**Largest open-interest changes**" + ("" if pick == "All" else f" - {pick.lower()}"),
                     shown[["Contract", "Build-up", "Change %", "OI change %", "OI", "LTP", "Volume",
                            "Traded (₹ Cr)", "Basis %"]],
                     "dhan_oi_changes", signed=("Change %", "OI change %"))
    source_note(p, *fetched)


def options_screen(p: Page, kind: str, category: str, rows: int) -> None:
    contracts, error, fetched = load(kind, category)
    if error:
        p.error(f"{error} Press 'Refresh now' to reconnect.")
    if not contracts:
        if not error:
            p.info("Dhan returned no option contracts.")
        return

    names = pd.Series([m.underlying for m in contracts]).value_counts()
    underlying = p.select("Underlying", list(names.index), key="dhan_option_underlying",
                          format_func=lambda name: f"{name} ({names[name]} contracts)")
    chosen = [m for m in contracts if m.underlying == underlying]
    calls = sum(m.open_interest or 0 for m in chosen if m.side == "CE")
    puts = sum(m.open_interest or 0 for m in chosen if m.side == "PE")
    spot = next((m.underlying_ltp for m in chosen if m.underlying_ltp), None)
    with p.row():
        p.metric("Expiry", chosen[0].expiry or "-")
        p.metric(f"{underlying} price", f"{spot:,.2f}" if spot else "-")
        p.metric("Call OI", f"{calls:,}", help="Summed over the contracts in this ranking, not the whole chain")
        p.metric("Put OI", f"{puts:,}")
        p.metric("Put/call OI", f"{puts / calls:.2f}" if calls and puts else "-",
                 help="Put open interest over call open interest, for the contracts in this ranking only")

    frame = contract_frame(chosen, with_side=True)
    with p.card():
        p.subheader("Open interest by strike")
        p.caption(f"The {len(chosen)} {underlying} contracts in Dhan's '{category.replace('_', ' ').lower()}' "
                  "ranking. Strikes outside the ranking are missing, so this is not the full option chain.")
        p.plotly(strike_chart(frame.dropna(subset=["Strike", "OI"])), key="dhan_strikes")
    movers_table(p, f"**{underlying} contracts, in Dhan's ranked order**",
                 frame.head(rows)[["Contract", "Side", "Strike", "Change %", "LTP", "OI", "OI change %",
                                   "Volume", "Traded (₹ Cr)", "PCR"]],
                 "dhan_options", signed=("Change %", "OI change %"))
    source_note(p, fetched)


def stored_frame(rows) -> pd.DataFrame:
    return pd.DataFrame([{"Symbol": r["symbol"], "Name": r["name"], "Change %": r["change_pct"], "LTP": r["ltp"]}
                         for r in rows])


def repeat_frame(rows) -> pd.DataFrame:
    return pd.DataFrame([{"Symbol": r["symbol"], "Name": r["name"], "Sessions": r["sessions"],
                          "Average move": r["avg_move"]} for r in rows])


def history_screen(p: Page, day: str, universe: str, rows: int) -> None:
    data = history_session(history_stamp(), day, universe)
    breadth = data["breadth"]
    today = next((b for b in breadth if b["trading_date"] == day), None)
    label = UNIVERSE_LABELS.get(universe, universe)
    if today is None:
        p.info(f"Nothing stored for {label} on {day}.")
        return

    def count(n: int, capped: int) -> str:
        return f"{n}+" if capped else str(n)

    with p.row():
        p.metric("Session", f"{pd.Timestamp(day):%a %d %b %Y}")
        p.metric("Advancing", count(today["advancing"], today["advancing_capped"]),
                 help="Stocks up that day. Dhan returns at most 100 per side, so a capped count is shown with +.")
        p.metric("Declining", count(today["declining"], today["declining_capped"]))
        p.metric("Sessions stored", len(breadth))

    left, right = p.columns(2)
    with left:
        movers_table(p, ":green[**Top gainers**]", stored_frame(data["gainers"][:rows]), "dhan_hist_gainers")
    with right:
        movers_table(p, ":red[**Top losers**]", stored_frame(data["losers"][:rows]), "dhan_hist_losers")

    with p.card():
        p.subheader(f"{label}: breadth over time")
        if len(breadth) < 2:
            p.caption("Needs two or more stored sessions. Run the capture script after each close to build it up.")
        else:
            p.caption("How many stocks closed up and down, session by session.")
            p.plotly(breadth_chart(breadth), key="dhan_hist_breadth")
            if any(b["advancing_capped"] or b["declining_capped"] for b in breadth):
                p.caption("A count that hit Dhan's 100-row limit is a floor, not the true figure.")

    with p.card():
        p.subheader("Stocks that keep topping the lists")
        p.caption(f"How often each {label} stock was among the top 10 gainers or losers, over every stored session. "
                  "More telling once several sessions are stored.")
        left, right = p.columns(2)
        with left:
            p.markdown(":green[**Most often a top gainer**]")
            p.table(repeat_frame(data["repeat_gainers"]), REPEAT_COLUMNS, key="dhan_repeat_gainers")
        with right:
            p.markdown(":red[**Most often a top loser**]")
            p.table(repeat_frame(data["repeat_losers"]), REPEAT_COLUMNS, key="dhan_repeat_losers")
    p.caption(f"Source: stored closes in {store.DB_PATH}, written by scripts/dhan.py. "
              "Nothing is fetched from Dhan here.")


# -- page ------------------------------------------------------------------------

OPTION_RANKINGS = {"Highest open interest": dm.HIGHEST_OI, "Most traded": dm.TOP_VOLUME,
                   "OI gainers": dm.OI_GAINERS, "OI losers": dm.OI_LOSERS}


def page_dhan_movers(p: Page) -> None:
    p.title("Dhan market movers")
    view = p.segmented("View", [VIEW_STOCKS, VIEW_FUTURES, VIEW_OPTIONS, VIEW_HISTORY], VIEW_STOCKS,
                       key="dhan_view", hide_label=True)
    # The refresh has to clear the caches before anything below reads them.
    refresh_pressed = p.action == "refresh"
    if refresh_pressed and view != VIEW_HISTORY and allow_refresh(p, "dhan_movers"):
        ranking.clear()
        last_session.clear()
        dhan_provider.clear()

    live = False
    with p.row(align="center"):
        if view == VIEW_HISTORY:
            p.caption("Stored closes: any past session's gainers and losers, and how they add up over time. "
                      "Read from the database; nothing is fetched from Dhan on this screen.")
        else:
            day = last_session()
            live = session_state() == SESSION_OPEN and (day is None or day == now_ist().date())
            if live:
                p.badge("Live", "green")
            else:
                p.badge(f"Last session{f': {day:%a %d %b %Y}' if day else ''}", "gray")
            p.caption({
                VIEW_STOCKS: "Top gainers and losers of a universe, ranked by Dhan.",
                VIEW_FUTURES: "Futures ranked by open-interest change and by trading volume.",
                VIEW_OPTIONS: "Option contracts ranked by open interest, volume and open-interest change.",
            }[view] + " Each move is against the previous close; outside market hours (and on holidays) "
                      "it is the last session's.")

    auto = False
    with p.sidebar():
        if view == VIEW_STOCKS:
            universe = p.select("Universe", list(dm.UNIVERSES), key="dhan_universe",
                                help="Dhan lists 58 universes, 31 of them NSE; these are the broad lists "
                                     "and the NSE sector indices.")
            screen, args = stocks_screen, (universe,)
        elif view == VIEW_FUTURES:
            contracts = p.segmented("Contracts", ["Stock futures", "Index futures"], "Stock futures",
                                    key="dhan_futures_kind")
            show = p.segmented("Show", ["Build-up", "Most traded"], "Build-up", key="dhan_futures_show")
            kind = dm.STOCK_FUTURES if contracts == "Stock futures" else dm.INDEX_FUTURES
            screen, args = futures_screen, (kind, show)
        elif view == VIEW_OPTIONS:
            contracts = p.segmented("Contracts", ["Index options", "Stock options"], "Index options",
                                    key="dhan_options_kind")
            chosen = p.select("Ranking", list(OPTION_RANKINGS), key="dhan_options_ranking")
            kind = dm.INDEX_OPTIONS if contracts == "Index options" else dm.STOCK_OPTIONS
            screen, args = options_screen, (kind, OPTION_RANKINGS[chosen])
        else:
            stamp = history_stamp()
            dates = history_index(stamp)
            if not dates:
                screen, args = None, ()
            else:
                session = p.select("Session", dates, key="dhan_history_day",
                                   format_func=lambda d: f"{pd.Timestamp(d):%a %d %b %Y}")
                keys = sorted(history_universes(stamp, session),
                              key=lambda k: UNIVERSE_ORDER.get(k, len(UNIVERSE_ORDER)))
                universe = p.select("Universe", keys, key="dhan_history_universe",
                                    format_func=lambda k: UNIVERSE_LABELS.get(k, k))
                screen, args = history_screen, (session, universe)
        rows = p.segmented("Rows per table", ROW_CHOICES, 10, key="dhan_rows")
        if view != VIEW_HISTORY:
            auto = p.toggle("Auto-refresh", True, key="dhan_auto",
                            help=f"Every {REFRESH_SECONDS} s while the market is open.")
            p.button("Refresh now", "refresh")

    if screen is None:
        p.info("No history stored yet. Run `python scripts/dhan.py` after 16:00 IST, or any time later: "
               "it stores the latest finished session's close.")
        return
    if auto and live:
        p.refresh_seconds = REFRESH_SECONDS
    screen(p, *args, rows)
