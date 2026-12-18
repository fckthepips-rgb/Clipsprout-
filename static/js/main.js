"use strict";

const $ = (selector) => document.querySelector(selector);
const RECENT_KEY = "clipsprout.recent";
const MAX_RECENT = 8;

/* ---------- helpers ---------- */

// Builds elements with textContent only, so text from TikTok or visitors is never run as HTML.
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  node.append(...children.filter(Boolean));
  return node;
}

async function api(path, { method = "GET", body } = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 45000);
  let response;
  let data = null;
  try {
    response = await fetch(path, {
      method,
      signal: controller.signal,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
    if (response.status !== 204) data = await response.json().catch(() => null);
  } catch (error) {
    throw new Error(error.name === "AbortError"
      ? "The server took too long to answer. Please try again."
      : "Could not reach the server. Check your connection and try again.");
  } finally {
    clearTimeout(timer);
  }
  if (!response.ok || (response.status !== 204 && data === null)) {
    const failure = new Error(data?.error?.message || `The request failed (status ${response.status}).`);
    failure.field = data?.error?.field;
    failure.status = response.status;
    throw failure;
  }
  return data;
}

function toast(message, type = "success") {
  const note = el("div", { class: `toast ${type}`, role: type === "error" ? "alert" : "status", text: message });
  $("#toasts").append(note);
  setTimeout(() => note.remove(), 4500);
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    // Plain http on a local network has no clipboard API.
    const area = el("textarea", { class: "visually-hidden" });
    area.value = text;
    document.body.append(area);
    area.select();
    const copied = document.execCommand("copy");
    area.remove();
    if (!copied) {
      toast("Copy is blocked here. Press and hold the text to copy it.", "error");
      return;
    }
  }
  toast("Copied.");
}

function setMessage(input, message, ok = false) {
  const target = document.getElementById(input.getAttribute("aria-describedby"));
  target.textContent = message;
  target.classList.toggle("ok", ok);
  if (message && !ok) input.setAttribute("aria-invalid", "true");
  else input.removeAttribute("aria-invalid");
}

/* ---------- navigation ---------- */

const menuButton = $("#menu-button");
const navLinks = $("#nav-links");

function setMenu(open) {
  navLinks.classList.toggle("open", open);
  menuButton.setAttribute("aria-expanded", String(open));
}
menuButton.addEventListener("click", () => setMenu(!navLinks.classList.contains("open")));
navLinks.addEventListener("click", (event) => { if (event.target.closest("a")) setMenu(false); });
document.addEventListener("keydown", (event) => { if (event.key === "Escape") setMenu(false); });

/* ---------- video form ---------- */

const form = $("#video-form");
const urlInput = $("#url");
const serviceSelect = $("#service");
const topicInput = $("#topic");
const toneSelect = $("#tone");
const captionInput = $("#caption");
const submitButton = $("#submit-button");
const formFields = { url: urlInput, topic: topicInput, caption: captionInput };
let checkTimer;

serviceSelect.setAttribute("aria-describedby", "service-message");
toneSelect.setAttribute("aria-describedby", "tone-message");
formFields.service = serviceSelect;
formFields.tone = toneSelect;

const needsTopic = () => serviceSelect.selectedOptions[0].dataset.needsTopic === "yes";

function updateTopicHint() {
  $("#topic-hint").textContent = needsTopic() ? "(required for this service)" : "(optional)";
  setMessage(topicInput, "");
}
serviceSelect.addEventListener("change", updateTopicHint);
updateTopicHint();

for (const button of document.querySelectorAll("[data-service]")) {
  button.addEventListener("click", () => {
    serviceSelect.value = button.dataset.service;
    updateTopicHint();
    $("#submit").scrollIntoView();
    urlInput.focus({ preventScroll: true });
    toast(`Selected: ${serviceSelect.selectedOptions[0].textContent}`);
  });
}

