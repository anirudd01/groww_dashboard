# Task: put the HTML web app on Railway and test it

Handover written on 2026-11-14. Read it top to bottom before touching anything. It is written for
someone (or a model) who has not seen the work so far.

## 1. The goal and where we stand

**Goal:** the Pulse dashboards (`pulse_dashboard.py`, a Streamlit app) should also run as a plain
web app: one HTML page with separate CSS and JavaScript, same pages, same controls, same numbers.
Then that web app should run on the public Railway server and be tested there.

**Status on 2026-11-14:**

| Part | State |
|---|---|
| Web app built (all 19 pages) | Done, works on the laptop |
| Tested locally in a browser | Done (see section 4) |
| Lint (Ruff) on the new files | Clean |
| README section | Done |
| Committed to git | **No.** Everything is untracked |
| Pushed to GitHub | **No** |
| Railway deploy bundle knows about the web app | **No.** Section 6 lists the changes |
| Running on Railway | **No** |
| Tested on Railway | **No** |

So the remaining work is: commit and push (section 5), teach the deploy bundle about the new files
(section 6), deploy (section 7), test (section 8).

The Streamlit app, the existing Railway deploy and the tests were **not changed**. The only
existing file edited is `README.md` (a new section and two lines in the file tree).

## 2. Rules that must not be broken

1. **Ask the user before each of these**: committing, pushing, deploying to Railway, queueing
   anything on Railway. A yes for one is not a yes for the next.
2. **Never commit**: `.env`, anything in `data/`, the three `*.xlsx` reports in the repo root,
   `context.md`, `scripts/groww_*_insights*.py`, `scripts/journal_insights.py`,
   `docs/DHAN_GOLD_STRATEGY.md`. They are personal and were untracked before this work. Stage files
   by name; never `git add .` or `git add -A`.
3. **Never deploy from the repo root.** Always through `python deploy/railway_deploy.py`, which
   builds a clean bundle and scans it for secrets.
4. **Never use `--push-db`** for this task. The server fetches its own data now, and a push would
   overwrite it. This task is code only.
5. **The public server must not get the personal pages.** `web/pages/journal.py` and
   `web/pages/explorer.py` must be left out of the bundle (section 6), the same way their Streamlit
   versions are.
6. **Do not change how the Streamlit app works.** Do not edit files under `apps/`, `market/`,
   `ui/`, `utils/` or `pulse_dashboard.py` for this task. If something there seems to need a
   change, stop and ask.
7. **Never print or log a secret** (tokens, passwords, `.env` values).
8. Branch type is `feature` or `bugfix`, never `chore`. This repo has only `main` (no `develop`).
   Ask the user whether to commit on `main` or on a `feature/...` branch.
9. Run Ruff before saying work is done: `.venv/Scripts/python -m ruff check --output-format concise web/ deploy/`.
   Do not combine `--fix` with a narrow `--select` (see `docs/LINTING.md`).
10. The machine is Windows 11 with PowerShell 5.1 and Git Bash. Check a command works there.

## 3. What was built

### Files

| File | What it is |
|---|---|
| `pulse_dashboard.html` (repo root) | The page frame only: navbar, sidebar and main area, empty |
| `web/css/pulse.css` | The one stylesheet. Light and dark follow the browser setting |
| `web/js/boot.js` | Shows "start the server" if the HTML is opened from disk |
| `web/js/app.js` | Navbar, which page is open, control values, the fetch-and-redraw loop |
| `web/js/render.js` | Draws the JSON blocks; updates in place so live pages do not flicker |
| `web/js/controls.js` | Segmented control, radio, select, multi-select, pills, toggle, slider, number, date, text |
| `web/js/table.js` | Tables: sorting, shaded cells, bars, ticks, small line charts, row selection |
| `web/js/charts.js` | Plotly glue and the sparkline |
| `web/js/format.js` | Markdown subset, printf-style number formats, a small DOM helper |
| `web/server.py` | The data server (Starlette + uvicorn) |
| `web/builder.py` | `Page`: the API the page ports use (`p.metric`, `p.table`, `p.plotly`, `p.segmented`, ...) |
| `web/cache.py` | `ttl_cache`: stands in for `st.cache_data` / `st.cache_resource` |
| `web/common.py` | Shared loaders and guards (the web twin of `apps/fno_common.py`) |
| `web/pages/__init__.py` | The page list and navbar sections (the web twin of `pulse_dashboard.py`) |
| `web/pages/sectors.py` | Nifty 50 Sectors, Sectoral Indices, both treemaps (live, refresh every second) |
| `web/pages/fno.py` | Nifty 50 Movers, All F&O Movers, F&O Heatmap |
| `web/pages/dhan_movers.py` | Dhan Movers |
| `web/pages/insights.py` | Breadth, Overnight vs Intraday, Rotation, Gap Fills, Gap Streaks |
| `web/pages/extremes.py` | Drop from High, Rise from Low |
| `web/pages/mcx.py` | MCX Futures |
| `web/pages/journal.py` | Trade Journal. **Personal: never on the public server** |
| `web/pages/explorer.py` | Dhan API Explorer. **Personal: never on the public server** |
| `web/pages/kite_login.py` | Hidden `/kite-login` page |

