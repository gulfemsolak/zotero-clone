"""Tests for app/services/bibliography.py (Task 4: APA 7 and IEEE)."""
from __future__ import annotations

import pytest

from app import models
from app.models import Creator, Item
from app.services import bibliography
from app.services.bibliography import (
    BOOK,
    JOURNAL_ARTICLE,
    THESIS,
    WEB_PAGE,
    format_apa,
    format_bibliography,
    format_ieee,
    normalize_item_type,
    parse_date,
)


def people(*names: str, role: str = "author") -> list[Creator]:
    """people("Kara, İkranur", "WHO") -> Creator list ('Last, First' or a single name)."""
    result = []
    for name in names:
        last, _, first = name.partition(", ")
        result.append(Creator(last_name=last, first_name=first, role=role))
    return result


@pytest.fixture
def article() -> Item:
    return Item(
        item_type="Journal Article",
        title="Deep learning for citation analysis",
        date="2021-03-15",
        publication="Journal of Informetrics",
        volume="15",
        issue="2",
        pages="101-118",
        doi="https://doi.org/10.1016/j.joi.2021.101118",
        creators=people("Kara, İkranur", "Yağçı, Sema Nur", "Smith, John R."),
    )


@pytest.fixture
def book() -> Item:
    return Item(
        item_type="book",
        title="Python ile Yazılım Testi",
        date="2019",
        publisher="Seçkin Yayıncılık",
        place="Ankara",
        creators=people("Öztürk, Ali"),
    )


@pytest.fixture
def webpage() -> Item:
    return Item(
        item_type="Web Page",
        title="Getting started",
        date="2023-05-14",
        publication="Zotero Documentation",
        url="https://www.zotero.org/support/quick_start_guide",
        access_date="2026-12-01",
        creators=people("Stillman, Dan"),
    )


@pytest.fixture
def thesis() -> Item:
    return Item(
        item_type="thesis",
        title="Kaynak yönetim sistemlerinin test edilmesi",
        date="2024",
        university="Muğla Sıtkı Koçman Üniversitesi",
        place="Muğla",
        thesis_type="PhD",
        creators=people("Kara, İkranur"),
    )


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Journal Article", JOURNAL_ARTICLE),
        ("journal_article", JOURNAL_ARTICLE),
        ("journalArticle", JOURNAL_ARTICLE),
        ("BOOK", BOOK),
        ("Web Page", WEB_PAGE),
        ("web_page", WEB_PAGE),
        ("webpage", WEB_PAGE),
        ("Thesis", THESIS),
        ("podcast", ""),
        (None, ""),
    ],
)
def test_normalize_item_type(raw, expected):
    assert normalize_item_type(raw) == expected


def test_type_constants_match_models():
    from app import models
    from app.services import bibliography

    assert bibliography.ITEM_TYPES is models.ITEM_TYPES
    assert {
        JOURNAL_ARTICLE, BOOK, WEB_PAGE, THESIS,
        bibliography.CONFERENCE_PAPER, bibliography.BOOK_SECTION,
    } == set(models.ITEM_TYPES)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2020", (2020, None, None)),
        ("2020-05", (2020, 5, None)),
        ("2020-05-14", (2020, 5, 14)),
        ("14.05.2020", (2020, 5, 14)),
        ("May 14, 2020", (2020, 5, 14)),
        ("14 Mayıs 2020", (2020, 5, 14)),
        ("2020-13-40", (2020, None, None)),
        ("", (None, None, None)),
        ("unknown", (None, None, None)),
    ],
)
def test_parse_date(raw, expected):
    assert parse_date(raw) == expected


# --------------------------------------------------------------------------- #
# APA 7 — four item types
# --------------------------------------------------------------------------- #
def test_apa_journal_article(article):
    assert format_apa(article) == (
        "Kara, İ., Yağçı, S. N., & Smith, J. R. (2021). Deep learning for citation analysis. "
        "Journal of Informetrics, 15(2), 101–118. https://doi.org/10.1016/j.joi.2021.101118"
    )


def test_apa_book(book):
    assert format_apa(book) == "Öztürk, A. (2019). Python ile Yazılım Testi. Seçkin Yayıncılık."


def test_apa_webpage_uses_full_date(webpage):
    assert format_apa(webpage) == (
        "Stillman, D. (2023, May 14). Getting started. Zotero Documentation. "
        "https://www.zotero.org/support/quick_start_guide"
    )


