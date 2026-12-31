// The input controls: the web counterparts of Streamlit's segmented control, radio, selectbox,
// multiselect, pills, toggle, slider, number, date and text inputs.
//
// A control never changes the page itself. It tells the app its new value (ctx.setParam) and the
// app asks the server for the page again. "Lazy" controls (password, text area) only hand their
// value over for the next button press (ctx.setLazy).

import { el, helpMark } from "./format.js";

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

function labelRow(block) {
  if (block.hide_label) return null;
  return el("div", { class: "control-label" }, block.label, helpMark(block.help));
}

function segmented(block, ctx) {
  const buttons = block.options.map((option) =>
    el("button", {
      type: "button",
      class: same(option.value, block.value) ? "on" : null,
      "aria-pressed": same(option.value, block.value) ? "true" : "false",
      onclick: () => ctx.setParam(block.key, option.value),
    }, option.label));
  return el("div", { class: "segmented", role: "group", "aria-label": block.label }, buttons);
}

function pills(block, ctx) {
  const chosen = block.value || [];
  const buttons = block.options.map((option) => {
    const on = chosen.includes(option.value);
    return el("button", {
      type: "button",
      class: on ? "on" : null,
      "aria-pressed": on ? "true" : "false",
      onclick: () => ctx.setParam(block.key, on ? chosen.filter((v) => v !== option.value) : [...chosen, option.value]),
    }, option.label);
  });
  return el("div", { class: "pills", role: "group", "aria-label": block.label }, buttons);
}

function radio(block, ctx) {
  const name = `radio-${block.key}`;
  return el("div", { class: "radio", role: "radiogroup", "aria-label": block.label },
    block.options.map((option) =>
      el("label", {},
        el("input", {
          type: "radio", name, checked: same(option.value, block.value),
          onchange: () => ctx.setParam(block.key, option.value),
        }),
        el("span", {}, option.label, option.caption ? el("small", {}, option.caption) : null))));
}

function select(block, ctx) {
  const node = el("select", {
    "aria-label": block.label,
    onchange: (event) => ctx.setParam(block.key, block.options[Number(event.target.value)].value),
  }, block.options.map((option, index) =>
    el("option", { value: index, selected: same(option.value, block.value) }, option.label)));
  return node;
}

function multiselect(block, ctx) {
  const chosen = block.value || [];
  const chips = chosen.map((value) =>
    el("span", { class: "chip" }, String(value),
      el("button", {
        type: "button", "aria-label": `Remove ${value}`,
        onclick: () => ctx.setParam(block.key, chosen.filter((v) => v !== value)),
      }, "×")));
  const rest = block.options.filter((option) => !chosen.includes(option.value));
  const adder = el("select", {
    "aria-label": block.label,
    onchange: (event) => {
      if (event.target.value !== "") ctx.setParam(block.key, [...chosen, rest[Number(event.target.value)].value]);
    },
  },
    el("option", { value: "" }, chosen.length ? "Add ..." : block.placeholder || "Choose ..."),
    rest.map((option, index) => el("option", { value: index }, option.label)));
  const clear = chosen.length
    ? el("button", { type: "button", class: "link", onclick: () => ctx.setParam(block.key, []) }, "Clear")
    : null;
  return el("div", { class: "multi" }, el("div", { class: "chips" }, chips), el("div", { class: "multi-add" }, adder, clear));
}

function toggle(block, ctx) {
  return el("label", { class: "toggle" },
    el("input", { type: "checkbox", checked: Boolean(block.value), onchange: (e) => ctx.setParam(block.key, e.target.checked) }),
    el("span", { class: "switch" }),
    el("span", {}, block.label, helpMark(block.help)));
}

function slider(block, ctx) {
  const suffix = block.suffix || "";
  const attrs = { type: "range", min: block.min, max: block.max, step: block.step || 1, "aria-label": block.label };
  const readout = el("span", { class: "slider-value" });
  if (!Array.isArray(block.value)) {
    const input = el("input", { ...attrs, value: block.value });
    const show = () => { readout.textContent = `${input.value}${suffix}`; };
    input.addEventListener("input", show);
    input.addEventListener("change", () => ctx.setParam(block.key, Number(input.value)));
    show();
    return el("div", { class: "slider" }, input, readout);
  }
  const low = el("input", { ...attrs, value: block.value[0], class: "low" });
  const high = el("input", { ...attrs, value: block.value[1], class: "high" });
  const pair = () => [Number(low.value), Number(high.value)].sort((a, b) => a - b);
  const show = () => {
    const [a, b] = pair();
    readout.textContent = `${a}${suffix} to ${b}${suffix}`;
  };
  for (const input of [low, high]) {
    input.addEventListener("input", show);
    input.addEventListener("change", () => ctx.setParam(block.key, pair()));
  }
  show();
  return el("div", { class: "slider" }, el("div", { class: "range-pair" }, low, high), readout);
}

function number(block, ctx) {
  return el("input", {
    type: "number", value: block.value, min: block.min, max: block.max, step: block.step || 1,
    "aria-label": block.label,
    onchange: (event) => {
      const value = Number(event.target.value);
      if (event.target.value !== "" && Number.isFinite(value)) ctx.setParam(block.key, value);
    },
  });
}

function date(block, ctx) {
  return el("input", {
    type: "date", value: block.value, min: block.min, max: block.max, "aria-label": block.label,
    onchange: (event) => { if (event.target.value) ctx.setParam(block.key, event.target.value); },
  });
}

function dateRange(block, ctx) {
  const start = el("input", { type: "date", value: block.value[0], min: block.min, max: block.max, "aria-label": `${block.label}: from` });
  const end = el("input", { type: "date", value: block.value[1], min: block.min, max: block.max, "aria-label": `${block.label}: to` });
  const send = () => { if (start.value && end.value) ctx.setParam(block.key, [start.value, end.value]); };
  start.addEventListener("change", send);
  end.addEventListener("change", send);
  return el("div", { class: "date-range" }, start, el("span", {}, "to"), end);
}

function textInput(block, ctx) {
  const password = block.kind === "password";
  const input = el("input", {
    type: password ? "password" : "text", value: block.value || "", placeholder: block.placeholder,
    "aria-label": block.label, autocomplete: password ? "current-password" : "off",
  });
  if (block.lazy) {
    ctx.setLazy(block.key, input.value);
    input.addEventListener("input", () => ctx.setLazy(block.key, input.value));
    input.addEventListener("keydown", (event) => { if (event.key === "Enter") ctx.pressDefault(input); });
  } else {
    input.addEventListener("change", () => ctx.setParam(block.key, input.value));
  }
  return input;
}

function textarea(block, ctx) {
  const area = el("textarea", { style: `height:${block.height || 200}px`, spellcheck: "false", "aria-label": block.label });
  area.value = block.value || "";
  // Sent with the next button press, together with the text it started from, so the server can
  // tell a hand edit of this body from a stale edit of an earlier one.
  ctx.setLazy(block.key, area.value);
  ctx.setLazy(`${block.key}__from`, block.source);
  area.addEventListener("input", () => ctx.setLazy(block.key, area.value));
  return area;
}

const KINDS = {
  segmented, pills, radio, select, multiselect, toggle, slider, number, date,
  date_range: dateRange, text: textInput, password: textInput, textarea,
};

export function createControl(block, ctx) {
  const build = KINDS[block.kind];
  const body = build ? build(block, ctx) : el("span", {}, `Unknown control: ${block.kind}`);
  const wrap = el("div", { class: `control control-${block.kind}` });
  if (block.kind !== "toggle") wrap.append(labelRow(block) || "");
  wrap.append(body);
  return wrap;
}
