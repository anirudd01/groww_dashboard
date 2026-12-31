"""The Insights pages built from the stored closes: breadth, overnight vs intraday, rotation,
gap fills and gap streaks. Ports of apps/fno_breadth_dashboard.py, fno_session_split_dashboard.py,
fno_rotation_dashboard.py, fno_gap_fills_dashboard.py and fno_gap_streaks_dashboard.py.

Data: data/market.db only. No API call. Visualisation only.
"""

import os

import pandas as pd

from market.breadth import HIGH_LOW_DAYS, LONG_MA, SHORT_MA, breadth_table, regime
from market.fno_consistency import (
    METRIC_CONSISTENCY,
    METRIC_NET_CHANGE,
    METRIC_UP_DAYS,
    METRICS,
    leaders,
    rank,
)
from market.gap_fills import (
    OUTCOME_FILLED,
    OUTCOME_GO,
    OUTCOME_HELD,
    fill_curve,
    fill_rates,
    filter_gaps,
    load_gaps,
    per_stock,
)
from market.gap_streaks import DEFAULT_FLAT_BELOW, gap_rows, session_after, streak_table
from market.intraday_store import BACKFILL_SCRIPT, DB_PATH
from market.price_panel import (
    UNIVERSE_ALL,
    UNIVERSE_EX_NIFTY,
    UNIVERSE_NIFTY50,
    equal_weight_index,
    restrict,
)
from market.rotation import (
    IMPROVING,
    LAGGING,
    LEADING,
    LOOKBACK,
    MOMENTUM,
    QUADRANTS,
    WEAKENING,
    latest,
    rotation,
    sector_indices,
    trails,
)
from market.session_split import split_returns, split_summary, universe_split
from ui.fno_heatmap import build_heatmap, colour_limit, rows_frame
from ui.insight_charts import (
    advance_decline,
    breadth_participation,
    fill_curve_chart,
    fill_rate_bars,
    highs_lows,
    rotation_chart,
    split_scatter,
)
from ui.insight_charts import universe_split as universe_split_chart
from web.builder import Page, Stop, check, num, progress
from web.cache import ttl_cache
from web.common import (
    NO_TOOLBAR,
    freshness,
    nifty50,
    panels,
    require_history,
    source_caption,
    suspected_toggle,
    universe_options,
    universe_picker,
)

# -- market breadth --------------------------------------------------------------

BREADTH_RANGES = {"1M": 21, "3M": 63, "All": None}


