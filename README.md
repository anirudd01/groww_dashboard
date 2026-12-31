# Pulse Tester: Groww Portfolio, FnO & Market Dashboards

Five Streamlit dashboards: four for a Groww trading account, sharing a common API client architecture, and one built only from TradingView widgets:

- **[`apps/fno_dashboard.py`](apps/fno_dashboard.py)** — Futures & Options (NSE FnO + MCX Commodity) position tracker: longs and shorts, P&L, realised P&L of positions closed today, direction (a sold call counts as bearish), Greeks, and a Quick Exit action for profitable positions. Expiry, lot and tick size come from Groww's instrument list. Prices and Greeks need Groww's paid data plan (active since 2026-10-18); without it positions are listed with no price or P&L, and the page says so. Groww has no Greeks for MCX options.
- **[`apps/app.py`](apps/app.py)** — Portfolio & MTF Decoupler: separates actual (cash-owned) delivery holdings from MTF (margin/leveraged) positions, with a margin health simulator.
- **[`pulse_dashboard.py`](pulse_dashboard.py)** — One app with an always-expanded top navbar ([`ui/navbar.py`](ui/navbar.py)): every page is a direct link, grouped as **Sectors** (Nifty 50 Sectors, Sectoral Indices, two treemaps), **F&O** (Nifty 50 Movers, All F&O Movers, F&O Heatmap, Dhan Movers) **Insights** (Breadth, Overnight vs Intraday, Rotation, Gap Fills, Gap Streaks, Drop from High, Rise from Low) **MCX** (MCX Futures), **Journal** (Trade Journal) and **Tools** (Dhan API Explorer). One row per group, with no dropdown or "more" menu to open first, and Streamlit's large top padding trimmed so the bar sits at the top of the page (from [`apps/sector_heatmap_dashboard.py`](apps/sector_heatmap_dashboard.py) and [`apps/fno_movers_dashboard.py`](apps/fno_movers_dashboard.py)). Live sector heatmaps, two boards: the **Nifty 50 board** aggregates the 50 constituents into sectors (equal- or market-cap weighted), and the **NSE Sectoral Indices board** shows the real index values. Both are grids of clickable tiles coloured by live percentage change, with one-click drill-down. Each tile also shows its weight (share of the Nifty, or the index's free-float market cap) and its impact on the index, and the sidebar orders tiles by **Biggest impact first** (default), **Largest sector first** (tiles stay put) or **Biggest move first**. Broker-agnostic and switchable from the sidebar: **Dhan** is the default live feed with **Groww** and **Zerodha Kite** as fallbacks, or pin any one broker to compare them. Visualisation only — it places no orders and generates no signals. See [`docs/SECTOR_HEATMAP.md`](docs/SECTOR_HEATMAP.md).
- **[`apps/fno_movers_dashboard.py`](apps/fno_movers_dashboard.py)** — F&O top gainers and losers, one card per day (last 1/3/5/7 days), as two navbar pages: the **Nifty 50** and **all ~210 NSE F&O stocks**. Past days come from a stored close history, and today from one bulk Kite quote. Visualisation only. See [`docs/FNO_MOVERS.md`](docs/FNO_MOVERS.md).
- **[`apps/fno_heatmap_dashboard.py`](apps/fno_heatmap_dashboard.py)** — **F&O consistency heatmap** (the **F&O Heatmap** navbar page): which F&O stocks rose or fell *steadily* over the last 3–20 trading days, not just which moved most. Three stock × day heatmaps in tabs: the **Nifty 50**, the most consistent **gainers** among the other F&O stocks, and the most consistent **losers** among them. Each cell is one day's % change. Rows are ranked by a consistency score (net move ÷ total distance moved) or, from a radio button, by up days or plain net change. Reads only the stored daily closes, with no API call. See [`docs/FNO_HEATMAP.md`](docs/FNO_HEATMAP.md).
- **F&O insights**: five pages in the **Insights** group, built only from the stored history, with no API call. They are **[Market Breadth](apps/fno_breadth_dashboard.py)** (% of stocks above their 20/50-day averages, A/D line, new highs vs lows), **[Overnight vs Intraday](apps/fno_session_split_dashboard.py)** (whether each stock's move came from the gaps or the session), **[Relative Rotation](apps/fno_rotation_dashboard.py)** (RRG-style quadrants for Nifty 50 sectors and stocks against an equal-weight Nifty 50) and **[Gap Fills](apps/fno_gap_fills_dashboard.py)** (how often and how fast gaps trade back to the previous close, from 1-minute bars in `data/market.db`) and **[Gap Streaks](apps/fno_gap_streaks_dashboard.py)** (which stocks gapped up or down day after day: stock × day heatmaps of each day's gap, current streaks, and whether the session held the gaps). See [`docs/FNO_INSIGHTS.md`](docs/FNO_INSIGHTS.md).
- **[Drop from High](apps/drawdown_dashboard.py)**: how far each stock trades below its high over 52 weeks, the year to date, 2 or 5 years or since any date, as a treemap of stocks (sized by free-float market cap, optionally boxed by sector) for the Nifty 50, Nifty 100, Nifty Next 50 or all F&O stocks. A range filter keeps, say, the stocks down 20% or more. Computed in SQLite over 5 years of stored daily bars, with no API call. See [`docs/DROP_FROM_HIGH.md`](docs/DROP_FROM_HIGH.md).
- **[Rise from Low](apps/rally_dashboard.py)**: the mirror of Drop from High. How far each stock trades above its lowest intraday low over the same windows (52 weeks, year to date, 2 or 5 years or since any date), with where it stands against its high, whether the low came after the high, and how much of that fall it has won back. Same treemap, universes and filters, plus a "Low came" filter. See [`docs/RISE_FROM_LOW.md`](docs/RISE_FROM_LOW.md).
- **[`apps/mcx_futures_dashboard.py`](apps/mcx_futures_dashboard.py)** — **MCX Futures**: one row per MCX commodity (bullion, energy, base metals, agri) with last price, change against the previous close, the day's range, volume and open interest, plus headline cards for gold, silver, crude, natural gas and copper. Shows the most active contract (highest open interest) by default, or the near/next/far month. Click a row for 5-minute, 15-minute, hourly or daily candles with open interest. **Dhan** serves it, **Kite** takes over automatically when Dhan fails (after `kite_login.py`). The contract list comes from `scripts/dhan.py --master`. Visualisation only. See [`docs/MCX_FUTURES.md`](docs/MCX_FUTURES.md).
- **[`apps/dhan_journal_dashboard.py`](apps/dhan_journal_dashboard.py)** — **Trade Journal**: your Dhan fills and ledger as round trips (flat to flat per contract and product), measured after every charge: net P&L, win rate, expectancy, profit factor, average win against average loss, drawdown, losing streaks, daily P&L against a ₹50,000 loss limit, round trips grouped by contract, side and product, and every split (underlying, side, holding time, product, weekday, hour) on one scrolling page. Daily P&L for MCX and F&O is Dhan's own daily settlement, and a Checks view reconciles the journal with the ledger. Data from `scripts/dhan.py --journal` or the page's Sync button. Reads statements only, no orders. See [`docs/DHAN_JOURNAL.md`](docs/DHAN_JOURNAL.md).
- **[`apps/dhan_movers_dashboard.py`](apps/dhan_movers_dashboard.py)** — **Dhan Movers**: Dhan's own server-side rankings (`/v2/data/marketmovers`). Four screens: **Stocks** (top gainers/losers of F&O stocks, Nifty 50/500 or a sector index, set against money traded), **Futures** (price against open-interest build-up, and the most traded contracts with their basis) **Options** (open interest by strike, calls against puts) and **History** (the stored closes, read from the database: any past session, breadth over time, the stocks that keep topping the lists). The live screens rank today against the previous close only. Needs Dhan credentials. Visualisation only. See [`docs/DHAN_MOVERS.md`](docs/DHAN_MOVERS.md).
- **[`apps/dhan_api_explorer.py`](apps/dhan_api_explorer.py)** — **Dhan API Explorer** (Tools): send one `/v2/data/marketmovers` request, built from controls or hand-edited JSON, and see the reply as a table and raw JSON with the time it took. A **Members** screen ticks which stocks of the stored Nifty 50 / Next 50 appear in each Dhan universe, next to the NSE sector, and shows why the rankings cannot replace NSE's lists (no sector field; sector universes are indices). Nothing stored. See [`docs/DHAN_API_EXPLORER.md`](docs/DHAN_API_EXPLORER.md).
- **[`apps/tradingview_dashboard.py`](apps/tradingview_dashboard.py)** — **Market pulse**: crude oil (WTI, Brent), natural gas (Henry Hub), USD/INR and EUR/INR, and Indian markets, each category in its own section. There are two views: **ticker tags** (compact pills; hover one for its chart) and **mini charts with TradingView's Top Stories** news alongside. It needs no credentials and the app makes no network calls: TradingView's widgets fetch their own data in the browser. NSE, MCX and GIFT Nifty are **not licensed for TradingView widgets**, so Nifty is shown through its BSE-listed ETFs, crude and gas through the CFDs that track the benchmarks, and the rest as links to tradingview.com. See [`docs/TRADINGVIEW_WIDGETS.md`](docs/TRADINGVIEW_WIDGETS.md), the widget reference to read before touching any TradingView widget.

