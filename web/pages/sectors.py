"""Live sector heatmap pages (Nifty 50 sectors, NSE sectoral indices, the two treemaps).
A port of apps/sector_heatmap_dashboard.py.

The live feed runs on a background thread owned by ``LiveMarketDataService``; this module keeps one
per board for the whole server process, and every request only reads its latest snapshot. The
browser asks again every ``ui_refresh_seconds``.

A market-visualisation tool only. It places no orders, produces no signals and makes no predictions.
"""

import dataclasses
import logging
import os
import threading

from apps.sector_heatmap_dashboard import (
    _STATUS_COLOURS,
    BOARD_INDICES,
    BOARD_LABELS,
    BOARD_SECTORS,
    DEFAULT_EQUITY_UNIVERSE,
    IDLE_CHECK_SECONDS,
    PROVIDER_AUTO,
    provider_option_label,
    provider_options,
    status_label,
    stop_idle_services,
    style_index_table,
)
from market.config import ORDER_BY_IMPACT, ORDERS, HeatmapConfig
from market.index_constituents import load_index_members
from market.index_mapping import index_by_label
from market.live_feed import LiveMarketDataService
from market.models import (
    PREV_CLOSE_DAILY_CANDLE,
    SOURCE_REST,
    STATUS_ERROR,
    STATUS_STALE,
)
from market.providers.registry import canonical_provider_name
from market.sector_aggregation import (
    aggregate_sectors,
    lagging_sector_highlights,
    leading_sector_highlights,
)
from market.sector_impact import (
    ORDER_BY_PERFORMANCE,
    ORDER_LABELS,
    attach_index_weights,
    attach_sector_impact,
    index_close_for_points,
    index_level_text,
    index_points_note,
    index_weight_line,
    index_weight_tooltip,
    order_sectors,
    partially_weighted_tiles,
    sector_impact_tooltip,
    sector_weight_line,
    unweighted_tiles,
)
from market.universe import INDEX_UNIVERSE_KEY, get_universe
from market.weights import load_weights
from ui.colours import change_colours, scale_limit
from ui.index_board import (
    build_index_table,
    format_index_summary,
    index_tooltip,
    split_index_table,
)
from ui.sector_detail import build_constituent_table, style_constituent_table
from ui.sector_heatmap import build_sector_treemap
from ui.sector_highlights import (
    build_highlight_table,
    combined_scale_limit,
    style_highlight_table,
)
from ui.sector_tiles import default_tooltip
from utils.public_mode import is_public
from web.builder import Page, Stop, escape
from web.cache import ttl_cache

logger = logging.getLogger("sector_heatmap.web")

#: Tile height in pixels, and what a third line (weight and impact) adds.
TILE_HEIGHT_PX = 96
TILE_DETAIL_PX = 18

# -- service bootstrap -----------------------------------------------------------

_services: dict = {}
_services_lock = threading.Lock()
_reaper_started = threading.Lock()
_reaper_thread: threading.Thread | None = None


def _start_idle_reaper() -> None:
    """One daemon thread per process that pauses feeds nobody is watching."""
    global _reaper_thread
    idle_after = HeatmapConfig.from_env().feed_idle_stop_seconds
    if idle_after <= 0:
        return
    with _reaper_started:
        if _reaper_thread is not None and _reaper_thread.is_alive():
            return

        def reap() -> None:
            stop = threading.Event()
            while not stop.wait(IDLE_CHECK_SECONDS):
                try:
                    stop_idle_services(_services, _services_lock, idle_after)
                except Exception:
                    logger.exception("Idle feed check failed")

        _reaper_thread = threading.Thread(target=reap, name="live-feed-idle-reaper", daemon=True)
        _reaper_thread.start()


