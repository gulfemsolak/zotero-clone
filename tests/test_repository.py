import inspect

import pytest

from app.db import fake_repository, repository
from app.models import Attachment, Collection, Creator, Item, Note
from app.db.repository import ITEM_COLUMNS

# Every test that takes `repo` runs twice: once on the in-memory fake and
# once on the real SQLite repository. Both must behave identically.


@pytest.fixture(params=["fake", "sqlite"])
def repo(request):
    if request.param == "fake":
        module = fake_repository
    else:
        module = repository
        module.connect(":memory:")  # fresh temporary database for each test
    module.reset()
    yield module
    module.reset()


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
        assert hasattr(fake_repository, name), f"fake_repository is missing {name}"
        fake_func = getattr(fake_repository, name)
        assert inspect.signature(fake_func) == inspect.signature(func), name


# --- Items -------------------------------------------------------------------


def test_add_and_get_item(repo):
    item = make_item(creators=[Creator("Smith", "Jane")], tags=["a"])
    item_id = repo.add_item(item)
    assert item.id == item_id
    stored = repo.get_item(item_id)
    assert stored == item


def test_get_missing_item_returns_none(repo):
    assert repo.get_item(999) is None


def test_returned_items_are_copies(repo):
    item_id = repo.add_item(make_item())
    repo.get_item(item_id).title = "Changed"
    assert repo.get_item(item_id).title == "Paper"


def test_update_item(repo):
    item_id = repo.add_item(make_item())
    item = repo.get_item(item_id)
    item.title = "New title"
    item.tags = ["x"]
    repo.update_item(item)
    assert repo.get_item(item_id).title == "New title"
    assert repo.get_item(item_id).tags == ["x"]


def test_update_missing_item_raises(repo):
    with pytest.raises(KeyError):
        repo.update_item(Item("book", "X", id=42))


def test_find_by_doi_is_case_insensitive(repo):
    repo.add_item(make_item(doi="10.1000/ABC"))
    assert repo.find_by_doi("10.1000/abc").doi == "10.1000/ABC"
    assert repo.find_by_doi("10.1000/other") is None


def test_find_by_isbn_ignores_hyphens(repo):
    repo.add_item(Item("book", "B", isbn="978-0-13-110362-7"))
    assert repo.find_by_isbn("9780131103627") is not None
    assert repo.find_by_isbn("") is None


def test_find_ignores_trashed_items(repo):
    item_id = repo.add_item(make_item(doi="10.1/x"))
    repo.delete_item(item_id)
    assert repo.find_by_doi("10.1/x") is None


# --- Trash -------------------------------------------------------------------


def test_delete_moves_to_trash_and_restore(repo):
    item_id = repo.add_item(make_item())
    repo.delete_item(item_id)
    assert repo.list_items() == []
    assert [i.id for i in repo.list_trash()] == [item_id]
    assert repo.get_item(item_id) is not None
    repo.restore_item(item_id)
    assert [i.id for i in repo.list_items()] == [item_id]
    assert repo.list_trash() == []


def test_delete_missing_item_raises(repo):
    with pytest.raises(KeyError):
        repo.delete_item(1)


def test_empty_trash_deletes_permanently(repo):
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


def test_collections_crud(repo):
    parent = repo.add_collection(Collection("Parent"))
    child = repo.add_collection(Collection("Child", parent_id=parent))
    repo.rename_collection(child, "Renamed")
    cols = repo.list_collections()
    assert [(c.id, c.name, c.parent_id) for c in cols] == [
        (parent, "Parent", None),
        (child, "Renamed", parent),
    ]


def test_add_collection_with_missing_parent_raises(repo):
    with pytest.raises(KeyError):
        repo.add_collection(Collection("X", parent_id=99))


