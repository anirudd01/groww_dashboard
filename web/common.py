"""Loaders and guards the page ports share. The web counterpart of apps/fno_common.py.

Nothing here draws anything on its own; the guards add an error to the page and raise ``Stop``.
"""

import threading
import time

import pandas as pd

from market.fno_movers import (
    UPDATE_SCRIPT,
    closes_available,
    closes_stamp,
    dashboard_since,
    load_closes,
    load_confirmed_moves,
    load_universe,
    suspected_corporate_actions,
)
from market.market_hours import now_ist
from market.price_panel import UNIVERSES, blank_out, price_panel, universe_sets
from market.universe import get_universe
from utils.public_mode import REFRESH_COOLDOWN_SECONDS, is_public
from web.builder import Page, Stop
from web.cache import ttl_cache

#: The history is called stale once its last day is this many calendar days old.
STALE_AFTER_DAYS = 4

#: Chart toolbar hidden, as on the Streamlit pages.
NO_TOOLBAR = {"displayModeBar": False}


@ttl_cache(600)
def history(stamp: float):
    """``(stored closes, suspected splits)``. ``stamp`` renews the cache when the database changes."""
    rows = load_closes(since=dashboard_since())
    return rows, suspected_corporate_actions(rows, load_confirmed_moves())


@ttl_cache(600)
def _panels(stamp: float, hide_suspected: bool):
    rows, actions = history(stamp)
    pairs = [(a.symbol, a.date) for a in actions] if hide_suspected else []
    return {
        field: blank_out(price_panel(rows, field), pairs)
        for field in ("open", "high", "low", "close", "volume")
    }, len(actions)


def panels(hide_suspected: bool = True):
    """``({field: date x symbol frame}, suspected_count)`` from the stored closes."""
    return _panels(closes_stamp(), hide_suspected)


def require_history(p: Page):
    """The F&O universe, or stop the page with the reason (nothing stored yet)."""
    universe = load_universe()
    if not universe.is_usable:
        p.error(universe.error)
        raise Stop
    if not closes_available():
        p.error(f"No close history stored. Run 'python {UPDATE_SCRIPT}'.")
        raise Stop
    return universe


def nifty50(p: Page):
    """The Nifty 50 universe (members and sectors), or stop the page saying what to run."""
    try:
        return get_universe("NIFTY50")
    except (KeyError, ValueError) as exc:
        p.error(str(exc))
        raise Stop from exc


def universe_options(p: Page, universe) -> dict:
    return universe_sets(universe.tokens, nifty50(p).symbols)


def universe_picker(p: Page, universe, key: str, default: str = UNIVERSES[0]):
    """Segmented control for Nifty 50 / All F&O / F&O outside Nifty 50. Returns (label, symbols)."""
    options = universe_options(p, universe)
    label = p.segmented("Stocks", list(UNIVERSES), default, key=key)
    return label, options[label]


def suspected_toggle(p: Page, key: str) -> bool:
    return p.toggle("Hide suspected splits/bonuses", True, key=key,
                    help="Blank a stock's day when its fall matches a split or bonus ratio, so a price "
                         "adjustment is not read as a market move.")


def freshness(p: Page, last_day, script: str = UPDATE_SCRIPT) -> None:
    """Warn when the data ends more than ``STALE_AFTER_DAYS`` calendar days ago."""
    if last_day is None:
        return
    age = (pd.Timestamp(now_ist().date()) - pd.Timestamp(last_day).normalize()).days
    if age > STALE_AFTER_DAYS:
        p.warning(f"The data ends on {pd.Timestamp(last_day):%a %d %b %Y}. Run 'python {script}' to catch up.")


def source_caption(p: Page, extra: str = "") -> None:
    p.caption(f"Data: the stored daily closes in data/market.db (daily candles from Kite, written by {UPDATE_SCRIPT}). "
              "No live prices and no API call on this page. " + extra)


# -- brokers -------------------------------------------------------------------


@ttl_cache(3600)
def dhan_provider():
    """A connected Dhan provider. Raises with the reason it could not be (and so is not cached)."""
    from market.providers.dhan import DhanProvider

    provider = DhanProvider()
    if not provider.is_configured():
        raise RuntimeError("Dhan is not configured - set DHAN_CLIENT_ID, DHAN_PIN and "
                           "DHAN_TOTP_SECRET in .env.")
    provider.connect()
    return provider


_refresh_lock = threading.Lock()
_last_refresh: dict[str, float] = {}


def allow_refresh(p: Page, key: str) -> bool:
    """True if a forced refresh named ``key`` may run now. Always True outside public mode.

    The same rule as utils.public_mode.allow_refresh: at most one cache-clearing refresh per
    cooldown across all visitors. A refused refresh shows a toast; the page keeps its cached data.
    """
    if not is_public():
        return True
    now = time.monotonic()
    with _refresh_lock:
        last = _last_refresh.get(key)
        if last is not None and now - last < REFRESH_COOLDOWN_SECONDS:
            wait = int(REFRESH_COOLDOWN_SECONDS - (now - last)) + 1
        else:
            _last_refresh[key] = now
            return True
    p.toast(f"Refreshed moments ago - data is shared by all visitors. Try again in {wait} s.")
    return False
