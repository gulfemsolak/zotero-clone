import pytest

from app.db import fake_repository, repository
from app.models import Attachment, Item, Note, SavedSearch
from app.services import fulltext
from app.services.duplicates import merge_items
from app.services.note_format import Paragraph, Run, serialize
from app.services.search import filter_items, query_with_tags


def write_pdf(path, text):
    """Write a one-page PDF holding this text."""
    stream = f"BT /F1 12 Tf 72 700 Td ({text}) Tj ET"
    objects = [
        "<</Type/Catalog/Pages 2 0 R>>",
        "<</Type/Pages/Kids[3 0 R]/Count 1>>",
        "<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R"
        "/Resources<</Font<</F1 5 0 R>>>>>>",
        f"<</Length {len(stream)}>>stream\n{stream}\nendstream",
        "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
    ]
    data, offsets = "%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(data))
        data += f"{number} 0 obj\n{body}\nendobj\n"
    start = len(data)
    data += "xref\n0 6\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offsets)
    data += f"trailer\n<</Root 1 0 R/Size 6>>\nstartxref\n{start}\n%%EOF\n"
    path.write_bytes(data.encode("latin-1"))
    return str(path)


@pytest.fixture(params=[fake_repository, repository])
def repo(request):
    module = request.param
    if module is repository:
        module.connect(":memory:")
    module.reset()
    yield module
    module.reset()


def test_extract_text(tmp_path):
    assert "quantum entanglement" in fulltext.extract_text(write_pdf(tmp_path / "a.pdf", "quantum entanglement"))
    assert fulltext.extract_text(str(tmp_path / "missing.pdf")) is None
    (tmp_path / "broken.pdf").write_bytes(b"not a pdf")
    assert fulltext.extract_text(str(tmp_path / "broken.pdf")) == ""


def test_join_broken_words():
    assert fulltext.join_broken_words("compu-\ntation and 10-\n20 and Smith-\nJones") == (
        "computation and 10-\n20 and Smith-\nJones")


def test_search_inside_pdfs(repo, tmp_path):
    first, second = repo.add_item(Item("book", "One")), repo.add_item(Item("book", "Two"))
    repo.add_attachment(Attachment(first, write_pdf(tmp_path / "a.pdf", "Quantum entanglement")))
    [waiting] = fulltext.pending_attachments(repo)
    repo.set_attachment_text(waiting.id, fulltext.extract_text(waiting.file_path))
    assert fulltext.pending_attachments(repo) == []
    assert [i.id for i in filter_items(repo, search="ENTANGLEMENT")] == [first]
    assert [i.id for i in filter_items(repo, search="fulltext:quantum")] == [first]
    assert [i.id for i in filter_items(repo, search="-fulltext:quantum")] == [second]


def test_note_markup_is_not_searched(repo):
    item_id = repo.add_item(Item("book", "One"))
    repo.add_note(Note(item_id, serialize([Paragraph([Run("very "), Run("important", bold=True)])])))
    assert len(filter_items(repo, search="very important")) == 1
    assert filter_items(repo, search="zotero-clone-note") == []


def test_saved_search_is_a_scope(repo):
    for title, kind, tags in (("Cats", "book", ["pet"]), ("Dogs", "book", ["pet"]), ("Cats", "thesis", [])):
        repo.add_item(Item(kind, title, tags=tags))
    saved = SavedSearch("Pets", query_with_tags("", ["pet"]), "book")
    assert saved.query == 'tag:"pet"'
    assert len(filter_items(repo, saved_search=saved)) == 2
    assert [i.title for i in filter_items(repo, saved_search=saved, search="dogs")] == ["Dogs"]


def test_merging_keeps_relations(repo):
    a, b, c = (repo.add_item(Item("book", title)) for title in "ABC")
    repo.add_relation(b, c)
    repo.add_relation(b, a)
    merge_items(a, b, repo)
    assert [i.id for i in repo.list_related(a)] == [c]
