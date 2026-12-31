// Data tables: sortable columns, formatted and shaded cells, bars, ticks, small line charts and
// (where a page asks for it) a clickable row.

import { sparkline } from "./charts.js";
import { el, formatNumber } from "./format.js";

/** Sort choice per table key, kept across redraws: {column index, direction 1 | -1}. */
const sorts = new Map();

const NUMERIC = new Set(["number", "progress"]);

function compare(a, b) {
  if (a === null || a === undefined) return b === null || b === undefined ? 0 : 1;
  if (b === null || b === undefined) return -1;
  if (typeof a === "number" && typeof b === "number") return a - b;
  if (typeof a === "boolean" && typeof b === "boolean") return Number(a) - Number(b);
  return String(a).localeCompare(String(b), undefined, { numeric: true });
}

function cell(block, column, rowIndex, columnIndex) {
  const value = block.rows[rowIndex][columnIndex];
  const position = `${rowIndex},${columnIndex}`;
  const shown = block.display ? block.display[position] : undefined;
  const style = block.styles ? block.styles[position] : undefined;
  const td = el("td", { class: NUMERIC.has(column.kind) ? "num" : null });
  if (style) td.style.cssText = style;

  if (shown !== undefined) {
    td.textContent = shown;
  } else if (column.kind === "checkbox") {
    td.textContent = value ? "✓" : "";
    td.classList.add("tick");
  } else if (column.kind === "spark") {
    const chart = sparkline(value, 110, 22);
    if (chart) td.append(chart);
  } else if (column.kind === "progress") {
    const low = column.min ?? 0;
    const high = column.max ?? 1;
    const share = typeof value === "number" ? Math.max(0, Math.min(1, (value - low) / (high - low || 1))) : 0;
    td.classList.add("progress");
    td.append(
      el("span", { class: "bar" }, el("span", { style: `width:${(share * 100).toFixed(1)}%` })),
      el("span", { class: "bar-text" }, formatNumber(value, column.format)),
    );
  } else if (column.kind === "number") {
    td.textContent = formatNumber(value, column.format);
  } else {
    td.textContent = value === null || value === undefined ? "" : String(value);
  }
  return td;
}

function fill(wrap, block, ctx) {
  const scroll = { top: wrap.scrollTop, left: wrap.scrollLeft };
  wrap.replaceChildren();
  if (!block.columns.length || !block.rows.length) {
    wrap.append(el("p", { class: "caption table-empty" }, "No rows."));
    return;
  }
  const sort = sorts.get(block.key);
  const order = block.rows.map((_, i) => i);
  if (sort && sort.column < block.columns.length) {
    order.sort((a, b) => sort.direction * compare(block.rows[a][sort.column], block.rows[b][sort.column]));
  }

  const head = el("tr");
  block.columns.forEach((column, index) => {
    const arrow = sort && sort.column === index ? (sort.direction > 0 ? " ▲" : " ▼") : "";
    head.append(
      el("th", {
        class: NUMERIC.has(column.kind) ? "num" : null,
        title: column.help || "Click to sort",
        onclick: () => {
          const current = sorts.get(block.key);
          if (!current || current.column !== index) sorts.set(block.key, { column: index, direction: 1 });
          else if (current.direction > 0) sorts.set(block.key, { column: index, direction: -1 });
          else sorts.delete(block.key);
          fill(wrap, block, ctx);
        },
      }, (column.label ?? column.name) + arrow),
    );
  });

  const select = block.select;
  const selectColumn = select ? block.columns.findIndex((c) => c.name === select.column) : -1;
  const body = el("tbody");
  for (const rowIndex of order) {
    const row = el("tr");
    block.columns.forEach((column, columnIndex) => row.append(cell(block, column, rowIndex, columnIndex)));
    if (selectColumn >= 0) {
      const value = block.rows[rowIndex][selectColumn];
      row.classList.add("selectable");
      if (value === select.value) row.classList.add("selected");
      row.addEventListener("click", () => ctx.setParam(select.param, value === select.value ? null : value));
    }
    body.append(row);
  }
  wrap.append(el("table", {}, el("thead", {}, head), body));
  wrap.scrollTop = scroll.top;
  wrap.scrollLeft = scroll.left;
}

export function createTable(block, ctx) {
  const wrap = el("div", { class: "table-wrap", style: `max-height:${block.height || 420}px` });
  fill(wrap, block, ctx);
  return wrap;
}

/** Same table, new data: keeps the sort and the scroll position. */
export function updateTable(wrap, block, ctx) {
  wrap.style.maxHeight = `${block.height || 420}px`;
  fill(wrap, block, ctx);
}