def get_service(universe_key: str, provider_choice: str = PROVIDER_AUTO) -> LiveMarketDataService:
    """One live-feed service per universe for the chosen provider.

    Switching provider stops the board's previous service before starting the new one: brokers
    cap concurrent sockets (Dhan at 5). The registry is process-wide, so the switch applies to
    every open tab.
    """
    _start_idle_reaper()
    key = (universe_key, provider_choice)
    with _services_lock:
        for other in [k for k in _services if k[0] == universe_key and k != key]:
            logger.info("Provider switched for %s - stopping the %s feed", universe_key, other[1])
            _services.pop(other).stop()
        service = _services.get(key)
        if service is None:
            config = HeatmapConfig.from_env()
            if provider_choice != PROVIDER_AUTO:
                # Pinned: exactly this broker, no failover, so a comparison
                # between brokers never quietly shows a third one's numbers.
                config = dataclasses.replace(config, providers=(provider_choice,))
            service = LiveMarketDataService(universe=get_universe(universe_key), config=config).start()
            _services[key] = service
        return service


def stop_all_services() -> None:
    """Close every feed (server shutdown)."""
    with _services_lock:
        services = list(_services.values())
        _services.clear()
    for service in services:
        try:
            service.stop()
        except Exception:
            logger.exception("Could not stop a live feed")


def _start_service(p: Page, universe_key: str, provider_choice: str) -> LiveMarketDataService:
    # Only the active page's feed is started, so opening the app on one page
    # never connects a websocket for a page you are not looking at.
    try:
        return get_service(universe_key, provider_choice)
    except Exception as exc:
        p.error(f"Could not start the live market data service: {exc}")
        raise Stop from exc


@ttl_cache(None)
def get_weights(path: str | None):
    """The stored weights, read once per process: two refreshes of one screen have to agree."""
    return load_weights(path)


@ttl_cache(None)
def get_index_members(path: str | None):
    """Index tile label -> its NSE constituents, read once per process (``--master`` stores them)."""
    stored = load_index_members(path)
    return {label: stored.get(d.symbol, []) for label, d in index_by_label().items()}


# -- status ----------------------------------------------------------------------


def render_status_bar(p: Page, status, index=None, index_name: str = "") -> None:
    """Feed state, last update and coverage. ``index`` adds the board's own index level."""
    colour = _STATUS_COLOURS.get(status.state, "#7f7f7f")
    last_update = status.last_tick_at.strftime("%H:%M:%S") if status.last_tick_at else "-"
    level = index_level_text(index)
    broker = f" via <b>{escape(status.provider)}</b>" if status.provider else ""
    level_html = (f" &nbsp;<span class='muted'>{escape(index_name)}</span> <b>{escape(level)}</b>"
                  if level else "")
    p.html(
        "<div class='status-bar'>"
        f"<div><span class='status-dot' style='color:{colour}'>&#9679;</span> "
        f"<b>{escape(status_label(status))}</b></div>"
        f"<div><span class='muted'>Last update</span> <b>{last_update}</b>{level_html}</div>"
        f"<div><span class='muted'>Instruments</span> <b>{status.priced_count}/"
        f"{status.requested_count}</b> priced{broker}</div>"
        "</div>"
    )

    if status.state == STATUS_ERROR:
        p.error(f"Live data unavailable: {status.detail}")
    elif status.source == SOURCE_REST:
        # The detail says whether the socket has actually failed or is merely still connecting.
        p.warning("Prices below are REST snapshots refreshed every few seconds, not "
                  f"the live websocket. {status.detail}")
    elif status.state == STATUS_STALE:
        p.warning("No tick received recently - the values below are not current.")

    if status.previous_close_source == PREV_CLOSE_DAILY_CANDLE:
        p.caption("Outside market hours the broker's OHLC endpoint reports *today's* "
                  "close, so percentages here are measured against the previous "
                  "session's close taken from daily candles instead.")
    elif not status.market_open and status.previous_close_source == "" and status.missing_previous_close:
        p.warning("No previous close could be resolved outside market hours, so no "
                  "percentage change can be shown. Prices below are last known values only.")

    problems = []
    if status.unresolved_symbols:
        problems.append(f"{len(status.unresolved_symbols)} symbol(s) missing an exchange token: "
                        + ", ".join(status.unresolved_symbols))
    if status.missing_previous_close:
        problems.append(f"{len(status.missing_previous_close)} symbol(s) missing a previous close: "
                        + ", ".join(status.missing_previous_close))
    if problems:
        with p.expander(f"Data gaps ({len(problems)})", key="data_gaps"):
            for problem in problems:
                p.caption(problem)