def test_items_in_collection(repo):
    col = repo.add_collection(Collection("C"))
    a = repo.add_item(make_item("A"))
    repo.add_item(make_item("B"))
    repo.add_item_to_collection(a, col)
    repo.add_item_to_collection(a, col)  # twice has no effect
    assert [i.id for i in repo.list_items(collection_id=col)] == [a]
    repo.remove_item_from_collection(a, col)
    assert repo.list_items(collection_id=col) == []


def test_collection_filter_is_direct_only(repo):
    parent = repo.add_collection(Collection("Parent"))
    child = repo.add_collection(Collection("Child", parent_id=parent))
    item_id = repo.add_item(make_item())
    repo.add_item_to_collection(item_id, child)
    assert repo.list_items(collection_id=parent) == []


def test_delete_collection_keeps_items_and_removes_subcollections(repo):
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


def test_search_matches_title_creators_publication_case_insensitive(repo):
    a = repo.add_item(make_item("Deep Learning"))
    b = repo.add_item(make_item("Other", creators=[Creator("Hinton", "Geoffrey")]))
    c = repo.add_item(make_item("Third", publication="Nature"))
    assert [i.id for i in repo.list_items(search="deep")] == [a]
    assert [i.id for i in repo.list_items(search="GEOFF")] == [b]
    assert [i.id for i in repo.list_items(search="natu")] == [c]
    assert repo.list_items(search="nothing") == []
    assert len(repo.list_items(search="")) == 3


def test_tag_filter_and_combined_filters(repo):
    a = repo.add_item(make_item("Python tips", tags=["python"]))
    repo.add_item(make_item("Java tips", tags=["java"]))
    repo.add_item(make_item("Python history", tags=["history"]))
    assert [i.id for i in repo.list_items(tag="python")] == [a]
    assert [i.id for i in repo.list_items(tag="python", search="tips")] == [a]
    assert repo.list_items(tag="java", search="python") == []


def test_list_tags_sorted_unique_without_trashed(repo):
    repo.add_item(make_item(tags=["b", "a"]))
    repo.add_item(make_item(tags=["a"]))
    trashed = repo.add_item(make_item(tags=["z"]))
    repo.delete_item(trashed)
    assert repo.list_tags() == ["a", "b"]


# --- Notes -------------------------------------------------------------------


def test_notes_crud(repo):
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


def test_note_for_missing_item_raises(repo):
    with pytest.raises(KeyError):
        repo.add_note(Note(99, "x"))


# --- Attachments -------------------------------------------------------------


def test_attachments_crud(repo):
    item_id = repo.add_item(make_item())
    att_id = repo.add_attachment(Attachment(item_id, "/tmp/paper.pdf", "PDF"))
    assert [a.file_path for a in repo.list_attachments(item_id)] == ["/tmp/paper.pdf"]
    repo.delete_attachment(att_id)
    assert repo.list_attachments(item_id) == []
    with pytest.raises(KeyError):
        repo.add_attachment(Attachment(99, "x.pdf"))


# --- Sample data -------------------------------------------------------------


def test_seed_sample_data(repo):
    repo.seed_sample_data()
    items = repo.list_items()
    assert len(items) == 8
    assert {i.item_type for i in items} == {"journalArticle", "book", "webpage", "thesis"}
    assert any(c.parent_id is not None for c in repo.list_collections())
    assert repo.list_tags()


# --- Extra edge cases (run on both) -----------------------------------------


def test_search_is_unicode_case_insensitive(repo):
    item_id = repo.add_item(make_item(creators=[Creator("van der Walt", "Stéfan J.")]))
    assert [i.id for i in repo.list_items(search="STÉFAN")] == [item_id]


@pytest.mark.parametrize("query", ["istanbul", "İSTANBUL", "ISTANBUL", "İstanbul"])
def test_search_finds_turkish_dotted_i(repo, query):
    item_id = repo.add_item(make_item("İstanbul'da kütüphaneler"))
    repo.add_item(make_item("Ankara"))
    assert [i.id for i in repo.list_items(search=query)] == [item_id]


