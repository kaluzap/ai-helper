from pathlib import Path

import pytest

from helper import notes


@pytest.fixture
def folder(tmp_path):
    texts = {
        "2026-01-05_bread.txt": "\n  Bread baking times\nOven\n",
        "2026-02-01_zebra.txt": "zebra",
        "2026-02-01_apples.txt": "Apples",
        "2026-13-01_wrong.txt": "Wrong month",
        "loose.txt": "",
        "other.md": "no note",
    }
    for name, text in texts.items():
        (tmp_path / name).write_text(text)
    (tmp_path / "folder.txt").mkdir()
    return tmp_path


def test_read_all_newest_first(folder):
    found = [(note["day"], note["title"]) for note in notes.read_all(folder)]
    assert found == [
        ("2026-02-01", "Apples"),
        ("2026-02-01", "zebra"),
        ("2026-01-05", "Bread baking times"),
        ("", "loose"),
        ("", "Wrong month"),
    ]


def test_no_folder_and_strange_bytes(tmp_path):
    assert notes.read_all(tmp_path / "missing") == []
    (tmp_path / "2026-01-01_x.txt").write_bytes(b"caf\xe9")
    assert notes.read_all(tmp_path)[0]["title"].startswith("caf")


def test_delete_moves_and_keeps_all(folder):
    for text in ("one", "two", "three"):
        (folder / "note.txt").write_text(text)
        assert notes.delete(folder, "note.txt")
        assert not (folder / "note.txt").exists()
    kept = {file.name: file.read_text() for file in (folder / "deleted").iterdir()}
    assert kept == {"note.txt": "one", "note_2.txt": "two", "note_3.txt": "three"}


def test_delete_only_notes_of_the_folder(folder):
    outside = folder.parent / "outside.txt"
    outside.write_text("x")
    wrong = ["../outside.txt", str(outside), "other.md", "folder.txt", "missing.txt", "", None, 3]
    for name in wrong:
        assert not notes.delete(folder, name)
    assert outside.exists() and (folder / "other.md").exists()


def test_each_project_has_its_own_folder():
    assert notes.folder_of(Path("/work/bread")) == notes.ROOT / "bread"
