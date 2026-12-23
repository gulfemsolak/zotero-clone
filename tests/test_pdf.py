"""Tests for app/services/pdf.py. Tiny PDFs are generated with pypdf in tmp_path."""

from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.errors import DependencyError
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.db import fake_repository
from app.models import Creator, Item
from app.services import pdf
from app.services.metadata import NetworkError


def make_pdf(path: Path, pages: list[str], title: str = "", author: str = "") -> str:
    """Write a PDF with one line of text per page and optional embedded metadata."""
    writer = PdfWriter()
    for text in pages:
        page = writer.add_blank_page(612, 792)
        font = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        # Brackets and backslashes have a special meaning inside PDF strings.
        safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET".encode("latin-1"))
        page.replace_contents(stream)
    metadata = {}
    if title:
        metadata["/Title"] = title
    if author:
        metadata["/Author"] = author
    if metadata:
        writer.add_metadata(metadata)
    with open(path, "wb") as file:
        writer.write(file)
    return str(path)


@pytest.fixture
def fake_fetch(monkeypatch):
    """Replace the Crossref call; record which DOIs were asked for."""
    asked = []

    def install(result=None, error=None):
        def fake(doi):
            asked.append(doi)
            if error:
                raise error
            return result

        monkeypatch.setattr(pdf, "fetch_by_doi", fake)
        return asked

    return install


def test_doi_in_text_uses_crossref(tmp_path, fake_fetch):
    crossref_item = Item("journalArticle", "Deep learning", doi="10.1038/nature14539")
    asked = fake_fetch(result=crossref_item)
    path = make_pdf(tmp_path / "paper.pdf", ["Nature 521 (doi:10.1038/nature14539)."],
                    title="Ignored embedded title")
    steps = []

    result = pdf.import_pdf(path, on_step=steps.append)

    assert asked == ["10.1038/nature14539"]
    assert result.item.title == "Deep learning"
    assert result.used_crossref and result.found_doi == "10.1038/nature14539"
    assert steps == ["Reading PDF", "Searching DOI", "Fetching metadata"]


def test_only_first_two_pages_are_searched(tmp_path, fake_fetch):
    asked = fake_fetch(result=Item("journalArticle", "unused"))
    path = make_pdf(tmp_path / "long.pdf", ["intro", "methods", "doi:10.1038/nature14539"])

    result = pdf.import_pdf(path)

    assert asked == []
    assert result.found_doi == "" and result.item.title == "long"


def test_offline_falls_back_to_embedded_metadata_but_keeps_doi(tmp_path, fake_fetch):
    fake_fetch(error=NetworkError("offline"))
    path = make_pdf(tmp_path / "x.pdf", ["doi:10.1038/nature14539"],
                    title="Deep Learning Review", author="LeCun, Yann; Yoshua Bengio")

    result = pdf.import_pdf(path)

    assert not result.used_crossref
    assert result.item.title == "Deep Learning Review"
    assert result.item.doi == "10.1038/nature14539"
    assert [(c.last_name, c.first_name) for c in result.item.creators] == [
        ("LeCun", "Yann"), ("Bengio", "Yoshua")]


def test_no_doi_and_no_metadata_uses_file_name(tmp_path, fake_fetch):
    asked = fake_fetch(result=None)
    path = make_pdf(tmp_path / "my_thesis_draft.pdf", ["just some text"])

    result = pdf.import_pdf(path)

    assert asked == []
    assert result.item.title == "my thesis draft"
    assert result.item.item_type == "journalArticle"
    assert result.item.creators == []


def test_not_a_pdf_or_missing_file_raises(tmp_path):
    fake = tmp_path / "notes.pdf"
    fake.write_text("this is not a pdf")
    with pytest.raises(pdf.PdfImportError):
        pdf.import_pdf(str(fake))
    with pytest.raises(pdf.PdfImportError):
        pdf.import_pdf(str(tmp_path / "missing.pdf"))


def test_parse_authors_handles_both_name_orders():
    assert pdf.parse_authors("Smith, John; Jane  Doe ;") == [
        Creator("Smith", "John"), Creator("Doe", "Jane")]
    assert pdf.parse_authors("") == []


def test_copy_to_attachments_creates_folder_and_avoids_clashes(tmp_path):
    source = tmp_path / "paper.pdf"
    source.write_bytes(b"%PDF-1.4 test")
    folder = tmp_path / "data" / "attachments"

    first = pdf.copy_to_attachments(str(source), folder)
    second = pdf.copy_to_attachments(str(source), folder)

    assert Path(first) == folder / "paper.pdf"
    assert Path(second) == folder / "paper_1.pdf"
    assert Path(second).read_bytes() == b"%PDF-1.4 test"


def test_no_doi_takes_year_from_first_page(tmp_path, fake_fetch):
    fake_fetch(result=None)
    path = make_pdf(tmp_path / "paper.pdf",
                    ["Proceedings of ICML 2019, pages 12015-12030", "Received 1987"])

    result = pdf.import_pdf(path)

    assert result.item.date == "2019"


def test_no_year_on_first_page_leaves_date_empty(tmp_path, fake_fetch):
    fake_fetch(result=None)
    path = make_pdf(tmp_path / "paper.pdf", ["no year here", "Published 2001"])

    assert pdf.import_pdf(path).item.date == ""