// Live link check. The server decides what counts as valid.
async function checkLink() {
  const value = urlInput.value.trim();
  if (!value) return setMessage(urlInput, "");
  try {
    await api("/api/validate", { method: "POST", body: { url: value } });
    if (urlInput.value.trim() === value) {
      setMessage(urlInput, "Link format looks good. The video itself is checked when you submit.", true);
    }
  } catch (error) {
    if (urlInput.value.trim() === value) setMessage(urlInput, error.message);
  }
}
urlInput.addEventListener("input", () => {
  clearTimeout(checkTimer);
  setMessage(urlInput, "");
  checkTimer = setTimeout(checkLink, 600);
});
topicInput.addEventListener("input", () => setMessage(topicInput, ""));

function showWorking() {
  $("#status-current").replaceChildren(
    el("p", { class: "status-line" },
      el("span", { class: "spinner", "aria-hidden": "true" }),
      el("span", { text: "Waiting for the server to process your link…" })),
  );
}

function showFailure(message) {
  $("#status-current").replaceChildren(el("p", { class: "alert", text: `Not processed: ${message}` }));
}

function showSteps(record) {
  const labels = { done: "Done", skipped: "Skipped", unavailable: "Unavailable" };
  const list = el("ul", { class: "steps" }, ...record.steps.map((step) =>
    el("li", {},
      el("span", { class: `tag-outcome ${step.outcome}`, text: labels[step.outcome] || step.outcome }),
      el("strong", { text: `${step.name}. ` }),
      el("span", { text: step.detail }))));

  $("#status-current").replaceChildren(
    el("p", { class: "status-line", text: record.video.details
      ? "Completed" : "Completed without video details" }),
    el("p", { class: "muted", text: `Request ID: ${record.id}` }),
    el("button", { type: "button", class: "button outline small", text: "Copy ID",
      onclick: () => copyText(record.id) }),
    list,
  );
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearTimeout(checkTimer);
  Object.values(formFields).forEach((input) => setMessage(input, ""));

  const body = {
    url: urlInput.value.trim(),
    service: serviceSelect.value,
    topic: topicInput.value.trim(),
    tone: toneSelect.value,
    caption: captionInput.value.trim(),
  };
  let firstBad = null;
  if (!body.url) {
    setMessage(urlInput, "Paste a TikTok video link.");
    firstBad = urlInput;
  }
  if (needsTopic() && !body.topic) {
    setMessage(topicInput, "Tell us what the video is about. This service needs a topic.");
    firstBad = firstBad || topicInput;
  }
  if (firstBad) {
    firstBad.focus();
    toast("Please fix the highlighted fields.", "error");
    return;
  }

  submitButton.disabled = true;
  submitButton.textContent = "Processing…";
  showWorking();
  try {
    const record = await api("/api/submissions", { method: "POST", body });
    showSteps(record);
    renderResults(record);
    remember(record);
    toast(record.video.details ? "Your results are ready."
      : "Ideas are ready, but TikTok details were unavailable.");
    $("#results").scrollIntoView();
  } catch (error) {
    showFailure(error.message);
    const input = formFields[error.field];
    if (input) {
      if (input === captionInput) $("#caption-details").open = true;
      setMessage(input, error.message);
      input.focus();
    }
    toast(error.message, "error");
  } finally {
    submitButton.disabled = false;
    submitButton.textContent = "Get free ideas";
  }
});

/* ---------- results ---------- */

function card(title, ...children) {
  return el("div", { class: "card" }, el("h3", { text: title }), ...children);
}

function copyList(title, items, note) {
  return card(title,
    note && el("p", { class: "muted", text: note }),
    ...items.map((text) => el("div", { class: "copy-item" },
      el("p", { text }),
      el("button", { type: "button", class: "button outline small", text: "Copy",
        onclick: () => copyText(text) }))));
}

