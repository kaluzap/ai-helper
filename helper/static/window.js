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
const images = document.getElementById("images");
const send = document.getElementById("send");
const stop = document.getElementById("stop");
const newChat = document.getElementById("new");
const saveNote = document.getElementById("save-note");
const openNotes = document.getElementById("open-notes");
const openChats = document.getElementById("open-chats");
const quit = document.getElementById("quit");
const viewer = document.getElementById("viewer");
const contextLine = document.getElementById("context");

// The same limits as in helper/window.py
const IMAGE_TYPES = ["image/png", "image/jpeg", "image/gif", "image/webp"];
const MAX_IMAGES = 5;
const MAX_IMAGE = 3_750_000;
const MAX_ALL_IMAGES = 7_000_000; // about 9.4 MB as base64
const ALMOST_FULL = 80; // percent of the context
const WINDOW_SIZE = [947, 587]; // of a new window: width and height in pixels

let pasted = []; // the images for the next question: the file and its preview
let shownId = null;
let folderPath = ""; // where Claude works
let shown = [];
let problem = ""; // of the last click, until the next one works
let busy = false;
let saved = false; // whether the chats are saved
let timer = null;
let ended = false; // after "Quit"

// HTML in an answer stays text (html: false)
const markdown = markdownit({ html: false, linkify: true });
markdown.linkify.set({ fuzzyLink: false, fuzzyEmail: false }); // "strict.py" is no website
markdown.renderer.rules.link_open = (tokens, i, options, env, self) => {
  tokens[i].attrSet("target", "_blank");
  tokens[i].attrSet("rel", "noopener noreferrer");
  return self.renderToken(tokens, i, options);
};
// Only a file of the images folder is shown, see helper/images.py. Any other image
// is only a link: loading one from the web could send data out
markdown.renderer.rules.image = (tokens, i, options, env, self) => {
  const escape = markdown.utils.escapeHtml;
  const source = tokens[i].attrGet("src");
  const caption = escape(self.renderInlineAsText(tokens[i].children, options, env));
  if (/^[\w-][\w.-]*$/.test(source)) return `<img data-file="${source}" alt="${caption}">`;
  if (!/^https?:/i.test(source)) return `[image: ${caption || escape(source)}]`;
  const link = `href="${escape(source)}" target="_blank" rel="noopener noreferrer"`;
  return `<a ${link}>${caption || escape(source)}</a>`;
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
    throw new Error("The helper does not answer. Start it again.");
  }
  if (response.status === 403) {
    throw new Error("This window belongs to an earlier start. Close it and use the new one.");
  }
  if (!response.ok) throw new Error(`That did not work (error ${response.status}).`);
  return response.json();
}

const loaded = new Map(); // the images of this chat: the path and the blob: address

// An <img> cannot send the key, so the page gets the file and shows it as a blob
async function loadImage(picture, path) {
  picture.title = picture.alt;
  picture.addEventListener("load", () => {
    if (picture.dataset.atEnd) list.scrollTop = list.scrollHeight;
  });
  if (!loaded.has(path)) {
    try {
      const response = await fetch(path, { headers: { "X-Key": key } });
      if (!response.ok) throw new Error();
      const address = URL.createObjectURL(await response.blob());
      // An answer that is still written asks several times
      if (loaded.has(path)) URL.revokeObjectURL(address);
      else loaded.set(path, address);
    } catch {
      picture.replaceWith(`[image not found: ${path.split("/").pop()}]`);
      return;
    }
  }
  picture.src = loaded.get(path);
}

// The images that the user has pasted, small. A click shows one large
function showPasted(element, names, atEnd) {
  const row = document.createElement("div");
  row.className = "pasted";
  for (const name of names) {
    const picture = document.createElement("img");
    picture.alt = "Pasted image";
    if (atEnd) picture.dataset.atEnd = "yes";
    const button = document.createElement("button");
    button.type = "button";
    button.append(picture);
    button.addEventListener("click", () => {
      if (!picture.src) return;
      viewer.querySelector("img").src = picture.src;
      viewer.showModal();
    });
    row.append(button);
    loadImage(picture, `/pasted/${name}`);
  }
  element.append(row);
}

viewer.addEventListener("click", () => viewer.close());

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
    if (risk.internet) {
      const internet = document.createElement("p");
      internet.className = "internet";
      internet.textContent = `Internet: ${risk.internet}`;
      title.after(internet);
    }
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

// The model and how full its context is; null before the first answer
function showContext(context) {
  contextLine.hidden = !context;
  if (!context) return;
  const percent = Math.min(100, Math.round((100 * context.used) / context.size));
  const model = document.getElementById("model");
  model.textContent = context.name;
  model.title = context.model;
  const use = document.getElementById("context-use");
  const [used, size] = [context.used, context.size].map((n) => n.toLocaleString("en"));
  use.title = `${used} of ${size} tokens`;
  use.classList.toggle("almost-full", percent >= ALMOST_FULL);
  use.querySelector("progress").value = percent;
  document.getElementById("percent").textContent = `${percent}%`;
}

