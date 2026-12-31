// Turns the server's JSON blocks into the page.
//
// reconcile() compares the new blocks with the ones on screen, position by position, and touches
// only what changed. So on the live pages (redrawn every second) an unchanged table keeps its
// scroll position, a chart updates in place, and open expanders and chosen tabs stay as they were.

import { drawPlot, resizePlots, sparkline } from "./charts.js";
import { createControl } from "./controls.js";
import { el, helpMark, md } from "./format.js";
import { createTable, updateTable } from "./table.js";

/** Which tab is showing and which expanders are open, by block key, across redraws. */
const activeTabs = new Map();
const openExpanders = new Map();

function signature(block) {
  if (block.__signature === undefined) {
    Object.defineProperty(block, "__signature", { value: JSON.stringify(block), enumerable: false });
  }
  return block.__signature;
}

function container(className, children, ctx) {
  const node = el("div", { class: className });
  reconcile(node, [], children, ctx);
  return node;
}

function metric(block) {
  const delta = block.delta
    ? el("div", {
        class: `metric-delta ${block.delta_color === "off" ? "off" : block.delta.trim().startsWith("-") ? "down" : "up"}`,
      }, `${block.delta.trim().startsWith("-") ? "↓" : "↑"} ${block.delta}`)
    : null;
  return el("div", { class: "metric" },
    el("div", { class: "metric-label" }, block.label, helpMark(block.help)),
    el("div", { class: "metric-row" },
      el("div", {}, el("div", { class: "metric-value", title: block.value }, block.value), delta),
      block.spark ? sparkline(block.spark, 96, 40) : null));
}

function tile(item, block, ctx) {
  const node = el("button", { type: "button", class: "tile", onclick: () => ctx.setParam(block.param, node.dataset.value) },
    el("strong", {}), el("span", { class: "tile-change" }), el("span", { class: "tile-detail" }));
  paintTile(node, item);
  return node;
}

function paintTile(node, item) {
  node.dataset.value = item.value;
  node.title = item.tooltip || "";
  node.style.background = item.background;
  node.style.color = item.color;
  node.children[0].textContent = item.name;
  node.children[1].textContent = item.change;
  node.children[2].textContent = item.detail || "";
}

function tiles(block, ctx) {
  return el("div", {
    class: "tiles",
    style: `grid-template-columns:repeat(${block.columns},minmax(0,1fr));--tile-height:${block.height}px`,
  }, block.items.map((item) => tile(item, block, ctx)));
}

function tabs(block, ctx) {
  const node = el("div", { class: "tabs" });
  const bar = el("div", { class: "tab-bar", role: "tablist" });
  const panels = el("div", { class: "tab-panels" });
  const show = (index) => {
    activeTabs.set(block.key, index);
    Array.from(bar.children).forEach((button, i) => {
      button.classList.toggle("on", i === index);
      button.setAttribute("aria-selected", i === index ? "true" : "false");
    });
    Array.from(panels.children).forEach((panel, i) => { panel.hidden = i !== index; });
    resizePlots(panels);
  };
  block.labels.forEach((label, index) => {
    bar.append(el("button", { type: "button", role: "tab", onclick: () => show(index) }, label));
    panels.append(container("tab-panel", block.children[index], ctx));
  });
  node.append(bar, panels);
  show(Math.min(activeTabs.get(block.key) || 0, block.labels.length - 1));
  return node;
}

function expander(block, ctx) {
  const open = openExpanders.has(block.key) ? openExpanders.get(block.key) : block.expanded;
  const body = container("expander-body", block.children, ctx);
  const node = el("details", { class: "expander", open }, el("summary", {}, block.label), body);
  node.addEventListener("toggle", () => {
    openExpanders.set(block.key, node.open);
    if (node.open) resizePlots(body);
  });
  return node;
}

function jsonView(block) {
  return el("pre", { class: "json" }, JSON.stringify(block.value, null, 2));
}

function button(block, ctx) {
  return el("button", {
    type: "button",
    class: `btn${block.primary ? " primary" : ""}`,
    "data-action": block.action,
    onclick: () => (block.set ? ctx.setParams(block.set) : ctx.action(block.action)),
  }, block.label);
}