---

## Project Structure

```
pulse_tester/
│
├── pulse_dashboard.py            # Main entry point: always-expanded top navbar (Sectors / F&O / Insights / MCX links)
├── pulse_dashboard.html          # The same app as a plain web page; served by `python -m web.server`
├── web/                          # HTML version: server.py (data server), builder.py, pages/ (one port per page), css/, js/
├── apps/                         # Every other Streamlit app (each also runs on its own)
│   ├── fno_dashboard.py          # FnO dashboard (NSE + MCX), Quick Exit
│   ├── app.py                    # Portfolio / MTF Decoupler dashboard
│   ├── sector_heatmap_dashboard.py  # Sector heatmap page functions (used by pulse_dashboard.py)
│   ├── fno_movers_dashboard.py   # F&O top gainers/losers (page functions + standalone entry point)
│   ├── dhan_movers_dashboard.py  # Dhan market movers: stocks, futures build-up, options OI (page + standalone)
│   ├── dhan_journal_dashboard.py # Trade journal: Dhan round trips after costs, daily P&L, splits (page + standalone)
│   ├── dhan_api_explorer.py      # Send one marketmovers request, see the raw reply; universe membership check
│   ├── mcx_futures_dashboard.py  # MCX commodity futures: board + candles, Dhan, then Kite (page + standalone)
│   ├── fno_heatmap_dashboard.py  # F&O consistency heatmap: Nifty 50 / other F&O gainers / losers (stored closes only)
│   ├── fno_breadth_dashboard.py  # Insights: market breadth (stored closes only)
│   ├── fno_session_split_dashboard.py  # Insights: overnight vs intraday (stored closes only)
│   ├── fno_rotation_dashboard.py # Insights: relative rotation, RRG-style (stored closes only)
│   ├── fno_gap_fills_dashboard.py  # Insights: gap fills (data/market.db)
│   ├── fno_gap_streaks_dashboard.py  # Insights: consistent gap-ups / gap-downs (stored closes only)
│   ├── drawdown_dashboard.py     # Insights: Drop from High treemap, 52w / YTD / 2y / 5y / since a date (SQL, no login)
│   ├── rally_dashboard.py        # Insights: Rise from Low treemap, the mirror of Drop from High (SQL, no login)
│   ├── fno_common.py             # Shared loaders/widgets for the Insights pages
│   └── tradingview_dashboard.py  # Market pulse: TradingView widgets, no credentials
├── groww_api/                    # Groww API code (paid data plan since 2026-10-18; see below)
│   ├── groww_client.py           # GrowwClient: delivery/MTF/margins, used by apps/app.py
│   ├── client.py                 # Singleton auth (one authentication per session)
│   ├── api_calls.py              # API wrappers (positions, LTP, orders, margins, Greeks)
│   ├── position_processor.py     # F&O positions: longs, shorts, closed today, P&L only when priced
│   ├── instruments.py            # Expiry, lot size, tick size from the instrument list (MCX ticks are paise)
│   ├── orders.py                 # Quick Exit order: side, whole lots, price on the tick grid
│   └── __init__.py
│
├── data/                         # Local data: one git-ignored SQLite database
│   └── market.db                  # F&O bars and closes, Dhan gainers/losers history, saved sessions, clock offset, generated reference data. See "What lives in data/market.db". Back it up
│
├── market/                       # Live market-data domain layer (sector heatmap)
│   ├── providers/                # Broker-agnostic market data providers
│   │   ├── base.py               # MarketDataProvider / FeedHandle interfaces
│   │   ├── dhan.py               # DhanHQ v2 REST + binary websocket (preferred)
│   │   ├── groww.py              # Adapter over the existing Groww stack
│   │   ├── kite.py               # Zerodha Kite Connect REST + binary websocket (read-only)
│   │   ├── kite_session.py       # Kite login flow + the saved daily session
│   │   ├── dhan_session.py       # Dhan token minted from TOTP, shared via market.db (dhan_session)
│   │   ├── token_store.py        # Small helpers both of those share (JWT claims, env spellings); the storage and lock are in state_store.py
│   │   ├── candles.py            # Shared daily-candle previous-close logic
│   │   └── registry.py           # Name -> provider, preference order
│   ├── config.py                 # HeatmapConfig - all tunables, env-overridable
│   ├── fno_movers.py             # F&O universe, close history, daily movers (pure)
│   ├── dhan_movers.py            # Dhan marketmovers request/response parsing, build-up classifier, session_date (pure)
│   ├── dhan_movers_history.py    # Takes one capture of the gainers/losers and stores it (session dating, once-per-session)
│   ├── dhan_movers_store.py      # dhan_movers + dhan_movers_breadth tables in market.db: schema, one-transaction write, reads
│   ├── fno_consistency.py        # Consistency score + ranking over the last N days (pure)
│   ├── price_panel.py            # Date x symbol frames, equal-weight index, universe sets (pure)
│   ├── breadth.py                # Advances/declines, % above MAs, new highs/lows (pure)
│   ├── session_split.py          # Overnight vs intraday split per stock (pure)
│   ├── rotation.py               # RRG-style RS-Ratio / RS-Momentum and quadrants (pure)
│   ├── gap_fills.py              # Gap fills from daily_gaps + minute bars (read-only SQLite)
│   ├── gap_streaks.py            # Consistent gap-ups/downs, streaks, session follow-through (pure)
│   ├── drawdown.py               # Drop from a high over a window, in one SQLite query over daily_bars
│   ├── rally.py                  # Rise from a low over a window (reuses drawdown's windows and resets)
│   ├── clock_offset.py           # PC clock vs NTP, saved to market.db (clock_offset); all TOTP codes use it
│   ├── intraday_store.py         # The shared SQLite database: connection, F&O bars schema, upserts, read-only handle
│   ├── state_store.py            # Saved sessions + clock offset as rows in that database, and the cross-process lock
│   ├── reference_store.py        # Generated reference data (instrument ids, weights, F&O list) as rows in it
│   ├── tradingview_symbols.py    # Market pulse: categories, symbols, proxies, what widgets cannot show
│   ├── universe.py               # Universe registry: Nifty 50, Nifty Next 50 (from the stored NSE lists) + index board
│   ├── index_constituents.py     # NSE constituent CSVs -> members + sector labels (index_constituents set)
│   ├── index_mapping.py          # which NSE indices the index board shows
│   ├── models.py                 # StockMarketData / SectorMarketData / FeedStatus
│   ├── live_feed.py              # LiveMarketDataService (background feed worker + failover)
│   ├── sector_aggregation.py     # % change, market-cap weighted sectors, highlights
│   ├── sector_impact.py          # Tile weight in the index, impact on it, and the three tile orders
│   ├── weights.py                # Reads the stored weights (never fetches)
│   └── market_hours.py           # NSE session classification
│
├── ui/                           # Heatmap presentation layer
│   ├── sector_tiles.py           # Clickable coloured sector tiles (default)
│   ├── sector_heatmap.py         # Plotly treemap (display-only alternative)
│   ├── colours.py                # Shared diverging colour scale
│   ├── sector_detail.py          # Constituent table + colour grading
│   ├── sector_highlights.py      # Leading / lagging sector tables
│   ├── shading.py                # Green/red cell shading for gainers/losers tables (F&O and Dhan movers)
│   ├── index_board.py            # NSE sectoral index board
│   ├── fno_heatmap.py            # Stock x day Plotly heatmap for the F&O consistency page
│   ├── drawdown_treemap.py       # Drop-from-high treemap (stocks, optional sector boxes) and tables
│   ├── rally_treemap.py          # Rise-from-low treemap and tables
│   ├── insight_charts.py         # Plotly figures for the Insights pages
│   ├── navbar.py                 # Always-expanded top navbar: every page a direct link
│   └── tradingview.py            # TradingView widget HTML for st.iframe (+ in-browser theme detection)
│
├── tests/                        # Unit tests for the non-UI logic (891 tests). Git-ignored for now, see below
│   ├── test_sector_heatmap.py     # % change, aggregation, ranking, staleness, universe
│   ├── test_sector_impact.py      # Tile weight, impact and the three tile orders
│   ├── test_providers.py          # Provider interface, registry, Dhan packet decoding
│   ├── test_kite.py               # Kite login/session expiry, packets, REST mapping, read-only guard
│   ├── test_fno_movers.py         # F&O universe, stored closes, confirmed moves, gap-safe daily moves
│   ├── test_state_store.py        # Sessions/offset documents, the lease lock, and the suite's safety net
│   ├── test_reference_store.py    # Reference sets must come back exactly as stored
│   ├── test_confirm_fno_move.py   # The command that confirms a suspected split as a real move
│   ├── test_dhan_journal.py       # Trade journal: parsing, round trips, statistics, daily P&L, sync, page
│   ├── test_dhan_movers.py        # Dhan marketmovers request, parsing, provider call, dashboard
│   ├── test_dhan_api_explorer.py  # API explorer page (Dhan faked) and the gainers+losers membership helper
│   ├── test_dhan_movers_history.py  # Movers history: session dating, once-per-session close, stored rows
│   ├── test_dhan_movers_store.py  # Movers tables in the shared store: schema, atomic write, reads, read-only handle
│   ├── test_fno_consistency.py    # Consistency score, ranking, gaps, heatmap figure, page AppTest
│   ├── test_drawdown.py           # Drop from high: windows, the SQL on a known database, resets, treemap, page AppTest
│   ├── test_rally.py              # Rise from low: the SQL on a known database, resets, treemap, page AppTest
│   ├── test_fno_insights.py       # Breadth, overnight/intraday, rotation, gap fills/streaks, navbar, page AppTests
│   ├── test_groww.py              # Groww: instrument units, positions (shorts, unpriced, closed), exit orders, margins, F&O page AppTest
│   ├── test_ui_colours.py         # Colour ramp, tile keys/labels/CSS, styled table
│   ├── test_weighting_and_breadth.py  # Weighting, breadth, leader/laggard tables
│   ├── test_index_board.py        # Index mapping, universe, tooltips, index table
│   ├── test_index_constituents.py # NSE lists -> universes and sectors, Dhan weights, broker command lines
│   ├── fixtures/nse/              # NSE's constituent CSVs (2026-10-15), seeded into the suite's database
│   ├── test_tradingview.py        # Market pulse symbols, widget HTML, feed choice, grid heights
│   └── test_tradingview_app.py    # Headless AppTest: both Market pulse views run
│
├── utils/                        # Shared formatting, sentiment & constants
│   ├── formatting.py             # format_inr, format_expiry_short, direction (sentiment) helpers
│   ├── constants.py               # Segments, exchanges, month maps
│   └── __init__.py
│
├── strategies/                   # Standalone order scripts: Groww Cloud exit strategies, Dhan gold band (dhan_gold_band_strategy.py)
│   ├── groww_cloud_equity_15pct_exit_strategy.py
│   └── groww_cloud_commodity_15pct_exit_strategy.py
│
├── scripts/                      # One command per broker; --master refreshes reference data first
│   ├── kite.py                   # Kite: F&O close history + 1-minute backfill (daily); --master: constituents + Kite ids
│   ├── dhan.py                   # Dhan: movers close (daily); --master: constituents, Dhan ids, MCX futures, weights; --journal: your fills and ledger
│   ├── kite_login.py             # Daily Zerodha login -> market.db (kite_session)
│   ├── confirm_fno_move.py       # Lists suspected splits, confirms one as a real move (or takes it back)
│   ├── jobs/                     # The jobs the three commands run (one module each, run(args) -> exit code)
│   │   ├── index_constituents.py # NSE's Nifty 50 / Next 50 lists, plus every index tile's members and Nifty 500 sectors (niftyindices.com) -> index_constituents
│   │   ├── kite_instruments.py   # -> kite_instruments (public dump, no login)
│   │   ├── dhan_instruments.py   # -> dhan_instruments (Dhan's 35 MB scrip master, downloaded once per run)
│   │   ├── mcx_futures.py        # -> mcx_futures (MCX contracts with Dhan + Kite ids)
│   │   ├── index_weights.py      # -> index_weights (Dhan companyinfo: market cap x (1 - promoter holding))
│   │   ├── fno_history.py        # -> fno_universe + daily_bars (needs Kite login)
│   │   ├── intraday.py           # -> minute_bars + daily_bars (needs Kite login)
│   │   ├── dhan_movers.py        # -> dhan_movers + dhan_movers_breadth
│   │   └── common.py             # .env, logging, run the jobs in order and summarise
│   └── debug/                    # Diagnostics and broker comparisons; nothing here writes the database
│       ├── check_heatmap_universe.py   # Verifies tokens, previous closes & the live feed
│       ├── compare_heatmap_startup.py  # Times each broker bringing up a board
│       ├── compare_intraday_providers.py # Measured 1-minute history comparison, Kite, Groww and Dhan
│       ├── probe_extended_session.py   # Does any feed carry pre-open / closing-auction data?
│       ├── probe_groww.py              # Which Groww calls work on the current plan + open questions (read-only)
│       └── test_api.py                 # CLI connectivity check for groww_api/groww_client.py
│
├── docs/                         # Reference docs, API notes, and dated project history
│   ├── PROVIDER_GUIDE.md          # Which broker API (Kite/Dhan/Groww) for which job — read first
│   ├── PROVIDER_COMPARISON_LOG.md # Dated, measured broker comparisons (the evidence behind the guide)
│   ├── GROWW_PAID_PLAN_CHECKS.md  # Groww paid-plan results (2026-10-18) and the checks still open
│   ├── INTRADAY_HISTORY.md        # SQLite store of 1-minute bars + daily gaps (data/market.db)
│   ├── SECTOR_HEATMAP.md          # Sector heatmap design notes
│   ├── FNO_MOVERS.md              # F&O movers: provider comparison, storage choice
│   ├── DHAN_JOURNAL.md            # Trade journal: Dhan statement APIs, round trips, daily P&L, checks against the ledger
│   ├── DHAN_GOLD_STRATEGY.md      # strategies/dhan_gold_band_strategy.py: MCX GOLD ±50 band orders, lot sizing, no stop loss
│   ├── DHAN_MOVERS.md             # Dhan Movers page: what marketmovers returns, quirks, limits
│   ├── DHAN_API_EXPLORER.md       # Raw marketmovers explorer; why it cannot replace NSE's constituent lists
│   ├── MCX_FUTURES.md             # MCX Futures page: provider choice, Dhan/Kite fallback, contract list, quirks
│   ├── FNO_HEATMAP.md             # F&O consistency heatmap: the score, the three heatmaps, controls
│   ├── DROP_FROM_HIGH.md          # Drop from High: windows, the SQL, corporate actions, the check against Dhan
│   ├── RISE_FROM_LOW.md           # Rise from Low: definitions, low before/after the high, fall won back
│   ├── FNO_INSIGHTS.md            # Breadth, overnight vs intraday, relative rotation, gap fills, gap streaks
│   ├── TRADINGVIEW_WIDGETS.md     # TradingView widget reference: formats, options, symbol availability, Streamlit notes
│   ├── ROADMAP.md                 # What is done and what is planned next
│   ├── QUICK_START.md
│   ├── api/                      # Groww (GROWW_API_*.md) and Kite API notes
│   └── _archived/                # Superseded docs (old architecture, status, Groww API index, changelog); git-ignored, local only
│
├── requirements.txt
└── .env.example                  # Credentials template
```

