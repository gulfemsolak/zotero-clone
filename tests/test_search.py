"""Unit tests for app.services.search."""

from __future__ import annotations

import pytest

from app.db import fake_repository as repo
from app.models import Item
from app.services.search import (
    add_tag_to_item,
    build_collection_tree,
    filter_items,
    get_collection_item_counts,
    get_item_collection_ids,
    get_tag_counts,
    remove_tag_from_item,
    set_item_collections,
)


def setup_function() -> None:
    repo.seed_sample_data()


def test_build_collection_tree_nested() -> None:
    tree = build_collection_tree(repo.list_collections())
    assert [node.collection.name for node in tree] == [
        "Thesis Research",
        "Programming",
    ]

    research_node = tree[0]
    assert [c.collection.name for c in research_node.children] == [
        "Machine Learning"
    ]
    ml_node = research_node.children[0]
    assert [c.collection.name for c in ml_node.children] == ["NLP"]


def test_filter_items_collection_and_subcollections() -> None:
    direct = filter_items(repo, collection_id=1, include_subcollections=False)
    assert [item.id for item in direct] == [7, 8]

    recursive = filter_items(repo, collection_id=1, include_subcollections=True)
    assert [item.id for item in recursive] == [1, 2, 5, 7, 8]


def test_unfiled_items_filter() -> None:
    assert filter_items(repo, unfiled_only=True) == []

    unfiled_id = repo.add_item(Item("book", "Unfiled Test Book"))
    unfiled = filter_items(repo, unfiled_only=True)
    assert [item.id for item in unfiled] == [unfiled_id]


def test_collection_and_tag_counts() -> None:
    counts = get_collection_item_counts(repo, include_subcollections=True)
    assert counts[1] == 5  # Thesis Research + ML + NLP
    assert counts[4] == 3  # Programming

    prog_items = filter_items(repo, collection_id=4)
    tag_counts = get_tag_counts(prog_items)
    assert tag_counts["python"] == 3


def test_filter_items_by_multiple_tags_and_type() -> None:
    results = filter_items(repo, tags=["nlp", "textbook"], item_type="book")
    assert len(results) == 1
    assert results[0].title == "Speech and Language Processing"


def test_filter_items_search_fields_and_notes() -> None:
    by_author = filter_items(repo, search="Yann LeCun")
    assert [item.id for item in by_author] == [2]

    by_note = filter_items(repo, search="chapter 2", include_notes=True)
    assert [item.id for item in by_note] == [1]

    without_notes = filter_items(repo, search="chapter 2", include_notes=False)
    assert without_notes == []


def test_filter_items_in_trash() -> None:
    repo.delete_item(4)
    assert all(item.id != 4 for item in filter_items(repo))

    trashed = filter_items(repo, in_trash=True)
    assert [item.id for item in trashed] == [4]


def test_add_and_remove_tag_on_item() -> None:
    tags = add_tag_to_item(repo, 4, "best-practices")
    assert "best-practices" in tags

    tags_again = add_tag_to_item(repo, 4, "PYTHON")
    assert tags_again.count("python") == 1

    remaining = remove_tag_from_item(repo, 4, "best-practices")
    assert "best-practices" not in remaining

    with pytest.raises(KeyError):
        add_tag_to_item(repo, 9999, "missing")


def test_set_and_get_item_collections() -> None:
    updated = set_item_collections(repo, 4, [1, 4])
    assert updated == [1, 4]
    assert get_item_collection_ids(repo, 4) == [1, 4]

def test_fold_for_search_turkish() -> None:
    from app.db.text_search import fold_for_search

    assert fold_for_search("İstanbul") == "istanbul"
    assert fold_for_search("İSTANBUL") == "istanbul"
    assert fold_for_search("i\u0307stanbul") == "istanbul"
    assert fold_for_search("Şahin") == "sahin"
    assert fold_for_search("Yılmaz") == "yilmaz"
    assert fold_for_search("Information Theory") == "information theory"


def test_search_matches_turkish_characters() -> None:
    from app.models import Creator, Note

    item_id = repo.add_item(
        Item(
            item_type="thesis",
            title="İstanbul Üniversitesi Tez Çalışması",
            creators=[Creator(last_name="Şahin", first_name="Yılmaz")],
            tags=["İstatistik"],
        )
    )
    repo.add_note(Note(item_id=item_id, content="İçerik özeti"))

    assert any(it.id == item_id for it in filter_items(repo, search="istanbul"))
    assert any(it.id == item_id for it in filter_items(repo, search="İSTANBUL"))
    assert any(it.id == item_id for it in filter_items(repo, search="calismasi"))
    assert any(it.id == item_id for it in filter_items(repo, search="sahin"))
    assert any(it.id == item_id for it in filter_items(repo, search="yilmaz"))
    assert any(it.id == item_id for it in filter_items(repo, search="icerik"))
    assert any(it.id == item_id for it in filter_items(repo, tags=["istatistik"]))