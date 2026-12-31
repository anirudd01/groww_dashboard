"""Dhan trade journal: fills and ledger as round trips, measured after costs.
A port of apps/dhan_journal_dashboard.py (its Altair charts are drawn with Plotly here).

Reads data/market.db, which ``python scripts/dhan.py --journal`` fills; "Sync now" runs the same
sync. Reads account statements only - it places no orders. Never loaded in public mode.
"""

import logging
from datetime import date, datetime

import pandas as pd
import plotly.graph_objects as go

from market import dhan_journal as j
from market.market_hours import now_ist
from ui.shading import shade_change
from utils.formatting import format_inr
from web.builder import Page, num, text

logger = logging.getLogger(__name__)

GREEN, RED, GREY, BLUE = "#2e9e5b", "#d9534f", "#8a8f98", "#3b82c4"
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
BREAKDOWNS = {
    "Underlying": lambda t: t.underlying,
    "Side": lambda t: t.side.title(),
    "Holding time": j.holding_bucket,
    "Product": lambda t: t.product or "-",
    "Entry weekday": lambda t: WEEKDAYS[datetime.fromisoformat(t.opened_at).weekday()],
    "Entry hour": lambda t: f"{t.opened_at[11:13]}:00",
    "Segment": lambda t: j.SEGMENT_LABELS.get(t.segment, t.segment),
}
VIEWS = ["Daily P&L", "Trades", "Breakdown", "Costs", "Checks"]
CUSTOM = "Dates"
PERIODS = [*j.PERIOD_KINDS, CUSTOM]
COUNT_LABELS = {"Financial year": "Financial years", "Month": "Months", "Week": "Weeks"}
RUPEES = "₹ %.0f"


def inr(value) -> str:
    return "—" if value is None else format_inr(value)


def pct(value) -> str:
    return "—" if value is None else f"{value * 100:.0f}%"


def ratio(value) -> str:
    return "—" if value is None else f"{value:.2f}"


def duration(seconds) -> str:
    if seconds is None:
        return "—"
    minutes = seconds / 60
    if minutes < 60:
        return f"{minutes:.0f} min"
    if minutes < 24 * 60:
        return f"{minutes / 60:.1f} h"
    return f"{minutes / 1440:.1f} d"


def load():
    """(fills, ledger) from the store, or None when nothing has been synced yet."""
    conn = j.connect_readonly()
    if conn is None:
        return None
    try:
        return j.load_fills(conn), j.load_ledger(conn)
    finally:
        conn.close()


def run_sync() -> tuple[str, str]:
    """Fetch the fills and ledger from Dhan. Returns (alert kind, message)."""
    try:
        result = j.sync(j.DhanAccount(), now_ist().date())
    except Exception as exc:  # noqa: BLE001 - shown on the page
        logger.warning("Journal sync failed: %s", exc)
        return "error", f"Sync failed: {exc}"
    return ("warning" if result.price_error else "success"), f"Stored {result.summary()}."


def header(p: Page) -> None:
    p.title("Trade journal")
    message = run_sync() if p.action == "sync" else None
    synced = j.last_sync() or {}
    with p.row(align="center"):
        stamp = synced.get("synced_at")
        p.caption(f"Dhan fills and ledger, last synced {stamp[:16].replace('T', ' ')} IST" if stamp
                  else "Dhan fills and ledger, not synced yet")
        p.button("Sync now", "sync")
    if message:
        getattr(p, message[0])(message[1])


def in_range(trip: j.Trip, start: date, end: date) -> bool:
    day = date.fromisoformat((trip.closed_at or trip.opened_at)[:10])
    return start <= day <= end


def kpis(p: Page, stats: dict, days: pd.DataFrame, limit: float) -> None:
    breaches = int((days["total"] < -limit).sum()) if not days.empty else 0
    with p.row():
        p.metric("Net P&L", inr(stats["net"]),
                 help="Closed round trips, after every charge on the fills. Open positions are not in it.")
        p.metric("Charges", inr(stats["charges"]),
                 help="Brokerage, STT, exchange, SEBI, stamp duty and GST on the fills of these trips.")
        p.metric("Round trips", stats["trips"])
        p.metric("Win rate", pct(stats["win_rate"]), help="Share of round trips with a positive net.")
        p.metric("Expectancy", inr(stats["expectancy"]), help="Average net per round trip.")
        p.metric("Profit factor", ratio(stats["profit_factor"]),
                 help="Money won divided by money lost. Below 1 loses money.")
    with p.row():
        p.metric("Average win", inr(stats["avg_win"]))
        p.metric("Average loss", inr(stats["avg_loss"]))
        p.metric("Win / loss size", ratio(stats["payoff"]), help="Average win divided by the average loss.")
        p.metric("Max drawdown", inr(stats["max_drawdown"]),
                 help="Largest fall of cumulative net P&L from a peak, trip by trip.")
        p.metric("Worst losing streak", stats["worst_losing_streak"])
        p.metric(f"Days below -{format_inr(limit, 0)}", breaches,
                 help="Days whose P&L (Daily P&L view) was below the daily loss limit.")