def breadth(p: Page) -> None:
    p.title("Market breadth")
    p.caption("How many stocks take part in the market's moves. An index can rise on a few heavyweights while "
              "most stocks fall; breadth counts the stocks instead. Descriptive, not a signal.")
    universe = require_history(p)

    with p.sidebar():
        label, symbols = universe_picker(p, universe, "breadth_universe", default=UNIVERSE_ALL)
        span = p.segmented("Show", list(BREADTH_RANGES), "3M", key="breadth_range",
                           help="Averages and highs/lows are computed on the full history; this "
                                "only sets how much of it the charts show.")
        hl_days = p.segmented("New high/low window", [20, 50], HIGH_LOW_DAYS, key="breadth_hl",
                              help="A new high = a close above every close of the previous N trading days.")
        hide = suspected_toggle(p, "breadth_hide")

    data, _ = panels(hide)
    closes = restrict(data["close"], symbols)
    table = breadth_table(closes, SHORT_MA, LONG_MA, hl_days)
    if table.empty:
        p.info("Not enough stored history.")
        raise Stop
    freshness(p, table.index[-1])

    last = table.iloc[-1]
    week_ago = table.iloc[-6] if len(table) > 5 else table.iloc[0]
    reading = regime(last["pct_above_long"])
    with p.row():
        p.metric("Breadth", reading.label, help=reading.detail)
        p.metric(f"Above {LONG_MA}-day avg", f"{last['pct_above_long']:.0f}%",
                 f"{last['pct_above_long'] - week_ago['pct_above_long']:+.0f} pts in 5 days",
                 spark=table["pct_above_long"].dropna().iloc[-30:].round(1).tolist())
        p.metric(f"Above {SHORT_MA}-day avg", f"{last['pct_above_short']:.0f}%",
                 f"{last['pct_above_short'] - week_ago['pct_above_short']:+.0f} pts in 5 days",
                 spark=table["pct_above_short"].dropna().iloc[-30:].round(1).tolist())
        p.metric("Last day", f"{int(last['advances'])} up · {int(last['declines'])} down",
                 help=f"{table.index[-1]:%a %d %b %Y}, {int(last['traded'])} stocks traded both days.")
        p.metric(f"New {hl_days}-day highs / lows", f"{last['new_highs']:.0f} / {last['new_lows']:.0f}")
    p.caption(f"{label}: {len(closes.columns)} stocks, {len(table) + 1} stored days "
              f"({closes.index[0]:%d %b} to {closes.index[-1]:%d %b %Y}). {reading.detail}")

    rows = BREADTH_RANGES[span]
    shown = table.iloc[-rows:] if rows else table
    with p.card():
        p.subheader("Participation")
        p.plotly(breadth_participation(shown, SHORT_MA, LONG_MA), key="breadth_participation", config=NO_TOOLBAR)
        p.caption("When the index rises but the share above the averages falls, fewer stocks are carrying it.")
    left, right = p.columns(2)
    with left, p.card():
        p.subheader("Advance / decline")
        p.plotly(advance_decline(shown), key="breadth_ad", config=NO_TOOLBAR)
    with right, p.card():
        p.subheader(f"New {hl_days}-day highs and lows")
        p.plotly(highs_lows(shown, hl_days), key="breadth_hl_chart", config=NO_TOOLBAR)
        p.caption("Closing highs and lows (the file stores closes, not intraday extremes).")

    with p.expander("Daily table", key="breadth_daily"):
        frame = shown.iloc[::-1].copy()
        frame.index = frame.index.strftime("%Y-%m-%d")
        p.table(
            frame[["advances", "declines", "net", "ad_line", "pct_above_short", "pct_above_long",
                   "new_highs", "new_lows", "ew_index"]],
            {"pct_above_short": num("%.0f%%", f"% > {SHORT_MA}d"),
             "pct_above_long": num("%.0f%%", f"% > {LONG_MA}d"),
             "ew_index": num("%.1f", "EW index"),
             "ad_line": num(label="A/D line")},
            key="breadth_table", hide_index=False)
    source_caption(p)


# -- overnight vs intraday -------------------------------------------------------

SPLIT_WINDOWS = {"20D": 20, "60D": 60, "All": None}
SPLIT_COLUMNS = {
    "overnight_pct": num("%+.2f%%", "Overnight"),
    "intraday_pct": num("%+.2f%%", "Intraday"),
    "total_pct": num("%+.2f%%", "Total"),
    "overnight_share": progress("percent", 0, 1, "Share from gaps"),
    "gap_up_days": num(label="Gap-up days"),
    "days": num(label="Days"),
    "pattern": {"kind": "text", "label": "Pattern"},
}
SPLIT_ORDER = ["total_pct", "overnight_pct", "intraday_pct", "overnight_share", "pattern", "gap_up_days", "days"]


def _ranked(summary, column: str, ascending: bool, limit: int):
    return summary.sort_values(column, ascending=ascending).head(limit)[SPLIT_ORDER]


