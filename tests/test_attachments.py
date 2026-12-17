"""Tests for finding an item's PDF attachment."""

import pytest

from app.db import fake_repository as repo
from app.models import Attachment, Item
from app.services.attachments import AttachmentMissing, get_pdf_path, list_pdf_paths


@pytest.fixture(autouse=True)
def clean_repo():
    repo.reset()
    yield
    repo.reset()


def new_item() -> int:
    return repo.add_item(Item("journalArticle", "Paper"))


def attach(item_id: int, path) -> None:
    repo.add_attachment(Attachment(item_id, str(path), title="Full Text PDF"))


def test_no_pdf_returns_none(tmp_path):
    item_id = new_item()
    notes = tmp_path / "notes.txt"
    notes.write_text("not a pdf")
    attach(item_id, notes)  # other attachments are ignored

    assert get_pdf_path(item_id, repo) is None


def test_existing_pdf_returns_its_path(tmp_path):
    item_id = new_item()
    pdf = tmp_path / "paper.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    attach(item_id, pdf)

    assert get_pdf_path(item_id, repo) == str(pdf.resolve())


def test_missing_file_raises_with_expected_path(tmp_path):
    item_id = new_item()
    gone = tmp_path / "moved.pdf"
    attach(item_id, gone)

    with pytest.raises(AttachmentMissing) as error:
        get_pdf_path(item_id, repo)
    assert error.value.path == str(gone.resolve())


def test_several_pdfs_first_is_returned_and_all_are_listed(tmp_path):
    item_id = new_item()
    first, second = tmp_path / "a.pdf", tmp_path / "b.PDF"
    for pdf in (first, second):
        pdf.write_bytes(b"%PDF-1.4")
        attach(item_id, pdf)

    assert get_pdf_path(item_id, repo) == str(first.resolve())
    assert list_pdf_paths(item_id, repo) == [str(first.resolve()), str(second.resolve())]
