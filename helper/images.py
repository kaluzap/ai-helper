"""
The images in the answers: files in one folder, a subfolder of the notes. Claude
saves them (with the usual permission questions), the window shows them. The
window never loads an image from the web: its address could send data out.
"""

from pathlib import Path

from helper.chat import image_type

FOLDER = "images"  # in the folder of the notes
MAX_SHOWN = 20_000_000  # bytes of the file

# Goes to Claude with every chat, after the rules of the notes
RULES = """
# Images
The window can show images in your answers, but only files in {folder}.
- Save the image there, then write ![caption](name.png) on a line of its own: only the name of \
the file, without a folder.
- PNG, JPEG, GIF or WebP, up to 20 MB, no SVG. Names only with the letters a-z, digits, "-", "_" \
and ".". Use a new name for each image, never overwrite one.
- An image from the web is not shown, only a link to it. To show it, download it into this folder \
and name its source in the answer.
- Download each image with one simple curl command of its own, with the full https address in it \
and no other steps: the user sees the website on the permission card and decides by it.
- Show an image when the user asks for one or when it clearly helps.
"""


def folder_of(notes_folder: Path) -> Path:
    return notes_folder / FOLDER


def read(folder: Path, name: str) -> tuple[bytes, str] | None:
    """The content and the type of an image. None if there is no such image."""
    # Only a name from the folder itself: `name` could be a path to elsewhere,
    # and so could a link
    files = {file.name: file for file in folder.glob("*") if file.is_file()}
    file = files.get(name)
    if file is None or file.is_symlink() or file.stat().st_size > MAX_SHOWN:
        return None
    content = file.read_bytes()
    kind = image_type(content)
    return (content, kind) if kind else None