def session_split(p: Page) -> None:
    p.title("Overnight vs intraday")
    p.caption("Every daily move has two parts: the overnight gap (previous close to open) and the session "
              "(open to close). This shows which part each stock's move came from.")
    universe = require_history(p)

    with p.sidebar():
        label, symbols = universe_picker(p, universe, "split_universe", default=UNIVERSE_ALL)
        window_label = p.segmented("Window", list(SPLIT_WINDOWS), "60D", key="split_window",
                                   help="Trading days, counted back from the last stored day.")
        limit = p.segmented("Rows per table", [10, 15, 20], 10, key="split_rows")
        hide = suspected_toggle(p, "split_hide")

    data, _ = panels(hide)
    opens, closes = restrict(data["open"], symbols), restrict(data["close"], symbols)
    overnight, intraday = split_returns(opens, closes)
    window = SPLIT_WINDOWS[window_label]
    summary = split_summary(overnight, intraday, window)
    if summary.empty:
        p.info("Not enough stored history.")
        raise Stop
    freshness(p, closes.index[-1])
    average = universe_split(overnight, intraday, window)
    first_day = average.index[0]

    last = average.iloc[-1]
    with p.row():
        p.metric("Average stock, total", f"{last['Total']:+.2f}%")
        p.metric("…from overnight gaps", f"{last['Overnight']:+.2f}%")
        p.metric("…from the session", f"{last['Intraday']:+.2f}%")
        p.metric("Gap-driven stocks", int(summary["pattern"].str.startswith("Gap-driven").sum()),
                 help="At least 65% of the movement came from overnight gaps.")
        p.metric("Gaps fought by the session", int(summary["pattern"].str.contains("in session").sum()),
                 help="Overnight and intraday moved in opposite directions over the window.")
    p.caption(f"{label}: {len(summary)} stocks, {first_day:%a %d %b} to {average.index[-1]:%a %d %b %Y}. "
              "Parts are compounded log returns, so overnight and intraday together give the total exactly.")

    with p.card():
        p.subheader("Where the average stock made its move")
        p.plotly(universe_split_chart(average), key="split_universe_chart", config=NO_TOOLBAR)
        p.caption("Cumulative, equal-weight across the stocks shown. A rising Overnight line with a falling "
                  "Intraday line means gaps up that get sold during the day.")

    with p.card():
        p.subheader("Each stock: overnight against intraday")
        p.plotly(split_scatter(summary), key="split_scatter", config=NO_TOOLBAR)
        p.caption("Right = gained in the gaps, up = gained in the session. Top-right: up both ways. Bottom-right: "
                  "gaps up, sold in session. Stocks on the dotted diagonal went nowhere overall. Colour = total.")

    def show(frame, key: str) -> None:
        p.table(frame, SPLIT_COLUMNS, key=key, hide_index=False)

    tab_gap, tab_session, tab_fight, tab_all = p.tabs(
        ["Gap-driven", "Session-driven", "Gaps fought by the session", "All stocks"], key="split_tabs")
    with tab_gap:
        left, right = p.columns(2)
        with left:
            p.markdown(":green[**Biggest overnight gains**]")
            show(_ranked(summary, "overnight_pct", False, limit), "split_on_up")
        with right:
            p.markdown(":red[**Biggest overnight losses**]")
            show(_ranked(summary, "overnight_pct", True, limit), "split_on_down")
    with tab_session:
        left, right = p.columns(2)
        with left:
            p.markdown(":green[**Biggest intraday gains**]")
            show(_ranked(summary, "intraday_pct", False, limit), "split_in_up")
        with right:
            p.markdown(":red[**Biggest intraday losses**]")
            show(_ranked(summary, "intraday_pct", True, limit), "split_in_down")
    with tab_fight:
        fight = summary[summary["pattern"].str.contains("in session")]
        fight = fight.assign(conflict=(fight["overnight_pct"].abs() + fight["intraday_pct"].abs()))
        p.caption("Overnight and intraday pulled in opposite directions. Sorted by how hard they pulled.")
        show(fight.sort_values("conflict", ascending=False).head(limit * 2)[SPLIT_ORDER], "split_fight")
    with tab_all:
        show(summary.sort_values("total_pct", ascending=False)[SPLIT_ORDER], "split_all")
    source_caption(p)


# -- relative rotation -----------------------------------------------------------

VIEW_SECTORS = "Nifty 50 sectors"
VIEW_NIFTY = "Nifty 50 stocks"
VIEW_OTHER = "Other F&O stocks"
ROTATION_VIEWS = (VIEW_SECTORS, VIEW_NIFTY, VIEW_OTHER)
#: Above this many names the chart drops its text labels and trails unless names are picked.
MAX_LABELLED = 20

QUADRANT_HELP = {
    LEADING: "Beating the benchmark, and the edge is growing.",
    WEAKENING: "Still beating it, but the edge is shrinking.",
    LAGGING: "Behind the benchmark, and falling further behind.",
    IMPROVING: "Behind the benchmark, but catching up.",
}


