"use strict";

// The list of the folders to work in. call(), refresh() and more are from
// window.js, the folders are found by helper/folders.py
const foldersPanel = document.getElementById("folders");
const folderList = document.getElementById("folder-list");
const folderForm = document.getElementById("folder-form");
const newFolder = document.getElementById("folder-path");
const foldersStatus = document.getElementById("folders-status");

async function loadFolders() {
  let paths;
  try {
    paths = (await call("/folders")).folders;
  } catch (error) {
    foldersStatus.textContent = error.message;
    return;
  }
  folderList.replaceChildren();
  for (const path of paths) {
    const button = document.createElement("button");
    button.type = "button";
    const name = document.createElement("strong");
    name.textContent = path.split("/").pop() || path;
    const where = document.createElement("span");
    where.textContent = path;
    button.append(name, where);
    if (path === folderPath) button.setAttribute("aria-current", "true");
    button.addEventListener("click", () => openFolder(path));
    folderList.append(button);
  }
}

function trustQuestion({ folder, warnings }) {
  const found = warnings.length
    ? `It brings its own settings:\n${warnings.map((text) => `- ${text}`).join("\n")}`
    : "No Claude settings were found in it.";
  return `Do you trust this folder?\n${folder}\n\n${found}\n\nClaude follows its CLAUDE.md. Go on only if you know where its files are from.`;
}

async function openFolder(path) {
  if (path !== folderPath && !mayLeaveChat()) return;
  foldersStatus.textContent = "";
  try {
    let answer = await call("/folders/open", { folder: path });
    if (answer.warnings) {
      if (!confirm(trustQuestion(answer))) return;
      answer = await call("/folders/open", { folder: answer.folder, trust: true });
    }
    if (answer.problem) {
      foldersStatus.textContent = answer.problem;
      return;
    }
  } catch (error) {
    foldersStatus.textContent = error.message;
    return;
  }
  newFolder.value = "";
  problem = "";
  foldersPanel.close();
  await refresh();
  question.focus();
}

folder.addEventListener("click", async () => {
  foldersStatus.textContent = "";
  foldersPanel.showModal();
  await loadFolders();
});
folderForm.addEventListener("submit", (event) => {
  event.preventDefault();
  if (newFolder.value.trim()) openFolder(newFolder.value);
});
document.getElementById("close-folders").addEventListener("click", () => foldersPanel.close());