function videoCard(record) {
  const { url, details } = record.video;
  const info = el("div", {},
    el("p", {}, el("strong", { text: record.service_label })),
    el("p", {}, el("a", { href: url, target: "_blank", rel: "noopener noreferrer", text: record.submitted_url })));
  const head = el("div", { class: "video-head" });

  if (details) {
    if (details.thumbnail_url) {
      const image = el("img", { alt: "Video thumbnail", referrerpolicy: "no-referrer", width: "90" });
      image.addEventListener("error", () => image.remove()); // TikTok thumbnail links expire
      image.src = details.thumbnail_url;
      head.append(image);
    }
    info.append(el("p", {},
      el("span", { text: "By " }),
      details.author_url
        ? el("a", { href: details.author_url, target: "_blank", rel: "noopener noreferrer",
          text: details.author_name || "this creator" })
        : el("span", { text: details.author_name || "unknown creator" })));
  }
  head.append(info);

  return card("Your video",
    head,
    !details && el("p", { class: "warning",
      text: "TikTok details were unavailable, so this video was not checked. The ideas use only what you typed." }),
    record.caption_used && el("p", { class: "muted",
      text: record.caption_source === "you" ? "Caption you pasted:" : "Caption returned by TikTok:" }),
    record.caption_used && el("p", { class: "quote", text: record.caption_used }));
}

function renderResults(record) {
  const s = record.sections;
  const blocks = [videoCard(record)];

  if (s.checks) {
    blocks.push(card(`Caption check: ${s.checks.passed} of ${s.checks.total} passed`,
      el("p", { class: "muted", text: "General writing guidelines, not a prediction of views." }),
      el("ul", { class: "check-list" }, ...s.checks.items.map((item) =>
        el("li", { class: item.passed ? "passed" : "failed" },
          el("span", { class: "mark", "aria-hidden": "true", text: item.passed ? "✓" : "!" }),
          el("span", { class: "visually-hidden", text: item.passed ? "Passed: " : "Needs work: " }),
          el("span", { text: item.label }),
          item.fix && el("small", { text: item.fix }))))));
  } else if (record.service === "analysis" || record.service === "optimization") {
    blocks.push(card("Caption check",
      el("p", { class: "muted", text: "No caption was available. Paste your caption in the form and submit again." })));
  }
  if (s.rewrite) blocks.push(copyList("Suggested full caption", [s.rewrite], "Edit it so it matches your video."));
  if (s.hooks) blocks.push(copyList("Opening hooks", s.hooks, "Use one as on-screen text in the first 3 seconds."));
  if (s.captions) blocks.push(copyList("Caption ideas", s.captions, "Template drafts based on your topic."));
  if (s.descriptions) blocks.push(copyList("Description ideas", s.descriptions, "Only keep what is true for your video."));
  if (s.hashtags) {
    const all = s.hashtags.recommended.join(" ");
    blocks.push(copyList("Recommended hashtags", [all],
      "Not ranked by popularity. Search each on TikTok to check it fits."));
    if (s.hashtags.alternates.length) {
      blocks.push(copyList("Other hashtags to swap in", s.hashtags.alternates));
    }
  }
  if (s.video_tips) {
    blocks.push(card("Filming and posting tips",
      el("ul", { class: "tip-list" }, ...s.video_tips.map((tip) => el("li", { text: tip })))));
  }

  blocks.push(el("div", { class: "actions" },
    el("button", { type: "button", class: "button primary", text: "Start another video", onclick: startAgain }),
    el("button", { type: "button", class: "button outline", text: "Delete this request",
      onclick: () => removeRequest(record.id) })));

  const body = $("#results-body");
  body.dataset.id = record.id;
  body.replaceChildren(...blocks);
}

function clearResults() {
  const body = $("#results-body");
  delete body.dataset.id;
  body.replaceChildren(el("div", { class: "card" },
    el("p", { class: "muted", text: "Your results will appear here." })));
  $("#status-current").replaceChildren(
    el("p", { class: "muted", text: "Nothing is being processed. Submit a video link to start." }));
}

function startAgain() {
  form.reset();
  Object.values(formFields).forEach((input) => setMessage(input, ""));
  updateTopicHint();
  clearResults();
  $("#submit").scrollIntoView();
  urlInput.focus({ preventScroll: true });
}

/* ---------- saved requests ---------- */

