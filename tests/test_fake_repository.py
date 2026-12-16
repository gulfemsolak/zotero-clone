import inspect

import pytest

from app.db import fake_repository as repo
from app.db import repository
from app.models import Attachment, Collection, Creator, Item, Note


@pytest.fixture(autouse=True)
def clean_repo():
    repo.reset()
    yield
    repo.reset()


def make_item(title="Paper", **kwargs) -> Item:
    return Item("journalArticle", title, **kwargs)


# --- Contract ----------------------------------------------------------------


def test_fake_has_same_signatures_as_real_repository():
    real = {
        name: func
        for name, func in inspect.getmembers(repository, inspect.isfunction)
        if not name.startswith("_") and func.__module__ == repository.__name__
    }
    assert real, "repository.py has no public functions"
    for name, func in real.items():
        assert hasattr(repo, name), f"fake_repository is missing {name}"
        assert inspect.signature(getattr(repo, name)) == inspect.signature(func), name


# --- Items -------------------------------------------------------------------


def test_add_and_get_item():
    item = make_item(creators=[Creator("Smith", "Jane")], tags=["a"])
    item_id = repo.add_item(item)
    assert item.id == item_id
    stored = repo.get_item(item_id)
    assert stored == item


def test_get_missing_item_returns_none():
    assert repo.get_item(999) is None


def test_returned_items_are_copies():
    item_id = repo.add_item(make_item())
    repo.get_item(item_id).title = "Changed"
    assert repo.get_item(item_id).title == "Paper"


def test_update_item():
    item_id = repo.add_item(make_item())
    item = repo.get_item(item_id)
    item.title = "New title"
    item.tags = ["x"]
    repo.update_item(item)
    assert repo.get_item(item_id).title == "New title"
    assert repo.get_item(item_id).tags == ["x"]


def test_update_missing_item_raises():
    with pytest.raises(KeyError):
        repo.update_item(Item("book", "X", id=42))


def test_find_by_doi_is_case_insensitive():
    repo.add_item(make_item(doi="10.1000/ABC"))
    assert repo.find_by_doi("10.1000/abc").doi == "10.1000/ABC"
    assert repo.find_by_doi("10.1000/other") is None


def test_find_by_isbn_ignores_hyphens():
    repo.add_item(Item("book", "B", isbn="978-0-13-110362-7"))
    assert repo.find_by_isbn("9780131103627") is not None
    assert repo.find_by_isbn("") is None


def test_find_ignores_trashed_items():
    item_id = repo.add_item(make_item(doi="10.1/x"))
    repo.delete_item(item_id)
    assert repo.find_by_doi("10.1/x") is None


# --- Trash -------------------------------------------------------------------


def test_delete_moves_to_trash_and_restore():
    item_id = repo.add_item(make_item())
    repo.delete_item(item_id)
    assert repo.list_items() == []
    assert [i.id for i in repo.list_trash()] == [item_id]
    assert repo.get_item(item_id) is not None
    repo.restore_item(item_id)
    assert [i.id for i in repo.list_items()] == [item_id]
    assert repo.list_trash() == []


def test_delete_missing_item_raises():
    with pytest.raises(KeyError):
        repo.delete_item(1)


def test_empty_trash_deletes_permanently():
    keep = repo.add_item(make_item("Keep"))
    gone = repo.add_item(make_item("Gone"))
    repo.add_note(Note(gone, "n"))
    repo.add_attachment(Attachment(gone, "f.pdf"))
    repo.delete_item(gone)
    repo.empty_trash()
    assert repo.list_trash() == []
    assert repo.get_item(gone) is None
    assert repo.list_notes(gone) == []
    assert repo.list_attachments(gone) == []
    assert [i.id for i in repo.list_items()] == [keep]


# --- Collections -------------------------------------------------------------


def test_collections_crud():
    parent = repo.add_collection(Collection("Parent"))
    child = repo.add_collection(Collection("Child", parent_id=parent))
    repo.rename_collection(child, "Renamed")
    cols = repo.list_collections()
    assert [(c.id, c.name, c.parent_id) for c in cols] == [
        (parent, "Parent", None),
        (child, "Renamed", parent),
    ]


def test_add_collection_with_missing_parent_raises():
    with pytest.raises(KeyError):
        repo.add_collection(Collection("X", parent_id=99))