---

## Getting Started

### 1. Set up the environment

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows PowerShell
pip install -r requirements.txt
```

### 2. Configure credentials

```bash
cp .env.example .env
```

**For the sector heatmap (Dhan — the default provider), three variables:**

```bash
DHAN_CLIENT_ID=your_10_digit_client_id
DHAN_PIN=your_6_digit_dhan_pin
DHAN_TOTP_SECRET=base32_secret_from_setup_totp
```

There's no access token in `.env`. `market/providers/dhan_session.py` mints a
24-hour token from TOTP when there's no usable one. It saves the token to the shared database (`data/market.db`, git-ignored), and every dashboard and script shares it.
It's replaced an hour before expiry, or at once if Dhan rejects it. Get the
TOTP secret from Dhan Web → DhanHQ Trading APIs → **Setup TOTP**. Market data
needs Dhan's paid **Data API** plan. Details:
[Dhan token generation](docs/PROVIDER_GUIDE.md#dhan-token-generation-tested-2026-09-27).

Choose the broker in the heatmap's sidebar (**Data provider**): *Auto* walks
`PULSE_MARKET_PROVIDERS` with failover, and picking one broker pins the boards
to it.

#### INDmoney removed (7 Nov 2026)

After weighing the pros and cons, INDmoney was eliminated as a data provider: its code, scripts, tests and documentation were removed. This section is the one place that records the decision.

- **What it offered:** it worked as a fallback for live quotes, the websocket feed and MCX quotes.
- **Why it went:** minting a new token revokes the previous one (re-verified live on 7 Nov 2026: token A was rejected as "revoked" right after token B was minted), so a server and a laptop sharing the account keep logging each other out. Only one token can be generated per 60 seconds, five wrong TOTP codes lock generation for 15 minutes, and tokens expire at 07:00 IST every day. Dhan and Groww already cover the same data (Groww was checked the same day: an older token stays valid after a new one is minted, as with Dhan). And it was one more set of account secrets to protect.
- The `IND_MONEY_*` variables can be deleted from `.env`.

**For Zerodha Kite (paid Kite Connect plan), two variables plus a daily login:**

```bash
KITE_API_KEY=your_kite_api_key       # KITE_APIKEY is accepted too
KITE_API_SECRET=your_kite_api_secret
```

Both come from your app at developers.kite.trade. Kite tokens cannot be pasted
in: they come from a browser login and expire at **06:00 IST every day**. So
each trading morning, run:

```bash
python scripts/kite_login.py          # opens Zerodha's login page, then asks you to paste the redirect URL
python scripts/kite_login.py --status # is today's session still accepted?
```

This saves the day's token to the `kite_session` row of `data/market.db`, which is git-ignored. The
dashboard picks it up the next time a board connects to Kite, with no restart
needed. Kite comes last in *Auto*, so until you log in it is just skipped. The
Kite code is read-only: it calls no order endpoint. Details are in
[`docs/api/KITE_API.md`](docs/api/KITE_API.md).

> **Groww's paid data plan is active (checked 2026-10-18).** Quotes, LTP and
> OHLC (NSE and MCX), NSE candles, the NSE option chain and NSE Greeks answer, so
> `apps/app.py` and `apps/fno_dashboard.py` price every position. MCX has prices
> only: no candles, option chain or Greeks. Without the plan (free API plan) every
> market-data call is refused with `Access forbidden for this request.`, the
> pages list positions without prices and say so, and the heatmap's Groww
> provider gets no prices, so another broker serves the board. Details:
> [`docs/api/GROWW_API_LIVE_DATA.md`](docs/api/GROWW_API_LIVE_DATA.md).
> No Groww API returns order history beyond today or a P&L report, so a year's
> orders and P&L come from the app's Excel exports
> ([`docs/api/GROWW_API_ORDERS.md`](docs/api/GROWW_API_ORDERS.md)). Paid-plan
> results, the checks still open and the probe that runs them:
> [`docs/GROWW_PAID_PLAN_CHECKS.md`](docs/GROWW_PAID_PLAN_CHECKS.md).

**For the Groww dashboards (and the heatmap's Groww fallback)**, fill in one of:

```bash
# Option A: TOTP flow (recommended)
GROWW_AUTH_MODE=TOTP
GROWW_API_KEY=your_api_key
GROWW_TOTP_SECRET=your_secret

