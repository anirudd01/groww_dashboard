// The app: the navbar, which page is showing, the control values, and the loop that asks the
// server for the page again whenever a control changes or a live page is due a refresh.

import { restylePlots } from "./charts.js";
import { el } from "./format.js";
import { reconcile } from "./render.js";

const APP_NAME = "Pulse Tester";
const RETRY_SECONDS = 5;

const state = {
  nav: null,
  pages: new Map(), // slug -> {slug, label, title, shared}
  slug: null,
  params: {}, // this page's control values, as the user set them
  lazy: {}, // values that only travel with a button press (password, request body)
  saved: new Map(), // slug -> params, so a page is as you left it when you come back
  shared: {}, // values several pages share (the sector boards' provider and tile order)
  shown: { main: [], sidebar: [] }, // the blocks on screen
  request: 0, // counts requests, so a slow old reply never overwrites a newer one
  busy: false,
  timer: null,
};

const dom = {
  navbar: document.getElementById("navbar"),
  sidebar: document.getElementById("sidebar"),
  sidebarBody: document.getElementById("sidebar-body"),
  main: document.getElementById("main"),
  progress: document.getElementById("progress"),
  toasts: document.getElementById("toasts"),
  layout: document.getElementById("layout"),
};

// -- address bar ---------------------------------------------------------------
// Control values live in the query string, so a view can be bookmarked or shared. Text is written
// as it is; anything else (numbers, switches, lists) as "~" followed by JSON.

function encodeValue(value) {
  return typeof value === "string" && !value.startsWith("~") ? value : `~${JSON.stringify(value)}`;
}

function decodeValue(text) {
  if (!text.startsWith("~")) return text;
  try {
    return JSON.parse(text.slice(1));
  } catch {
    return text;
  }
}

function paramsFromAddress() {
  const params = {};
  for (const [key, value] of new URLSearchParams(window.location.search)) params[key] = decodeValue(value);
  return params;
}

function address(slug, params) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) query.set(key, encodeValue(value));
  const text = query.toString();
  return `/${slug}${text ? `?${text}` : ""}`;
}

function slugFromAddress() {
  const slug = decodeURIComponent(window.location.pathname.replace(/^\/+|\/+$/g, ""));
  return slug || state.nav.default;
}

// -- navbar --------------------------------------------------------------------