def relative_rotation(p: Page) -> None:
    p.title("Relative rotation")
    p.caption("Who is leading the market and who is turning. Right = beating an equal-weight Nifty 50; "
              "up = that edge is growing. Names tend to rotate clockwise: Improving → Leading → Weakening → "
              "Lagging.")
    universe = require_history(p)

    with p.sidebar():
        view = p.segmented("Plot", list(ROTATION_VIEWS), VIEW_SECTORS, key="rrg_view")
        trail = p.slider("Trail (trading days)", 2, 20, 8, key="rrg_trail")
        lookback = p.segmented("RS-Ratio lookback", [10, 20, 40], LOOKBACK, key="rrg_lookback",
                               help="Days of relative strength the ratio compares against. "
                                    "Shorter = more responsive, noisier.")
        momentum = p.segmented("RS-Momentum over", [3, 5, 10], MOMENTUM, key="rrg_momentum",
                               help="Days back the momentum compares the ratio with.")
        hide = suspected_toggle(p, "rrg_hide")

    data, _ = panels(hide)
    options = universe_options(p, universe)
    closes = data["close"]
    benchmark = equal_weight_index(restrict(closes, options[UNIVERSE_NIFTY50]))
    if view == VIEW_SECTORS:
        series = sector_indices(closes, {c.symbol: c.sector for c in nifty50(p).constituents
                                         if c.symbol in options[UNIVERSE_NIFTY50]})
    else:
        series = restrict(closes, options[UNIVERSE_NIFTY50 if view == VIEW_NIFTY else UNIVERSE_EX_NIFTY])
    ratio, mom = rotation(series, benchmark, lookback, momentum)
    points = latest(ratio, mom)
    if points.empty:
        p.info(f"Not enough stored history for a {lookback}-day ratio and {momentum}-day momentum.")
        raise Stop
    freshness(p, closes.index[-1])

    many = len(points) > MAX_LABELLED
    picked = p.multiselect(
        "Highlight" if many else "Show only", sorted(points.index), key="rrg_pick",
        placeholder=("Pick names to draw their trails and labels" if many else "All shown"),
        help="With many names the chart shows dots only; pick some to see where they came from.")
    shown = points.loc[picked] if picked else points
    trail_names = picked if (picked or not many) else []
    if not trail_names and not many:
        trail_names = list(shown.index)

    moved = points[(points["was"] != "") & (points["was"] != points["quadrant"])]
    with p.row():
        for quadrant in QUADRANTS:
            p.metric(quadrant, int((points["quadrant"] == quadrant).sum()), help=QUADRANT_HELP[quadrant])
        p.metric("Changed quadrant (5 days)", len(moved))
    p.caption(f"{view}: {len(points)} plotted, as of {ratio.index[-1]:%a %d %b %Y}. Benchmark: equal-weight Nifty 50 "
              f"built from its members' closes. RS-Ratio = relative strength vs its {lookback}-day average; "
              f"RS-Momentum = RS-Ratio vs {momentum} days earlier. An open approximation of RRG, so values differ "
              "from commercial RRG charts.")

    with p.card():
        p.plotly(rotation_chart(shown, trails(ratio, mom, trail_names, trail), label_all=bool(picked) or not many),
                 key="rrg_chart", config=NO_TOOLBAR)

    left, right = p.columns([3, 2])
    with left:
        p.subheader("Where each name sits")
        order = points["quadrant"].map({q: i for i, q in enumerate(QUADRANTS)})
        table = points.assign(_order=order).sort_values(["_order", "rs_ratio"], ascending=[True, False]).drop(
            columns="_order").rename(
            columns={"rs_ratio": "RS-Ratio", "rs_momentum": "RS-Momentum", "quadrant": "Quadrant",
                     "was": "5 days ago"})
        p.table(table, {"RS-Ratio": num("%.2f"), "RS-Momentum": num("%.2f")}, key="rrg_table", hide_index=False)
    with right:
        p.subheader("Changed quadrant in 5 days")
        if moved.empty:
            p.caption("None.")
        else:
            p.table(moved.assign(move=moved["was"] + " → " + moved["quadrant"])[["move"]]
                    .rename(columns={"move": "Move"}).sort_values("Move"), key="rrg_moved", hide_index=False)
    source_caption(p)


# -- gap fills -------------------------------------------------------------------

