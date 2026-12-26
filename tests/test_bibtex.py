"""Tests for app/services/bibtex.py (Task 4: BibTeX import/export).

Every import test runs twice: with the installed bibtexparser and with the
built-in fallback parser (used when bibtexparser is missing).
"""
from __future__ import annotations

import re

import pytest

from app.models import CREATOR_ROLES, Creator, Item
from app.services import bibtex
from app.services.bibliography import BOOK, CONFERENCE_PAPER, JOURNAL_ARTICLE, THESIS, WEB_PAGE
from app.services.bibtex import export_bibtex, import_bibtex, latex_decode, latex_escape


@pytest.fixture(params=["bibtexparser", "fallback"], autouse=True)
def parser_backend(request, monkeypatch):
    if request.param == "bibtexparser" and bibtex._bibtexparser is None:
        pytest.skip("bibtexparser is not installed")
    if request.param == "fallback":
        monkeypatch.setattr(bibtex, "_bibtexparser", None)
    return request.param


def make_items() -> list[Item]:
    return [
        Item(
            item_type="journalArticle",
            title="Yazılım testinde çığır açan yöntemler",
            date="2021-03-15",
            publication="Journal of Software Testing",
            volume="15",
            issue="2",
            pages="101-118",
            doi="10.1016/j.jst.2021.101118",
            url="https://example.org/article?id=1&lang=tr",
            abstract="Özet: %50 daha hızlı.",
            creators=[Creator("Kara", "İkranur"), Creator("Yağçı", "Sema Nur")],
            tags=["testing", "çığ"],
        ),
        Item(
            item_type="book",
            title="Python ile Yazılım Testi",
            date="2019",
            publisher="Seçkin Yayıncılık",
            place="Ankara",
            isbn="978-605-02-0000-0",
            publication="Bilgisayar Dizisi",
            creators=[Creator("Öztürk", "Ali"), Creator("Şahin", "Gül", role="editor")],
        ),
        Item(
            item_type="webpage",
            title="Quick Start Guide",
            date="2023-05-14",
            publication="Zotero Documentation",
            url="https://www.zotero.org/support/quick_start_guide",
            access_date="2026-12-01",
            creators=[Creator("World Health Organization")],
        ),
        Item(
            item_type="thesis",
            title="Kaynak yönetim sistemlerinin test edilmesi",
            date="2024",
            university="Muğla Sıtkı Koçman Üniversitesi",
            place="Muğla",
            thesis_type="Master's thesis",
            extra="Danışman: Dr. Öğr. Üyesi Didem Abidin",
            creators=[Creator("Kara", "İkranur")],
        ),
    ]


COMPARED_FIELDS = (
    "item_type", "title", "date", "publication", "volume", "issue", "pages", "publisher",
    "place", "university", "thesis_type", "doi", "isbn", "url", "access_date", "abstract",
    "extra", "creators", "tags",
)


# --------------------------------------------------------------------------- #
# Import
# --------------------------------------------------------------------------- #
def test_import_article():
    text = r"""
    @article{smith2020,
      author  = {Smith, John and Doe, Jane},
      title   = {{A Study of Things}},
      journal = {Nature},
      year    = 2020,
      month   = may,
      volume  = {5}, number = {3}, pages = {10--20},
      doi     = {https://doi.org/10.1000/xyz},
      keywords = {alpha; beta, gamma}
    }"""
    [item] = import_bibtex(text)
    assert item.item_type == JOURNAL_ARTICLE
    assert item.title == "A Study of Things"
    assert item.publication == "Nature"
    assert item.date == "2020-05"
    assert (item.volume, item.issue, item.pages) == ("5", "3", "10-20")
    assert item.doi == "10.1000/xyz"
    assert item.creators == [Creator("Smith", "John"), Creator("Doe", "Jane")]
    assert item.tags == ["alpha", "beta", "gamma"]
    assert item.id is None


def test_import_book_with_editor():
    [item] = import_bibtex(
        "@book{k, editor = {Jane Doe}, title = {Edited}, publisher = {Pub}, "
        "address = {Ankara}, year = {1999}, isbn = {123}}"
    )
    assert item.item_type == BOOK
    assert item.creators == [Creator("Doe", "Jane", "editor")]
    assert (item.publisher, item.place, item.date, item.isbn) == ("Pub", "Ankara", "1999", "123")


@pytest.mark.parametrize("entry_type", ["misc", "online", "MISC"])
def test_import_web_page(entry_type):
    [item] = import_bibtex(
        f"@{entry_type}{{k, title = {{Page}}, url = {{https://a.org/x_y}}, "
        "urldate = {2024-01-02}, organization = {Site}}"
    )
    assert item.item_type == WEB_PAGE
    assert (item.url, item.access_date, item.publication) == ("https://a.org/x_y", "2024-01-02", "Site")