def _chart(figure: go.Figure, height: int) -> go.Figure:
    figure.update_layout(height=height, margin={"l": 10, "r": 10, "t": 20, "b": 10}, showlegend=False)
    return figure


def _net_bars(frame: pd.DataFrame, group: str) -> go.Figure:
    """Net P&L per group as horizontal bars, the largest at the top."""
    ordered = frame.sort_values("Net", ascending=True)
    figure = go.Figure(go.Bar(
        x=ordered["Net"], y=ordered[group].astype(str), orientation="h",
        marker={"color": [GREEN if v >= 0 else RED for v in ordered["Net"]]},
        customdata=ordered[["Trips", "Win rate"]].to_numpy(),
        hovertemplate=("<b>%{y}</b><br>Net ₹%{x:,.0f}<br>%{customdata[0]} trips"
                       "<br>Win rate %{customdata[1]:.0%}<extra></extra>"),
    ))
    figure.update_xaxes(title="Net P&L (₹)")
    figure.update_yaxes(type="category")
    return _chart(figure, max(120, 28 * len(frame)) + 50)


def money_columns(columns) -> dict:
    return {c: num(RUPEES, c) for c in columns
            if c not in ("date", "trips", "group", "win_rate", "profit_factor")}


def daily_view(p: Page, days: pd.DataFrame, limit: float) -> None:
    if days.empty:
        p.info("No P&L days in this period.")
        return
    frame = days.assign(date=pd.to_datetime(days["date"]), cumulative=days["total"].cumsum())
    green, red = int((frame["total"] > 0).sum()), int((frame["total"] < 0).sum())
    with p.row():
        p.metric("Days traded", len(frame))
        p.metric("Green days", green)
        p.metric("Red days", red)
        p.metric("Best day", inr(frame["total"].max()))
        p.metric("Worst day", inr(frame["total"].min()))

    bars = go.Figure(go.Bar(
        x=frame["date"], y=frame["total"],
        marker={"color": [GREEN if v >= 0 else RED for v in frame["total"]]},
        hovertemplate="%{x|%a %d %b %Y}<br>P&L ₹%{y:,.0f}<extra></extra>",
    ))
    bars.add_hline(y=-limit, line={"color": GREY, "dash": "dash", "width": 1})
    bars.update_yaxes(title="P&L (₹)")
    p.plotly(_chart(bars, 280), key="journal_daily")

    line = go.Figure(go.Scatter(
        x=frame["date"], y=frame["cumulative"], mode="lines+markers", line={"color": BLUE},
        hovertemplate="%{x|%a %d %b %Y}<br>Cumulative ₹%{y:,.0f}<extra></extra>",
    ))
    line.update_yaxes(title="Cumulative P&L (₹)")
    p.plotly(_chart(line, 220), key="journal_cumulative")

    breaches = frame[frame["total"] < -limit]
    if not breaches.empty:
        p.subheader(f"{len(breaches)} days below the -{format_inr(limit, 0)} limit")
        p.table(breaches.drop(columns=["cumulative"]).assign(date=breaches["date"].dt.strftime("%a %d %b %Y")),
                money_columns(breaches.columns), key="journal_breaches")
    p.caption("MCX and NSE F&O: Dhan's daily settlement from the ledger, net of charges, with positions carried "
              "overnight marked to market. NSE cash: closed round trips on the day they closed.")