function show(chat) {
  const atEnd = list.scrollHeight - list.scrollTop - list.clientHeight < 40;
  if (chat.id !== shownId) {
    list.replaceChildren();
    shown = [];
    shownId = chat.id;
    loaded.forEach((address) => URL.revokeObjectURL(address));
    loaded.clear();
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
    else if (message.role === "helper") {
      element.innerHTML = markdown.render(message.text);
      for (const picture of element.querySelectorAll("img")) {
        if (atEnd) picture.dataset.atEnd = "yes";
        loadImage(picture, `/images/${picture.dataset.file}`);
      }
    }
    else {
      element.textContent = message.text;
      if (message.images) showPasted(element, message.images, atEnd);
    }
  });
  setBusy(chat.busy);
  showContext(chat.context);
  chatName.textContent = chat.title;
  chatName.title = `${chat.title}\nClick to change the name`;
  document.title = `${chat.title} – AI helper`;
  folder.textContent = chat.folder.split("/").pop() || chat.folder;
  folder.title = chat.folders ? `${chat.folder}\nClick to work in another project` : chat.folder;
  folder.disabled = ended || !chat.folders; // the locked helper has only one
  folderPath = chat.folder;
  openNotes.hidden = saveNote.hidden = !chat.notes; // the locked helper has none
  saved = chat.saved;
  openChats.hidden = !saved;
  saveNote.disabled = busy || !chat.messages.length;
  const waiting = chat.messages.some((message) => message.state === "open");
  statusLine.textContent = problem || (waiting ? "Waiting for your answer" : busy ? "Working…" : "");
  if (atEnd) list.scrollTop = list.scrollHeight;
}

async function refresh() {
  if (ended) return;
  try {
    show(await call("/chat"));
  } catch (error) {
    if (ended) return;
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
  const sent = [...pasted];
  if (send.disabled || !(text.trim() || sent.length)) return;
  send.disabled = true;
  const data = await Promise.all(sent.map(({ file }) => base64(file)));
  // If it fails, the question stays in the box
  if (!(await act("/ask", { question: text, images: data }))) return;
  // What was typed in the meantime stays
  if (question.value.startsWith(text)) question.value = question.value.slice(text.length);
  sent.forEach(removeImage);
  list.scrollTop = list.scrollHeight;
});

function base64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(",")[1]);
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}

function removeImage(image) {
  pasted = pasted.filter((other) => other !== image);
  URL.revokeObjectURL(image.preview.querySelector("img").src);
  image.preview.remove();
}

// Why this image cannot be sent, "" if it can
function imageProblem(file) {
  if (!IMAGE_TYPES.includes(file.type)) return "Only PNG, JPEG, GIF and WebP images can be sent.";
  if (file.size > MAX_IMAGE) return "This image is too large (more than 3.75 MB).";
  if (pasted.length >= MAX_IMAGES) return `Not more than ${MAX_IMAGES} images in one question.`;
  const all = pasted.reduce((sum, image) => sum + image.file.size, file.size);
  return all > MAX_ALL_IMAGES ? "The images are too large together (more than 7 MB)." : "";
}

// Gives the problem, "" if the image was added
function addImage(file) {
  const why = imageProblem(file);
  if (why) return why;
  const picture = document.createElement("img");
  picture.src = URL.createObjectURL(file);
  picture.alt = "Pasted image";
  const remove = document.createElement("button");
  remove.type = "button";
  remove.textContent = "×";
  remove.title = "Remove the image";
  const preview = document.createElement("div");
  preview.append(picture, remove);
  const image = { file, preview };
  remove.addEventListener("click", () => {
    removeImage(image);
    question.focus();
  });
  pasted.push(image);
  images.append(preview);
  return "";
}

question.addEventListener("paste", (event) => {
  // Text first: office programs copy a table as text and also as an image
  const files = [...event.clipboardData.files];
  if (!files.length || event.clipboardData.getData("text/plain")) return;
  event.preventDefault();
  // All are tried; the first problem is shown
  problem = files.map(addImage).find(Boolean) ?? "";
  statusLine.textContent = problem;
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

// Ends the helper, not only this window
quit.addEventListener("click", async () => {
  if (!mayLeaveChat()) return;
  try {
    await call("/quit", {});
  } catch (error) {
    problem = statusLine.textContent = error.message;
    return;
  }
  ended = true;
  clearTimeout(timer);
  document.querySelectorAll("button, textarea").forEach((element) => (element.disabled = true));
  statusLine.textContent = "The helper has ended. You can close this window.";
  window.close(); // the browser may refuse it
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
    // Not with --window-size: a browser that is already running ignores it
    window.resizeTo(...WINDOW_SIZE);
    try {
      const login = await call("/login", { ticket });
      key = login.key;
      problem = login.notice;
      sessionStorage.setItem("key", key);
    } catch (error) {
      problem = error.message;
    }
  }
  refresh();
}

start();