def test_import_howpublished_url():
    [item] = import_bibtex(r"@misc{k, title = {T}, howpublished = {\url{https://a.org}}}")
    assert item.url == "https://a.org" and item.publication == ""


@pytest.mark.parametrize(
    ("entry_type", "expected_type"),
    [("phdthesis", "Doctoral dissertation"), ("mastersthesis", "Master's thesis")],
)
def test_import_theses(entry_type, expected_type):
    [item] = import_bibtex(f"@{entry_type}{{k, author = {{Kara, İkranur}}, title = {{T}}, school = {{MSKÜ}}, year = {{2024}}}}")
    assert item.item_type == THESIS
    assert item.thesis_type == expected_type
    assert item.university == "MSKÜ"


def test_import_thesis_type_field_wins():
    [item] = import_bibtex("@phdthesis{k, title = {T}, type = {Doktora Tezi}}")
    assert item.thesis_type == "Doktora Tezi"


def test_import_latex_turkish_characters():
    [item] = import_bibtex(
        r"@article{k, author = {{\c{S}}ahin, G{\"u}l and Ya{\u{g}}{\c{c}}{\i}, Sema}, "
        r"title = {{\.I}stanbul'da {\"O}l{\c c}{\"u}m \& Test}}"
    )
    assert item.title == "İstanbul'da Ölçüm & Test"
    assert item.creators == [Creator("Şahin", "Gül"), Creator("Yağçı", "Sema")]


def test_import_utf8_and_bom():
    [item] = import_bibtex("\ufeff@book{k, title = {Çığ ve Öğün}, author = {Işık, Ümit}}")
    assert item.title == "Çığ ve Öğün" and item.creators == [Creator("Işık", "Ümit")]


def test_import_name_forms():
    [item] = import_bibtex(
        "@article{k, author = {John Smith and van der Berg, Anna and Ludwig van Beethoven and "
        "{World Health Organization} and Ford, Jr., Henry and Plato}}"
    )
    assert item.creators == [
        Creator("Smith", "John"),
        Creator("van der Berg", "Anna"),
        Creator("van Beethoven", "Ludwig"),
        Creator("World Health Organization", ""),
        Creator("Ford Jr.", "Henry"),
        Creator("Plato", ""),
    ]


def test_import_ignores_and_others():
    [item] = import_bibtex("@article{k, author = {Smith, J. and others}}")
    assert item.creators == [Creator("Smith", "J.")]


def test_import_string_macros_and_concatenation():
    text = '@string{jn = "Journal of Tests"}\n@article{k, journal = jn # " (Online)", title = "A {B} C"}'
    [item] = import_bibtex(text)
    assert item.publication == "Journal of Tests (Online)"
    assert item.title == "A B C"


def test_import_parentheses_entry_and_comment():
    text = "@comment{ignore me}\n@article(k, title = {Round}, year = {2001})"
    [item] = import_bibtex(text)
    assert item.title == "Round" and item.date == "2001"


def test_import_multiple_entries_and_unknown_types():
    items = import_bibtex(
        "@inproceedings{a, title={Conf}, booktitle={Proc. X}}\n"
        "@techreport{b, title={Report}, institution={Lab}}\n"
        "@unknowntype{c, title={U}, url={https://u.org}}"
    )
    assert [i.item_type for i in items] == [CONFERENCE_PAPER, BOOK, WEB_PAGE]
    assert items[0].publication == "Proc. X" and items[1].publisher == "Lab"


@pytest.mark.parametrize("text", ["", "   ", "not bibtex at all", "@article{broken, title = {no end"])
def test_import_garbage_never_crashes(text):
    assert isinstance(import_bibtex(text), list)


def test_import_entry_without_fields():
    items = import_bibtex("@article{onlykey,}")
    assert len(items) == 1 and items[0].title == ""


def test_import_translator_kept_in_extra_not_as_creator():
    [item] = import_bibtex(
        "@book{k, author = {Orwell, George}, translator = {Akgül, Celâl and Doe, Jane}, "
        "title = {1984}, note = {İlk not}}"
    )
    assert item.creators == [Creator("Orwell", "George")]
    assert item.extra == "İlk not\nTranslator: Akgül, Celâl; Doe, Jane"


def test_imported_roles_are_always_supported_by_the_model():
    items = import_bibtex(
        "@book{a, author = {A, B}, editor = {C, D}, translator = {E, F}, title = {T}}"
    )
    assert all(c.role in CREATOR_ROLES for i in items for c in i.creators)


def test_import_tex_logos():
    [item] = import_bibtex(r"@book{k, title = {Using {\TeX} and \LaTeX{} with \BibTeX\ files, \LaTeXe}}")
    assert item.title == "Using TeX and LaTeX with BibTeX files, LaTeX2e"