def test_find_year_skips_non_years_and_future_years():
    assert pdf.find_year("Report 3021, pages 12015-12030, (c) 1998 ACM") == "1998"
    assert pdf.find_year("To appear in 2099. Draft of 2024.") == "2024"
    assert pdf.find_year("1899 and 2150") == ""


# --- attach_pdf_to_item: a PDF for an item that is already in the library ---


@pytest.fixture
def repo():
    fake_repository.reset()
    yield fake_repository
    fake_repository.reset()


def files_in(folder: Path) -> list[str]:
    return sorted(file.name for file in folder.iterdir()) if folder.exists() else []


def test_attach_copies_and_records_without_changing_the_item(tmp_path, repo, fake_fetch):
    asked = fake_fetch(result=Item("book", "From Crossref"))
    item_id = repo.add_item(Item("thesis", "My title", doi="10.1/mine"))
    path = make_pdf(tmp_path / "paper.pdf", ["doi:10.1038/nature14539"], title="Other title")
    folder = tmp_path / "attachments"

    pdf.attach_pdf_to_item(path, item_id, repo, folder)

    [attachment] = repo.list_attachments(item_id)
    assert Path(attachment.file_path) == (folder / "paper.pdf").resolve()
    assert files_in(folder) == ["paper.pdf"]
    assert asked == []  # nothing is looked up online
    [item] = repo.list_items()
    assert (item.item_type, item.title, item.doi) == ("thesis", "My title", "10.1/mine")


@pytest.mark.parametrize("name, content", [
    ("text.pdf", b"this is not a pdf"),
    ("empty.pdf", b""),
    # pypdf opens this one and only fails when the pages are read.
    ("no_root.pdf", b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\nstartxref\n5\n%%EOF"),
])
def test_attach_broken_pdf_leaves_no_copy_and_no_record(tmp_path, repo, name, content):
    item_id = repo.add_item(Item("book", "Book"))
    broken = tmp_path / name
    broken.write_bytes(content)
    folder = tmp_path / "attachments"

    with pytest.raises(pdf.PdfImportError):
        pdf.attach_pdf_to_item(str(broken), item_id, repo, folder)

    assert files_in(folder) == []
    assert repo.list_attachments(item_id) == []


def test_attach_needs_the_pdf_extension(tmp_path, repo):
    item_id = repo.add_item(Item("book", "Book"))
    path = make_pdf(tmp_path / "paper.bin", ["text"])
    with pytest.raises(pdf.PdfImportError):
        pdf.attach_pdf_to_item(path, item_id, repo, tmp_path / "attachments")
    assert repo.list_attachments(item_id) == []


def test_attach_same_file_name_keeps_the_first_copy(tmp_path, repo):
    first_item = repo.add_item(Item("book", "One"))
    second_item = repo.add_item(Item("book", "Two"))
    (tmp_path / "other").mkdir()
    first = make_pdf(tmp_path / "paper.pdf", ["first"])
    second = make_pdf(tmp_path / "other" / "paper.pdf", ["second"])
    folder = tmp_path / "attachments"

    pdf.attach_pdf_to_item(first, first_item, repo, folder)
    pdf.attach_pdf_to_item(second, second_item, repo, folder)

    assert (folder / "paper.pdf").read_bytes() == Path(first).read_bytes()
    assert (folder / "paper_1.pdf").read_bytes() == Path(second).read_bytes()
    assert repo.list_attachments(second_item)[0].file_path.endswith("paper_1.pdf")


def test_attach_to_missing_item_removes_only_the_new_copy(tmp_path, repo):
    path = make_pdf(tmp_path / "paper.pdf", ["text"])
    folder = tmp_path / "attachments"
    folder.mkdir()
    (folder / "paper.pdf").write_bytes(b"someone else's file")

    with pytest.raises(KeyError):
        pdf.attach_pdf_to_item(path, 999, repo, folder)

    assert files_in(folder) == ["paper.pdf"]
    assert (folder / "paper.pdf").read_bytes() == b"someone else's file"
    assert Path(path).exists()  # the user's own file is never touched


@pytest.mark.parametrize("user_password", ["secret", ""])
def test_attach_accepts_a_password_protected_pdf(tmp_path, repo, user_password):
    item_id = repo.add_item(Item("book", "Book"))
    writer = PdfWriter()
    writer.add_blank_page(100, 100)
    writer.encrypt(user_password, owner_password="owner", algorithm="RC4-128")
    path = tmp_path / "locked.pdf"
    with open(path, "wb") as file:
        writer.write(file)
    assert PdfReader(path).is_encrypted

    pdf.attach_pdf_to_item(str(path), item_id, repo, tmp_path / "attachments")

    assert len(repo.list_attachments(item_id)) == 1


def test_attach_accepts_aes_when_pypdf_cannot_decrypt_it(tmp_path, repo, monkeypatch):
    # Writing a real AES PDF needs the cryptography package, which is not a
    # project dependency, so pypdf's error is simulated.
    def cannot_decrypt(path):
        raise DependencyError("cryptography>=3.1 is required for AES algorithm")

    monkeypatch.setattr(pdf, "_open_pdf", cannot_decrypt)
    item_id = repo.add_item(Item("book", "Book"))
    path = make_pdf(tmp_path / "aes.pdf", ["text"])

    pdf.attach_pdf_to_item(path, item_id, repo, tmp_path / "attachments")

    assert len(repo.list_attachments(item_id)) == 1
