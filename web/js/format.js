// Text and number formatting: HTML escaping, the small Markdown subset the pages use, and
// printf-style number formats ("%+.2f%%", "₹ %.0f", "compact", "percent").

const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

export function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ESCAPES[ch]);
}

/** Markdown as the Streamlit pages write it: **bold**, *italic*, `code`, :green[text], :warning:. */
export function md(source) {
  let text = esc(source);
  text = text.replace(/:material\/[a-z0-9_]+:\s?/g, "").replace(/:warning:/g, "⚠️");
  const codes = [];
  text = text.replace(/`([^`]+)`/g, (_, code) => {
    codes.push(code);
    return `\u0000${codes.length - 1}\u0000`;
  });
  text = text.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  text = text.replace(/(^|[^*\w])\*([^*\s][^*]*?)\*(?![*\w])/g, "$1<em>$2</em>");
  text = text.replace(/:(green|red|gray|grey|blue|orange)\[(.*?)\](?!\w)/g, '<span class="c-$1">$2</span>');
  text = text.replace(/\n\n+/g, "<br><br>").replace(/\n/g, " ");
  return text.replace(/\u0000(\d+)\u0000/g, (_, i) => `<code>${codes[Number(i)]}</code>`);
}

function group(digits) {
  return digits.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

/** One printf-style format applied to one number: flags + and , with %d, %f and %g. */
export function sprintf(format, value) {
  const number = Number(value);
  return format.replace(/%%|%([+,]*)(?:\.(\d+))?([dfg])/g, (match, flags, precision, type) => {
    if (match === "%%") return "%";
    let body;
    if (type === "d") body = String(Math.round(Math.abs(number)));
    else if (type === "g") body = String(parseFloat(Math.abs(number).toPrecision(precision ? Number(precision) : 6)));
    else body = Math.abs(number).toFixed(precision === undefined ? 6 : Number(precision));
    if (flags.includes(",")) {
      const [whole, fraction] = body.split(".");
      body = group(whole) + (fraction === undefined ? "" : `.${fraction}`);
    }
    const sign = number < 0 ? "-" : flags.includes("+") ? "+" : "";
    return sign + body;
  });
}

const COMPACT = new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 });
const PERCENT = new Intl.NumberFormat("en", { style: "percent", maximumFractionDigits: 2 });

/** A number as a table cell or label shows it. No format = plain, floats to four decimals. */
export function formatNumber(value, format) {
  if (value === null || value === undefined || value === "") return "";
  if (typeof value !== "number") return String(value);
  if (format === "compact") return COMPACT.format(value);
  if (format === "percent") return PERCENT.format(value);
  if (format) return sprintf(format, value);
  return Number.isInteger(value) ? String(value) : String(parseFloat(value.toFixed(4)));
}

/** Create an element: el("div", {class: "x", title: "y"}, child, "text", ...). */
export function el(tag, attributes, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (name === "class") node.className = value;
    else if (name === "html") node.innerHTML = value;
    else if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else node.setAttribute(name, value === true ? "" : value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

/** The small "?" that carries a control's or a metric's help text. */
export function helpMark(text) {
  return text ? el("span", { class: "help", title: text, tabindex: "0", "aria-label": text }, "?") : null;
}
