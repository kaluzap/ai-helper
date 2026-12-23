"use strict";

// The panel with the notes. call() is from window.js, the files are read by
// helper/notes.py
const panel = document.getElementById("notes");
const search = document.getElementById("search");
const noteList = document.getElementById("note-list");
const noteText = document.getElementById("note-text");
const copyNote = document.getElementById("copy-note");
const deleteNote = document.getElementById("delete-note");
const notesStatus = document.getElementById("notes-status");

let notes = [];
let current = null;

function select(note) {
  current = note;
  noteText.textContent = note ? note.text : "";
  noteText.scrollTop = 0;
  copyNote.disabled = deleteNote.disabled = !note;
  for (const button of noteList.querySelectorAll("button")) {
    if (button.dataset.file === note?.file) button.setAttribute("aria-current", "true");
    else button.removeAttribute("aria-current");
  }
}

// Every word must be in the text or the file name, in any order
function found() {
  const words = search.value.toLowerCase().split(/\s+/).filter(Boolean);
  return notes.filter((note) => {
    const all = `${note.file}\n${note.text}`.toLowerCase();
    return words.every((word) => all.includes(word));
  });
}

function showNotes() {
  const list = found();
  noteList.replaceChildren();
  let day = null;
  for (const note of list) {
    if (note.day !== day) {
      day = note.day;
      const heading = document.createElement("h2");
      heading.textContent = day || "No date";
      noteList.append(heading);
    }
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.file = note.file;
    button.textContent = note.title;
    button.addEventListener("click", () => select(note));
    noteList.append(button);
  }
  if (!list.length) noteList.textContent = notes.length ? "Nothing found." : "No notes yet.";
  select(list.find((note) => note.file === current?.file) ?? list[0] ?? null);
}

async function loadNotes() {
  try {
    const answer = await call("/notes");
    notes = answer.notes;
    notesStatus.textContent = answer.folder;
  } catch (error) {
    notesStatus.textContent = error.message;
  }
  showNotes();
}

document.getElementById("open-notes").addEventListener("click", async () => {
  panel.showModal();
  search.focus();
  await loadNotes();
});
document.getElementById("close-notes").addEventListener("click", () => panel.close());
search.addEventListener("input", showNotes);

// Escape first clears the search, then closes the panel
search.addEventListener("keydown", (event) => {
  if (event.key !== "Escape" || !search.value) return;
  event.preventDefault();
  search.value = "";
  showNotes();
});

copyNote.addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(current.text);
    notesStatus.textContent = "Copied.";
  } catch {
    notesStatus.textContent = "Copying did not work. Select the text and press Ctrl+C.";
  }
});

deleteNote.addEventListener("click", async () => {
  if (!confirm(`Delete "${current.title}"? It is moved to the folder "deleted".`)) return;
  try {
    await call("/notes/delete", { file: current.file });
  } catch (error) {
    notesStatus.textContent = error.message;
    return;
  }
  await loadNotes();
});
