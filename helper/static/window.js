"use strict";

// The secret key of this start of the server, see helper/window.py. It is kept
// for a reload of this window only
let key = sessionStorage.getItem("key") ?? "";
const folder = document.getElementById("folder");
const chatName = document.getElementById("chat-name");
const newName = document.getElementById("new-name");
const list = document.getElementById("messages");
const statusLine = document.getElementById("status");
const form = document.getElementById("form");
const question = document.getElementById("question");
const send = document.getElementById("send");
const stop = document.getElementById("stop");
const newChat = document.getElementById("new");
const saveNote = document.getElementById("save-note");
const openNotes = document.getElementById("open-notes");
const openChats = document.getElementById("open-chats");

let shownId = null;
let shown = [];
let problem = ""; // of the last click, until the next one works
let busy = false;
let saved = false; // whether the chats are saved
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

const RISKS = {
  file: "Changes or reads a file",
  careful: "Look carefully",
  danger: "Can do lasting damage",
};

// Claude wants to use a tool. Everything it wants to do is shown, only as text
function showQuestion(element, message) {
  const title = document.createElement("strong");
  title.textContent = `Claude wants to use: ${message.tool}`;
  const details = document.createElement("pre");
  details.textContent = message.text;
  element.replaceChildren(title, details);
  const risk = message.risk; // chats saved earlier have none
  if (risk) {
    const label = document.createElement("p");
    label.className = "risk";
    label.textContent = `${RISKS[risk.level]}: ${risk.reason}`;
    title.after(label);
    element.classList.add(risk.level);
  }
  if (message.state !== "open") {
    const state = document.createElement("span");
    state.className = "state";
    state.textContent = message.state;
    element.append(state);
    return;
  }
  element.classList.add("open");
  const buttons = [["Allow", true], ["Refuse", false]];
  // A quick click on the usual place must not allow something dangerous
  if (risk?.level === "danger") buttons.reverse();
  for (const [label, allow] of buttons) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    button.addEventListener("click", () => act("/answer", { id: message.id, allow }));
    element.append(button);
  }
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
    shown = [];
    shownId = chat.id;
  }
  chat.messages.forEach((message, i) => {
    let element = list.children[i];
    if (!element) {
      element = document.createElement("div");
      list.append(element);
    }
    const now = JSON.stringify(message);
    if (shown[i] === now) return;
    shown[i] = now;
    element.className = `message ${message.role}`;
    if (message.role === "question") showQuestion(element, message);
    else if (message.role === "helper") element.innerHTML = markdown.render(message.text);
    else element.textContent = message.text;
  });
  setBusy(chat.busy);
  chatName.textContent = chat.title;
  document.title = `${chat.title} – AI helper`;
  folder.textContent = chat.folder.split("/").pop() || chat.folder;
  folder.title = chat.folder;
  openNotes.hidden = saveNote.hidden = !chat.notes; // the locked helper has none
  saved = chat.saved;
  openChats.hidden = !saved;
  saveNote.disabled = busy || !chat.messages.length;
  const waiting = chat.messages.some((message) => message.state === "open");
  statusLine.textContent = problem || (waiting ? "Waiting for your answer" : busy ? "Working…" : "");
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
  // Also without a question: Claude can go on by itself, e.g. when another
  // session has replied
  timer = setTimeout(refresh, busy ? 250 : 2000);
}

// A click or a question: true if it worked
async function act(path, body) {
  try {
    await call(path, body);
    problem = "";
  } catch (error) {
    problem = error.message;
  }
  await refresh();
  return !problem;
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const text = question.value;
  if (send.disabled || !text.trim()) return;
  send.disabled = true;
  if (!(await act("/ask", { question: text }))) return; // the question stays in the box
  question.value = "";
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
  await act("/stop", {});
  question.focus();
});

// Before another chat is shown: false if the user wants to stay
function mayLeaveChat() {
  if (!list.children.length) return true;
  if (!saved) return confirm("The questions and answers of this chat will be lost. Go on?");
  return !busy || confirm("Claude is still working in this chat. Stop it and go on?");
}

newChat.addEventListener("click", async () => {
  if (!mayLeaveChat()) return;
  await act("/new", {});
  question.focus();
});

saveNote.addEventListener("click", async () => {
  saveNote.disabled = true;
  await act("/ask", { question: "Save the result of this chat as a note." });
  list.scrollTop = list.scrollHeight;
});

// The name of the chat: Enter or a click elsewhere saves it, Escape does not
function editName(edit) {
  chatName.hidden = edit;
  newName.hidden = !edit;
}

chatName.addEventListener("click", () => {
  newName.value = chatName.textContent;
  editName(true);
  newName.select();
});

async function saveName() {
  if (newName.hidden) return; // Enter and Escape hide it, which also ends the focus
  editName(false);
  if (newName.value !== chatName.textContent) await act("/rename", { name: newName.value });
}

newName.addEventListener("blur", saveName);
newName.addEventListener("keydown", (event) => {
  if (event.isComposing || !["Enter", "Escape"].includes(event.key)) return;
  if (event.key === "Enter") saveName();
  else editName(false);
  question.focus();
});

// The address holds a ticket that works once; it is changed for the key
async function start() {
  const ticket = location.hash.slice(1);
  if (ticket) {
    history.replaceState(null, "", "/");
    try {
      key = (await call("/login", { ticket })).key;
      sessionStorage.setItem("key", key);
    } catch (error) {
      problem = error.message;
    }
  }
  refresh();
}

start();