def trades_view(p: Page, trips, prices: dict) -> None:
    open_trips = [t for t in trips if t.is_open]
    if open_trips:
        p.subheader("Open positions")
        p.table(pd.DataFrame([{
            "Opened": t.opened_at.replace("T", " ")[:16], "Contract": t.symbol, "Side": t.side.title(),
            "Product": t.product, "Quantity": abs(t.open_quantity), "Average price": round(t.avg_entry, 2),
            "Last price": prices.get(t.security_id), "Unrealised": t.unrealised(prices.get(t.security_id)),
            "Booked so far": t.booked - t.charges if t.exit_quantity else None,
        } for t in open_trips]), {"Unrealised": num(RUPEES), "Booked so far": num(RUPEES)},
            key="journal_open")
        p.caption("Last price as of the last sync. Booked so far: closed part of the position, after charges.")

    p.subheader("Round trips by contract, side and product")
    scored = j.scored(trips)
    groups = {}
    for t in scored:
        groups.setdefault((t.symbol, t.side.title(), t.product or "-"), []).append(t)
    if not groups:
        p.info("No closed round trips in this period.")
        return
    rows = []
    for (contract, side, product), members in groups.items():
        stats = j.trip_stats(members)
        held = sorted(t.holding_seconds for t in members)
        rows.append({
            "Contract": contract, "Side": side, "Product": product, "Trips": stats["trips"],
            "Win rate": stats["win_rate"],
            "Size": round(sum(t.max_quantity for t in members) / len(members)),
            "Points": round(sum((t.avg_exit - t.avg_entry) * t.sign for t in members) / len(members), 1),
            "Held": duration(held[len(held) // 2]),
            "Gross": stats["gross"], "Charges": stats["charges"], "Net": stats["net"], "Per trip": stats["expectancy"],
        })
    frame = pd.DataFrame(rows).sort_values("Net", ascending=False)
    p.table(frame.style.apply(shade_change, subset=["Net"]), {
        "Win rate": num("percent"),
        "Size": num(help="Average largest position held during a trip"),
        "Points": num(help="Average move captured per trip, in price points"),
        "Held": text(help="Median time from first to last fill"),
        **{c: num(RUPEES) for c in ("Gross", "Charges", "Net", "Per trip")}}, key="journal_trips")
    left_out = [t for t in trips if not t.is_open and t not in scored]
    if left_out:
        p.caption(f"{len(left_out)} closed round trips left out: today's, without charges yet, or shares bought "
                  "before the stored history (see Checks).")


def breakdown_view(p: Page, trips) -> None:
    if not j.scored(trips):
        p.info("No closed round trips in this period.")
        return
    for choice, key in BREAKDOWNS.items():
        p.subheader(f"By {choice.lower()}")
        frame = pd.DataFrame(j.breakdown(trips, key)).rename(columns={
            "group": choice, "trips": "Trips", "win_rate": "Win rate", "net": "Net", "expectancy": "Per trip",
            "gross": "Gross", "charges": "Charges", "avg_win": "Average win", "avg_loss": "Average loss",
            "profit_factor": "Profit factor"})
        slug = choice.lower().replace(" ", "_")
        p.plotly(_net_bars(frame, choice), key=f"journal_by_{slug}_chart")
        p.table(frame.style.apply(shade_change, subset=["Net"]), {
            "Win rate": num("percent"),
            "Profit factor": num("%.2f"),
            **{c: num(RUPEES) for c in ("Net", "Per trip", "Gross", "Charges", "Average win", "Average loss")}},
            key=f"journal_by_{slug}")


def costs_view(p: Page, fills: list, trips, ledger: list, stats: dict) -> None:
    by_kind = j.charges_by_kind(fills)
    frame = pd.DataFrame([{"Charge": k, "Amount": v} for k, v in by_kind.items()]).sort_values(
        "Amount", ascending=False)
    with p.row():
        p.metric("Charges on fills", inr(sum(by_kind.values())))
        p.metric("Gross P&L of closed trips", inr(stats["gross"]))
        p.metric("Charges / gross P&L", pct(stats["charges_share"]),
                 help="How much of the gross profit went on charges. Over 100% means charges turned a profit "
                      "into a loss.")
    ordered = frame.sort_values("Amount", ascending=True)
    bars = go.Figure(go.Bar(x=ordered["Amount"], y=ordered["Charge"], orientation="h", marker={"color": RED},
                            hovertemplate="<b>%{y}</b><br>₹%{x:,.0f}<extra></extra>"))
    bars.update_xaxes(title="₹")
    bars.update_yaxes(type="category")
    p.plotly(_chart(bars, 240), key="journal_charges")
    p.caption("Dhan reports STT and CTT in one field; fills on MCX pay CTT, the rest STT.")

    by_segment = j.breakdown(trips, lambda t: j.SEGMENT_LABELS.get(t.segment, t.segment))
    if by_segment:
        p.table(pd.DataFrame([{"Segment": r["group"], "Trips": r["trips"], "Gross": r["gross"],
                               "Charges": r["charges"], "Net": r["net"],
                               "Charges per trip": r["charges"] / r["trips"]} for r in by_segment]),
                {c: num(RUPEES) for c in ("Gross", "Charges", "Net", "Charges per trip")},
                key="journal_cost_segments")

    others = j.other_costs(ledger)
    if others:
        p.subheader("Other costs in the ledger")
        p.table(pd.DataFrame(others).rename(columns={"kind": "Kind", "amount": "Amount"}),
                {"Amount": num("₹ %.2f")}, key="journal_other_costs")
        p.caption("Interest, account and data fees: not part of any trade's P&L above.")


def checks_view(p: Page, ledger: list, trips, prices: dict) -> None:
    p.markdown("Dhan's ledger books each day's MCX and NSE F&O result separately from the fills. The journal's "
               "total should match it: closed round trips after charges, plus open positions at the last price.")
    rows = j.reconcile(ledger, trips, prices)
    p.table(pd.DataFrame(rows).rename(columns={
        "segment": "Segment", "ledger": "Ledger", "journal": "Journal", "difference": "Difference",
        "unpriced_open": "Open, no price"}),
        {c: num("₹ %.2f") for c in ("Ledger", "Journal", "Difference")}, key="journal_checks")
    p.caption("A small difference is normal while a position is open: the ledger values it at the last settlement "
              "price, the journal at the last traded price. Whole history, not the period filter.")
    incomplete = [t for t in trips if t.incomplete]
    pending = [t for t in trips if not t.charges_known]
    if incomplete:
        p.warning(f"{len(incomplete)} sales of shares bought before the stored history are left out of the "
                  "statistics. Sync from an earlier date (`python scripts/dhan.py --journal --since YYYY-MM-DD`).")
    if pending:
        p.info(f"{len(pending)} round trips include today's fills, which Dhan gives without charges. "
               "They join the statistics after tomorrow's sync.")


def page_dhan_journal(p: Page) -> None:
    header(p)
    data = load()
    if not data or not data[0]:
        p.info("Nothing synced yet. Press **Sync now**, or run `python scripts/dhan.py --journal`.")
        return
    fills, ledger = data
    synced = j.last_sync() or {}
    prices = synced.get("prices") or {}
    all_trips = j.round_trips(fills)

    first = date.fromisoformat(fills[0]["trade_date"])
    today = now_ist().date()
    segments = sorted({j.SEGMENT_LABELS.get(f["segment"], f["segment"]) for f in fills})
    with p.row(align="end"):
        kind = p.segmented("Period", PERIODS, PERIODS[0], key="journal_span")
        if kind == CUSTOM:
            start, end = p.date_range("From - to", (max(first, j.financial_year_start(today)), today),
                                      key="journal_period", low=first, high=today)
        else:
            count = p.number(COUNT_LABELS[kind], 1, 60, 1, key=f"journal_count_{kind}",
                             help="1 = the current one, 2 = this and the one before")
            start, end = j.period_start(kind, count, today), today
        chosen = p.multiselect("Segments", segments, key="journal_segments", default=segments, pills=True)
        limit = p.number("Daily loss limit (₹)", 0.0, None, j.DAILY_LOSS_LIMIT, key="journal_limit", step=5000.0,
                         integer=False)
    p.caption(f"{start:%a %d %b %Y} to {end:%a %d %b %Y}")
    chosen = set(chosen or segments)

    trips = [t for t in all_trips if in_range(t, start, end) and j.SEGMENT_LABELS.get(t.segment, t.segment) in chosen]
    stats = j.trip_stats(trips)
    days = pd.DataFrame(j.daily_pnl(ledger, all_trips))
    if not days.empty:
        days = days[(days["date"] >= start.isoformat()) & (days["date"] <= end.isoformat())]
        keep = [c for c in days.columns if c in ("date", "total") or c in chosen]
        days = days[keep].fillna(0.0)
        days = days.assign(total=days.drop(columns=["date", "total"]).sum(axis=1))
        days = days[days.drop(columns=["date"]).abs().sum(axis=1) > 0]

    kpis(p, stats, days, limit)
    view = p.segmented("View", VIEWS, VIEWS[0], key="journal_view", hide_label=True)
    if view == "Daily P&L":
        daily_view(p, days, limit)
    elif view == "Trades":
        trades_view(p, trips, prices)
    elif view == "Breakdown":
        breakdown_view(p, trips)
    elif view == "Costs":
        trip_ids = {t.trip_id for t in j.scored(trips)}
        period_fills = [f for f in fills if start.isoformat() <= f["trade_date"] <= end.isoformat()
                        and j.SEGMENT_LABELS.get(f["segment"], f["segment"]) in chosen]
        ledger_in = [r for r in ledger if start.isoformat() <= r["entry_date"] <= end.isoformat()]
        if trip_ids or period_fills:
            costs_view(p, period_fills, trips, ledger_in, stats)
        else:
            p.info("No fills in this period.")
    else:
        checks_view(p, ledger, all_trips, prices)