function drawNavbar() {
  dom.navbar.replaceChildren(
    ...state.nav.sections.map((section) =>
      el("div", { class: "nav-row" },
        el("span", { class: "nav-section" }, section.label),
        el("nav", { class: "nav-links", "aria-label": section.label },
          section.pages.map((page) =>
            el("a", {
              href: `/${page.slug}`,
              "data-slug": page.slug,
              onclick: (event) => {
                if (event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return;
                event.preventDefault();
                navigate(page.slug);
              },
            }, page.label))))),
  );
}

function markActiveLink() {
  for (const link of dom.navbar.querySelectorAll("a")) {
    const on = link.dataset.slug === state.slug;
    link.classList.toggle("on", on);
    if (on) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
}

// -- pages ---------------------------------------------------------------------

function sharedKeys(slug) {
  return state.pages.get(slug)?.shared || [];
}

function openPage(slug, params) {
  clearTimeout(state.timer);
  state.slug = slug;
  state.params = { ...params };
  for (const key of sharedKeys(slug)) {
    if (key in state.params) state.shared[key] = state.params[key];
    else if (key in state.shared) state.params[key] = state.shared[key];
  }
  state.lazy = {};
  state.shown = { main: [], sidebar: [] };
  dom.main.replaceChildren(el("p", { class: "caption" }, "Loading ..."));
  dom.sidebarBody.replaceChildren();
  markActiveLink();
  window.scrollTo(0, 0);
  load({ user: true });
}

function navigate(slug) {
  if (slug === state.slug) return;
  state.saved.set(state.slug, state.params);
  const params = state.saved.get(slug) || {};
  openPage(slug, params);
  window.history.pushState(null, "", address(slug, state.params));
}

function setParams(changes) {
  for (const [key, value] of Object.entries(changes)) {
    if (value === null || value === undefined) delete state.params[key];
    else state.params[key] = value;
    if (sharedKeys(state.slug).includes(key)) {
      if (value === null || value === undefined) delete state.shared[key];
      else state.shared[key] = value;
    }
  }
  window.history.replaceState(null, "", address(state.slug, state.params));
  load({ user: true });
}

const ctx = {
  setParam: (key, value) => setParams({ [key]: value }),
  setParams,
  action: (name) => load({ user: true, action: name }),
  setLazy: (key, value) => { state.lazy[key] = value; },
  downloadUrl: (name) =>
    `/api/download/${encodeURIComponent(state.slug)}?name=${encodeURIComponent(name)}` +
    `&params=${encodeURIComponent(JSON.stringify(state.params))}`,
  /** Enter in a password box presses the primary button next to it. */
  pressDefault: (input) => {
    const scope = input.closest(".card, .row") || dom.main;
    scope.querySelector(".btn.primary")?.click();
  },
};

function toast(message) {
  const node = el("div", { class: "toast", role: "status" }, message);
  dom.toasts.append(node);
  setTimeout(() => node.remove(), 6000);
}

function draw(page) {
  if (page.clear_params === true) state.params = {};
  else for (const key of page.clear_params || []) delete state.params[key];
  Object.assign(state.params, page.set_params || {});
  if (page.clear_params || Object.keys(page.set_params || {}).length) {
    window.history.replaceState(null, "", address(state.slug, state.params));
  }

  if (!state.shown.main.length) dom.main.replaceChildren();
  reconcile(dom.main, state.shown.main, page.main, ctx);
  reconcile(dom.sidebarBody, state.shown.sidebar, page.sidebar, ctx);
  state.shown = { main: page.main, sidebar: page.sidebar };
  dom.layout.classList.toggle("no-sidebar", page.sidebar.length === 0);
  document.title = `${page.title} · ${APP_NAME}`;
  for (const message of page.toasts || []) toast(message);
}

function schedule(seconds) {
  clearTimeout(state.timer);
  if (!seconds) return;
  state.timer = setTimeout(() => {
    // A hidden tab stops asking, so a board nobody is looking at lets its live feed go idle.
    if (document.hidden) schedule(seconds);
    else load({});
  }, seconds * 1000);
}

function problem(message) {
  const old = dom.main.querySelector(":scope > .alert-connection");
  const note = el("div", { class: "alert alert-error alert-connection", role: "alert" }, message);
  if (old) old.replaceWith(note);
  else dom.main.prepend(note);
}

async function load({ user = false, action = null }) {
  // An automatic refresh waits its turn; something the user did always goes through.
  if (state.busy && !user) return;
  clearTimeout(state.timer);
  const request = ++state.request;
  const slug = state.slug;
  state.busy = true;
  if (user) dom.progress.classList.add("on");
  const params = action ? { ...state.params, ...state.lazy } : state.params;
  let page = null;
  let failure = null;
  try {
    const reply = await fetch(`/api/page/${encodeURIComponent(slug)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ params, action }),
    });
    if (reply.status === 404) failure = "There is no page at this address.";
    else if (!reply.ok) failure = `The server answered with an error (${reply.status}).`;
    else page = await reply.json();
  } catch {
    failure = `The data server is not answering. Is 'python -m web.server' still running? Trying again every ${RETRY_SECONDS} s.`;
  }
  if (request !== state.request || slug !== state.slug) return; // a newer request took over
  state.busy = false;
  dom.progress.classList.remove("on");
  if (page) {
    // The connection note is not one of the page's blocks, so it goes before they are compared.
    dom.main.querySelector(":scope > .alert-connection")?.remove();
    draw(page);
    schedule(page.refresh);
  } else {
    // Keep what is on screen; the note sits above it and is removed before the next draw.
    if (!state.shown.main.length) dom.main.replaceChildren();
    problem(failure);
    if (!failure.startsWith("There is no page")) schedule(RETRY_SECONDS);
  }
}

// -- start ---------------------------------------------------------------------

function wireSidebarToggle() {
  const key = "pulse-sidebar-hidden";
  let hidden = false;
  try {
    hidden = window.localStorage.getItem(key) === "1";
  } catch {
    // Private windows may refuse storage; the panel then just starts open.
  }
  dom.layout.classList.toggle("sidebar-hidden", hidden);
  document.getElementById("sidebar-toggle").addEventListener("click", () => {
    const now = dom.layout.classList.toggle("sidebar-hidden");
    try {
      window.localStorage.setItem(key, now ? "1" : "0");
    } catch {
      // See above.
    }
    window.dispatchEvent(new Event("resize")); // charts take the freed width
  });
}

async function start() {
  if (window.location.protocol === "file:") return; // boot.js shows what to do
  wireSidebarToggle();
  try {
    const reply = await fetch("/api/nav");
    state.nav = await reply.json();
  } catch {
    dom.main.replaceChildren(el("div", { class: "alert alert-error", role: "alert" },
      "The data server is not answering. Start it with 'python -m web.server' and reload."));
    return;
  }
  for (const page of [...state.nav.sections.flatMap((section) => section.pages), ...state.nav.hidden]) {
    state.pages.set(page.slug, page);
  }
  drawNavbar();
  openPage(slugFromAddress(), paramsFromAddress());
  window.addEventListener("popstate", () => openPage(slugFromAddress(), paramsFromAddress()));
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", restylePlots);
}

start();
