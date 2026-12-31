// Plotly glue and the small inline line chart (sparkline) used by metrics and table cells.

function cssVar(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

/** Page colours for every chart. A figure's own settings still win over these. */
function themeTemplate() {
  const text = cssVar("--text");
  const grid = cssVar("--grid");
  const axis = { gridcolor: grid, zerolinecolor: grid, linecolor: grid, automargin: true };
  return {
    layout: {
      paper_bgcolor: "rgba(0,0,0,0)",
      plot_bgcolor: "rgba(0,0,0,0)",
      font: { color: text, family: cssVar("--font"), size: 13 },
      xaxis: axis,
      yaxis: axis,
      colorway: ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#7b61c4"],
      hoverlabel: { font: { family: cssVar("--font") } },
      legend: { bgcolor: "rgba(0,0,0,0)" },
    },
  };
}

/** Draw or update one chart. The same element is reused, so a refresh does not flicker. */
export function drawPlot(node, block) {
  if (!window.Plotly) {
    node.textContent = "The chart library did not load.";
    return;
  }
  const figure = block.figure || {};
  const layout = { ...(figure.layout || {}) };
  layout.template = themeTemplate();
  layout.autosize = true;
  delete layout.width;
  // Keeps zoom and legend choices across the automatic refreshes of the live pages.
  layout.uirevision = block.key;
  const config = { responsive: true, displaylogo: false, ...(block.config || {}) };
  window.Plotly.react(node, figure.data || [], layout, config);
}

/** Charts drawn while hidden (a closed tab or expander) need their width measured again. */
export function resizePlots(container) {
  if (!window.Plotly) return;
  for (const node of container.querySelectorAll(".js-plotly-plot")) {
    if (node.offsetParent !== null) window.Plotly.Plots.resize(node);
  }
}

/** Redraw every chart, for a light/dark switch. */
export function restylePlots() {
  if (!window.Plotly) return;
  for (const node of document.querySelectorAll(".js-plotly-plot")) {
    window.Plotly.relayout(node, { template: themeTemplate() });
  }
}

/** A list of numbers as a small SVG line. Returns an SVG element, or null with under two points. */
export function sparkline(values, width = 90, height = 24) {
  const points = (values || []).filter((v) => typeof v === "number");
  if (points.length < 2) return null;
  const low = Math.min(...points);
  const high = Math.max(...points);
  const span = high - low || 1;
  const step = (width - 2) / (points.length - 1);
  const path = points
    .map((v, i) => `${i ? "L" : "M"}${(1 + i * step).toFixed(1)},${(height - 2 - ((v - low) / span) * (height - 4)).toFixed(1)}`)
    .join(" ");
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.setAttribute("width", width);
  svg.setAttribute("height", height);
  svg.setAttribute("class", `spark ${points[points.length - 1] >= points[0] ? "up" : "down"}`);
  const line = document.createElementNS("http://www.w3.org/2000/svg", "path");
  line.setAttribute("d", path);
  svg.append(line);
  return svg;
}
