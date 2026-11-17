"use strict";

const contents = document.querySelector("#contents");
const navPanel = document.querySelector("#nav-panel");
const navToggle = document.querySelector("#nav-toggle");
const mobile = window.matchMedia("(max-width: 800px)");
const search = document.querySelector("#section-filter");
const groups = [...contents.querySelectorAll(".nav-group")];
const links = [...contents.querySelectorAll("a")];
const targets = links.map((link) => document.getElementById(link.hash.slice(1)));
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
  document.getElementById(link.hash.slice(1)).focus({ preventScroll: true });
});

function filterContents() {
  const words = search.value.toLowerCase().trim().split(/\s+/);
  for (const group of groups) {
    let hasMatch = false;
    const label = group.querySelector(".nav-label").textContent;
    for (const item of group.querySelectorAll("li")) {
      const text = `${label} ${item.textContent}`.toLowerCase();
      const matches = words.every((word) => text.includes(word));
      item.hidden = !matches;
      hasMatch ||= matches;
    }
    group.hidden = !hasMatch;
  }
  document.querySelector("#nav-empty").hidden = groups.some((group) => !group.hidden);
}

search.addEventListener("input", filterContents);
search.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && search.value) {
    event.preventDefault();
    search.value = "";
    filterContents();
  }
});

function openLinkedExample() {
  const example = document.getElementById(window.location.hash.slice(1));
  if (example?.matches("details.example")) example.open = true;
}

window.addEventListener("hashchange", openLinkedExample);
openLinkedExample();

let activeLink;
let scrollFrame;
function updateActiveSection() {
  scrollFrame = undefined;
  let current = 0;
  for (let index = 1; index < targets.length; index += 1) {
    if (targets[index].getBoundingClientRect().top > 100) break;
    current = index;
  }
  if (links[current] !== activeLink) {
    activeLink?.removeAttribute("aria-current");
    activeLink = links[current];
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
