"""Dhan API explorer: send one market-movers request and look at exactly what comes back.
A port of apps/dhan_api_explorer.py.

Nothing is stored and nothing runs until a button is pressed. Read-only: no orders. Never loaded
in public mode.
"""

import json
import time
from datetime import date

import pandas as pd

from market import dhan_movers as dm
from market.universe import available_universes
from web.builder import Page, check
from web.cache import ttl_cache
from web.common import dhan_provider

VIEW_REQUEST, VIEW_MEMBERS = "Request", "Members"
KIND_LABELS = {dm.STOCKS: "Stocks", dm.STOCK_FUTURES: "Stock futures", dm.INDEX_FUTURES: "Index futures",
               dm.STOCK_OPTIONS: "Stock options", dm.INDEX_OPTIONS: "Index options"}
#: The NSE sector indices among Dhan's universes, the default columns of the Members screen.
SECTOR_UNIVERSES = ["Nifty Bank", "Nifty Private Bank", "Nifty PSU Bank", "Nifty IT", "Nifty Auto",
                    "Nifty Pharma", "Nifty FMCG", "Nifty Metal", "Nifty Energy", "Nifty Realty",
                    "Nifty Infra", "Nifty Media"]
TRIES = 3


def send(body: dict) -> dict:
    """One raw call. Returns {ok, seconds, payload | error}; never raises."""
    started = time.perf_counter()
    try:
        payload = dhan_provider().market_movers(body)
        return {"ok": True, "seconds": time.perf_counter() - started, "payload": payload}
    except Exception as exc:  # noqa: BLE001 - shown on the page
        return {"ok": False, "seconds": time.perf_counter() - started, "error": str(exc),
                "code": getattr(exc, "code", None)}


@ttl_cache(300)
def ranking_rows(universe: str, category: str) -> list:
    """Raw ``data`` rows of one stock ranking (100 rows, the most Dhan returns), retried on a timeout."""
    body = dm.build_request(dm.STOCKS, category, universe=universe, limit=dm.MAX_LIMIT)
    error = None
    for attempt in range(TRIES):
        result = send(body)
        if result["ok"]:
            return result["payload"].get("data") or []
        if result.get("code") == dm.NO_DATA_CODE:
            return []
        error = result["error"]
        time.sleep(1 + attempt)
    raise RuntimeError(error)


def request_screen(p: Page) -> None:
    with p.card():
        with p.row(align="end"):
            kind = p.select("Instruments", list(KIND_LABELS), key="api_kind", format_func=KIND_LABELS.get)
            category = p.select("Ranking", dm.CATEGORIES[kind], key=f"api_category_{kind}")
            limit = p.number("Limit", 1, dm.MAX_LIMIT, 20, key="api_limit")
        options = {"limit": int(limit)}
        with p.row(align="end"):
            if kind == dm.STOCKS:
                labels = list(dm.UNIVERSES)
                label = p.select("Universe", labels, key="api_universe", default=labels[1],
                                 help="The ones the Dhan Movers page uses. Type any other Dhan key on the right.")
                other = p.text_input("Or any Dhan universe key", key="api_universe_other",
                                     placeholder="e.g. NIFTY_FIN_SERVICE")
                options["universe"] = other.strip().upper() or dm.UNIVERSES[label]
            else:
                options["expiry"] = p.date("Expiry", dm.monthly_expiry(date.today()), key="api_expiry",
                                           help="Derivative rankings are per expiry; the default is this month's.")
        body = dm.build_request(kind, category, **options)
        # Refilled whenever the controls change the body; hand edits survive until then.
        body_text = p.textarea("Request body (edit freely, it is sent as written)", json.dumps(body, indent=2),
                               key="api_body", height=200)
        if p.button("Send", "send", primary=True):
            try:
                sent = json.loads(body_text)
            except ValueError as exc:
                p.error(f"The body is not valid JSON: {exc}")
                return
            p.session["api_result"] = {"body": sent, **send(sent)}

    result = p.session.get("api_result")
    if not result:
        p.caption("Pick a request and press Send. `POST https://api.dhan.co/v2/data/marketmovers`")
        return
    rows = (result.get("payload") or {}).get("data") or []
    with p.row():
        p.metric("Status", "OK" if result["ok"] else (result.get("code") or "Error"))
        p.metric("Took", f"{result['seconds']:.2f} s")
        p.metric("Rows", len(rows) if result["ok"] else "-")
    if not result["ok"]:
        p.error(result["error"])
        p.json(result["body"])
        return
    table, raw, sent_tab = p.tabs(["Table", "Raw JSON", "Request sent"], key="api_tabs")
    with table:
        if rows:
            p.table(pd.DataFrame(rows), key="api_rows", height=min(38 * len(rows) + 40, 640))
        else:
            p.info("Dhan answered with no rows.")
    with raw:
        p.json(result["payload"])
        p.download("Download JSON", "json", "marketmovers.json",
                   lambda: json.dumps(result["payload"], indent=2), mime="application/json")
    with sent_tab:
        p.json(result["body"])


