"""Describe a page as JSON blocks, with an API shaped like the Streamlit calls it replaces.

A page function receives a :class:`Page`, reads its controls and adds blocks::

    def render(p: Page) -> None:
        p.title("Market breadth")
        with p.sidebar():
            span = p.segmented("Show", ["1M", "3M", "All"], "3M", key="breadth_range")
        p.plotly(figure, key="breadth_chart")

Every control returns its current value: the one the browser sent if it is still valid, else the
default. The browser draws the blocks (web/js/render.js), and when a control changes it asks for
the page again with the new values. That is Streamlit's rerun model over plain HTTP.

``raise Stop`` ends a page early, like ``st.stop()``: what was added so far is still shown.
"""

import contextlib
import datetime as dt
import html
import json
import math
from collections.abc import Callable, Sequence
from typing import Any

import pandas as pd


class Stop(Exception):
    """End the page here; everything added so far is shown."""


def jsonable(value: Any) -> Any:
    """``value`` as plain JSON: NaN and NaT become null, numpy scalars and dates become plain."""
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(k): jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [jsonable(v) for v in value]
    if value is pd.NaT:
        return None
    if isinstance(value, (pd.Timestamp, dt.datetime)):
        return value.isoformat(sep=" ", timespec="seconds")
    if isinstance(value, dt.date):
        return value.isoformat()
    if hasattr(value, "tolist"):  # numpy scalars and arrays
        return jsonable(value.tolist())
    return str(value)


def figure_json(figure) -> dict:
    """A Plotly figure as JSON, without Plotly's default template (the browser applies its own)."""
    data = json.loads(figure.to_json())
    data.get("layout", {}).pop("template", None)
    return data


# -- table columns -------------------------------------------------------------


def num(fmt: str | None = None, label: str | None = None, help: str | None = None) -> dict:
    """A number column. ``fmt`` is printf-style ("%+.2f%%", "₹ %.0f") or "compact" / "percent"."""
    return {"kind": "number", "format": fmt, "label": label, "help": help}


def text(label: str | None = None, help: str | None = None) -> dict:
    return {"kind": "text", "label": label, "help": help}


def progress(fmt: str, low: float, high: float, label: str | None = None) -> dict:
    """A number drawn as a bar between ``low`` and ``high``."""
    return {"kind": "progress", "format": fmt, "min": low, "max": high, "label": label}


def check(label: str | None = None) -> dict:
    return {"kind": "checkbox", "label": label}


def spark(help: str | None = None) -> dict:
    """A list of numbers drawn as a small line chart."""
    return {"kind": "spark", "help": help}


def when(strftime: str, label: str | None = None, help: str | None = None) -> dict:
    """A date or datetime column shown with ``strftime``; it still sorts by the real value."""
    return {"kind": "date", "strftime": strftime, "label": label, "help": help}


def _default_display(value) -> str:
    """What pandas' Styler prints for a cell that was given no format of its own."""
    if isinstance(value, float):
        return f"{value:.6f}"
    return str(value)


def table_block(data, columns: dict | None = None, *, key: str, hide_index: bool = True,
                height: int | None = None, select: dict | None = None) -> dict:
    """A DataFrame, or a pandas Styler (its cell colours and formats are kept), as a table block."""
    columns = columns or {}
    styler = data if hasattr(data, "ctx") and hasattr(data, "data") else None
    frame = styler.data if styler is not None else data
    if frame is None or len(frame.columns) == 0:
        return {"type": "table", "key": key, "columns": [], "rows": []}

    offset = 0
    shown = frame
    if not hide_index:
        offset = frame.index.nlevels
        shown = frame.reset_index()
    names = [str(c) for c in shown.columns]

    specs = []
    for position, name in enumerate(names):
        spec = dict(columns.get(name) or {})
        series = shown.iloc[:, position]
        if "kind" not in spec:
            if pd.api.types.is_bool_dtype(series):
                spec["kind"] = "checkbox"
            elif pd.api.types.is_numeric_dtype(series):
                spec["kind"] = "number"
            else:
                spec["kind"] = "text"
        spec["name"] = name
        spec["label"] = spec.get("label") or ("" if name.startswith("level_") or name == "index" else name)
        specs.append({k: v for k, v in spec.items() if v is not None})

    values = shown.to_numpy(dtype=object)
    rows = [[jsonable(cell) for cell in row] for row in values]

    display: dict[str, str] = {}
    styles: dict[str, str] = {}
    for position, spec in enumerate(specs):
        pattern = spec.pop("strftime", None)
        if pattern:
            for r, cell in enumerate(values[:, position]):
                if cell is not None and not pd.isna(cell):
                    display[f"{r},{position}"] = pd.Timestamp(cell).strftime(pattern)
    if styler is not None:
        styler._compute()
        for (r, c), rules in styler.ctx.items():
            css = "; ".join(f"{prop}: {val}" for prop, val in rules)
            if css:
                styles[f"{r},{c + offset}"] = css
        formatters = styler._display_funcs
        for r in range(len(frame)):
            for c in range(len(frame.columns)):
                if (r, c) not in formatters:
                    continue
                cell = frame.iat[r, c]
                shown_as = str(formatters[(r, c)](cell))
                # Only a format the page asked for; pandas' own default would print 1234.500000.
                if shown_as != _default_display(cell):
                    display[f"{r},{c + offset}"] = shown_as

    block = {"type": "table", "key": key, "columns": specs, "rows": rows}
    if display:
        block["display"] = display
    if styles:
        block["styles"] = styles
    if height:
        block["height"] = height
    if select:
        block["select"] = select
    return block