No Node, no build step, no framework. Nothing is loaded from a CDN: the chart script is the
`plotly.min.js` inside the installed `plotly` Python package, served at `/vendor/plotly.min.js`.
Starlette and uvicorn are already installed because Streamlit depends on them, so
`requirements.txt` did not change.

### How it works

1. The browser loads `pulse_dashboard.html` from the server (any address, for example `/fno-heatmap`).
2. `app.js` asks `GET /api/nav` for the navbar, then `POST /api/page/<address>` with the current
   control values as JSON.
3. The server runs that page's Python function. The function calls the same `market/` and `ui/`
   code as the Streamlit page and returns a list of JSON blocks (title, metric, table, chart, control...).
4. The browser draws the blocks. When a control changes, it asks for the page again. A page can
   ask to be refreshed (`p.refresh_seconds`): 1 s on the sector boards, 30 s on MCX and Dhan
   Movers while the market is live.

Other facts worth knowing:

- Addresses are the Streamlit `url_path` values (`/nifty50-sectors`, `/fno-heatmap`, `/kite-login`, ...).
- Control values live in the address bar. Text is written plainly; anything else as `~` plus JSON
  (`?fno_hm_window=~10`).
- `POST /api/page/...` accepts only `Content-Type: application/json` (else 415), so another
  website cannot press buttons for the user.
- A cookie `pulse_sid` holds a small in-memory session (the API Explorer's last reply, the Kite
  login "unlocked" flag). It is lost on restart, which is fine.
- `PULSE_PUBLIC_MODE=1` behaves as in Streamlit: Journal and Tools are not registered and their
  modules are never imported, the provider picker is hidden, refresh buttons share a 60 s cooldown.
- The server changes directory to the repo root at start, because `market/` reads `data/market.db`
  by a relative path.

### Known differences from the Streamlit app

- Charts that used Altair (MCX candles, Dhan Movers, Trade Journal) are drawn with Plotly.
- No Material icons.
- The clicked MCX row is remembered by contract name, not row number.
- The page ports import a few helpers from `apps/sector_heatmap_dashboard.py` and
  `apps/kite_login_dashboard.py`, so Streamlit must stay installed.
- Page logic now exists twice. A change to a Streamlit page must be repeated in its port.

## 4. What was tested, and what was not

**Tested on the laptop on Saturday 2026-11-14 (market closed):**

- Every page function ran against the real `data/market.db` with no error.
- Driven in headless Edge: tile click and back, sidebar radio shared across the sector pages,
  1-second refresh, tabs (kept across redraws), expanders, table sorting, MCX row click and
  interval change, pills, toggles, sliders (one and two handles), multi-select, date inputs, CSV
  download, opening a bookmarked address, browser back, the API Explorer's Send with a hand-edited
  body, an unknown address, opening the HTML from disk. No JavaScript errors.
- Public mode, by calling the page functions directly: navbar has only Sectors, F&O, Insights and
  MCX; the journal module is not loaded; the refresh cooldown refuses a second refresh; the Kite
  page asks for the password, refuses a wrong one, accepts the right one, refuses a bad `state` code.
- Ruff passes on `web/`.

**Not tested:**

- Anything on Railway or inside the Docker image.
- Live market hours (websocket ticks, the 30 s auto-refresh on MCX and Dhan Movers).
- A real Kite login through Zerodha's site.
- The Trade Journal's "Sync now" button (it would have called the user's Dhan account).
- Public mode through a real browser (only through the page functions).
- Firefox, Safari and phone-sized screens (only Edge at 1500 px wide).
- There are **no automated tests** for `web/`. The browser test script was a throwaway and was not kept.

## 5. Step 1: commit and push (ask first)

Ask the user: commit on `main` or on a branch such as `feature/html-web-app`?

Stage exactly these, by name:

```bash
git add pulse_dashboard.html web/ README.md docs/TASK_WEB_APP_RAILWAY.md
git status --short        # check: only the files above are staged ("A " or "M ")
```