# Option B: API Key + Secret
GROWW_AUTH_MODE=API_KEY
GROWW_API_KEY=your_key
GROWW_API_SECRET=your_secret

# Option C: Direct access token (short-lived)
GROWW_AUTH_MODE=TOKEN
GROWW_ACCESS_TOKEN=your_access_token
```

### 3. Run a dashboard

```bash
streamlit run apps/fno_dashboard.py               # FnO tracker + Quick Exit
streamlit run apps/app.py                         # Portfolio / MTF Decoupler
streamlit run pulse_dashboard.py             # Everything, one always-expanded top navbar
streamlit run apps/fno_movers_dashboard.py --server.port 8503   # F&O movers pages on their own
streamlit run apps/fno_heatmap_dashboard.py --server.port 8510  # F&O consistency heatmap on its own (stored closes only, no login)
streamlit run apps/drawdown_dashboard.py --server.port 8511     # Drop from High on its own (stored daily bars only, no login)
streamlit run apps/rally_dashboard.py --server.port 8513        # Rise from Low on its own (stored daily bars only, no login)
streamlit run apps/fno_breadth_dashboard.py --server.port 8506  # Insights pages on their own (8506-8509, 8511; no login)
streamlit run apps/tradingview_dashboard.py --server.port 8504  # Market pulse (TradingView widgets, no .env needed)
streamlit run apps/dhan_movers_dashboard.py --server.port 8505  # Dhan market movers on their own (needs Dhan credentials)
streamlit run apps/dhan_journal_dashboard.py --server.port 8506  # Trade journal on its own (needs Dhan credentials)
streamlit run apps/dhan_api_explorer.py --server.port 8506      # Dhan API explorer on its own (needs Dhan credentials)
streamlit run apps/mcx_futures_dashboard.py --server.port 8512  # MCX commodity futures on their own (Dhan, then Kite)
```

The first one opens at `http://localhost:8501`; start others with `--server.port` (for example
`streamlit run pulse_dashboard.py --server.port 8502`) to run them alongside it.