GAP_THRESHOLDS = [0.25, 0.5, 1.0, 2.0]
GAP_DIRECTIONS = {"Both": None, "Gap up": "Gap up", "Gap down": "Gap down"}
GAP_STOCK_COLUMNS = {
    "gaps": num(label="Gaps"),
    "filled_pct": progress("%.0f%%", 0, 100, "Filled"),
    "up_filled_pct": num("%.0f%%", "Gap-ups filled"),
    "down_filled_pct": num("%.0f%%", "Gap-downs filled"),
    "median_fill_minutes": num("%.0f", "Median minutes to fill", "From 09:15. 0 = within the first minute."),
    "gap_and_go_pct": num("%.0f%%", "Gap and go",
                          "Never filled, and closed beyond the open in the gap's direction."),
    "avg_abs_gap": num("%.2f%%", "Avg gap"),
}


@ttl_cache(1800, max_entries=2)
def _gaps_table(path: str, mtime: float) -> pd.DataFrame:
    return load_gaps(path)


def gap_fills(p: Page) -> None:
    p.title("Gap fills")
    p.caption("When a stock opens away from yesterday's close, does it trade back to that close the same day? "
              "A gap-up is filled when the price falls back to the previous close, and a gap-down when it rises "
              "back to it.")
    universe = require_history(p)
    if not os.path.exists(DB_PATH):
        p.error(f"No intraday store at {DB_PATH}. It is not checked in: build it with "
                f"'python {BACKFILL_SCRIPT}' (needs today's Kite login, about 5 minutes).")
        raise Stop

    with p.sidebar():
        label, symbols = universe_picker(p, universe, "gaps_universe", default=UNIVERSE_ALL)
        threshold = p.segmented("Smallest gap", GAP_THRESHOLDS, 0.5, key="gaps_min",
                                format_func=lambda v: f"{v:g}%")
        direction = p.segmented("Direction", list(GAP_DIRECTIONS), "Both", key="gaps_dir")
        min_gaps = p.slider("Stock table: at least N gaps", 1, 15, 5, key="gaps_min_count")

    everything = _gaps_table(DB_PATH, os.path.getmtime(DB_PATH))
    gaps = filter_gaps(everything, threshold, symbols, GAP_DIRECTIONS[direction])
    if gaps.empty:
        p.info("No gaps match these settings.")
        raise Stop
    freshness(p, gaps["date"].max(), BACKFILL_SCRIPT)

    filled = gaps["filled"].mean() * 100
    up, down = gaps[gaps["gap_pct"] > 0], gaps[gaps["gap_pct"] < 0]
    with p.row():
        p.metric("Gaps", f"{len(gaps):,}",
                 help=f"{gaps['date'].nunique()} trading days, {gaps['symbol'].nunique()} stocks.")
        p.metric("Filled the same day", f"{filled:.0f}%")
        if len(up):
            p.metric("Gap-ups filled", f"{up['filled'].mean() * 100:.0f}%", help=f"{len(up):,} gap-ups")
        if len(down):
            p.metric("Gap-downs filled", f"{down['filled'].mean() * 100:.0f}%", help=f"{len(down):,} gap-downs")
        p.metric("Median minutes to fill", f"{gaps['fill_minutes'].median():.0f}",
                 help="Of the gaps that filled, counted from 09:15.")
        p.metric("Gap and go", f"{(gaps['outcome'] == OUTCOME_GO).mean() * 100:.0f}%",
                 help="Never filled, and closed beyond the open in the gap's direction.")
    p.caption(f"{label}, gaps of {threshold:g}% or more, {gaps['date'].min()} to {gaps['date'].max()}. "
              "Gap = official open against the previous official close (daily candles). Fill = a minute bar "
              "reaching the previous close, or the official close getting back through it in the closing auction "
              "(counted at 15:15).")

    left, right = p.columns(2)
    with left, p.card():
        p.subheader("Fill rate by gap size")
        p.plotly(fill_rate_bars(fill_rates(gaps)), key="gaps_rates", config=NO_TOOLBAR)
        p.caption("Bigger gaps fill less often. n = how many gaps in each bar.")
    with right, p.card():
        p.subheader("How fast gaps fill")
        p.plotly(fill_curve_chart(fill_curve(gaps)), key="gaps_curve", config=NO_TOOLBAR)
        p.caption("Share of all gaps (filled or not) that had filled by each time of day.")

    outcomes = gaps["outcome"].value_counts()
    with p.row():
        for outcome, meaning in ((OUTCOME_FILLED, "Traded back to the previous close."),
                                 (OUTCOME_HELD, ("Never filled, but closed back inside the gap (between the "
                                                 "previous close and the open).")),
                                 (OUTCOME_GO, "Never filled, and closed beyond the open.")):
            p.metric(outcome, f"{outcomes.get(outcome, 0) / len(gaps) * 100:.0f}%", help=meaning)

    stocks = per_stock(gaps, min_gaps)
    tab_fill, tab_go, tab_all = p.tabs(["Fill most often", "Gap and go most often", "Every gap"], key="gaps_tabs")
    with tab_fill:
        p.table(stocks.head(25), GAP_STOCK_COLUMNS, key="gaps_fill", hide_index=False)
    with tab_go:
        p.table(stocks.sort_values(["gap_and_go_pct", "gaps"], ascending=False).head(25), GAP_STOCK_COLUMNS,
                key="gaps_go", hide_index=False)
    with tab_all:
        p.table(
            gaps.sort_values(["date", "abs_gap"], ascending=[False, False])[
                ["date", "symbol", "gap_pct", "prev_close", "open", "close", "outcome", "fill_minutes"]],
            {"gap_pct": num("%+.2f%%", "Gap"), "fill_minutes": num("%.0f", "Minutes to fill")},
            key="gaps_all")
    p.caption(f"Data: {DB_PATH} (Kite 1-minute and daily candles, written by {BACKFILL_SCRIPT}; not checked in). "
              "No live prices and no API call on this page.")