@pytest.mark.parametrize("query", ["yilmaz", "YILMAZ", "Yılmaz", "sahin", "ŞAHİN"])
def test_search_ignores_turkish_letters_in_names(repo, query):
    yilmaz = repo.add_item(make_item(creators=[Creator("Yılmaz", "Ayşe")]))
    sahin = repo.add_item(make_item(creators=[Creator("Şahin", "Mehmet")]))
    expected = yilmaz if query.lower().startswith("y") else sahin
    assert [i.id for i in repo.list_items(search=query)] == [expected]


def test_search_special_characters_are_plain_text(repo):
    repo.add_item(make_item("100% accuracy"))
    repo.add_item(make_item("Other"))
    assert len(repo.list_items(search="%")) == 1
    assert repo.list_items(search="_") == []


def test_creator_and_tag_order_is_kept(repo):
    creators = [Creator("Zeta"), Creator("Alpha"), Creator("Mid", role="editor")]
    item_id = repo.add_item(make_item(creators=creators, tags=["z", "a", "m"]))
    stored = repo.get_item(item_id)
    assert stored.creators == creators
    assert stored.tags == ["z", "a", "m"]


def test_tags_are_stored_exactly_as_given(repo):
    item_id = repo.add_item(make_item(tags=["python", "Python", "python"]))
    assert repo.get_item(item_id).tags == ["python", "Python", "python"]
    assert [i.id for i in repo.list_items(tag="Python")] == [item_id]
    assert repo.list_tags() == ["Python", "python"]


def test_ids_are_not_reused_after_empty_trash(repo):
    first = repo.add_item(make_item())
    repo.delete_item(first)
    repo.empty_trash()
    assert repo.add_item(make_item()) != first


def test_deeply_nested_collections_are_deleted(repo):
    a = repo.add_collection(Collection("A"))
    b = repo.add_collection(Collection("B", parent_id=a))
    c = repo.add_collection(Collection("C", parent_id=b))
    item_id = repo.add_item(make_item())
    repo.add_item_to_collection(item_id, c)
    repo.delete_collection(a)
    assert repo.list_collections() == []
    assert repo.get_item(item_id) is not None


def test_trashed_item_keeps_notes_and_collections(repo):
    col = repo.add_collection(Collection("C"))
    item_id = repo.add_item(make_item())
    repo.add_item_to_collection(item_id, col)
    repo.add_note(Note(item_id, "keep me"))
    repo.delete_item(item_id)
    repo.restore_item(item_id)
    assert [i.id for i in repo.list_items(collection_id=col)] == [item_id]
    assert [n.content for n in repo.list_notes(item_id)] == ["keep me"]


def test_update_note_for_missing_note_raises(repo):
    with pytest.raises(KeyError):
        repo.update_note(Note(1, "x", id=99))


def test_rename_and_add_to_missing_collection_raise(repo):
    item_id = repo.add_item(make_item())
    with pytest.raises(KeyError):
        repo.rename_collection(99, "X")
    with pytest.raises(KeyError):
        repo.add_item_to_collection(item_id, 99)


# --- SQLite only ---------------------------------------------------------------


def test_items_table_has_a_column_for_every_item_field():
    """Fails if someone adds a field to Item but not to the database."""
    from dataclasses import fields

    model_fields = {f.name for f in fields(Item)} - {"creators", "tags", "id"}
    assert set(ITEM_COLUMNS) == model_fields


def test_data_survives_reconnect(tmp_path):
    db_file = str(tmp_path / "test.db")
    repository.connect(db_file)
    item_id = repository.add_item(make_item(tags=["saved"]))
    repository.add_note(Note(item_id, "on disk"))
    repository.connect(db_file)  # like closing and reopening the app
    assert repository.get_item(item_id).tags == ["saved"]
    assert repository.list_notes(item_id)[0].content == "on disk"
    repository.connect(":memory:")