#### The same dashboards as a plain web app (HTML, CSS and JavaScript)

`pulse_dashboard.py` also exists as a web page that needs no Streamlit in the browser:

```bash
python -m web.server              # then open http://127.0.0.1:8600
python -m web.server --port 8700  # another port; --host 0.0.0.0 to reach it from other machines
```

- **[`pulse_dashboard.html`](pulse_dashboard.html)** (repo root) is the page frame. Its stylesheet is
  [`web/css/pulse.css`](web/css/pulse.css) and its scripts are in [`web/js/`](web/js/) (plain ES modules:
  no Node, no build step, no framework). Charts use the `plotly.min.js` that ships inside the installed
  `plotly` package, so nothing is loaded from a CDN.
- **[`web/server.py`](web/server.py)** is the data server. A browser cannot read `data/market.db` or hold
  broker credentials, so the page asks this server for each page as JSON. It runs on Starlette and
  uvicorn, which Streamlit already installs. Opening the HTML file straight from disk only shows a
  note telling you to start the server.
- **[`web/pages/`](web/pages/)** holds one port per Streamlit page. Each calls the same `market/` and
  `ui/` functions as the Streamlit page and describes the result with [`web/builder.py`](web/builder.py)
  (`p.metric`, `p.table`, `p.plotly`, `p.segmented`, ...), so both apps show the same numbers.
  A change to a Streamlit page has to be repeated in its port.
- Same pages, same addresses (`/fno-heatmap`, `/kite-login`, ...), same controls, same
  `PULSE_PUBLIC_MODE` rules. Control values are kept in the address bar, so a view can be bookmarked.
  The live pages ask again every second (sector boards) or every 30 s (MCX, Dhan Movers while live).
- Differences from Streamlit: the Altair charts (MCX candles, Dhan Movers, Trade Journal) are drawn
  with Plotly; there are no Material icons; the MCX row you click is remembered by contract name.
- It is a second front end, not a replacement: the Streamlit app, the Railway deploy and the tests are
  unchanged. The server keeps its own live feeds, so running both apps at once opens two sets of broker
  websockets (Dhan allows 5 per client id).

### 4. Maintenance scripts (not run by the dashboard)

Data the dashboard *reads* but never *fetches*, so that no third-party
source can fail or stall while the market is open. There is one command per broker, and each
stores its results in the shared database (see "What lives in `data/market.db`" below):

```bash
python scripts/kite_login.py              # once per trading day, before the Kite data jobs
python scripts/kite.py                    # daily after 16:00 IST: F&O close history, then the 1-minute backfill
python scripts/kite.py history            # just one job (history | intraday)
python scripts/dhan.py                    # daily after 16:00 IST: the close of Dhan's gainers and losers
python scripts/dhan.py --journal          # your Dhan fills and ledger for the Trade Journal (after the close, or any time)
python scripts/kite.py --master           # monthly: NSE constituents + Kite ids, then the daily jobs
python scripts/dhan.py --master           # monthly: NSE constituents, Dhan ids, MCX futures, weights, then the movers
python scripts/kite.py --master-only      # reference data only, no data jobs (works the same for dhan.py)
python scripts/confirm_fno_move.py suspected   # which falls the F&O pages flag as possible splits (add / remove / list too)
```