# -- boards ----------------------------------------------------------------------


def weigh_sector_board(p: Page, snapshot, service: LiveMarketDataService):
    """The Nifty 50 board's sectors: market-cap weighted %, share and impact."""
    weight_set = get_weights(service.config.weights_path)
    if not weight_set.is_usable:
        # Never present an unweighted number as weighted.
        p.warning("No market-cap weights are stored, so every sector % is a plain "
                  f"average of its constituents. {weight_set.error}")
    sectors = aggregate_sectors(snapshot.stocks, weights=weight_set.weights)
    return attach_sector_impact(
        sectors, snapshot.stocks, weight_set.weights,
        # The board's own feed carries its index, so points need no other board.
        index_previous_close=index_close_for_points(snapshot.index),
    )


def weigh_index_board(snapshot, service: LiveMarketDataService):
    """The index board's tiles with their free-float cap and rupee impact."""
    weight_set = get_weights(service.config.weights_path)
    return attach_index_weights(aggregate_sectors(snapshot.stocks),
                                get_index_members(service.config.weights_path), weight_set.weights)


def render_tiles(p: Page, sectors, param: str, columns: int, min_colour_scale_pct: float, tooltip, detail) -> None:
    """The clickable heatmap, in the order given. A click sets ``param`` to the tile's name."""
    limit = scale_limit([s.change_pct for s in sectors], min_colour_scale_pct)
    items = []
    for sector in sectors:
        background, foreground = change_colours(sector.change_pct, limit)
        items.append({
            "value": sector.sector,
            "name": sector.sector,
            "change": "no data" if sector.change_pct is None else f"{sector.change_pct:+.2f}%",
            "detail": detail(sector),
            "tooltip": tooltip(sector),
            "background": background,
            "color": foreground,
        })
    p.tiles(items, param=param, columns=columns, height=TILE_HEIGHT_PX + TILE_DETAIL_PX)


def render_weight_notes(p: Page, sectors, order: str) -> None:
    """Say which tiles have no weight, or only part of one - never pretend."""
    missing = unweighted_tiles(sectors)
    partial = partially_weighted_tiles(sectors)
    if missing and order != ORDER_BY_PERFORMANCE:
        p.caption(f":warning: No stored weight for {len(missing)} tile(s), so they are "
                  f"ranked last, by name: {', '.join(missing)}. Run "
                  "'python scripts/dhan.py --master' to generate the weights.")
    if partial:
        p.caption(f"Weights cover only some members of {', '.join(partial)} - hover a "
                  "tile for how many. Their size and impact are understated.")


def render_fallback_note(p: Page, sectors) -> None:
    """Name the Nifty 50 sectors whose % is a plain average because no member has a weight."""
    plain = [s.sector for s in sectors if s.fell_back_to_equal_weight]
    if plain:
        p.caption(f"No member of {', '.join(plain)} has a stored weight, so its % is a "
                  "plain average of its constituents, not market-cap weighted.")


