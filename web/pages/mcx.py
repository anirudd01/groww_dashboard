"""MCX commodity futures: one row per commodity, and candles for the one clicked.
A port of apps/mcx_futures_dashboard.py (its Altair candles are drawn with Plotly here).

Data from Dhan, falling back to Kite. Visualisation only.
"""

import logging
from datetime import timedelta

import pandas as pd
import plotly.graph_objects as go

from market import mcx_futures as mf
from market.market_hours import now_ist
from ui.shading import shade_change
from web.builder import Page, num, text, when
from web.cache import ttl_cache
from web.common import allow_refresh

logger = logging.getLogger(__name__)

#: Auto-refresh period while MCX is trading. The quote cache expires a little sooner, so a
#: refresh always reaches the broker.
REFRESH_SECONDS = 30
CACHE_SECONDS = 20
GREEN, RED, GREY = "#2e9e5b", "#d9534f", "#8a8f98"
#: Warn when the stored contract list runs out within this many days.
EXPIRY_WARNING_DAYS = 45

COLUMNS = {
    "Contract": text(),
    "Expiry": when("%d %b %Y"),
    "LTP": num("%.2f"),
    "Change": num("%+.2f"),
    "Change %": num("%+.2f%%", help="Against the previous session's close"),
    "Open": num("%.2f"),
    "High": num("%.2f"),
    "Low": num("%.2f"),
    "Prev close": num("%.2f"),
    "Volume": num("compact", help="Lots traded in the session"),
    "OI": num("compact", help="Open interest as the broker reports it"),
    "Last trade": when("%a %d %b, %H:%M:%S", help="IST"),
}

LABELS = {"dhan": "Dhan", "kite": "Kite"}
NOT_CONFIGURED = {
    "dhan": "Dhan is not configured - set DHAN_CLIENT_ID, DHAN_PIN and DHAN_TOTP_SECRET in .env.",
    "kite": "No Kite session for today - run 'python scripts/kite_login.py'.",
}
SOURCE_NOTES = {
    "kite": " Kite reports volume as 0 after the session, so it is blank then.",
}

# -- data ------------------------------------------------------------------------


@ttl_cache(3600)
def provider(name: str):
    """A connected Dhan or Kite provider. Raises with the reason it could not be (and so is not cached)."""
    if name == "kite":
        from market.providers.kite import KiteProvider as Provider
    else:
        from market.providers.dhan import DhanProvider as Provider

    connected = Provider()
    if not connected.is_configured():
        raise RuntimeError(NOT_CONFIGURED[name])
    connected.connect()
    return connected


@ttl_cache(3600)
def stored_contracts():
    return mf.load_contracts()


@ttl_cache(CACHE_SECONDS)
def live_quotes(day: str):
    """Quotes for every unexpired contract, from the first broker that answers.

    Returns (quotes, source, failures, fetched_at). Failures are shown, not raised.
    """
    contracts, _, error = stored_contracts()
    if error:
        return [], "", {}, None
    quotes, source, failures = mf.quotes_with_fallback(
        provider, mf.live_contracts(contracts, pd.Timestamp(day).date()))
    for name, reason in failures.items():
        logger.warning("MCX quotes from %s failed: %s", name, reason)
    return quotes, source, failures, now_ist() if source else None


@ttl_cache(60)
def candles(security_id: str, interval: str, source: str):
    """Candles from the broker serving the quotes first, then the others. (rows, source, failures)."""
    contract = next(c for c in stored_contracts()[0] if c.security_id == security_id)
    order = (source, *tuple(name for name in mf.PROVIDERS if name != source))
    return mf.candles_with_fallback(provider, contract, interval, now_ist(), order)


def failure_text(failures) -> str:
    return " ".join(f"{LABELS[name]}: {reason}" for name, reason in failures.items())


# -- views -----------------------------------------------------------------------


def quote_frame(quotes) -> pd.DataFrame:
    return pd.DataFrame([{
        "Group": q.contract.group, "Contract": q.contract.name, "Expiry": q.contract.expiry,
        "LTP": q.ltp, "Change": q.change, "Change %": q.change_pct, "Open": q.open, "High": q.high,
        "Low": q.low, "Prev close": q.prev_close, "Volume": q.volume, "OI": q.oi,
        "Last trade": q.last_trade.replace(tzinfo=None) if q.last_trade else None,
    } for q in quotes])


def headline_metrics(p: Page, quotes) -> None:
    by_commodity = {q.contract.commodity: q for q in quotes}
    with p.row():
        for commodity in mf.HEADLINE:
            quote = by_commodity.get(commodity)
            if quote is None or quote.ltp is None:
                continue
            delta = f"{quote.change_pct:+.2f}%" if quote.change_pct is not None else None
            p.metric(quote.contract.name.title(), f"{quote.ltp:,.2f}", delta,
                     help=f"Expires {quote.contract.expiry:%d %b %Y}. Change against the previous close.")