# -- gap streaks -----------------------------------------------------------------

STREAK_WINDOWS = [5, 10, 15, 20, 30]
STREAK_LIMITS = [10, 15, 20, 25, 30]
STREAK_FLAT = [0.0, 0.1, 0.25, 0.5]
#: Gaps are smaller than daily moves, so the colour scale saturates sooner than on the F&O Heatmap.
STREAK_MIN_LIMIT_PCT = 0.5

RANK_LABELS = {METRIC_CONSISTENCY: "Consistency", METRIC_UP_DAYS: "Gap-up days", METRIC_NET_CHANGE: "Net gap"}
RANK_HELP = {
    METRIC_CONSISTENCY: "Net gap ÷ total gap distance, −100 to +100. +100 = opened above the previous close "
                        "every day.",
    METRIC_UP_DAYS: "Gap-up days minus gap-down days; ties broken by net gap.",
    METRIC_NET_CHANGE: "All the window's gaps compounded: the biggest overnight movers.",
}
STREAK_COLUMNS = {
    "streak": num("%+d", "Current streak", "Consecutive gap-ups (+) or gap-downs (−) up to the last day."),
    "gap_up_days": num(label="Gap-up days"),
    "gap_down_days": num(label="Gap-down days"),
    "net_gap_pct": num("%+.2f%%", "Net gap"),
    "avg_gap_pct": num("%+.2f%%", "Avg gap"),
    "consistency": num("%+.0f", "Consistency"),
    "session_after_pct": num(
        "%+.2f%%", "Session, same days",
        "Open-to-close moves over the same days, compounded. Opposite sign to the net gap = the gaps "
        "were sold (or bought) back during the day."),
    "nifty50": check("Nifty 50"),
}


def _streak_card(p: Page, rows, title: str, caption: str, limit: float, key: str) -> None:
    with p.card():
        p.subheader(title)
        p.caption(caption)
        if not rows:
            p.info("No stock qualifies over this window.")
            return
        p.plotly(build_heatmap(rows, limit, scale_title="Gap %"), key=key, config=NO_TOOLBAR)
        with p.expander("As a table", key=f"{key}_table_box"):
            p.table(rows_frame(rows, "Gap-up days", "Gap-down days").rename(columns={"Net change %": "Net gap %"}),
                    {"Net gap %": num("%+.2f%%")}, key=f"{key}_table")


def _held_share(table: pd.DataFrame) -> float:
    moved = table[(table["net_gap_pct"] != 0) & table["session_after_pct"].notna()]
    if moved.empty:
        return 0.0
    same = (moved["net_gap_pct"] > 0) == (moved["session_after_pct"] > 0)
    return same.mean() * 100