def test_items_in_collection():
    col = repo.add_collection(Collection("C"))
    a = repo.add_item(make_item("A"))
    repo.add_item(make_item("B"))
    repo.add_item_to_collection(a, col)
    repo.add_item_to_collection(a, col)  # twice has no effect
    assert [i.id for i in repo.list_items(collection_id=col)] == [a]
    repo.remove_item_from_collection(a, col)
    assert repo.list_items(collection_id=col) == []


def test_collection_filter_is_direct_only():
    parent = repo.add_collection(Collection("Parent"))
    child = repo.add_collection(Collection("Child", parent_id=parent))
    item_id = repo.add_item(make_item())
    repo.add_item_to_collection(item_id, child)
    assert repo.list_items(collection_id=parent) == []


def test_delete_collection_keeps_items_and_removes_subcollections():
    parent = repo.add_collection(Collection("Parent"))
    child = repo.add_collection(Collection("Child", parent_id=parent))
    other = repo.add_collection(Collection("Other"))
    item_id = repo.add_item(make_item())
    repo.add_item_to_collection(item_id, child)
    repo.delete_collection(parent)
    assert [c.id for c in repo.list_collections()] == [other]
    assert [i.id for i in repo.list_items()] == [item_id]
    with pytest.raises(KeyError):
        repo.delete_collection(parent)


# --- Search and tags ---------------------------------------------------------


def test_search_matches_title_creators_publication_case_insensitive():
    a = repo.add_item(make_item("Deep Learning"))
    b = repo.add_item(make_item("Other", creators=[Creator("Hinton", "Geoffrey")]))
    c = repo.add_item(make_item("Third", publication="Nature"))
    assert [i.id for i in repo.list_items(search="deep")] == [a]
    assert [i.id for i in repo.list_items(search="GEOFF")] == [b]
    assert [i.id for i in repo.list_items(search="natu")] == [c]
    assert repo.list_items(search="nothing") == []
    assert len(repo.list_items(search="")) == 3


def test_tag_filter_and_combined_filters():
    a = repo.add_item(make_item("Python tips", tags=["python"]))
    repo.add_item(make_item("Java tips", tags=["java"]))
    repo.add_item(make_item("Python history", tags=["history"]))
    assert [i.id for i in repo.list_items(tag="python")] == [a]
    assert [i.id for i in repo.list_items(tag="python", search="tips")] == [a]
    assert repo.list_items(tag="java", search="python") == []


def test_list_tags_sorted_unique_without_trashed():
    repo.add_item(make_item(tags=["b", "a"]))
    repo.add_item(make_item(tags=["a"]))
    trashed = repo.add_item(make_item(tags=["z"]))
    repo.delete_item(trashed)
    assert repo.list_tags() == ["a", "b"]


# --- Notes -------------------------------------------------------------------


def test_notes_crud():
    item_id = repo.add_item(make_item())
    note = Note(item_id, "first")
    note_id = repo.add_note(note)
    assert note.id == note_id
    note.content = "edited"
    repo.update_note(note)
    assert [n.content for n in repo.list_notes(item_id)] == ["edited"]
    repo.delete_note(note_id)
    assert repo.list_notes(item_id) == []
    with pytest.raises(KeyError):
        repo.delete_note(note_id)


def test_note_for_missing_item_raises():
    with pytest.raises(KeyError):
        repo.add_note(Note(99, "x"))


# --- Attachments -------------------------------------------------------------


def test_attachments_crud():
    item_id = repo.add_item(make_item())
    att_id = repo.add_attachment(Attachment(item_id, "/tmp/paper.pdf", "PDF"))
    assert [a.file_path for a in repo.list_attachments(item_id)] == ["/tmp/paper.pdf"]
    repo.delete_attachment(att_id)
    assert repo.list_attachments(item_id) == []
    with pytest.raises(KeyError):
        repo.add_attachment(Attachment(99, "x.pdf"))


# --- Sample data -------------------------------------------------------------


def test_seed_sample_data():
    repo.seed_sample_data()
    items = repo.list_items()
    assert len(items) == 8
    assert {i.item_type for i in items} == {"journalArticle", "book", "webpage", "thesis"}
    assert any(c.parent_id is not None for c in repo.list_collections())
    assert repo.list_tags()