def candle_charts(rows, daily: bool) -> tuple[go.Figure, go.Figure]:
    """Candles (green up / red down), and open interest as a second chart."""
    frame = pd.DataFrame(rows)
    hover_time = "%a %d %b %Y" if daily else "%d %b %H:%M"
    extra = [f"Volume {v:,.0f}<br>OI {o:,.0f}" if pd.notna(v) and pd.notna(o) else ""
             for v, o in zip(frame["volume"], frame["open_interest"])]
    price = go.Figure(go.Candlestick(
        x=frame["time"], open=frame["open"], high=frame["high"], low=frame["low"], close=frame["close"],
        increasing={"line": {"color": GREEN}, "fillcolor": GREEN},
        decreasing={"line": {"color": RED}, "fillcolor": RED},
        text=extra, name="",
    ))
    price.update_layout(height=340, margin={"l": 10, "r": 10, "t": 10, "b": 10}, showlegend=False,
                        xaxis={"rangeslider": {"visible": False}, "hoverformat": hover_time},
                        yaxis={"title": "Price"})
    oi = go.Figure(go.Scatter(
        x=frame["time"], y=frame["open_interest"], mode="lines", line={"color": GREY, "shape": "hv"},
        hovertemplate="OI %{y:,.0f}<extra></extra>",
    ))
    oi.update_layout(height=140, margin={"l": 10, "r": 10, "t": 10, "b": 10}, showlegend=False,
                     xaxis={"hoverformat": hover_time}, yaxis={"title": "Open interest"})
    return price, oi


def chart_card(p: Page, quote, source: str) -> None:
    contract = quote.contract
    with p.card():
        with p.row(align="center"):
            p.subheader(contract.name.title())
            interval = p.segmented("Interval", list(mf.INTERVALS), "15 min", key="mcx_interval", hide_label=True)
        rows, served_by, failures = candles(contract.security_id, interval, source)
        if not rows:
            p.info(f"No {interval} candles for {contract.name}. {failure_text(failures)}")
            return
        price, oi = candle_charts(rows, daily=mf.INTERVALS[interval][0] is None)
        p.plotly(price, key="mcx_price")
        p.plotly(oi, key="mcx_oi")
        p.caption(f"{len(rows)} candles from {LABELS[served_by]}, IST. Daily candles are a continuous "
                  "series that reaches back before this contract was the active one (open interest drops "
                  "at each monthly roll), and their close is MCX's daily close, which can differ from "
                  "the last trade.")


def board(p: Page, pick: str, groups, show_minis: bool) -> None:
    quotes, source, failures, fetched_at = live_quotes(now_ist().date().isoformat())
    if not source:
        p.error(f"No broker returned MCX prices. {failure_text(failures)} Press 'Refresh now' to retry.")
        return
    if failures:
        p.warning(f"Showing {LABELS[source]} because {failure_text(failures)}")
    chosen = mf.choose(quotes, pick)
    headline_metrics(p, mf.choose(quotes, mf.MOST_ACTIVE) if pick != mf.MOST_ACTIVE else chosen)

    shown = [q for q in chosen if q.contract.group in groups and (show_minis or not q.contract.is_mini)]
    if not shown:
        p.info("No contracts match the filters.")
        return
    frame = quote_frame(shown)
    selected = p.params.get("mcx_selected")
    focus = next((q for q in shown if q.contract.name == selected), None)
    p.table(frame.style.apply(shade_change, subset=["Change %"]), COLUMNS, key="mcx_table",
            select={"param": "mcx_selected", "column": "Contract", "value": focus.contract.name if focus else None})
    if focus is None:
        focus = next((q for q in shown if q.contract.commodity == "GOLD"), shown[0])
    note = SOURCE_NOTES.get(source, "")
    p.caption(f"Click a row to chart it. Source: {LABELS[source]}, fetched {fetched_at:%H:%M:%S} IST.{note}")
    chart_card(p, focus, source)


def page_mcx_futures(p: Page) -> None:
    p.title("MCX commodity futures")
    if p.action == "refresh" and allow_refresh(p, "mcx"):
        live_quotes.clear()
        candles.clear()
        stored_contracts.clear()
        provider.clear()

    contracts, generated_at, load_error = stored_contracts()
    if load_error:
        p.info(load_error)
        return

    today = now_ist().date()
    quotes, _, _, _ = live_quotes(today.isoformat())
    latest = mf.latest_trade(quotes)
    live = mf.is_live(quotes, now_ist())
    with p.row(align="center"):
        if live:
            p.badge("Live", "green")
        elif latest:
            p.badge(f"Last trade: {latest:%a %d %b, %H:%M}", "gray")
        p.caption("One contract per commodity. Change is against the previous session's close. "
                  "MCX trades 09:00 to 23:30 IST (23:55 while the US is on summer time).")

    last = mf.last_expiry(contracts)
    if last is None or last - today < timedelta(days=EXPIRY_WARNING_DAYS):
        p.warning(f"The stored contract list runs out on {last}. Run `python {mf.SCRIPT}` to refresh it.")

    with p.sidebar():
        pick = p.segmented("Contract", list(mf.PICKS), mf.MOST_ACTIVE, key="mcx_pick",
                           help="Most active = highest open interest. MCX liquidity often sits in "
                                "a later month than the nearest expiry.")
        groups = p.multiselect("Groups", mf.GROUP_ORDER, key="mcx_groups", default=mf.GROUP_ORDER, pills=True)
        show_minis = p.toggle("Show mini contracts", False, key="mcx_minis",
                              help="GOLDM, SILVERM, CRUDEOILM and the other small-lot copies.")
        auto = p.toggle("Auto-refresh", True, key="mcx_auto",
                        help=f"Every {REFRESH_SECONDS} s while MCX is trading.")
        p.button("Refresh now", "refresh")
        if generated_at:
            p.caption(f"{len(contracts)} contracts stored {generated_at.astimezone():%d %b %Y}.")

    if auto and live:
        p.refresh_seconds = REFRESH_SECONDS
    board(p, pick, groups, show_minis)