def gap_streaks(p: Page) -> None:
    p.title("Gap streaks")
    p.caption("Which F&O stocks opened above (or below) the previous close day after day. Each cell is one day's "
              "gap: the open against the previous trading day's close. A solid green row = gapped up every day.")
    universe = require_history(p)

    with p.sidebar():
        window = p.segmented("Trading days", STREAK_WINDOWS, 10, key="gs_window")
        metric = p.radio("Rank by", METRICS, key="gs_metric", format_func=RANK_LABELS.get,
                         captions=[RANK_HELP[m] for m in METRICS])
        flat = p.segmented("Ignore gaps smaller than", STREAK_FLAT, DEFAULT_FLAT_BELOW, key="gs_flat",
                           format_func=lambda v: f"{v:g}%",
                           help="Such a day counts as neither a gap-up nor a gap-down (for the day "
                                "counts and streaks; the heatmap still shows it).")
        limit = p.segmented("Stocks per Other F&O heatmap", STREAK_LIMITS, 15, key="gs_limit")
        hide = suspected_toggle(p, "gs_hide")

    data, _ = panels(hide)
    overnight, intraday = split_returns(data["open"], data["close"])
    options = universe_options(p, universe)
    nifty = options[UNIVERSE_NIFTY50]
    every, left_out = gap_rows(overnight, window, options[UNIVERSE_ALL], flat)
    if not every:
        p.info(f"Not enough stored history for {window} trading days.")
        raise Stop
    freshness(p, every[0].dates[-1])

    nifty_rows = rank([r for r in every if r.symbol in nifty], metric)
    gappers_up, gappers_down = leaders([r for r in every if r.symbol not in nifty], metric, limit)
    scale = colour_limit(every, STREAK_MIN_LIMIT_PCT)
    table = streak_table(every, session_after(intraday, window))
    dates = every[0].dates

    with p.row():
        p.metric("Gapped up every day", int((table["gap_up_days"] == window).sum()),
                 help=f"Gap of more than {flat:g}% on all {window} days.")
        p.metric("Gapped down every day", int((table["gap_down_days"] == window).sum()))
        longest_up = table["streak"].max()
        longest_down = table["streak"].min()
        p.metric("Longest gap-up streak now", f"{max(longest_up, 0)} days",
                 help=", ".join(table.index[table["streak"] == longest_up][:5]) if longest_up > 0 else None)
        p.metric("Longest gap-down streak now", f"{max(-longest_down, 0)} days",
                 help=", ".join(table.index[table["streak"] == longest_down][:5]) if longest_down < 0 else None)
        p.metric("Gaps held by the session", f"{_held_share(table):.0f}%",
                 help="Of stocks with a net gap, the share whose same-day sessions moved the same way.")
    p.caption(
        f"{pd.Timestamp(dates[0]):%a %d %b} to {pd.Timestamp(dates[-1]):%a %d %b %Y}, ranked by "
        f"**{RANK_LABELS[metric].lower()}**: {RANK_HELP[metric]} Colour scale ±{scale:.2f}%."
    )
    if left_out:
        p.caption(f"Left out for a missing day in the window: {', '.join(left_out)}.")

    tab_nifty, tab_up, tab_down, tab_streaks = p.tabs([
        f"Nifty 50 ({len(nifty_rows)})",
        f"Other F&O: consistent gap-ups ({len(gappers_up)})",
        f"Other F&O: consistent gap-downs ({len(gappers_down)})",
        "Streaks and follow-through",
    ], key="gs_tabs")
    with tab_nifty:
        _streak_card(p, nifty_rows, "Nifty 50", "Every Nifty 50 stock, most consistent gap-ups at the top, "
                     "gap-downs at the bottom.", scale, "gs_nifty")
    with tab_up:
        _streak_card(p, gappers_up, "Consistent gap-ups: F&O stocks outside the Nifty 50",
                     f"The top {limit} with a net gap up over the window, strongest first.", scale, "gs_up")
    with tab_down:
        _streak_card(p, gappers_down, "Consistent gap-downs: F&O stocks outside the Nifty 50",
                     f"The top {limit} with a net gap down over the window, weakest first.", scale, "gs_down")
    with tab_streaks:
        p.caption("Every F&O stock. Sort any column. A long streak with the session moving the other way means "
                  "the gaps keep getting faded.")
        shown = table.assign(nifty50=table.index.isin(nifty)).sort_values(["streak", "net_gap_pct"],
                                                                          ascending=False)
        p.table(shown, STREAK_COLUMNS, key="gs_streaks", hide_index=False)
    source_caption(p)