def render_breadth_summary(p: Page, sectors) -> None:
    """Market-wide advance/decline and day-range context, from the snapshot the tiles use."""
    priced = [s for s in sectors if s.change_pct is not None]
    if not priced:
        return

    advancing = sum(s.positive_count for s in sectors)
    declining = sum(s.negative_count for s in sectors)
    unchanged = sum(s.unchanged_count for s in sectors)
    total = advancing + declining + unchanged
    up_sectors = sum(1 for s in priced if s.change_pct > 0)
    down_sectors = sum(1 for s in priced if s.change_pct < 0)
    ranged = [s for s in sectors if s.avg_range_position_pct is not None]
    range_count = sum(s.range_count for s in sectors)

    columns = p.columns(4 if ranged else 3)
    with columns[0]:
        p.metric("Stocks advancing", f"{advancing}/{total}" if total else "-",
                 help="Constituents up on the previous close, out of those with a live price.")
    with columns[1]:
        p.metric("Stocks declining", f"{declining}/{total}" if total else "-",
                 help="Constituents down on the previous close.")
    with columns[2]:
        p.metric("Sectors up / down", f"{up_sectors} / {down_sectors}",
                 help="Sectors with a positive vs negative aggregate change.")
    if ranged:
        mean_position = sum(s.avg_range_position_pct * s.range_count for s in ranged) / max(
            1, sum(s.range_count for s in ranged))
        with columns[3]:
            p.metric("Avg day-range position", f"{mean_position:.0f}%",
                     help=(f"Where prices sit between the day's low (0%) and high (100%), "
                           f"averaged over the {range_count} constituents whose range the "
                           f"feed reports. Above 50% means most stocks are nearer their high."))


def render_highlight_tables(p: Page, snapshot, sectors, config) -> None:
    """The two tables under the heatmap: leading and lagging sectors. Observations, not advice."""
    limit = config.highlight_table_limit or None
    leaders = leading_sector_highlights(snapshot.stocks, sectors, limit=limit)
    laggards = lagging_sector_highlights(snapshot.stocks, sectors, limit=limit)
    if not leaders and not laggards:
        return

    leader_frame = build_highlight_table(leaders, stock_column="Best Stock")
    laggard_frame = build_highlight_table(laggards, stock_column="Worst Stock")
    # One scale across both tables, so -2% and +2% are equally dark.
    scale = combined_scale_limit([leader_frame, laggard_frame], config.min_colour_scale_pct)

    left, right = p.columns(2)
    with left:
        p.heading("Leading sectors")
        if leaders:
            p.table(style_highlight_table(leader_frame, limit=scale), key="sector_leaders")
            p.caption("Each advancing sector with its best-performing stock.")
        else:
            p.caption("No sector is up right now.")
    with right:
        p.heading("Lagging sectors")
        if laggards:
            p.table(style_highlight_table(laggard_frame, limit=scale), key="sector_laggards")
            p.caption("Each declining sector with its worst-performing stock.")
        else:
            p.caption("No sector is down right now.")


def render_heatmap_view(p: Page, service: LiveMarketDataService, order: str) -> None:
    snapshot = service.snapshot()
    index_name = service.universe.label
    render_status_bar(p, snapshot.status, snapshot.index, index_name)

    ordered = order_sectors(weigh_sector_board(p, snapshot, service), order)
    if not ordered:
        p.info("Waiting for the first market snapshot ...")
        return

    render_tiles(
        p, ordered, "selected_sector", service.config.heatmap_columns, service.config.min_colour_scale_pct,
        tooltip=lambda s: f"{default_tooltip(s)}. {sector_impact_tooltip(s, index_name)}",
        detail=lambda s: sector_weight_line(s, index_name),
    )
    p.caption(
        "Tile colour = sector percentage change (market-cap weighted); darker "
        "means a bigger move. "
        "Tile size is constant and carries no meaning. The small line is the "
        f"sector's share of {index_name} by free-float market cap and its impact "
        f"on {index_name} (share × market-cap weighted change), "
        + index_points_note(snapshot.index, index_name, snapshot.status.provider)
        + "Click a tile to see its constituents."
    )
    render_weight_notes(p, ordered, order)
    render_fallback_note(p, ordered)

    p.divider()
    render_breadth_summary(p, ordered)
    if service.config.show_highlight_tables:
        p.divider()
        render_highlight_tables(p, snapshot, ordered, service.config)