let memoryRecent = []; // used when the browser blocks storage

function readRecent() {
  try {
    const saved = JSON.parse(localStorage.getItem(RECENT_KEY) || "[]");
    return Array.isArray(saved) ? saved.filter((item) => item && typeof item.id === "string") : [];
  } catch {
    return memoryRecent;
  }
}

function writeRecent(items) {
  memoryRecent = items;
  try {
    localStorage.setItem(RECENT_KEY, JSON.stringify(items));
  } catch { /* keep the in-memory copy */ }
  renderRecent();
}

function remember(record) {
  const entry = { id: record.id, label: record.service_label, url: record.submitted_url, at: record.created_at };
  const items = readRecent();
  if (items.some((item) => item.id === record.id)) return; // viewing again keeps the order
  writeRecent([entry, ...items].slice(0, MAX_RECENT));
}

const forget = (id) => writeRecent(readRecent().filter((item) => item.id !== id));

function renderRecent() {
  const items = readRecent();
  $("#recent-empty").hidden = items.length > 0;
  $("#recent-list").replaceChildren(...items.map((item) => el("li", {},
    el("div", { class: "recent-text" },
      el("strong", { text: item.label }),
      el("small", { text: item.url }),
      el("small", { text: new Date(item.at).toLocaleString() })),
    el("div", { class: "actions" },
      el("button", { type: "button", class: "button outline small", text: "View",
        onclick: () => openRequest(item.id) }),
      el("button", { type: "button", class: "button outline small", text: "Delete",
        onclick: () => removeRequest(item.id) })))));
}

async function openRequest(id) {
  const message = $("#lookup-message");
  message.textContent = "";
  try {
    const record = await api(`/api/submissions/${encodeURIComponent(id)}`);
    showSteps(record);
    renderResults(record);
    remember(record);
    $("#results").scrollIntoView();
    toast("Saved request opened.");
  } catch (error) {
    message.textContent = error.message;
    if (error.status === 404) forget(id);
    toast(error.message, "error");
  }
}

async function removeRequest(id) {
  if (!window.confirm("Delete this request and its results?")) return;
  try {
    await api(`/api/submissions/${encodeURIComponent(id)}`, { method: "DELETE" });
  } catch (error) {
    if (error.status !== 404) return toast(error.message, "error");
  }
  forget(id);
  if ($("#results-body").dataset.id === id) clearResults();
  toast("Request deleted.");
}

$("#lookup-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const id = $("#lookup-id").value.trim();
  if (!/^[A-Za-z0-9_-]{8,32}$/.test(id)) {
    $("#lookup-message").textContent = "Enter the request ID shown after you submit a video.";
    return;
  }
  openRequest(id);
});

renderRecent();

/* ---------- contact form ---------- */

const contactForm = $("#contact-form");
const contactFields = {
  name: $("#contact-name"),
  email: $("#contact-email"),
  message: $("#contact-message"),
};

contactForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const body = { website: $("#contact-website").value };
  for (const [name, input] of Object.entries(contactFields)) {
    body[name] = input.value.trim();
    setMessage(input, "");
  }

  const problems = [];
  if (body.name.length < 2) problems.push(["name", "Enter your name (at least 2 characters)."]);
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/.test(body.email)) problems.push(["email", "Enter a valid email address."]);
  if (body.message.length < 10) problems.push(["message", "Write at least 10 characters."]);
  if (problems.length) {
    problems.forEach(([name, text]) => setMessage(contactFields[name], text));
    contactFields[problems[0][0]].focus();
    return;
  }

  const button = contactForm.querySelector("button");
  button.disabled = true;
  button.textContent = "Sending…";
  try {
    await api("/api/contact", { method: "POST", body });
    contactForm.reset();
    toast("Your message was saved for the site owner.");
  } catch (error) {
    if (contactFields[error.field]) setMessage(contactFields[error.field], error.message);
    toast(error.message, "error");
  } finally {
    button.disabled = false;
    button.textContent = "Send message";
  }
});
