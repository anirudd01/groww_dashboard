"""Every page of the web app, grouped as the navbar shows them. The web twin of pulse_dashboard.py.

    Sectors:  Nifty 50 Sectors | Sectoral Indices | Treemap: Sectors | Treemap: Indices
    F&O:      Nifty 50 Movers | All F&O Movers | F&O Heatmap | Dhan Movers
    Insights: Breadth | Overnight vs Intraday | Rotation | Gap Fills | Gap Streaks | Drop from High
              | Rise from Low
    MCX:      MCX Futures
    Journal:  Trade Journal (Dhan)
    Tools:    Dhan API Explorer

The addresses are the Streamlit app's ``url_path`` values, so links and bookmarks carry over.
With PULSE_PUBLIC_MODE=1 the Journal and Tools sections are left out and their modules are never
imported (utils/public_mode.py).
"""

import dataclasses
from collections.abc import Callable

from utils.public_mode import is_public
from web.builder import Page
from web.pages import dhan_movers, extremes, fno, insights, kite_login, mcx, sectors


@dataclasses.dataclass(frozen=True)
class PageSpec:
    slug: str  # the address, e.g. "fno-heatmap"
    title: str  # browser tab title
    label: str  # navbar link
    render: Callable[[Page], None]
    #: Controls that keep their value when moving between pages (the sector boards share them).
    shared: tuple[str, ...] = ()


SECTOR_SHARED = ("provider_choice", "sector_order")
DEFAULT_SLUG = "nifty50-sectors"


def public_sections() -> list[tuple[str, list[PageSpec]]]:
    return [
        ("Sectors", [
            PageSpec("nifty50-sectors", "Nifty 50 Sectors", "Nifty 50 Sectors", sectors.page_sectors, SECTOR_SHARED),
            PageSpec("sectoral-indices", "NSE Sectoral Indices", "Sectoral Indices", sectors.page_indices,
                     SECTOR_SHARED),
            PageSpec("treemap-sectors", "Treemap: Nifty 50 Sectors", "Treemap: Sectors",
                     sectors.page_treemap_sectors, SECTOR_SHARED),
            PageSpec("treemap-indices", "Treemap: NSE Indices", "Treemap: Indices",
                     sectors.page_treemap_indices, SECTOR_SHARED),
        ]),
        ("F&O", [
            PageSpec("fno-nifty50", "F&O Nifty 50", "Nifty 50 Movers", fno.movers_nifty50),
            PageSpec("fno-all", "F&O All Stocks", "All F&O Movers", fno.movers_all),
            PageSpec("fno-heatmap", "F&O Heatmap", "F&O Heatmap", fno.heatmap),
            PageSpec("dhan-movers", "Dhan Movers", "Dhan Movers", dhan_movers.page_dhan_movers),
        ]),
        ("Insights", [
            PageSpec("market-breadth", "Market Breadth", "Breadth", insights.breadth),
            PageSpec("overnight-intraday", "Overnight vs Intraday", "Overnight vs Intraday",
                     insights.session_split),
            PageSpec("relative-rotation", "Relative Rotation", "Rotation", insights.relative_rotation),
            PageSpec("gap-fills", "Gap Fills", "Gap Fills", insights.gap_fills),
            PageSpec("gap-streaks", "Gap Streaks", "Gap Streaks", insights.gap_streaks),
            PageSpec("drop-from-high", "Drop from High", "Drop from High", extremes.drop_from_high),
            PageSpec("rise-from-low", "Rise from Low", "Rise from Low", extremes.rise_from_low),
        ]),
        ("MCX", [
            PageSpec("mcx-futures", "MCX Commodity Futures", "MCX Futures", mcx.page_mcx_futures),
        ]),
    ]


def private_sections() -> list[tuple[str, list[PageSpec]]]:
    """The pages about the account holder's own Dhan account. Never registered in public mode.

    Imported here, not at the top, so a public server never even loads these modules (the public
    deploy bundle leaves the Streamlit files out altogether).
    """
    from web.pages import explorer, journal

    return [
        ("Journal", [
            PageSpec("trade-journal", "Trade Journal", "Trade Journal", journal.page_dhan_journal),
        ]),
        ("Tools", [
            PageSpec("dhan-api-explorer", "Dhan API Explorer", "Dhan API Explorer",
                     explorer.page_dhan_api_explorer),
        ]),
    ]


def nav_spec() -> list[tuple[str, list[PageSpec]]]:
    """Every navbar page, grouped by section."""
    return public_sections() + ([] if is_public() else private_sections())


def hidden_pages() -> list[PageSpec]:
    """Reachable by address only (/kite-login, Kite's redirect URL), never drawn in the navbar."""
    return [PageSpec("kite-login", "Kite login", "Kite login", kite_login.page_kite_login)]


def all_pages() -> dict[str, PageSpec]:
    pages = [page for _, links in nav_spec() for page in links] + hidden_pages()
    return {page.slug: page for page in pages}