def render_sector_view(p: Page, service: LiveMarketDataService, sector: str) -> None:
    snapshot = service.snapshot()
    render_status_bar(p, snapshot.status, snapshot.index, service.universe.label)

    members = snapshot.for_sector(sector)
    if not members:
        p.warning(f"No constituents configured for {sector}.")
        return

    weights = get_weights(service.config.weights_path).weights
    summary = aggregate_sectors(members, weights=weights)[0]
    change = "no data" if summary.change_pct is None else f"{summary.change_pct:+.2f}%"
    p.subheader(f"{sector}   `{change}`")
    if summary.fell_back_to_equal_weight:
        basis = "Plain average (no member has a stored weight)"
    elif summary.weight_coverage < 1.0:
        basis = (f"Market-cap weighted over the {summary.weight_coverage:.0%} of priced "
                 "members that have a weight")
    else:
        basis = "Market-cap weighted"
    p.caption(f"{basis} - {summary.priced_count} of {summary.constituent_count} constituents priced  |  "
              f"{summary.positive_count} advancing, {summary.negative_count} declining")

    p.table(style_constituent_table(build_constituent_table(members),
                                    min_colour_scale_pct=service.config.min_colour_scale_pct),
            key="sector_members")
    p.caption("Sorted by live percentage change, highest first. Shade intensity tracks the size of the move.")


def render_index_board(p: Page, service: LiveMarketDataService, order: str) -> None:
    """Tiles of real NSE index values - no aggregation of any kind."""
    snapshot = service.snapshot()
    render_status_bar(p, snapshot.status)

    ordered = order_sectors(weigh_index_board(snapshot, service), order)
    if not ordered:
        p.info("Waiting for the first index snapshot ...")
        return

    render_tiles(
        p, ordered, "selected_index", service.config.heatmap_columns, service.config.min_colour_scale_pct,
        tooltip=lambda s: f"{index_tooltip(s)}. {index_weight_tooltip(s)}",
        detail=index_weight_line,
    )
    p.caption(
        "Each tile is a real NSE index measured against its own previous "
        "close - nothing here is averaged from Nifty 50 members, so these "
        "numbers can differ from the Nifty 50 Sectors board. The small line is "
        "the index's free-float market cap and the rupee value its constituents "
        "gained or lost today (cap × the index's % change). Indices overlap, so "
        "these do not add up to anything."
    )
    render_weight_notes(p, ordered, order)

    p.divider()
    # Gainers above losers so neither needs a long scroll. One colour scale
    # over both, so +1% and -1% are equally dark.
    table = build_index_table(snapshot.stocks)
    gainers, losers = split_index_table(table)
    limit = scale_limit(list(table["Change %"]), service.config.min_colour_scale_pct)
    for title, frame, empty in (
        ("Gainers", gainers, "No index is up right now."),
        ("Losers", losers, "No index is down right now."),
    ):
        p.heading(title)
        if frame.empty:
            p.caption(empty)
        else:
            p.table(style_index_table(frame, limit), key=f"index_{title.lower()}")


