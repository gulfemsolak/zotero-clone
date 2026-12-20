"""Tests for app/services/duplicates.py and pdf.add_pdf_to_library."""

import pytest

from app.db import fake_repository as repo
from app.models import Attachment, Creator, Item, Note
from app.services import duplicates, pdf
from app.services.duplicates import find_all_duplicates, find_duplicate, is_duplicate, merge_items
from tests.test_pdf import make_pdf


@pytest.fixture(autouse=True)
def sample_library():
    repo.seed_sample_data()  # 8 items; item 2 is "Deep Learning" with a DOI
    yield
    repo.reset()


def article(title, year="", author="", doi="", isbn=""):
    creators = [Creator(author, "")] if author else []
    return Item("journalArticle", title, creators=creators, date=year, doi=doi, isbn=isbn)


def test_same_doi_is_duplicate_ignoring_case():
    found = find_duplicate(article("Anything", doi="10.1038/NATURE14539"), repo)
    assert found.title == "Deep Learning"


def test_isbn10_matches_stored_isbn13_with_hyphens():
    # Fluent Python is stored as "978-1-4920-5635-5"; its ISBN-10 is 1492056359.
    found = find_duplicate(Item("book", "Other title", isbn="1-4920-5635-9"), repo)
    assert found.title == "Fluent Python"


def test_similar_title_and_same_year_is_duplicate():
    found = find_duplicate(article("Attention is all you need!", year="2017-06-12"), repo)
    assert found.title == "Attention Is All You Need"


def test_similar_title_and_same_first_author_is_duplicate():
    found = find_duplicate(article("Attention Is All You Need.", author="vaswani"), repo)
    assert found.title == "Attention Is All You Need"


def test_similar_title_alone_is_not_enough():
    assert find_duplicate(article("Attention Is All You Need", year="1999"), repo) is None


def test_different_title_is_not_duplicate():
    assert find_duplicate(article("Attention Is Not Explanation", year="2017"), repo) is None


def test_different_dois_are_never_duplicates():
    a = article("Deep Learning", year="2015", doi="10.1/a")
    b = article("Deep Learning", year="2015", doi="10.1/b")
    assert not is_duplicate(a, b)


def test_saved_item_is_not_its_own_duplicate():
    assert find_duplicate(repo.get_item(2), repo) is None


def test_find_all_duplicates_groups_matching_items():
    repo.add_item(article("Deep learning", year="2015", author="LeCun"))
    repo.add_item(article("Fluent  Python", year="2022"))
    repo.add_item(Item("book", "Fluent Python", date="2022", isbn="9781492056355"))

    groups = find_all_duplicates(repo)

    titles = sorted(sorted(i.title for i in group) for group in groups)
    assert titles == [
        ["Deep Learning", "Deep learning"],
        ["Fluent  Python", "Fluent Python", "Fluent Python"],
    ]


def test_merge_fills_empty_fields_unions_tags_and_trashes_other():
    copy_id = repo.add_item(Item(
        "journalArticle", "Deep learning", date="2015", abstract="A review.",
        url="https://doi.org/10.1038/nature14539", tags=["review", "ai"]))

    merged = merge_items(2, copy_id, repo)

    stored = repo.get_item(2)
    assert stored == merged
    assert stored.abstract == "A review."  # was empty, filled from the copy
    assert stored.title == "Deep Learning"  # kept item's own value wins
    assert stored.volume == "521"
    assert stored.tags == ["deep learning", "review", "ai"]
    assert [i.id for i in repo.list_trash()] == [copy_id]


def test_merge_unknown_id_raises():
    with pytest.raises(KeyError):
        merge_items(2, 999, repo)


def test_add_pdf_saves_item_and_attachment(tmp_path, monkeypatch):
    monkeypatch.setattr(pdf, "fetch_by_doi", lambda doi: article("New Paper", doi=doi))
    path = make_pdf(tmp_path / "new.pdf", ["doi:10.5555/new.paper"])
    folder = tmp_path / "attachments"
    steps = []

    outcome = pdf.add_pdf_to_library(path, repo, steps.append, folder)

    assert outcome.added and outcome.item.id is not None
    assert steps == list(pdf.STEPS)
    assert repo.list_attachments(outcome.item.id) == [
        Attachment(outcome.item.id, str(folder / "new.pdf"), "Full Text PDF", id=2)]


def test_add_pdf_duplicate_saves_and_copies_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(pdf, "fetch_by_doi", lambda doi: article("Deep learning", doi=doi))
    path = make_pdf(tmp_path / "lecun.pdf", ["doi:10.1038/nature14539"])
    folder = tmp_path / "attachments"
    before = len(repo.list_items())

    outcome = pdf.add_pdf_to_library(path, repo, folder=folder)

    assert not outcome.added and outcome.item.id == 2
    assert len(repo.list_items()) == before
    assert not folder.exists()


