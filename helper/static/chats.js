"use strict";

// The list of the saved chats. call(), refresh() and more are from window.js,
// the files are read by helper/chats.py
const chatsPanel = document.getElementById("chats");
const chatList = document.getElementById("chat-list");
const chatsStatus = document.getElementById("chats-status");

function chatButton(label, onClick) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = label;
  button.addEventListener("click", onClick);
  return button;
}

async function loadChats() {
  let chats;
  try {
    chats = (await call("/chats")).chats;
    chatsStatus.textContent = "";
  } catch (error) {
    chatsStatus.textContent = error.message;
    return;
  }
  chatList.replaceChildren();
  let day = null;
  for (const chat of chats) {
    if (chat.used.slice(0, 10) !== day) {
      day = chat.used.slice(0, 10);
      const heading = document.createElement("h2");
      heading.textContent = day;
      chatList.append(heading);
    }
    const row = document.createElement("div");
    const title = chatButton(chat.title, () => openChat(chat));
    if (chat.id === shownId) title.setAttribute("aria-current", "true");
    // Two chats can have the same name
    const time = document.createElement("time");
    time.textContent = chat.used.slice(11, 16);
    row.append(time, title, chatButton("Delete", () => deleteChat(chat)));
    chatList.append(row);
  }
  if (!chats.length) chatList.textContent = "No chats yet.";
}

async function openChat(chat) {
  if (chat.id !== shownId && !mayLeaveChat()) return;
  try {
    await call("/chats/open", { id: chat.id });
  } catch (error) {
    chatsStatus.textContent = error.message;
    return;
  }
  chatsPanel.close();
  await refresh();
  list.scrollTop = list.scrollHeight;
  question.focus();
}

async function deleteChat(chat) {
  if (!confirm(`Delete the chat "${chat.title}"? It cannot be restored. Your notes stay.`)) return;
  try {
    await call("/chats/delete", { id: chat.id });
  } catch (error) {
    chatsStatus.textContent = error.message;
    return;
  }
  await refresh();
  await loadChats();
}

openChats.addEventListener("click", async () => {
  chatsPanel.showModal();
  await loadChats();
});
document.getElementById("close-chats").addEventListener("click", () => chatsPanel.close());