def render_index_detail(p: Page, index_service: LiveMarketDataService, label: str, provider_choice: str) -> None:
    """Drill-down for one index tile: the Nifty 50 members of the matching sector.

    That is emphatically not the index's real constituent list, and the caption says so.
    """
    snapshot = index_service.snapshot()
    render_status_bar(p, snapshot.status)

    definition = index_by_label().get(label)
    index_stock = next((s for s in snapshot.stocks if s.sector == label), None)

    p.subheader(label)
    p.markdown(format_index_summary(index_stock))

    if definition is None:
        p.warning(f"{label} is not a configured index.")
        return
    if definition.sector is None:
        if definition.is_benchmark:
            p.info(f"{label} is a broad market benchmark, not a sector. It has no "
                   "constituent breakdown on this board.")
        else:
            p.info(f"No Nifty 50 constituent is classified under {label}'s sector, "
                   "so there is nothing to break down here. The index value above "
                   "is live and correct.")
        return

    equity_snapshot = get_service(get_universe(DEFAULT_EQUITY_UNIVERSE).key, provider_choice).snapshot()
    members = equity_snapshot.for_sector(definition.sector)

    p.heading(f"Nifty 50 members classified as {definition.sector}")
    p.caption(
        f"These are the **{len(members)} Nifty 50 constituents** we classify as "
        f"{definition.sector} - **not** the real constituent list of {label}, "
        "which is wider and is not published by either broker. The two move "
        "differently, which is exactly why both boards exist."
    )
    if not members:
        p.info("No constituents mapped to this sector.")
        return
    p.table(style_constituent_table(build_constituent_table(members),
                                    min_colour_scale_pct=index_service.config.min_colour_scale_pct),
            key="index_members")


def render_treemap_view(p: Page, service: LiveMarketDataService, board: str, order: str) -> None:
    """The Plotly treemap of either board. Display only; the tile pages are the way to drill down."""
    snapshot = service.snapshot()
    render_status_bar(p, snapshot.status, snapshot.index, service.universe.label)

    if board == BOARD_INDICES:
        sectors = weigh_index_board(snapshot, service)
        detail = index_weight_line
        weight_text = "the index's free-float market cap and today's rupee impact"
    else:
        sectors = weigh_sector_board(p, snapshot, service)
        index_name = service.universe.label

        def detail(sector):
            return sector_weight_line(sector, index_name)

        weight_text = (f"the sector's share of {index_name} and its impact on it, "
                       + index_points_note(snapshot.index, index_name, snapshot.status.provider).rstrip(". "))
    ordered = order_sectors(sectors, order)
    if not ordered:
        p.info("Waiting for the first market snapshot ...")
        return

    p.plotly(build_sector_treemap(ordered, min_colour_scale_pct=service.config.min_colour_scale_pct,
                                  detail=detail), key=f"treemap_{board}")
    p.caption(
        "Treemap colour = percentage change; darker means a bigger move. Tile "
        "size is constant and carries no meaning; tiles follow the sidebar's "
        f"order from the top left. The small line is {weight_text}. The treemap "
        "is display-only - use the tile pages to click through to constituents."
    )
    render_weight_notes(p, ordered, order)
    if board == BOARD_SECTORS:
        render_fallback_note(p, ordered)
        p.divider()
        render_breadth_summary(p, ordered)
        if service.config.show_highlight_tables:
            p.divider()
            render_highlight_tables(p, snapshot, ordered, service.config)


# -- sidebar and pages -----------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Controls:
    provider_choice: str
    order: str


def render_weights_provenance(p: Page, config: HeatmapConfig) -> None:
    """Where the market-cap weights came from, and whether they are stale."""
    weight_set = get_weights(config.weights_path)
    if not weight_set.is_usable:
        p.caption(f":warning: {weight_set.error}")
        return
    p.caption(f"Sector % is market-cap weighted. {weight_set.describe()}")
    if weight_set.is_stale:
        p.caption(f":warning: Weights are over {int(weight_set.age_days)} days old. Re-run "
                  "scripts/dhan.py --master.")


