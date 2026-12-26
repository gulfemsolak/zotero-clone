"""Tests for app/db/demo_library.py, run on both the fake and the real repository."""

from __future__ import annotations

import pytest

from app.db import fake_repository, repository
from app.db.demo_library import DEMO_COLLECTIONS, DEMO_NOTES, DEMO_PDFS, load_demo_library
from app.models import Item, Note
from app.services.attachments import get_pdf_path


@pytest.fixture(params=["fake", "sqlite"])
def repo(request):
    if request.param == "fake":
        module = fake_repository
    else:
        module = repository
        module.connect(":memory:")
    module.reset()
    yield module
    module.reset()


def test_fills_an_empty_library(repo):
    added = load_demo_library(repo)
    items = repo.list_items()
    assert added == len(items) >= 12
    assert {i.item_type for i in items} >= {"journalArticle", "book", "webpage", "thesis"}
    assert [c.name for c in repo.list_collections()] == [name for name, _, _ in DEMO_COLLECTIONS]
    assert "python" in repo.list_tags()


def test_nested_collections_and_memberships(repo):
    load_demo_library(repo)
    by_name = {c.name: c for c in repo.list_collections()}
    assert by_name["Machine Learning"].parent_id == by_name["Thesis Research"].id
    for name, _, title_starts in DEMO_COLLECTIONS:
        assert len(repo.list_items(collection_id=by_name[name].id)) == len(title_starts)


def test_every_item_is_in_a_collection(repo):
    load_demo_library(repo)
    in_collections = {
        item.id
        for collection in repo.list_collections()
        for item in repo.list_items(collection_id=collection.id)
    }
    assert in_collections == {item.id for item in repo.list_items()}


def test_adds_the_notes(repo):
    load_demo_library(repo)
    notes = [n for item in repo.list_items() for n in repo.list_notes(item.id)]
    assert len(notes) == len(DEMO_NOTES)
    assert any("Türkçe" in n.content for n in notes)


def test_never_touches_an_existing_library(repo):
    item_id = repo.add_item(Item("book", "My own book"))
    repo.add_note(Note(item_id, "keep me"))
    assert load_demo_library(repo) == 0
    assert [i.title for i in repo.list_items()] == ["My own book"]
    assert repo.list_notes(item_id)[0].content == "keep me"


def test_trash_only_library_is_not_empty(repo):
    item_id = repo.add_item(Item("book", "Trashed"))
    repo.delete_item(item_id)
    assert load_demo_library(repo) == 0
    assert repo.list_items() == []


def test_second_call_does_nothing(repo):
    first = load_demo_library(repo)
    assert load_demo_library(repo) == 0
    assert len(repo.list_items()) == first


def test_reset_replaces_existing_data(repo):
    repo.add_item(Item("book", "Old data"))
    added = load_demo_library(repo, reset=True)
    titles = [i.title for i in repo.list_items()]
    assert "Old data" not in titles and len(titles) == added


def test_demo_library_survives_reopening_the_database(tmp_path):
    db_file = str(tmp_path / "demo.db")
    repository.connect(db_file)
    added = load_demo_library(repository)
    repository.connect(db_file)  # like closing and reopening the app
    assert len(repository.list_items()) == added
    assert load_demo_library(repository) == 0
    repository.connect(":memory:")


def attached_pdfs(repo) -> dict[str, str]:
    """{item title: absolute PDF path} for every item with a PDF."""
    paths = {item.title: get_pdf_path(item.id, repo) for item in repo.list_items()}
    return {title: path for title, path in paths.items() if path}


def test_links_the_demo_pdfs_it_finds(repo, tmp_path):
    for _, file_name in DEMO_PDFS:
        (tmp_path / file_name).write_bytes(b"%PDF-1.4")
    load_demo_library(repo, pdf_folder=tmp_path)
    attached = attached_pdfs(repo)
    assert len(attached) == len(DEMO_PDFS)
    for title_start, file_name in DEMO_PDFS:
        [path] = [p for title, p in attached.items() if title.startswith(title_start)]
        assert path == str((tmp_path / file_name).resolve())


def test_missing_demo_pdfs_are_skipped(repo, tmp_path):
    assert load_demo_library(repo, pdf_folder=tmp_path / "no_such_folder") >= 12
    assert attached_pdfs(repo) == {}
    (tmp_path / "pep8.pdf").write_bytes(b"%PDF-1.4")
    load_demo_library(repo, reset=True, pdf_folder=tmp_path)
    assert len(attached_pdfs(repo)) == 1


def test_repeated_resets_create_no_extra_files(repo, tmp_path):
    (tmp_path / "attention.pdf").write_bytes(b"%PDF-1.4")
    for _ in range(2):
        load_demo_library(repo, reset=True, pdf_folder=tmp_path)
        assert [file.name for file in tmp_path.iterdir()] == ["attention.pdf"]
        assert len(attached_pdfs(repo)) == 1