# -- the page ------------------------------------------------------------------


class _Slot:
    """One column or tab: ``with slot:`` sends the blocks added inside it there."""

    def __init__(self, page: "Page", blocks: list):
        self._page, self._blocks = page, blocks

    def __enter__(self):
        self._page._stack.append(self._blocks)
        return self

    def __exit__(self, *exc):
        self._page._stack.pop()
        return False


class Page:
    def __init__(self, params: dict | None = None, action: str | None = None, session: dict | None = None,
                 download: str | None = None):
        self.params: dict = dict(params or {})
        self.action = action
        self.session: dict = session if session is not None else {}
        self.wanted_download = download
        self.download_result: tuple[str, str, str] | None = None
        self.main: list = []
        self.side: list = []
        self._stack: list[list] = [self.main]
        self.refresh_seconds: float | None = None
        self.toasts: list[str] = []
        self.clear_params: list[str] | bool = False
        self.set_params: dict = {}

    # -- plumbing --

    def add(self, block: dict) -> dict:
        self._stack[-1].append(block)
        return block

    @contextlib.contextmanager
    def _inside(self, blocks: list):
        self._stack.append(blocks)
        try:
            yield
        finally:
            self._stack.pop()

    def to_json(self) -> dict:
        return {"main": self.main, "sidebar": self.side, "refresh": self.refresh_seconds,
                "toasts": self.toasts, "clear_params": self.clear_params, "set_params": self.set_params}

    # -- layout --

    def sidebar(self):
        return self._inside(self.side)

    def row(self, align: str = "stretch"):
        """Blocks side by side, wrapping (``st.container(horizontal=True)``)."""
        return self._inside(self.add({"type": "row", "align": align, "children": []})["children"])

    def card(self):
        """A bordered box (``st.container(border=True)``)."""
        return self._inside(self.add({"type": "card", "children": []})["children"])

    def expander(self, label: str, key: str, expanded: bool = False):
        block = self.add({"type": "expander", "label": label, "key": key, "expanded": expanded, "children": []})
        return self._inside(block["children"])

    def columns(self, spec: int | Sequence[float]) -> list[_Slot]:
        widths = [1] * spec if isinstance(spec, int) else list(spec)
        block = self.add({"type": "columns", "widths": widths, "children": [[] for _ in widths]})
        return [_Slot(self, blocks) for blocks in block["children"]]

    def tabs(self, labels: Sequence[str], key: str) -> list[_Slot]:
        block = self.add({"type": "tabs", "key": key, "labels": list(labels), "children": [[] for _ in labels]})
        return [_Slot(self, blocks) for blocks in block["children"]]

    # -- text --

    def title(self, value: str) -> None:
        self.add({"type": "title", "text": value})

    def header(self, value: str) -> None:
        self.add({"type": "header", "text": value})

    def subheader(self, value: str) -> None:
        self.add({"type": "subheader", "text": value})

    def heading(self, value: str) -> None:
        """A small heading (Streamlit's ``##### text``)."""
        self.add({"type": "heading", "text": value})

    def caption(self, value: str) -> None:
        self.add({"type": "caption", "text": value})

    def markdown(self, value: str) -> None:
        self.add({"type": "markdown", "text": value})

    def html(self, trusted: str) -> None:
        """Raw HTML. Escape anything that did not come from this code (``html.escape``)."""
        self.add({"type": "html", "html": trusted})

    def code(self, value: str) -> None:
        self.add({"type": "code", "text": value})

    def json(self, value, expanded: bool = True) -> None:
        self.add({"type": "json", "value": jsonable(value), "expanded": expanded})

    def divider(self) -> None:
        self.add({"type": "divider"})

    def badge(self, value: str, color: str = "gray") -> None:
        self.add({"type": "badge", "text": value, "color": color})

    def error(self, value: str) -> None:
        self.add({"type": "alert", "kind": "error", "text": value})

    def warning(self, value: str) -> None:
        self.add({"type": "alert", "kind": "warning", "text": value})

    def info(self, value: str) -> None:
        self.add({"type": "alert", "kind": "info", "text": value})

    def success(self, value: str) -> None:
        self.add({"type": "alert", "kind": "success", "text": value})

    def toast(self, value: str) -> None:
        self.toasts.append(value)

    # -- data --

    def metric(self, label: str, value, delta: str | None = None, help: str | None = None,
               spark: Sequence[float] | None = None, delta_color: str = "normal") -> None:
        self.add({"type": "metric", "label": label, "value": str(value), "delta": delta, "help": help,
                  "spark": jsonable(spark) if spark else None, "delta_color": delta_color})

    def plotly(self, figure, key: str, config: dict | None = None) -> None:
        self.add({"type": "plotly", "key": key, "figure": figure_json(figure), "config": config or {}})

    def table(self, data, columns: dict | None = None, *, key: str, hide_index: bool = True,
              height: int | None = None, select: dict | None = None) -> None:
        self.add(table_block(data, columns, key=key, hide_index=hide_index, height=height, select=select))

    def tiles(self, items: list[dict], param: str, columns: int, height: int) -> None:
        """A grid of coloured, clickable tiles. A click sets ``param`` to the tile's value."""
        self.add({"type": "tiles", "items": items, "param": param, "columns": columns, "height": height})

    def download(self, label: str, name: str, filename: str, content: Callable[[], str],
                 mime: str = "text/csv") -> None:
        """A download link. ``content`` runs only when the file is asked for."""
        if self.wanted_download == name:
            self.download_result = (filename, mime, content())
        self.add({"type": "download", "label": label, "name": name})

    def link_button(self, label: str, url: str, primary: bool = False) -> None:
        self.add({"type": "link", "label": label, "url": url, "primary": primary})

    # -- controls --

    def _control(self, key: str, kind: str, label: str, value, **extra) -> None:
        block = {"type": "control", "kind": kind, "key": key, "label": label, "value": jsonable(value)}
        block.update({k: jsonable(v) for k, v in extra.items() if v is not None})
        self.add(block)

    @staticmethod
    def _options(options, format_func) -> list[dict]:
        label = format_func or str
        return [{"value": jsonable(o), "label": str(label(o))} for o in options]

    def _choice(self, key: str, options: Sequence, default):
        """The sent value if it is one of ``options``, else ``default``."""
        sent = self.params.get(key)
        for option in options:
            if jsonable(option) == sent and type(jsonable(option)) is type(sent):
                return option
        for option in options:  # "10" in a hand-typed address still means 10
            if str(jsonable(option)) == str(sent):
                return option
        return default

    def segmented(self, label: str, options: Sequence, default, key: str, help: str | None = None,
                  format_func: Callable | None = None, hide_label: bool = False):
        options = list(options)
        value = self._choice(key, options, default)
        self._control(key, "segmented", label, value, options=self._options(options, format_func),
                      help=help, hide_label=hide_label or None)
        return value

    def radio(self, label: str, options: Sequence, key: str, default=None, help: str | None = None,
              format_func: Callable | None = None, captions: Sequence[str] | None = None,
              hide_label: bool = False):
        options = list(options)
        value = self._choice(key, options, options[0] if default is None else default)
        choices = self._options(options, format_func)
        for choice, caption in zip(choices, captions or []):
            choice["caption"] = caption
        self._control(key, "radio", label, value, options=choices, help=help, hide_label=hide_label or None)
        return value

    def select(self, label: str, options: Sequence, key: str, default=None, help: str | None = None,
               format_func: Callable | None = None):
        options = list(options)
        value = self._choice(key, options, options[0] if default is None and options else default)
        self._control(key, "select", label, value, options=self._options(options, format_func), help=help)
        return value

    def multiselect(self, label: str, options: Sequence, key: str, default: Sequence = (),
                    help: str | None = None, placeholder: str | None = None,
                    pills: bool = False) -> list:
        options = list(options)
        sent = self.params.get(key)
        value = [o for o in options if o in sent] if isinstance(sent, list) else list(default)
        self._control(key, "pills" if pills else "multiselect", label, value,
                      options=self._options(options, None), help=help, placeholder=placeholder)
        return value

    def toggle(self, label: str, value: bool, key: str, help: str | None = None) -> bool:
        sent = self.params.get(key)
        current = sent if isinstance(sent, bool) else value
        self._control(key, "toggle", label, current, help=help)
        return current

    def slider(self, label: str, low: int, high: int, value, key: str, step: int = 1,
               suffix: str = "", help: str | None = None):
        """One handle for a number, two for a ``(low, high)`` pair."""
        sent = self.params.get(key)
        clamp = lambda v: max(low, min(high, int(v)))
        if isinstance(value, tuple):
            ok = isinstance(sent, list) and len(sent) == 2 and all(isinstance(v, (int, float)) for v in sent)
            current = tuple(sorted(clamp(v) for v in sent)) if ok else value
        else:
            current = clamp(sent) if isinstance(sent, (int, float)) and not isinstance(sent, bool) else value
        self._control(key, "slider", label, current, min=low, max=high, step=step, suffix=suffix, help=help)
        return current

    def number(self, label: str, low: float, high: float | None, value: float, key: str, step: float = 1,
               help: str | None = None, integer: bool = True):
        sent = self.params.get(key)
        current = value
        if isinstance(sent, (int, float)) and not isinstance(sent, bool):
            current = max(low, sent if high is None else min(high, sent))
            current = int(current) if integer else float(current)
        self._control(key, "number", label, current, min=low, max=high, step=step, help=help)
        return current

    @staticmethod
    def _date(sent, fallback: dt.date, low: dt.date | None, high: dt.date | None) -> dt.date:
        try:
            day = dt.date.fromisoformat(sent) if isinstance(sent, str) else fallback
        except ValueError:
            day = fallback
        if (low and day < low) or (high and day > high):
            return fallback
        return day

    def date(self, label: str, value: dt.date, key: str, low: dt.date | None = None,
             high: dt.date | None = None, help: str | None = None) -> dt.date:
        current = self._date(self.params.get(key), value, low, high)
        self._control(key, "date", label, current, min=low, max=high, help=help)
        return current

    def date_range(self, label: str, value: tuple[dt.date, dt.date], key: str, low: dt.date | None = None,
                   high: dt.date | None = None) -> tuple[dt.date, dt.date]:
        sent = self.params.get(key)
        pair = sent if isinstance(sent, list) and len(sent) == 2 else [None, None]
        start = self._date(pair[0], value[0], low, high)
        end = self._date(pair[1], value[1], low, high)
        if start > end:
            start, end = end, start
        self._control(key, "date_range", label, [start, end], min=low, max=high)
        return start, end

    def text_input(self, label: str, key: str, placeholder: str | None = None, help: str | None = None,
                   password: bool = False, lazy: bool = False) -> str:
        """``lazy`` = the value travels only with a button press, never triggers a redraw itself."""
        sent = self.params.get(key)
        current = sent if isinstance(sent, str) else ""
        self._control(key, "password" if password else "text", label, "" if password else current,
                      placeholder=placeholder, help=help, lazy=lazy or None)
        return current

    def textarea(self, label: str, value: str, key: str, height: int = 200) -> str:
        """Free text sent with the next button press. ``value`` refills it whenever it changes."""
        sent = self.params.get(key)
        stamp = self.params.get(f"{key}__from")
        current = sent if isinstance(sent, str) and stamp == value else value
        self._control(key, "textarea", label, current, height=height, source=value)
        return current

    def button(self, label: str, action: str, primary: bool = False, set_params: dict | None = None) -> bool:
        """True on the request the button was pressed. ``set_params`` changes controls instead."""
        self.add({"type": "button", "label": label, "action": action, "primary": primary,
                  "set": jsonable(set_params) if set_params is not None else None})
        return self.action == action


def escape(value) -> str:
    return html.escape(str(value), quote=True)