def test_apa_webpage_without_date_uses_retrieved(webpage):
    webpage.date = ""
    assert format_apa(webpage) == (
        "Stillman, D. (n.d.). Getting started. Zotero Documentation. "
        "Retrieved December 1, 2026, from https://www.zotero.org/support/quick_start_guide"
    )


def test_apa_thesis_doctoral(thesis):
    assert format_apa(thesis) == (
        "Kara, İ. (2024). Kaynak yönetim sistemlerinin test edilmesi "
        "[Doctoral dissertation, Muğla Sıtkı Koçman Üniversitesi]."
    )


def test_apa_thesis_masters_turkish_label(thesis):
    thesis.thesis_type = "Yüksek Lisans Tezi"
    assert "[Master's thesis, Muğla Sıtkı Koçman Üniversitesi]" in format_apa(thesis)


def test_apa_thesis_without_university_or_type(thesis):
    thesis.university = ""
    thesis.thesis_type = ""
    assert format_apa(thesis).endswith("test edilmesi [Thesis].")


# --------------------------------------------------------------------------- #
# APA 7 — authors
# --------------------------------------------------------------------------- #
def test_apa_one_author(book):
    assert format_apa(book).startswith("Öztürk, A. (2019).")


def test_apa_two_authors(article):
    article.creators = people("Kara, İkranur", "Yağçı, Sema Nur")
    assert format_apa(article).startswith("Kara, İ., & Yağçı, S. N. (2021).")


def test_apa_twenty_one_authors_uses_ellipsis(article):
    article.creators = people(*[f"Author{i}, A" for i in range(1, 22)])
    text = format_apa(article)
    assert "Author19, A., . . . Author21, A. (2021)." in text
    assert "Author20" not in text


def test_apa_hyphenated_first_name(book):
    book.creators = people("Sartre, Jean-Paul")
    assert format_apa(book).startswith("Sartre, J.-P. (2019).")


def test_apa_corporate_author(book):
    book.creators = people("World Health Organization")
    book.publisher = "World Health Organization"
    # publisher equal to author is omitted (APA 7)
    assert format_apa(book) == "World Health Organization. (2019). Python ile Yazılım Testi."


def test_apa_editors_when_no_author(book):
    book.creators = people("Kara, İkranur", "Yağçı, Sema Nur", role="editor")
    assert format_apa(book).startswith("Kara, İ., & Yağçı, S. N. (Eds.). (2019).")


def test_apa_no_author_moves_title_first(article):
    article.creators = []
    assert format_apa(article).startswith("Deep learning for citation analysis. (2021). Journal of")


# --------------------------------------------------------------------------- #
# APA 7 — missing fields
# --------------------------------------------------------------------------- #
def test_apa_no_date(article):
    article.date = ""
    assert "(n.d.)" in format_apa(article)


def test_apa_no_doi_falls_back_to_url(article):
    article.doi = ""
    article.url = "https://example.org/paper"
    assert format_apa(article).endswith("101–118. https://example.org/paper")


def test_apa_no_pages_no_issue(article):
    article.pages = ""
    article.issue = ""
    assert "Journal of Informetrics, 15. https://doi.org" in format_apa(article)


def test_apa_doi_prefix_variants(article):
    for raw in ("doi:10.1/x", "https://dx.doi.org/10.1/x", "10.1/x"):
        article.doi = raw
        assert format_apa(article).endswith("https://doi.org/10.1/x")


def test_apa_title_with_question_mark_gets_no_extra_period(article):
    article.title = "Is testing enough?"
    assert "Is testing enough? Journal" in format_apa(article)


# --------------------------------------------------------------------------- #
# IEEE — four item types
# --------------------------------------------------------------------------- #
def test_ieee_journal_article(article):
    assert format_ieee(article) == (
        'İ. Kara, S. N. Yağçı, and J. R. Smith, "Deep learning for citation analysis," '
        "Journal of Informetrics, vol. 15, no. 2, pp. 101–118, Mar. 2021, "
        "doi: 10.1016/j.joi.2021.101118."
    )


def test_ieee_book(book):
    assert format_ieee(book) == "A. Öztürk, Python ile Yazılım Testi. Ankara: Seçkin Yayıncılık, 2019."


