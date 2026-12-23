"use strict";

// The secret key of this start of the server, see helper/window.py
const key = location.hash.slice(1);
const list = document.getElementById("messages");
const statusLine = document.getElementById("status");
const form = document.getElementById("form");
const question = document.getElementById("question");
const send = document.getElementById("send");
const newChat = document.getElementById("new");

let shownId = null;
let busy = false;
let timer = null;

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

function show(chat) {
  const atEnd = list.scrollHeight - list.scrollTop - list.clientHeight < 40;
  if (chat.id !== shownId) {
    list.replaceChildren();
    shownId = chat.id;
  }
  chat.messages.forEach((message, i) => {
    let element = list.children[i];
    if (!element) {
      element = document.createElement("div");
      element.className = `message ${message.role}`;
      list.append(element);
    }
    // Only as text, never as HTML: an answer must not run code here
    if (element.textContent !== message.text) element.textContent = message.text;
  });
  busy = chat.busy;
  send.disabled = busy;
  statusLine.textContent = busy ? "Working…" : "";
  if (atEnd) list.scrollTop = list.scrollHeight;
}

async function refresh() {
  try {
    show(await call("/chat"));
  } catch (error) {
    busy = false;
    send.disabled = false;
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