Every command runs its jobs in order, keeps going when one fails, and ends with a summary (exit
code 0 all ok, 2 partly done, 1 a job failed). `--help` on each lists the job options
(`--symbols`, `--full`, `--history-days`, `--fix-splits`, `--intraday-days` on Kite; `--top`,
`--universes`, `--intraday`, `--dry-run` on Dhan).

| Job | What it writes | Re-run it |
|---|---|---|
| NSE index constituents (every `--master`) | The Nifty 50 and Nifty Next 50 members and their sectors, from NSE's own CSVs on niftyindices.com (`index_constituents`). NSE's `Industry` is the sector; banks are split out of Financial Services by Nifty Bank membership. Every universe and every broker's ids follow this list. It also stores the member list of every index on the Sectoral Indices board (`index_members`), so those tiles can be sized by free-float market cap, and the sector of every Nifty 500 stock (`sectors`, for the Drop from High page) | After an NSE index reconstitution (end of March / end of September). Monthly otherwise |
| Dhan ids (`dhan.py --master`) | Broker security ids for every tracked symbol. Dhan publishes these only as a 35 MB uncompressed CSV of every F&O contract; this pulls out the rows that matter | Same as the constituents, or when the dashboard reports unresolved symbols |
| Kite ids (`kite.py --master`) | Kite's `instrument_token` (websocket/candles) **and** `tradingsymbol` (REST quotes) for the same symbols, from Kite's public 0.7 MB NSE dump | Same |
| MCX futures (`dhan.py --master`) | Every MCX commodity future with Dhan's security id and Kite's `instrument_token` + `tradingsymbol`, matched on commodity and expiry. From the same Dhan master (downloaded once per run) and Kite's public 1.3 MB MCX list | Monthly, as new expiries are listed. The MCX page warns when the stored list runs out within 45 days |
| Weights (`dhan.py --master`) | Free-float market caps for cap-weighted sector aggregation and for each tile's weight and impact: Dhan's `companyinfo` market cap x (1 - promoter holding), one call per stock - the Nifty 50 / Next 50 plus every constituent of the sectoral board's indices (~510 stocks, about six minutes) | Monthly; the dashboard warns after 45 days |
| `kite.py history` | The F&O stock list, plus each stock's daily OHLCV in the `daily_bars` table (the one the backfill fills too), and the same for the Nifty 100 members without futures. One Kite request per stock however many days are missing, up to 2000 days per request (~216 requests, 75-200 s). 5 years stored since 2026-10-23 (`--full --history-days 1830`). Reports candles fetched as new / revised / already stored. `--fix-splits` re-fetches the stocks whose history shows a split-like fall | Daily after 16:00 IST, or weekly: one run fills every missing day. The movers dashboard warns when the history is more than 4 days old |
| `kite.py intraday` | 1-minute bars and daily open/close for the F&O stocks, plus a `daily_gaps` view. One 60-day minute call + one daily call per stock (~420 requests, ~5 min). See [`docs/INTRADAY_HISTORY.md`](docs/INTRADAY_HISTORY.md) | Whenever you want fresher bars; one run fills every missing day |
| `dhan.py` (movers) | The close of Dhan's gainers and losers (price and % change only; up to 100 per side) for 21 universes, into the `dhan_movers` and `dhan_movers_breadth` tables, in one transaction. Rows are filed under the session the prices belong to (read from Dhan's last trade time), so a weekend or holiday run files the last trading day. Once per session date; no intraday unless `--intraday`. About 50 s. The Dhan Movers page's History screen reads it. **Dhan only ever returns the current session, so this history cannot be rebuilt: back `market.db` up** | Any time after 16:00 on a trading day, or the next day |
| `confirm_fno_move.py` | Nothing from a broker. `suspected` lists the falls the F&O pages flag as a possible split or bonus; `add SYMBOL YYYY-MM-DD "why"` records one as a real move so it stops being flagged; `remove` takes that back; `list` shows what is confirmed | When you have checked a flagged fall |

Diagnostics and broker comparisons live in `scripts/debug/` (next section); none of them write the database.

If stored data is stale or missing the dashboard says so rather than guessing: unresolved
symbols appear in the "Data gaps" panel with the script named in the logs, and
a sector with no stored weight falls back to a plain average with a visible note.

### 5. (Optional) Verify connectivity from the CLI

```bash
python scripts/debug/test_api.py                   # Groww connectivity (groww_api/groww_client.py)
python scripts/debug/check_heatmap_universe.py     # heatmap data pipeline + live feed
python scripts/debug/check_heatmap_universe.py --provider dhan --seconds 20
python scripts/debug/check_heatmap_universe.py --board indices --provider dhan
python scripts/debug/check_heatmap_universe.py --provider kite --seconds 20     # after kite_login.py
```

`scripts/debug/check_heatmap_universe.py` exits `OK` only if the **websocket** delivered
ticks, and says so explicitly when prices came from the REST fallback instead.

### 6. (Optional) Run the tests

```bash
python -m unittest discover -s tests -t .    # 827 tests, no extra dependencies
```

---

## Tests are not committed yet

`tests/` is in `.gitignore`: the suite stays on this machine for now and will be committed later. Run it with `.venv\Scripts\python.exe -m unittest discover -s tests`. `tests/__init__.py` and `tests/support.py` were committed earlier and stay tracked (ignore rules do not untrack files); every other test file is untracked.

## What lives in `data/market.db`

One SQLite file, `data/market.db` (git-ignored), holds the project's local data. Its code is
[`market/intraday_store.py`](market/intraday_store.py) (the connection and the F&O tables) and one small
module per feature that adds its own tables to the same file. `.env` (credentials) is the only other file.

| Tables | What | Written by | Can be rebuilt? |
|---|---|---|---|
| `daily_bars`, `minute_bars` | Daily bars for the F&O stocks and the Nifty 100 (5 years: the closes behind every F&O page, which read the last 400 days, and the Drop from High page) and 1-minute bars, plus the `daily_gaps` view | `scripts/kite.py history` (daily), `scripts/kite.py intraday` (both) | Yes, from Kite |
| `dhan_movers`, `dhan_movers_breadth` | Dhan's gainers/losers, one close per session | `scripts/dhan.py` | **No**: Dhan only returns the current session |
| `dhan_fills`, `dhan_ledger` | Your Dhan fills (with charges) and ledger | `scripts/dhan.py --journal` | Yes: `--journal --since <date>` |
| `runtime_state`, `state_locks` | The saved Dhan and Kite sessions (**live tokens**), the clock offset, and the lock that stops two processes minting one token | The providers, `scripts/kite_login.py` | Yes: log in again |
| `reference_sets`, `reference_rows` | Generated reference data: NSE's index members and sectors (`index_constituents`), each broker's instrument ids (`dhan_instruments`, `kite_instruments`), the MCX contracts (`mcx_futures`), `index_weights`, `fno_universe`, and `fno_confirmed_moves` (falls confirmed as real moves) | `--master` on `scripts/kite.py` and `dhan.py`, `scripts/kite.py history`, and `confirm_fno_move.py` | Yes: run the script. The confirmed moves are a person's decisions, so they are re-added with `confirm_fno_move.py` |