def test_ieee_webpage(webpage):
    assert format_ieee(webpage) == (
        'D. Stillman, "Getting started," Zotero Documentation. Accessed: Dec. 1, 2026. '
        "[Online]. Available: https://www.zotero.org/support/quick_start_guide"
    )


def test_ieee_thesis(thesis):
    assert format_ieee(thesis) == (
        'İ. Kara, "Kaynak yönetim sistemlerinin test edilmesi," Ph.D. dissertation, '
        "Muğla Sıtkı Koçman Üniversitesi, Muğla, 2024."
    )


def test_ieee_masters_thesis(thesis):
    thesis.thesis_type = "Master's thesis"
    assert "M.S. thesis" in format_ieee(thesis)


# --------------------------------------------------------------------------- #
# IEEE — authors and missing fields
# --------------------------------------------------------------------------- #
def test_ieee_two_authors(article):
    article.creators = people("Kara, İkranur", "Yağçı, Sema Nur")
    assert format_ieee(article).startswith('İ. Kara and S. N. Yağçı, "Deep')


def test_ieee_six_authors_listed_seven_uses_et_al(article):
    article.creators = people(*[f"Author{i}, A" for i in range(1, 7)])
    assert "A. Author5, and A. Author6," in format_ieee(article)
    article.creators = people(*[f"Author{i}, A" for i in range(1, 8)])
    assert format_ieee(article).startswith('A. Author1 et al., "Deep')


def test_ieee_single_page(article):
    article.pages = "42"
    assert "p. 42," in format_ieee(article)


def test_ieee_no_doi_uses_online_url(article):
    article.doi = ""
    article.url = "https://example.org/p"
    assert format_ieee(article).endswith("Mar. 2021. [Online]. Available: https://example.org/p")


def test_ieee_book_without_place_publisher_date(book):
    book.place = book.publisher = book.date = ""
    assert format_ieee(book) == "A. Öztürk, Python ile Yazılım Testi."


def test_ieee_editor(book):
    book.creators = people("Kara, İkranur", role="editor")
    assert format_ieee(book).startswith("İ. Kara, Ed., Python")


# --------------------------------------------------------------------------- #
# Robustness: empty/None fields, unknown types, every type x style
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("item_type", ["Journal Article", "Book", "Web Page", "Thesis", "unknown", ""])
@pytest.mark.parametrize("formatter", [format_apa, format_ieee])
def test_empty_items_never_crash(item_type, formatter):
    text = formatter(Item(item_type=item_type, title=""))
    assert text and "None" not in text
    assert "[Untitled]" in text


@pytest.mark.parametrize("formatter", [format_apa, format_ieee])
def test_none_values_are_tolerated(formatter, article):
    for name in ("date", "publication", "volume", "issue", "pages", "doi", "url"):
        setattr(article, name, None)
    article.creators = [Creator(last_name="", first_name=""), Creator(last_name="Kara", first_name="")]
    text = formatter(article)
    assert "None" not in text and "Kara" in text


def test_unknown_type_uses_generic_format():
    item = Item(item_type="podcast", title="Episode 1", date="2022", publisher="Radio",
                creators=people("Kara, İkranur"))
    assert format_apa(item) == "Kara, İ. (2022). Episode 1. Radio."
    assert format_ieee(item) == 'İ. Kara, "Episode 1," Radio, 2022.'


# --------------------------------------------------------------------------- #
# Whole bibliography
# --------------------------------------------------------------------------- #
def test_format_bibliography_apa_is_sorted(article, book, thesis):
    lines = format_bibliography([book, article, thesis], "APA").splitlines()
    assert [line.split(",")[0] for line in lines] == ["Kara", "Kara", "Öztürk"]
    assert lines[0].startswith("Kara, İ. (2024)") or lines[0].startswith("Kara, İ., Yağçı")


def test_format_bibliography_apa_sorts_turkish_letters_with_base_letter():
    items = [
        Item(item_type="book", title="Z", creators=people("Zengin, Ali")),
        Item(item_type="book", title="S", creators=people("Şahin, Gül")),
        Item(item_type="book", title="O", creators=people("Öztürk, Can")),
        Item(item_type="book", title="I", creators=people("Işık, Deniz")),
        Item(item_type="book", title="T", creators=people("Tan, Ece")),
    ]
    names = [line.split(",")[0] for line in format_bibliography(items, "apa").splitlines()]
    assert names == ["Işık", "Öztürk", "Şahin", "Tan", "Zengin"]