def members_screen(p: Page) -> None:
    stored = [u for u in available_universes() if not u.is_index_board]
    if not stored:
        p.error("No NSE index lists stored. Run 'python scripts/dhan.py --master' first.")
        return
    with p.card():
        base = p.segmented("Compare against", [u.key for u in stored], stored[0].key, key="api_base",
                           format_func=lambda k: next(u.label for u in stored if u.key == k))
        chosen = p.multiselect("Dhan universes (two calls each: gainers and losers)", list(dm.UNIVERSES),
                               key="api_members_universes", default=SECTOR_UNIVERSES)
        go = p.button("Fetch", "fetch", primary=True)
    if go:
        found, capped, errors = {}, [], {}
        for label in chosen:
            key = dm.UNIVERSES[label]
            try:
                members, cut = dm.universe_members(ranking_rows(key, dm.PRICE_GAINERS),
                                                   ranking_rows(key, dm.PRICE_LOSERS))
                found[label] = members
                if cut:
                    capped.append(label)
            except Exception as exc:  # noqa: BLE001 - shown on the page
                errors[label] = str(exc)
        p.session["api_members"] = {"base": base, "found": found, "capped": capped, "errors": errors}

    state = p.session.get("api_members")
    if not state:
        p.caption("Choose the Dhan universes to fetch and press Fetch. Each one is two calls (~1 s each).")
        return
    universe = next((u for u in stored if u.key == state["base"]), stored[0])
    found = state["found"]
    for label, error in state["errors"].items():
        p.warning(f"{label}: {error}")
    if state["capped"]:
        p.warning(f"Dhan returned 100 rows on a side for {', '.join(state['capped'])}: "
                  "those lists may be cut short.")

    frame = pd.DataFrame([{"Symbol": c.symbol, "NSE sector": c.sector,
                           **{label: c.symbol in members for label, members in found.items()}}
                          for c in universe.constituents])
    frame["Dhan universes"] = frame[list(found)].sum(axis=1) if found else 0
    none = frame[frame["Dhan universes"] == 0]
    several = frame[frame["Dhan universes"] > 1]
    with p.row():
        p.metric(f"{universe.label} stocks", len(frame))
        p.metric("In none of these universes", len(none))
        p.metric("In two or more", len(several))
    p.caption("A tick means the stock appeared in that universe's gainers or losers. Dhan's rows carry no sector "
              "field: the NSE sector column comes from the stored NSE list, not from Dhan.")
    p.table(frame.sort_values(["NSE sector", "Symbol"]), {label: check(label) for label in found},
            key="api_members_table", height=min(38 * len(frame) + 40, 900))

    sizes = pd.DataFrame([{"Dhan universe": label, "Members returned": len(members),
                           f"Also in {universe.label}": len(set(members) & set(universe.symbols)),
                           f"Not in {universe.label}": len(set(members) - set(universe.symbols))}
                          for label, members in found.items()])
    p.subheader("Universe sizes")
    p.table(sizes, key="api_sizes")


def page_dhan_api_explorer(p: Page) -> None:
    p.title("Dhan API explorer")
    p.caption("Send a market-movers request and see Dhan's reply exactly as it comes back. Nothing is stored.")
    view = p.segmented("View", [VIEW_REQUEST, VIEW_MEMBERS], VIEW_REQUEST, key="api_view", hide_label=True)
    try:
        dhan_provider()
    except Exception as exc:  # noqa: BLE001 - shown on the page
        p.error(f"Could not connect to Dhan: {exc}")
        return
    (request_screen if view == VIEW_REQUEST else members_screen)(p)
