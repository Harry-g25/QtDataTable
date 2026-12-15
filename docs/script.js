"use strict";

const contents = document.querySelector("#contents");
const navPanel = document.querySelector("#nav-panel");
const navToggle = document.querySelector("#nav-toggle");
const mobile = window.matchMedia("(max-width: 800px)");
const search = document.querySelector("#section-filter");
const groups = [...contents.querySelectorAll(".nav-group:not(#symbol-results)")];
const results = document.querySelector("#symbol-results");
const symbols = [...document.querySelectorAll("[data-symbol]")];
const links = [...contents.querySelectorAll("a")];
const targets = links.map((link) => document.getElementById(link.hash.slice(1)));
const chapters = links.filter((link) => !link.classList.contains("sub-link"));
const backTop = document.querySelector(".back-top");
const feedback = document.querySelector("#copy-feedback");

function showContents(open) {
  navPanel.hidden = !open;
  navToggle.setAttribute("aria-expanded", String(open));
}

navToggle.hidden = false;
search.closest(".nav-filter").hidden = false;
showContents(!mobile.matches);
mobile.addEventListener("change", () => showContents(!mobile.matches));
navToggle.addEventListener("click", () => showContents(navPanel.hidden));
contents.addEventListener("click", (event) => {
  const link = event.target.closest("a");
  if (!link || !mobile.matches || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) {
    return;
  }
  showContents(false);
  const target = document.getElementById(link.hash.slice(1));
  revealTarget(target);
  target.focus({ preventScroll: true });
});

// Index each heading and the text below it once, including API names in tables.
const searchable = new Map();
for (const [index, link] of links.entries()) {
  const target = targets[index];
  const parts = [link.textContent];
  if (target.id !== "top") {
    let next = target.nextElementSibling;
    while (next && !next.matches("h2, h3, h4")) {
      parts.push(next.textContent);
      next = next.nextElementSibling;
    }
  }
  searchable.set(link, parts.join(" ").toLowerCase());
}

const demo = document.querySelector("#demo");
const controls = document.querySelector(".demo-controls");
controls.hidden = false;
for (const button of controls.querySelectorAll("button")) {
  button.addEventListener("click", () => {
    demo.src = "assets/" + button.dataset.demo;
    for (const other of controls.querySelectorAll("button")) {
      other.setAttribute("aria-pressed", String(other === button));
    }
  });
}

function renderSymbols(query) {
  const list = results.querySelector("ul");
  list.replaceChildren();
  const term = query.replace(/\(\)$/, "");
  if (term.length >= 2) {
    const matches = symbols.filter((node) => node.dataset.symbol.toLowerCase().includes(term));
    const rank = (node) => {
      const name = node.dataset.symbol.toLowerCase();
      const member = name.split(".").at(-1);
      return name === term ? 0 : member === term ? 1 : member.startsWith(term) ? 2 : 3;
    };
    matches.sort((a, b) => rank(a) - rank(b));
    for (const node of matches.slice(0, 10)) {
      const item = document.createElement("li");
      const link = document.createElement("a");
      link.href = "#" + node.id;
      link.textContent = node.dataset.symbol;
      item.append(link);
      list.append(item);
    }
  }
  results.hidden = !list.childElementCount;
}

function filterContents() {
  const query = search.value.toLowerCase().trim();
  const words = query.split(/\s+/);
  renderSymbols(query);
  for (const group of groups) {
    let hasMatch = false;
    const label = group.querySelector(".nav-label").textContent;
    for (const item of group.querySelectorAll("li")) {
      const text = label.toLowerCase() + " " + searchable.get(item.querySelector("a"));
      const matches = query ? words.every((word) => text.includes(word)) : !item.classList.contains("sub-item");
      item.hidden = !matches;
      hasMatch ||= matches;
    }
    group.hidden = !hasMatch;
  }
  document.querySelector("#nav-empty").hidden = !results.hidden || groups.some((group) => !group.hidden);
  if (mobile.matches) contents.scrollTop = 0;
  else if (query) contents.closest(".sidebar").scrollTop = 0;
}

filterContents();
search.addEventListener("input", filterContents);
document.addEventListener("keydown", (event) => {
  if (event.key === "/" && !event.metaKey && !event.ctrlKey && event.target !== search) {
    event.preventDefault();
    showContents(true);
    search.focus();
    search.select();
  }
});
search.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && search.value) {
    contents.querySelector(".nav-group:not([hidden]) li:not([hidden]) a")?.click();
  }
  if (event.key === "Escape" && search.value) {
    event.preventDefault();
    search.value = "";
    filterContents();
  }
});

function revealTarget(target) {
  const details = target?.closest("details");
  if (details) details.open = true;
}

function openLinkedEntry() {
  const target = document.getElementById(window.location.hash.slice(1));
  if (!target?.closest("details")) return;
  revealTarget(target);
  target.scrollIntoView({ behavior: "instant" });
}

window.addEventListener("hashchange", openLinkedEntry);
document.addEventListener("click", (event) => {
  const link = event.target.closest('a[href^="#"]');
  if (link) revealTarget(document.getElementById(link.hash.slice(1)));
});
openLinkedEntry();

let activeLink;
let scrollFrame;
function updateActiveSection() {
  scrollFrame = undefined;
  let current = 0;
  for (let index = 1; index < chapters.length; index += 1) {
    if (document.getElementById(chapters[index].hash.slice(1)).getBoundingClientRect().top > 100) break;
    current = index;
  }
  if (chapters[current] !== activeLink) {
    activeLink?.removeAttribute("aria-current");
    activeLink = chapters[current];
    activeLink.setAttribute("aria-current", "location");
  }
  backTop.hidden = window.scrollY < 650;
}

function scheduleUpdate() {
  scrollFrame ??= requestAnimationFrame(updateActiveSection);
}

window.addEventListener("scroll", scheduleUpdate, { passive: true });
window.addEventListener("resize", scheduleUpdate);
window.addEventListener("load", scheduleUpdate);
scheduleUpdate();

function selectCode(code) {
  const range = document.createRange();
  range.selectNodeContents(code);
  const selection = window.getSelection();
  selection.removeAllRanges();
  selection.addRange(range);
}

async function copyCode(code) {
  try {
    await navigator.clipboard.writeText(code.textContent);
    return true;
  } catch {
    // Local or restricted previews can still support copying selected text.
    selectCode(code);
    try {
      if (!document.execCommand("copy")) return false;
      window.getSelection().removeAllRanges();
      return true;
    } catch {
      return false;
    }
  }
}

for (const card of document.querySelectorAll(".code-card")) {
  const code = card.querySelector("pre code");
  const button = document.createElement("button");
  button.type = "button";
  button.className = "copy-button";
  button.textContent = "Copy";
  button.setAttribute("aria-label", "Copy code");
  card.querySelector(".code-header").append(button);

  let resetLabel;
  button.addEventListener("click", async () => {
    const copied = await copyCode(code);
    button.textContent = copied ? "Copied" : "Selected";
    feedback.textContent = copied ? "Code copied." : "Code selected. Use your device’s copy command.";
    window.clearTimeout(resetLabel);
    resetLabel = window.setTimeout(() => {
      button.textContent = "Copy";
      feedback.textContent = "";
    }, 2000);
  });
}