def test_format_bibliography_ieee_is_numbered(article, book):
    lines = format_bibliography([article, book], "ieee").splitlines()
    assert lines[0].startswith("[1] İ. Kara") and lines[1].startswith("[2] A. Öztürk")


def test_format_bibliography_unknown_style():
    with pytest.raises(ValueError):
        format_bibliography([], "vancouver")


def test_services_work_with_repository_output(article, book):
    """Integration-style: services take whatever repo.list_items() returns."""

    class StubRepo:
        def list_items(self, **filters):
            return [article, book]

    references = [format_apa(i) for i in StubRepo().list_items(tag="python")]
    assert len(references) == 2 and references[1].startswith("Öztürk")


# --- More styles and types ---------------------------------------------------------

AUTHORS = [Creator("Smith", "John Paul"), Creator("Lee", "Ann")]
ARTICLE = Item("journalArticle", "Deep nets", AUTHORS, "2020-05-14", "Nature",
               volume="12", issue="3", pages="45-60", doi="10.1/x")
CHAPTER = Item("bookSection", "Chapter one",
               AUTHORS[:1] + [Creator("Kaya", "Ali", "editor"), Creator("Öz", "Naz", "editor")],
               "2016", "Big book", pages="7-9", publisher="Springer", place="Berlin")


@pytest.mark.parametrize("item, style, expected", [
    (ARTICLE, "mla", 'Smith, John Paul, and Ann Lee. "Deep nets." Nature, vol. 12, no. 3, '
                     '14 May 2020, pp. 45–60, https://doi.org/10.1/x.'),
    (ARTICLE, "chicago", 'Smith, John Paul, and Ann Lee. 2020. "Deep nets." Nature 12 (3): 45–60. '
                         'https://doi.org/10.1/x.'),
    (ARTICLE, "harvard", "Smith, J.P. and Lee, A. (2020) 'Deep nets', Nature, 12(3), pp. 45–60. "
                         "Available at: https://doi.org/10.1/x."),
    (CHAPTER, "apa", "Smith, J. P. (2016). Chapter one. In A. Kaya & N. Öz (Eds.), Big book "
                     "(pp. 7–9). Springer."),
    (CHAPTER, "ieee", 'J. P. Smith, "Chapter one," in Big book, A. Kaya and N. Öz, Eds., '
                      'Berlin: Springer, 2016, pp. 7–9.'),
    (CHAPTER, "mla", 'Smith, John Paul. "Chapter one." Big book, edited by Ali Kaya and Naz Öz, '
                     'Springer, 2016, pp. 7–9.'),
    (CHAPTER, "chicago", 'Smith, John Paul. 2016. "Chapter one." In Big book, edited by Ali Kaya '
                         'and Naz Öz, 7–9. Berlin: Springer.'),
    (CHAPTER, "harvard", "Smith, J.P. (2016) 'Chapter one', in Kaya, A. and Öz, N. (eds) Big book. "
                         "Berlin: Springer, pp. 7–9."),
])
def test_new_styles_and_types(item, style, expected):
    assert bibliography.format_reference(item, style) == expected


def test_every_style_accepts_almost_empty_items_of_every_type():
    for style in bibliography.STYLES:
        for item_type in models.ITEM_TYPES + ("unknown",):
            for item in (Item(item_type, ""), Item(item_type, "Why?", [Creator("Editor", "", "editor")])):
                text = bibliography.format_reference(item, style)
                assert text and ".." not in text and ",," not in text and " ." not in text


def test_new_styles_sort_the_bibliography():
    lines = format_bibliography([Item("book", "Z", [Creator("Şen")]), Item("book", "A", [Creator("Ak")])], "mla")
    assert lines.splitlines()[0].startswith("Ak")


def test_intext_citations():
    assert bibliography.format_intext(ARTICLE, "mla") == ("(Smith and Lee)", "Smith and Lee")
    assert bibliography.format_intext(ARTICLE, "chicago") == ("(Smith and Lee 2020)", "Smith and Lee (2020)")
    assert bibliography.format_intext(ARTICLE, "harvard") == ("(Smith and Lee, 2020)", "Smith and Lee (2020)")