def test_title_similarity_threshold_is_ninety_percent():
    assert duplicates.TITLE_SIMILARITY == 0.9
    assert duplicates.normalize_title("  Deep-Learning:  A Review! ") == "deeplearning a review"


def test_doi_in_url_matches_stored_doi_without_changing_the_item():
    # Different title and no year/author, so only the DOI in the URL can match.
    item = Item("journalArticle", "Some other title",
                url="https://doi.org/10.1038/NATURE14539")

    found = find_duplicate(item, repo)

    assert found.title == "Deep Learning"
    assert item.doi == "" and item.url == "https://doi.org/10.1038/NATURE14539"


def test_doi_in_url_against_a_different_doi_is_not_duplicate():
    a = article("Deep Learning", year="2015", doi="10.5555/a")
    b = Item("journalArticle", "Deep Learning", date="2015", url="https://dx.doi.org/10.5555/b")
    assert not is_duplicate(a, b)


def test_stored_item_with_doi_only_in_url_is_found():
    stored_id = repo.add_item(Item("journalArticle", "Paper A", url="doi.org/10.5555/abc"))

    found = find_duplicate(article("Unrelated", doi="10.5555/ABC"), repo)

    assert found.id == stored_id
    assert repo.get_item(stored_id).doi == ""


def test_ordinary_url_is_not_treated_as_doi():
    assert duplicates.doi_for_comparison(Item("webpage", "x", url="https://numpy.org")) == ""


# --- Merge keeps notes and attachments (runs on the fake and the real DB) ---


@pytest.fixture(params=["fake", "sqlite"])
def any_repo(request):
    from app.db import fake_repository, repository
    module = fake_repository
    if request.param == "sqlite":
        module = repository
        module.connect(":memory:")  # fresh temporary database for each test
    module.reset()
    yield module
    module.reset()


def two_copies(any_repo):
    keep = any_repo.add_item(Item("book", "Same Book", isbn="9780262035613"))
    other = any_repo.add_item(Item("book", "Same Book", isbn="9780262035613"))
    return keep, other


def test_merge_moves_notes_to_kept_item(any_repo):
    keep, other = two_copies(any_repo)
    any_repo.add_note(Note(keep, "kept note"))
    any_repo.add_note(Note(other, "first"))
    any_repo.add_note(Note(other, "second"))

    merge_items(keep, other, any_repo)

    assert [n.content for n in any_repo.list_notes(keep)] == ["kept note", "first", "second"]
    assert any_repo.list_notes(other) == []  # moved, not copied


def test_merge_moves_attachments_without_duplicate_paths(any_repo):
    keep, other = two_copies(any_repo)
    any_repo.add_attachment(Attachment(keep, "data/attachments/a.pdf", "Full Text PDF"))
    any_repo.add_attachment(Attachment(other, "data/attachments/a.pdf", "Full Text PDF"))
    any_repo.add_attachment(Attachment(other, "data/attachments/b.pdf", "Supplement"))

    merge_items(keep, other, any_repo)

    kept = [(a.file_path, a.title) for a in any_repo.list_attachments(keep)]
    assert kept == [("data/attachments/a.pdf", "Full Text PDF"),
                    ("data/attachments/b.pdf", "Supplement")]
    assert any_repo.list_attachments(other) == []


def test_notes_and_attachments_survive_empty_trash_after_merge(any_repo):
    keep, other = two_copies(any_repo)
    any_repo.add_note(Note(other, "important"))
    any_repo.add_attachment(Attachment(other, "data/attachments/paper.pdf"))

    merge_items(keep, other, any_repo)
    any_repo.empty_trash()

    assert any_repo.get_item(other) is None
    assert [n.content for n in any_repo.list_notes(keep)] == ["important"]
    assert [a.file_path for a in any_repo.list_attachments(keep)] == ["data/attachments/paper.pdf"]


@pytest.mark.parametrize("date", ["2015", "2015-05-27", "27.05.2015", "27/05/2015"])
def test_extract_year_finds_year_in_all_date_formats(date):
    assert duplicates.extract_year(date) == "2015"


@pytest.mark.parametrize("date", ["", None, "n.d.", "12345", "1850", "05/27"])
def test_extract_year_returns_empty_without_a_year(date):
    assert duplicates.extract_year(date) == ""


@pytest.mark.parametrize("other", ["2015", "2015-05-27", "27.05.2015", "27/05/2015"])
def test_same_year_rule_works_across_date_formats(other):
    a = article("Attention Is All You Need", year="12/06/2015")
    b = article("Attention is all you need!", year=other)
    assert is_duplicate(a, b)
    assert not is_duplicate(a, article("Attention is all you need!", year="12/06/2016"))