- **Back it up.** The Dhan history cannot be re-fetched, and the confirmed moves are your own notes. The file also
  holds live tokens, which all expire within a day (Kite at 06:00 IST, Dhan after 24 hours), so an
  old backup holds nothing usable, but do not share it.
- **A fresh checkout starts empty**, and the dashboards say which script to run: `kite_login.py`, then
  `scripts/kite.py --master` and `scripts/dhan.py --master` (the Dhan
  session mints itself). Until a `--master` run stores NSE's lists there are no Nifty 50 / Next 50 universes.
- **`PULSE_STATE_DB`** points the sessions, offset, reference data and daily closes at another database file. The
  test suite sets it to a throwaway file, so tests never touch the real one.
- Two processes can use it at once (the file runs in WAL mode). A token is minted by one process under a
  short lease row, so a dashboard and a script starting together make one token, not two.

## Dhan market movers: universes

Reference for the Dhan Movers page and `scripts/dhan.py`. Full detail is in
[`docs/DHAN_MOVERS.md`](docs/DHAN_MOVERS.md).

**Scope: NSE only. BSE universes are out of scope.** Nothing here is meant to use the BSE segment
or any BSE universe (`SENSEX` and the `BSE_*` ones). Do not add them unless that changes.

Dhan's `/v2/data/marketmovers` takes a `universe`, the list of stocks to rank. Its Swagger schema lists 58;
each was tried on 2026-10-02 (a Dhan token and the Data API plan are needed). Dhan's published docs
(export of 2026-10-09) list only the 33 NSE ones, and spell three of them differently
(`NIFTY_MIDCAP_50`, `NIFTY_SERVICES_SECTOR`, `NIFTY_CONSUMPTION`); see [`docs/DHAN_MOVERS.md`](docs/DHAN_MOVERS.md#universes):

| Result | Count | Which |
|---|---|---|
| **Used** (NSE, in `market/dhan_movers.py` `UNIVERSES`) | 21 | `FNO_STOCKS`, `NIFTY_50`, `NIFTY_NEXT_50`, `NIFTY_100`, `NIFTY_200`, `NIFTY_500`, `NIFTY_MIDCAP_100`, `NIFTY_SMALLCAP_100`, `NIFTY_BANK`, `NIFTY_PRIVATE_BANK`, `NIFTY_PSU_BANK`, `NIFTY_IT`, `NIFTY_AUTO`, `NIFTY_PHARMA`, `NIFTY_FMCG`, `NIFTY_METAL`, `NIFTY_ENERGY`, `NIFTY_REALTY`, `NIFTY_INFRA`, `NIFTY_MEDIA`, `ALL` (all NSE stocks) |
| NSE, works, **not used yet** | 10 | `FINNIFTY`, `NIFTY_MIDCAP`, `NIFTY_SMALLCAP_50`, `NIFTY_MID_CAP_50`, `NIFTY_MIDCAP_150`, `NIFTY_SMALLCAP_250`, `NIFTY_MICROCAP_250`, `NIFTY_MNC`, `NIFTY_SERVICE_SECTOR`, `NIFTY_CUNSUMPTION` (Dhan's own spelling) |
| BSE, **out of scope** | 25 | `SENSEX` and the 24 `BSE_*` universes. They answer only on the `BSE_EQ` segment (the NSE segment returns `DH-907`) |
| Return nothing | 2 | `INDIA_VIX`, `GIFT_NIFTY` |

To use one of the 10 spare NSE universes, add it to `UNIVERSES` in `market/dhan_movers.py`
(label to Dhan key); the page's dropdown and the history script's default pick it up.

Things to know before building on this:

- **At most 100 rows per ranking, and no paging.** `limit=101` is rejected, and `offset`/`page` are
  ignored. A universe with more than 100 gainers or losers (Nifty 500, `ALL`, the larger F&O side)
  shows only its best 100 and worst 100.
- **A gainers list holds only stocks that are up**, so for a universe of 100 stocks or fewer the gainers
  plus the losers are every stock that moved, and the counts are exact breadth (Nifty 50 always
  sums to 50).
- **`DH-907` means an empty ranking** (Nifty Auto and Media had no gainers on a day they were all
  down), not an error.
- **A universe is a list of stocks.** There is no index open/high/low/close in this endpoint; those
  come from Dhan's quote endpoint (`IDX_I`), which the NSE Sectoral Indices page already uses.
- **Responses carry no date.** Outside market hours and on holidays they show the last session,
  so the session date is read from the quote endpoint's `last_trade_time`.

## Architecture Notes

- **Two separate API client layers exist on purpose:** `groww_api/groww_client.py` (`GrowwClient`) backs `apps/app.py`, while the `groww_api/` package (`GrowwAPIClient` + `GrowwAPIService` + `PositionProcessor`) backs `apps/fno_dashboard.py`. The `groww_api/` package uses a singleton auth pattern so the app authenticates once per session instead of on every cache refresh.
- **Shared formatting/sentiment logic** lives in `utils/` and is imported by both `apps/fno_dashboard.py` and `groww_api/groww_client.py` (for `format_inr`/`format_inr_full`) to avoid duplicated implementations.
- **Quick Exit** (in `apps/fno_dashboard.py`, order built by `groww_api/orders.py`) offers profitable, priced positions, highest P&L% first. It sells a long at LTP − 0.5% rounded down to the tick, buys back a short at LTP + 0.5% rounded up, in the position's own product, and reads back the order status via `GrowwAPIService.get_order_status`. It refuses, with the reason, when there is no live price, no tick size, or the quantity is not whole lots.
- **The sector heatmap is broker-agnostic.** `market/providers/` defines a `MarketDataProvider` + `FeedHandle` interface, implemented by **Dhan** (DhanHQ v2, preferred), **Groww** (an adapter over the existing stack) and **Kite** (Zerodha Kite Connect, last in *Auto*). `PULSE_MARKET_PROVIDERS` sets the preference order for *Auto*; the service adopts the first broker that authenticates and fails over if its websocket cannot deliver. The sidebar's **Data provider** switch can instead pin one broker with no failover, for comparing them. Kite is called without the `kiteconnect` SDK: the SDK's ticker runs on Twisted, whose reactor cannot restart within a process, and this service reconnects feeds as a matter of course.
- **Two boards share one engine.** The Nifty 50 board aggregates constituents into sectors; the NSE Sectoral Indices board shows real index values (Dhan's `IDX_I` segment, or Kite's NSE indices), where each tile is one index and nothing is averaged. Each board runs its own feed (Dhan allows 5 connections per client id) and a board you have not opened is never started. The index drill-down shows the Nifty 50 members of the matching sector, labelled explicitly as *not* the index's real constituent list — no broker publishes that.
- **Sector percentages are market-cap weighted** — "how did this sector's big names do". (An Equal / Market-cap switch existed until 2026-10-18 and was removed at the user's request.) Market caps are not in any broker's quote feed, so free-float weights are generated offline by `scripts/dhan.py --master` (Dhan's `companyinfo`: market cap x (1 - promoter holding)) into the `index_weights` set in `data/market.db` and only *read* at runtime — the dashboard never fetches fundamentals while the market is open. A sector with no weight falls back to a plain average and says so rather than presenting an unweighted number as weighted.
- **It reuses, rather than duplicates, the existing Groww stack:** it authenticates through the same `GrowwAPIClient` singleton and extends `GrowwAPIService` with NSE-CASH helpers (instrument resolution, previous close via `get_ohlc`, batched LTP). Its live feed runs on a background daemon thread owned by `LiveMarketDataService`, deliberately outside Streamlit's rerun lifecycle, so reruns and view changes never rebuild the websocket. Full design notes and the REST fallback are in [`docs/SECTOR_HEATMAP.md`](docs/SECTOR_HEATMAP.md); how Groww's websocket differs from Dhan's, and what the adapter does about it, is in [`docs/api/GROWW_API_FEED.md`](docs/api/GROWW_API_FEED.md#websocket-behaviour-in-practice-observed).

---

## Requirements

```
Python >=3.9
streamlit >=1.35.0
pandas >=2.0.0
plotly >=5.20.0
growwapi >=0.1.0
pyotp >=2.9.0
python-dotenv >=1.0.0
requests >=2.31.0
websockets >=12.0
```

`websockets` backs the Dhan binary market feed. Dhan needs no SDK — its REST
and websocket APIs are called directly.

---

## Troubleshooting

- **Groww: "Access forbidden for this request."** on prices, candles, option chain or Greeks — the account is on Groww's free API plan, which has no market data (2026-10-17). Account and order calls still work. See the note in Setup.
- **Groww: "Your API token does not have the required permissions"** at login — no active Groww API subscription (seen 2026-09-30). Renew it and regenerate the key on Groww's Cloud API Keys page.
- **"Client not authenticated"** — verify `.env` credentials and `GROWW_AUTH_MODE`. Direct access tokens are short-lived; regenerate one when it expires.
- **Restarting after a credential change** — `GrowwAPIClient`/`GrowwClient` authenticate once per running process. The sidebar's "Refresh Data" button only clears the Streamlit data cache; after changing `.env` credentials, fully restart the Streamlit process to re-authenticate.
- **Dashboard won't start** — confirm the venv is activated and Streamlit is installed (`python -m streamlit run apps/fno_dashboard.py`).

- **Kite shows "no credentials" in the provider list** — the API key is set but nobody has logged in today, or the session passed 06:00 IST. Run `python scripts/kite_login.py`.
- **Kite: "authentication failed (HTTP 403 ... TokenException)"** — the token was revoked, for example by logging out of all Kite sessions. Log in again with `scripts/kite_login.py`.
- **Kite: "market data unavailable (HTTP 403 ... PermissionException)"** — the app is on the free *Personal* plan, which has no quotes, historical data or websocket. The paid *Kite Connect* plan is needed.
- **Kite login: "Token is invalid or has expired"** — the `request_token` in the redirect URL is single-use and lasts a few minutes. Log in again and paste the new URL promptly.

- **Market pulse shows "Permission denied – This symbol is only available on TradingView"** — that exchange is not licensed for TradingView widgets (NSE, MCX, NSEIX/GIFT Nifty, NYMEX and ICE all are not). No setting fixes it. Use a proxy symbol, or list it as a link in `market/tradingview_symbols.py`. Check a symbol with `python scripts/tradingview_symbol_probe.py EXCHANGE:TICKER`.
- **Market pulse: Indian charts ignore a 1-day range** — deliberate. BSE data in widgets is end of day, which rejects intraday ranges, so those charts use 3 months as a minimum.
- **Market pulse widgets are blank** — the widgets load from `widgets.tradingview-widget.com` and `s3.tradingview.com` in *your browser*, so an ad blocker or a corporate proxy blocking those hosts blanks them. The Streamlit server needs no internet access at all.

- **Clicking a heatmap tile does nothing** — you are on the Treemap view. Streamlit cannot receive Plotly treemap clicks (it listens for `plotly_click`; treemaps emit `plotly_treemapclick`). Switch the sidebar to **Tiles (clickable)**, which is the default.
- **Sector heatmap shows "LIVE (Dhan REST polling)"** — the websocket is not delivering, so prices are batched REST snapshots (labelled as such, never shown as socket-live). Most common cause: the Dhan access token was minted **before** the Data API plan was activated — regenerate it after subscribing. Diagnose with `python scripts/debug/check_heatmap_universe.py --provider dhan`, which reports `dataPlan` explicitly.
- **Terminal says "Dhan websocket delivered nothing for 10.0s - reconnecting"** — the socket went quiet or dropped, and the service is getting it back. A dropped Dhan socket reconnects in ~2 s and the board stays on Dhan; REST covers the gap, which is why nothing changes on screen. Only if two reconnects in a row fail does the board move to the next broker. See "Recovery before failover" in [`docs/SECTOR_HEATMAP.md`](docs/SECTOR_HEATMAP.md).

- **Sector heatmap shows "LIVE (Groww REST polling)" for the first few seconds** — normal. Groww's socket handshake is slow (1 s in the best case, tens of seconds routinely), so the board polls REST until it lands and then switches to `LIVE (websocket)` by itself, typically within 10–20 s. The banner says whether it is still negotiating or has actually failed.

- **Groww logs a run of empty `ERROR ... nats_client: Error:` lines, then works** — also normal, and the single most misleading thing this feed does. Each line is a `TimeoutError` from Groww's gateway with an empty message; `nats-py` retries every ~4 s until one lands. It is not a fault and needs no action. Groww's websocket behaves quite differently from Dhan's in several other ways too — buffered rather than pushed, no drop notification, no `close()` — all measured and explained in [`docs/api/GROWW_API_FEED.md`](docs/api/GROWW_API_FEED.md#websocket-behaviour-in-practice-observed). **Read that before assuming the two brokers' sockets behave alike.**

- **Groww REST starts failing with `Extra data: line 1 column 5` or `Authentication failed: The requested resource was not found`** — Groww throttles its REST and auth endpoints, and restarting the dashboard repeatedly while debugging will trip it. Neither is a socket problem; wait a few minutes.

See [`docs/`](docs/) for deeper API reference and historical design notes, [`docs/SECTOR_HEATMAP.md`](docs/SECTOR_HEATMAP.md) for the sector heatmap, and [`docs/ROADMAP.md`](docs/ROADMAP.md) for what is planned next.
