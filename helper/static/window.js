"use strict";

// The secret key of this start of the server, see helper/window.py
const key = location.hash.slice(1);
const list = document.getElementById("messages");
const statusLine = document.getElementById("status");
const form = document.getElementById("form");
const question = document.getElementById("question");
const send = document.getElementById("send");
const stop = document.getElementById("stop");
const newChat = document.getElementById("new");

let shownId = null;
let shownTexts = [];
let busy = false;
let timer = null;

// HTML in an answer stays text (html: false), and images are off: loading one
// from the web could send data out
const markdown = markdownit({ html: false, linkify: true }).disable("image");
markdown.linkify.set({ fuzzyLink: false, fuzzyEmail: false }); // "strict.py" is no website
markdown.renderer.rules.link_open = (tokens, i, options, env, self) => {
  tokens[i].attrSet("target", "_blank");
  tokens[i].attrSet("rel", "noopener noreferrer");
  return self.renderToken(tokens, i, options);
};
// The rules of the page forbid style="text-align:right": use a class instead
for (const cell of ["th_open", "td_open"]) {
  markdown.renderer.rules[cell] = (tokens, i, options, env, self) => {
    const align = /text-align:\s*(\w+)/.exec(tokens[i].attrGet("style") ?? "");
    tokens[i].attrs = align ? [["class", align[1]]] : null;
    return self.renderToken(tokens, i, options);
  };
}

async function call(path, body) {
  const options = { headers: { "X-Key": key } };
  if (body) {
    options.method = "POST";
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("The helper does not answer. Start it again in the terminal.");
  }
  if (response.status === 403) {
    throw new Error("This window belongs to an earlier start. Close it and use the new one.");
  }
  if (!response.ok) throw new Error(`That did not work (error ${response.status}).`);
  return response.json();
}

function setBusy(value) {
  busy = value;
  send.disabled = busy;
  send.hidden = busy;
  stop.hidden = !busy;
}

function show(chat) {
  const atEnd = list.scrollHeight - list.scrollTop - list.clientHeight < 40;
  if (chat.id !== shownId) {
    list.replaceChildren();
    shownTexts = [];
    shownId = chat.id;
  }
  chat.messages.forEach((message, i) => {
    let element = list.children[i];
    if (!element) {
      element = document.createElement("div");
      element.className = `message ${message.role}`;
      list.append(element);
    }
    if (shownTexts[i] === message.text) return;
    shownTexts[i] = message.text;
    if (message.role === "helper") element.innerHTML = markdown.render(message.text);
    else element.textContent = message.text;
  });
  setBusy(chat.busy);
  statusLine.textContent = busy ? "Working…" : "";
  if (atEnd) list.scrollTop = list.scrollHeight;
}

async function refresh() {
  try {
    show(await call("/chat"));
  } catch (error) {
    setBusy(false);
    statusLine.textContent = error.message;
  }
  clearTimeout(timer);
  if (busy) timer = setTimeout(refresh, 250);
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const text = question.value;
  if (send.disabled || !text.trim()) return;
  send.disabled = true;
  try {
    await call("/ask", { question: text });
  } catch (error) {
    send.disabled = false;
    statusLine.textContent = error.message;
    return; // the question stays in the box
  }
  question.value = "";
  await refresh();
  list.scrollTop = list.scrollHeight;
});

question.addEventListener("keydown", (event) => {
  // isComposing: Enter that only ends an accent or a character
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    form.requestSubmit();
  }
});

stop.addEventListener("click", async () => {
  try {
    await call("/stop", {});
  } catch (error) {
    statusLine.textContent = error.message;
  }
  question.focus();
});

newChat.addEventListener("click", async () => {
  if (list.children.length && !confirm("Start a new chat? This one is not saved.")) return;
  try {
    await call("/new", {});
  } catch (error) {
    statusLine.textContent = error.message;
    return;
  }
  await refresh();
  question.focus();
});

// Another window may have gone on with the chat
window.addEventListener("focus", refresh);
refresh();
