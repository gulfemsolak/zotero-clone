"""Tests for finding an item's PDF attachment."""

from pathlib import Path

import pytest

from app.db import fake_repository as repo
from app.models import Attachment, Item
from app.services import attachments
from app.services import pdf as pdf_service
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


def test_default_attachments_dir_is_under_project_root():
    root = Path(__file__).resolve().parents[1]
    assert attachments.PROJECT_ROOT == root
    assert attachments.ATTACHMENTS_DIR == root / "data" / "attachments"
    assert pdf_service.copy_to_attachments.__defaults__ == (attachments.ATTACHMENTS_DIR,)


def test_relative_paths_resolve_from_project_root_not_cwd(tmp_path, monkeypatch):
    project = tmp_path / "project"
    stored_file = project / "data" / "attachments" / "paper.pdf"
    stored_file.parent.mkdir(parents=True)
    stored_file.write_bytes(b"%PDF-1.4")
    monkeypatch.setattr(attachments, "PROJECT_ROOT", project)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)  # the app was started from another folder

    item_id = new_item()
    attach(item_id, "data/attachments/paper.pdf")

    assert get_pdf_path(item_id, repo) == str(stored_file.resolve())


def test_copy_stores_relative_path_that_opens_from_any_cwd(tmp_path, monkeypatch):
    project = tmp_path / "project"
    monkeypatch.setattr(attachments, "PROJECT_ROOT", project)
    source = tmp_path / "download" / "paper.pdf"
    source.parent.mkdir()
    source.write_bytes(b"%PDF-1.4")

    stored = pdf_service.copy_to_attachments(str(source), project / "data" / "attachments")
    assert stored == "data/attachments/paper.pdf"

    monkeypatch.chdir(source.parent)
    item_id = new_item()
    attach(item_id, stored)
    expected = project / "data" / "attachments" / "paper.pdf"
    assert get_pdf_path(item_id, repo) == str(expected.resolve())