def sidebar_controls(p: Page, config: HeatmapConfig, show_weights: bool = True) -> Controls:
    """The sidebar shared by every live-heatmap page."""
    with p.sidebar():
        p.subheader("Data provider")
        options = provider_options()
        default_choice = canonical_provider_name(os.getenv("PULSE_HEATMAP_PROVIDER", ""))
        initial = default_choice if default_choice in options else PROVIDER_AUTO
        if is_public():
            # A switch here reconnects the feed for every visitor, so on a shared server the
            # provider stays the one the operator set.
            provider_choice = initial
            p.caption(provider_option_label(provider_choice, config))
        else:
            provider_choice = p.radio(
                "Data provider", options, key="provider_choice", default=initial,
                format_func=lambda v: provider_option_label(v, config), hide_label=True,
                help=("Auto uses the first broker in PULSE_MARKET_PROVIDERS that "
                      "works and fails over to the next. Picking one broker uses "
                      "only that broker, so two brokers can be compared honestly."),
            )
            p.caption("Switching reconnects the board's feed. It applies to every open tab.")

        p.subheader("Display")
        order = p.radio(
            "Sector tile order", list(ORDERS), key="sector_order",
            default=config.sector_order if config.sector_order in ORDERS else ORDER_BY_IMPACT,
            format_func=lambda v: ORDER_LABELS[v],
            help=("Biggest impact first: by how much the tile moved its index "
                  "(free-float weight × market-cap weighted change), largest "
                  "either way first - colour shows the direction. Largest sector "
                  "first: by free-float weight, which does not change during the "
                  "session, so tiles stay put. Biggest move first: by the % on "
                  "the tile, which is market-cap weighted too."),
        )
        p.caption("Colour and percentages update every second in every order; only "
                  "the tile positions differ.")
        if show_weights:
            render_weights_provenance(p, config)
    return Controls(provider_choice, order)


def _refresh(service: LiveMarketDataService) -> float:
    return max(0.5, service.config.ui_refresh_seconds)


def _equity_universe(p: Page, config: HeatmapConfig):
    try:
        return get_universe(config.universe_key)
    except (KeyError, ValueError) as exc:
        p.error(str(exc))
        raise Stop from exc


def page_sectors(p: Page) -> None:
    """Nifty 50 sector tiles, with drill-down to a sector's constituents."""
    config = HeatmapConfig.from_env()
    universe = _equity_universe(p, config)
    controls = sidebar_controls(p, config)
    service = _start_service(p, universe.key, controls.provider_choice)
    p.header(f"{universe.label} Sector Heatmap")
    p.refresh_seconds = _refresh(service)

    selected = p.params.get("selected_sector")
    if isinstance(selected, str) and selected:
        p.button("← Back to Sector Heatmap", "back", set_params={"selected_sector": None})
        render_sector_view(p, service, selected)
    else:
        render_heatmap_view(p, service, controls.order)


def page_indices(p: Page) -> None:
    """Real NSE sectoral index tiles, with drill-down."""
    config = HeatmapConfig.from_env()
    controls = sidebar_controls(p, config, show_weights=False)
    service = _start_service(p, INDEX_UNIVERSE_KEY, controls.provider_choice)
    p.header("NSE Sectoral Indices")
    p.refresh_seconds = _refresh(service)

    selected = p.params.get("selected_index")
    if isinstance(selected, str) and selected:
        p.button("← Back to Index Heatmap", "back", set_params={"selected_index": None})
        render_index_detail(p, service, selected, controls.provider_choice)
    else:
        render_index_board(p, service, controls.order)


def _page_treemap(p: Page, board: str) -> None:
    """Display-only treemap of the Nifty 50 sectors or the NSE indices."""
    config = HeatmapConfig.from_env()
    universe = _equity_universe(p, config)
    controls = sidebar_controls(p, config, show_weights=board == BOARD_SECTORS)
    p.header(f"Treemap: {BOARD_LABELS[board]}")
    key = INDEX_UNIVERSE_KEY if board == BOARD_INDICES else universe.key
    service = _start_service(p, key, controls.provider_choice)
    p.refresh_seconds = _refresh(service)
    render_treemap_view(p, service, board, controls.order)


def page_treemap_sectors(p: Page) -> None:
    _page_treemap(p, BOARD_SECTORS)


def page_treemap_indices(p: Page) -> None:
    _page_treemap(p, BOARD_INDICES)