const CREATE = {
  title: (b) => el("h1", {}, b.text),
  header: (b) => el("h2", {}, b.text),
  subheader: (b) => el("h3", { html: md(b.text) }),
  heading: (b) => el("h5", {}, b.text),
  caption: (b) => el("p", { class: "caption", html: md(b.text) }),
  markdown: (b) => el("p", { class: "markdown", html: md(b.text) }),
  html: (b) => el("div", { html: b.html }),
  code: (b) => el("pre", { class: "code" }, b.text),
  json: jsonView,
  divider: () => el("hr", {}),
  badge: (b) => el("span", { class: `badge badge-${b.color}` }, b.text),
  alert: (b) => el("div", { class: `alert alert-${b.kind}`, role: b.kind === "error" ? "alert" : "status", html: md(b.text) }),
  metric,
  row: (b, ctx) => container(`row align-${b.align}`, b.children, ctx),
  card: (b, ctx) => container("card", b.children, ctx),
  columns: (b, ctx) => el("div", {
    class: "columns",
    style: `grid-template-columns:${b.widths.map((w) => `minmax(0,${w}fr)`).join(" ")}`,
  }, b.children.map((children) => container("column", children, ctx))),
  tabs,
  expander,
  plotly: (b) => {
    const node = el("div", { class: "plot" });
    // Drawn once the element is on the page, so Plotly can measure its width.
    requestAnimationFrame(() => drawPlot(node, b));
    return node;
  },
  table: createTable,
  tiles,
  control: createControl,
  button,
  download: (b, ctx) => el("a", { class: "btn", href: ctx.downloadUrl(b.name), download: "" }, b.label),
  link: (b) => el("a", { class: `btn${b.primary ? " primary" : ""}`, href: b.url, target: "_blank", rel: "noopener" }, b.label),
};

/** In-place updates, for blocks that can take new data without being rebuilt. True = handled. */
const UPDATE = {
  row: (node, old, block, ctx) => {
    if (old.align !== block.align) return false;
    reconcile(node, old.children, block.children, ctx);
    return true;
  },
  card: (node, old, block, ctx) => {
    reconcile(node, old.children, block.children, ctx);
    return true;
  },
  columns: (node, old, block, ctx) => {
    if (JSON.stringify(old.widths) !== JSON.stringify(block.widths)) return false;
    block.children.forEach((children, i) => reconcile(node.children[i], old.children[i], children, ctx));
    return true;
  },
  tabs: (node, old, block, ctx) => {
    if (old.key !== block.key || old.labels.length !== block.labels.length) return false;
    const [bar, panels] = node.children;
    block.labels.forEach((label, i) => {
      bar.children[i].textContent = label;
      reconcile(panels.children[i], old.children[i], block.children[i], ctx);
    });
    return true;
  },
  expander: (node, old, block, ctx) => {
    if (old.key !== block.key) return false;
    node.children[0].textContent = block.label;
    reconcile(node.children[1], old.children, block.children, ctx);
    return true;
  },
  plotly: (node, old, block) => {
    if (old.key !== block.key) return false;
    drawPlot(node, block);
    return true;
  },
  table: (node, old, block, ctx) => {
    if (old.key !== block.key) return false;
    updateTable(node, block, ctx);
    return true;
  },
  tiles: (node, old, block) => {
    if (old.param !== block.param || old.columns !== block.columns || old.items.length !== block.items.length) {
      return false;
    }
    block.items.forEach((item, i) => paintTile(node.children[i], item));
    return true;
  },
};

function create(block, ctx) {
  const build = CREATE[block.type];
  return build ? build(block, ctx) : el("div", { class: "caption" }, `Unknown block: ${block.type}`);
}

/** Make ``parent``'s children show ``blocks``, given that they currently show ``previous``. */
export function reconcile(parent, previous, blocks, ctx) {
  const before = previous || [];
  const nodes = Array.from(parent.children);
  blocks.forEach((block, index) => {
    const old = before[index];
    const node = nodes[index];
    if (node && old && signature(old) === signature(block)) return;
    if (node && old && old.type === block.type && UPDATE[block.type] && UPDATE[block.type](node, old, block, ctx)) {
      return;
    }
    const fresh = create(block, ctx);
    if (node) {
      release(node);
      parent.replaceChild(fresh, node);
    } else {
      parent.append(fresh);
    }
  });
  for (let index = nodes.length - 1; index >= blocks.length; index -= 1) {
    release(nodes[index]);
    nodes[index].remove();
  }
}

/** Let Plotly free the charts inside a node that is about to leave the page. */
function release(node) {
  if (!window.Plotly) return;
  const plots = node.matches(".js-plotly-plot") ? [node] : node.querySelectorAll(".js-plotly-plot");
  for (const plot of plots) window.Plotly.purge(plot);
}