Notes:

- On 2026-11-14 `git status` showed two modified tracked files: `README.md` (this work) and
  `.gitignore` (one earlier, unrelated line; leave it for the user). Everything else listed is
  untracked. If more files show as modified by the time you read this, they are not part of this
  work: do not stage them.
- Confirm no `__pycache__` got staged (`.gitignore` already covers it).
- Show the user the staged list and the commit message, and wait for a yes before `git commit`,
  and again before `git push`.

## 6. Step 2: what the Railway bundle needs

Today the bundle (`deploy/stage_public.py`) and the container (`deploy/railway/start.sh`) know
nothing about the web app. Facts about the current setup:

- Railway project `pulse-dashboards`, service `dashboards`, public at
  `https://market-pulse-dashboard.up.railway.app`.
- The container runs Streamlit on `$PORT` and the job trigger on port 8090 (private network only).
- The database is on a volume at `/app/data`. **A Railway volume attaches to one service only**, so
  the web app cannot be a separate service: it has to run in the same container.
- The image sets `PULSE_PUBLIC_MODE=1`.
- The health check is `/_stcore/health` (Streamlit's).

### A decision the user has to make first

| Option | What visitors get | Risk | Cost |
|---|---|---|---|
| **A. Side by side (recommended for testing)**: keep Streamlit on `$PORT`, start the web server on a second port, give it a second Railway domain | Old address unchanged, new address for the web app | Low: the live site is untouched | More memory while both run (two copies of the cached data, two sets of live feeds) |
| **B. Switch over**: `start.sh` starts the web server on `$PORT` in place of Streamlit | The existing address shows the web app | Higher: any bug is public at once; health check path must change | Less memory than A |

Recommendation: do **A** now, test, and switch to **B** later if the user is happy. Ask the user;
do not pick silently. The steps below are for A.

### Changes for option A

**1. `deploy/stage_public.py`: ship the web app, without the personal pages.**

- Add `"pulse_dashboard.html"` to `COPY_FILES`.
- Add `"web"` to `COPY_DIRS`.
- Add `"web/pages/journal.py"` and `"web/pages/explorer.py"` to `EXCLUDE`.
- `copy_code` copies only `.py` files from `COPY_DIRS`. The web app also needs
  `web/css/pulse.css` and every `web/js/*.js`. Add them (for example a small `COPY_ASSET_DIRS = ["web/css", "web/js"]`
  loop that copies `.css` and `.js` files). Without this the page loads with no styles and no scripts.
- Leave the secret scan as it is; it already covers every file in the bundle.

Check the result before any deploy:

```bash
python deploy/stage_public.py <an empty folder outside the repo>
# expect: "no .env value found", and in the folder:
#   pulse_dashboard.html, web/server.py, web/css/pulse.css, web/js/app.js   -> present
#   web/pages/journal.py, web/pages/explorer.py                             -> absent
```

**2. `deploy/railway/start.sh`: start the web server next to Streamlit.** Before the final
`exec streamlit ...` line, add something like:

```sh
# The HTML version of the dashboards (web/server.py), on its own port and Railway domain.
python -m web.server --host 0.0.0.0 --port "${PULSE_WEB_PORT:-8600}" &
```

Keep Unix line endings in this file (the stage script already converts them).

**3. Three small fixes in `web/server.py` before it faces the public.** These are known gaps:

- **Hide error details in public mode.** `run_page` shows `"This page hit an error: <type>: <message>"`
  to the visitor. On the public server Streamlit is set to show no details
  (`showErrorDetails = "none"`). When `is_public()` is true, show only a plain
  "Something went wrong on this page." and keep the details in the log.
- **Trust Railway's proxy headers**, so the session cookie is marked `Secure` on HTTPS: pass
  `proxy_headers=True, forwarded_allow_ips="*"` to `uvicorn.run(...)`. Without it the server sees
  plain HTTP behind the proxy and the cookie is not marked `Secure`.
- **Optional:** a tiny `GET /healthz` route returning 200, for option B's health check later.
  (`/api/nav` already returns 200 and can serve as one.)

**4. Railway settings (the user, or with the user's go-ahead).**

- Add a second public domain to the `dashboards` service that targets port **8600**
  (Railway dashboard: service, Settings, Networking, Generate Domain, target port 8600). This
  detail is from memory of Railway's UI, not checked today; confirm it in the dashboard or with
  `railway domain --help`.
- For the hidden Kite login to work on the new domain, `https://<new domain>/kite-login` would have
  to be the redirect URL registered on developers.kite.trade. Kite allows one redirect URL per app,
  so leave it on the Streamlit domain while testing and only note this for option B.
- No new environment variable is required. `PULSE_WEB_PORT` is optional.

### If the user chooses option B instead

- In `start.sh`, replace the `exec streamlit run ...` block with
  `exec python -m web.server --host 0.0.0.0 --port "${PORT:-8600}"`.
- In `deploy/railway/railway.json`, change `healthcheckPath` from `/_stcore/health` to `/api/nav`
  (or `/healthz` if added).
- Keep `pulse_dashboard.py` and `apps/` in the bundle: the web pages import from `apps/`.
- The Kite redirect URL stays valid, because the address `/kite-login` is the same.

## 7. Step 3: deploy (ask first)

```bash
python deploy/railway_deploy.py        # code only. Never add --push-db for this task
```

It needs the Railway CLI (installed) and `RAILWAY_PULSE_PROJECT_TOKEN` in `.env` (present). It
prints `deployed: https://market-pulse-dashboard.up.railway.app` when the upload is done.

To read the server's log afterwards, `railway ssh` is usually blocked in this setup. Use Railway's
GraphQL `deploymentLogs` with `RAILWAY_API_TOKEN`, as described in `docs/TASK_DAILY_DATA_JOBS.md`.
Look for the line `Pulse dashboards: http://0.0.0.0:8600`.

If the deploy breaks the Streamlit site, redeploy the previous commit's bundle (check out the
previous commit, run the deploy script again) and tell the user.

## 8. Step 4: test

### Before deploying, on the laptop

```bash
python -m web.server --port 8611                      # leave running; stop it when done
# In PowerShell, public mode:   $env:PULSE_PUBLIC_MODE = '1'; python -m web.server --port 8611
```

Quick checks from a second terminal (Git Bash):

```bash
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8611/api/nav                 # 200
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8611/web/css/pulse.css       # 200
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8611/vendor/plotly.min.js    # 200
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8611/web/server.py           # 404 (source is not served)
curl -s -o /dev/null -w "%{http_code}\n" -X POST -d "a=1" http://127.0.0.1:8611/api/page/fno-heatmap   # 415
```

A script that runs every page function once and prints any error (save it outside the repo, run
it from the repo root with `.venv/Scripts/python`):

```python
import os, sys
sys.path.insert(0, os.getcwd())
from dotenv import load_dotenv
load_dotenv(os.path.join(os.getcwd(), ".env"), override=True)
from web import pages
from web.pages import sectors
from web.server import run_page

def walk(blocks):
    for block in blocks:
        yield block
        for child in block.get("children") or []:
            yield from walk(child if isinstance(child, list) else [child])

for slug, spec in pages.all_pages().items():
    page = run_page(spec, {}, None, {})
    errors = [b["text"] for b in walk(page.main) if b["type"] == "alert" and b["kind"] == "error"]
    print(f"{slug:20s} {'ERROR: ' + errors[0][:150] if errors else 'ok'}")
sectors.stop_all_services()
```

Note: this starts the live feeds (read-only market data) and makes a few read-only broker calls.
It never presses "Sync now" and places no orders. On a weekend the sector feed needs about 50 s
before it shows prices; until then the page says CONNECTING, which is normal.

### On Railway, on the new domain

Public-mode checklist. Each line is pass or fail:

1. `/` opens the Nifty 50 Sectors page; the navbar shows four sections: Sectors, F&O, Insights, MCX.
2. **Journal and Tools are absent from the navbar.**
3. **`/trade-journal` and `/dhan-api-explorer` show "There is no page at this address."**
   (`POST /api/page/trade-journal` returns 404.) If either page renders, stop and tell the user at once.
4. The sector page has no provider picker in the sidebar, only a caption naming the provider.
5. Sector tiles show prices within about a minute; the "Last update" time moves during market hours.
6. Clicking a tile opens its constituents; "Back to Sector Heatmap" returns.
7. Each of these opens with charts and tables and no red error box: F&O Heatmap, Nifty 50 Movers,
   All F&O Movers, Dhan Movers (all four views), Breadth, Overnight vs Intraday, Rotation, Gap Fills,
   Gap Streaks, Drop from High, Rise from Low, MCX Futures, both treemaps, Sectoral Indices.
8. A download button returns a CSV (F&O Heatmap: "Download all ranked stocks").
9. Pressing "Refresh now" on MCX twice within a minute shows the "Refreshed moments ago" toast the second time.
10. `/kite-login` shows the password box (or "disabled" if `PULSE_ADMIN_PASSWORD` is unset). Do not
    type the real password during testing unless the user asks.
11. The old Streamlit address still works exactly as before.
12. In the browser's developer tools: no errors in the console, the `pulse_sid` cookie is `HttpOnly`
    and `Secure`.
13. During market hours (09:15 to 15:30 IST, weekdays): the status reads "LIVE (Dhan websocket)",
    and MCX and Dhan Movers refresh by themselves every 30 s.
14. A forced page error shows no traceback, file path or broker message to the visitor.

Report results to the user as a table of these 14 lines with pass, fail or not checked, and say
plainly which were not checked and why.

## 9. Things to watch

- **Memory.** The user avoids services that raise the Railway bill. Option A runs two apps with two
  sets of cached data. Compare the service's memory before and after and report it.
- **Broker connections.** Dhan allows 5 websockets per client id. Each app opens one per board that
  someone is viewing. A feed nobody has viewed for 10 minutes is paused
  (`PULSE_HEATMAP_FEED_IDLE_STOP_SECONDS`). A hidden browser tab stops asking, so it goes idle too.
- **Load.** Each open sector tab asks the server once a second. There is no rate limit on
  `/api/page`. Fine for a handful of visitors; mention it if the user expects many.
- **No automated tests for `web/`.** Worth adding later: a test per page function with
  `PULSE_STATE_DB` pointing at the suite's throwaway database, as the Streamlit tests do. `tests/`
  is git-ignored in this repo for now.
- **`web/server.py` binds `127.0.0.1` by default.** On Railway it must be started with
  `--host 0.0.0.0` (already in the `start.sh` line above).

## 10. If a page needs fixing

Each port mirrors its Streamlit page almost line by line. To compare, open both side by side:

| Web port | Streamlit original |
|---|---|
| `web/pages/sectors.py` | `apps/sector_heatmap_dashboard.py` |
| `web/pages/fno.py` | `apps/fno_movers_dashboard.py`, `apps/fno_heatmap_dashboard.py` |
| `web/pages/dhan_movers.py` | `apps/dhan_movers_dashboard.py` |
| `web/pages/insights.py` | `apps/fno_breadth_dashboard.py`, `fno_session_split_dashboard.py`, `fno_rotation_dashboard.py`, `fno_gap_fills_dashboard.py`, `fno_gap_streaks_dashboard.py` |
| `web/pages/extremes.py` | `apps/drawdown_dashboard.py`, `apps/rally_dashboard.py` |
| `web/pages/mcx.py` | `apps/mcx_futures_dashboard.py` |
| `web/pages/journal.py` | `apps/dhan_journal_dashboard.py` |
| `web/pages/explorer.py` | `apps/dhan_api_explorer.py` |
| `web/pages/kite_login.py` | `apps/kite_login_dashboard.py` |
| `web/common.py` | `apps/fno_common.py` |
| `web/pages/__init__.py` | `pulse_dashboard.py` |

How Streamlit calls map onto `web/builder.py`:

| Streamlit | Web |
|---|---|
| `st.title`, `st.caption`, `st.markdown`, `st.subheader` | `p.title`, `p.caption`, `p.markdown`, `p.subheader` |
| `st.error` + `st.stop()` | `p.error(...)` then `raise Stop` |
| `with st.sidebar:` | `with p.sidebar():` |
| `st.container(horizontal=True)` | `with p.row():` |
| `st.container(border=True)` | `with p.card():` |
| `st.columns(2)`, `st.tabs([...])` | `p.columns(2)`, `p.tabs([...], key=...)` (use each with `with`) |
| `st.metric(..., border=True)` | `p.metric(label, value, delta, help=..., spark=[...])` |
| `st.plotly_chart(fig)` | `p.plotly(fig, key=...)` |
| `st.dataframe(frame_or_styler, column_config=...)` | `p.table(frame_or_styler, {col: num("%+.2f%%")}, key=...)` |
| `st.segmented_control`, `st.radio`, `st.selectbox`, `st.toggle`, `st.slider` | `p.segmented`, `p.radio`, `p.select`, `p.toggle`, `p.slider` |
| `st.button(...)` | `p.button(label, "action")`; it is true on the request the button was pressed |
| `st.download_button` | `p.download(label, name, filename, lambda: content)` |
| `@st.cache_data(ttl=...)` | `@ttl_cache(seconds)` from `web/cache.py` |
| `st.fragment(run_every=30)` | `p.refresh_seconds = 30` |
| `st.session_state[...]` | `p.session[...]` (per browser) or a control value in `p.params` |

Every control needs a unique `key`. Every table and chart needs a unique `key` too: the browser
uses it to keep sort order, zoom and open tabs across redraws.
