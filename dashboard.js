// The dashboard's buttons, in place. Start, Stop and Screenshots on a project card don't reload the
// page: the button shows a spinner while the server works, then the card is swapped for its new
// state, so the page stays where it is. Without this script every button still works, by
// reloading the page.

const POLL = 700;                                    // ms between checks of a card's state
const WAIT = { start: 90000, stop: 20000, shoot: 0 }; // how long to wait for each to finish
const LABEL = { start: "Starting…", stop: "Stopping…", shoot: "Taking screenshots…" };
// When each is finished, by the card's state: on (running), busy (starting) or off
const DONE = { start: (s) => s !== "busy", stop: (s) => s === "off", shoot: () => true };

const live = document.getElementById("live-status");  // read out by screen readers
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function fetchCard(slug) {
  const r = await fetch(`/card/${slug}`, { cache: "no-store" });
  if (!r.ok) throw new Error(`card ${r.status}`);
  return r.json();
}

function cardName(card) {
  const title = card.querySelector(".card-title");
  return (title.querySelector("a") || title).firstChild.textContent.trim();
}

function spinner(label) {
  return `<span class="spinner" aria-hidden="true"></span> ${label}`;
}

function showBusy(card, form, kind) {
  card.setAttribute("aria-busy", "true");
  form.classList.add("is-working");
  const button = form.querySelector("button");
  button.setAttribute("aria-disabled", "true");
  button.innerHTML = spinner(LABEL[kind]);
  if (kind !== "shoot") {
    const state = card.querySelector(".project-state");
    state.dataset.state = "busy";
    state.innerHTML = `<span class="glyph" aria-hidden="true">◐</span> ${LABEL[kind]}`;
  }
  live.textContent = `${cardName(card)}: ${LABEL[kind]}`;
}

function swapIn(card, data, refocus) {
  const t = document.createElement("template");
  t.innerHTML = data.html.trim();
  const fresh = t.content.firstElementChild;
  // An open Screenshots accordion stays open in the new card
  if (card.querySelector(".shots-acc")?.open) {
    const acc = fresh.querySelector(".shots-acc");
    if (acc) acc.open = true;
  }
  card.replaceWith(fresh);
  if (refocus) fresh.querySelector(refocus)?.focus();
  const count = document.getElementById("projects");
  if (count) count.textContent = `${data.running} of ${data.total} running`;
  // Screenshot all shows while something is running; Start all, while something isn't
  const shootAll = document.querySelector(".head-actions form.shoot");
  if (shootAll) shootAll.hidden = data.running === 0;
  const startAll = document.querySelector(".head-actions form.start-all");
  if (startAll && !startAll.dataset.sent) startAll.hidden = data.running === data.total;
  live.textContent = `${cardName(fresh)}: ${fresh.querySelector(".project-state").textContent.trim()}`;
  return fresh;
}

// Check a card until kind is finished (or the wait is up), then show it as it is now
async function settle(card, kind, refocus) {
  const slug = card.id.replace(/^project-/, "");
  const deadline = Date.now() + WAIT[kind];
  let data = await fetchCard(slug);
  while (!DONE[kind](data.state) && Date.now() < deadline) {
    await sleep(POLL);
    data = await fetchCard(slug);
  }
  return swapIn(document.getElementById(card.id) || card, data, refocus);
}

// Press a card's Start, Stop or Screenshots button in place: spinner, request, then follow the card
async function run(card, form) {
  if (card.getAttribute("aria-busy") === "true") return;
  const kind = form.matches(".shoot") ? "shoot" : form.dataset.action;
  const hadFocus = card.contains(document.activeElement);
  showBusy(card, form, kind);
  const r = await fetch(form.action, { method: "POST", headers: { "X-Localhosts-Fetch": "1" } });
  if (!r.ok) throw new Error(`${kind} ${r.status}`);
  await settle(card, kind, hadFocus ? (kind === "shoot" ? "form.shoot button" : "form.toggle button") : null);
}

// Start all: press Start on every stopped card at once, so each shows its own spinner
async function startAll(form) {
  if (form.dataset.sent) return;
  form.dataset.sent = "1";
  const button = form.querySelector("button");
  const label = button.innerHTML;
  button.setAttribute("aria-disabled", "true");
  button.innerHTML = spinner("Starting all…");
  const starts = [...document.querySelectorAll('.project form.toggle[data-action="start"]')]
    .map((f) => run(f.closest(".project"), f));
  live.textContent = `Starting ${starts.length} project${starts.length === 1 ? "" : "s"}`;
  await Promise.allSettled(starts);
  delete form.dataset.sent;
  button.removeAttribute("aria-disabled");
  button.innerHTML = label;
  const count = document.getElementById("projects")?.textContent.match(/(\d+) of (\d+)/);
  form.hidden = Boolean(count && count[1] === count[2]);
}

document.addEventListener("submit", async (e) => {
  const form = e.target;
  if (form.matches("form[data-confirm]")) {
    if (!confirm(form.dataset.confirm)) e.preventDefault();
    return;
  }
  if (form.matches(".start-all")) {
    e.preventDefault();
    return startAll(form).catch(() => location.reload());
  }
  const card = form.closest(".project");
  if (!card) {
    // Screenshot all: the page reloads when they're taken, so just say it's working
    if (form.matches(".shoot")) {
      if (form.dataset.sent) return e.preventDefault();
      form.dataset.sent = "1";
      form.querySelector("button").innerHTML = spinner(LABEL.shoot);
    }
    return;
  }
  if (!form.matches(".toggle, .shoot")) return;     // Open folder: the server answers 204 already
  e.preventDefault();
  try {
    await run(card, form);
  } catch {
    location.reload();                               // show whatever the server has now
  }
});

// A project that was starting when the page loaded (started in another tab, say): follow it too
for (const state of document.querySelectorAll('.project-state[data-state="busy"]')) {
  const card = state.closest(".project");
  card.setAttribute("aria-busy", "true");
  settle(card, "start", null).catch(() => {});
}