def test_import_abstract_keeps_paragraphs():
    [item] = import_bibtex(
        "@article{k, title = {T}, abstract = {First paragraph\n   continues.\n\n\n   Second   paragraph.}}"
    )
    assert item.abstract == "First paragraph\ncontinues.\n\nSecond paragraph."


def test_round_trip_multiline_abstract_and_extra():
    original = Item(
        item_type="journalArticle",
        title="T",
        abstract="Birinci paragraf.\n\nİkinci paragraf: %50 & daha fazla.",
        extra="Satır 1\nSatır 2",
    )
    [restored] = import_bibtex(export_bibtex([original]))
    assert restored.abstract == original.abstract
    assert restored.extra == original.extra


# --------------------------------------------------------------------------- #
# Export
# --------------------------------------------------------------------------- #
def test_export_entry_types_and_fields():
    text = export_bibtex(make_items())
    assert re.findall(r"^@(\w+)\{", text, re.M) == ["article", "book", "misc", "mastersthesis"]
    assert "author = {Kara, İkranur and Yağçı, Sema Nur}" in text
    assert "pages = {101--118}" in text
    assert "editor = {Şahin, Gül}" in text
    assert "author = {{World Health Organization}}" in text
    assert "school = {Muğla Sıtkı Koçman Üniversitesi}" in text
    assert "keywords = {testing, çığ}" in text


def test_export_keeps_utf8_and_escapes_specials():
    text = export_bibtex(make_items())
    assert "Yazılım testinde çığır açan yöntemler" in text
    assert r"abstract = {Özet: \%50 daha hızlı.}" in text
    # URLs and DOIs are written verbatim
    assert "url = {https://example.org/article?id=1&lang=tr}" in text
    text.encode("utf-8")  # must be encodable as UTF-8


def test_export_unique_citation_keys():
    article = make_items()[0]
    text = export_bibtex([article, article, article])
    keys = re.findall(r"^@\w+\{([^,]+),", text, re.M)
    assert keys == ["kara2021yazilim", "kara2021yazilima", "kara2021yazilimb"]


def test_export_key_for_item_without_author_or_date():
    text = export_bibtex([Item(item_type="book", title="The Untold"), Item(item_type="book", title="")])
    assert re.findall(r"^@\w+\{([^,]+),", text, re.M) == ["anonuntold", "anon"]


def test_export_empty_list():
    assert export_bibtex([]) == ""


def test_export_does_not_write_default_thesis_type():
    text = export_bibtex([make_items()[3]])
    assert "type =" not in text


def test_latex_escape_and_decode_are_inverse():
    raw = r"50% & $5 #1 a_b {x} ~y^ c:\path"
    assert latex_decode(latex_escape(raw)) == raw


# --------------------------------------------------------------------------- #
# Round trip
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("index", range(4), ids=["article", "book", "webpage", "thesis"])
def test_round_trip_each_type(index):
    original = make_items()[index]
    [restored] = import_bibtex(export_bibtex([original]))
    for name in COMPARED_FIELDS:
        assert getattr(restored, name) == getattr(original, name), name


def test_round_trip_special_characters():
    original = Item(
        item_type="journalArticle",
        title=r"C++ & C# for 100% coverage_{test} ~ ^ \ $",
        creators=[Creator("O'Brien", "Seán"), Creator("Smith, Jr.", "John")],
        extra="Not: {önemli}",
    )
    [restored] = import_bibtex(export_bibtex([original]))
    assert restored.title == original.title
    assert restored.creators == original.creators
    assert restored.extra == original.extra


def test_round_trip_many_items_keeps_order():
    items = make_items() * 2
    restored = import_bibtex(export_bibtex(items))
    assert [i.title for i in restored] == [i.title for i in items]


# --------------------------------------------------------------------------- #
# Repository integration (mocked repository, no real DB)
# --------------------------------------------------------------------------- #
def test_import_then_save_through_repository():
    class StubRepo:
        def __init__(self):
            self.saved: list[Item] = []

        def add_item(self, item: Item) -> int:
            self.saved.append(item)
            return len(self.saved)

        def list_items(self, **filters) -> list[Item]:
            return list(self.saved)

    repo = StubRepo()
    for item in import_bibtex(export_bibtex(make_items())):
        repo.add_item(item)
    assert len(repo.list_items()) == 4
    assert export_bibtex(repo.list_items()) == export_bibtex(make_items())


def test_conference_papers_and_chapters_round_trip():
    items = [
        Item("conferencePaper", "Paper", [Creator("Smith", "Jane")], "2017", "Proc. X", pages="1-9"),
        Item("bookSection", "Chapter", [Creator("Smith", "Jane"), Creator("Kaya", "Ali", "editor")],
             "2016", "Big Book", publisher="Springer"),
    ]
    text = export_bibtex(items)
    assert "@inproceedings{" in text and "@incollection{" in text and "booktitle = {Proc. X}" in text
    assert import_bibtex(text) == items
