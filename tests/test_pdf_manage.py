"""Tests for removing/replacing PDF attachments and managed disk cleanup."""

from __future__ import annotations

from pathlib import Path

import pytest
from pypdf import PdfWriter

from app.db import fake_repository, repository
from app.models import Attachment, Item
from app.services.attachments import (
    empty_trash_with_files,
    permanently_delete_item_with_files,
    remove_attachment,
    to_absolute_path,
    to_stored_path,
)
from app.services.pdf import PdfImportError, attach_pdf_to_item, replace_pdf_attachment


def _make_pdf(path: Path) -> Path:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    with open(path, "wb") as fh:
        writer.write(fh)
    return path


@pytest.fixture(params=[fake_repository, repository], ids=["fake", "sqlite"])
def repo(request):
    mod = request.param
    if mod is repository:
        mod.connect(":memory:")
    mod.reset()
    return mod


def test_remove_attachment_deletes_managed_file(repo, tmp_path: Path) -> None:
    managed_dir = tmp_path / "attachments"
    source_pdf = _make_pdf(tmp_path / "paper.pdf")
    item_id = repo.add_item(Item("journalArticle", "Test Paper"))

    att = attach_pdf_to_item(str(source_pdf), item_id, repo, folder=managed_dir)
    copied = Path(to_absolute_path(att.file_path))
    assert copied.is_file()

    deleted_file = remove_attachment(att, repo, folder=managed_dir)
    assert deleted_file is True
    assert not copied.exists()
    assert source_pdf.is_file()
    assert repo.list_attachments(item_id) == []


def test_remove_attachment_keeps_unmanaged_demo_file(repo, tmp_path: Path) -> None:
    managed_dir = tmp_path / "attachments"
    demo_dir = tmp_path / "demo_pdfs"
    demo_dir.mkdir()
    demo_pdf = _make_pdf(demo_dir / "demo.pdf")
    item_id = repo.add_item(Item("journalArticle", "Demo Paper"))

    att = Attachment(item_id, to_stored_path(demo_pdf), title="Full Text PDF")
    repo.add_attachment(att)

    deleted_file = remove_attachment(att, repo, folder=managed_dir)
    assert deleted_file is False
    assert demo_pdf.is_file()
    assert repo.list_attachments(item_id) == []


def test_replace_pdf_replaces_record_and_removes_old_managed_file(
    repo, tmp_path: Path
) -> None:
    managed_dir = tmp_path / "attachments"
    pdf_v1 = _make_pdf(tmp_path / "v1.pdf")
    pdf_v2 = _make_pdf(tmp_path / "v2.pdf")
    item_id = repo.add_item(Item("book", "Book"))

    old_att = attach_pdf_to_item(str(pdf_v1), item_id, repo, folder=managed_dir)
    old_file = Path(to_absolute_path(old_att.file_path))

    new_att = replace_pdf_attachment(old_att, str(pdf_v2), repo, folder=managed_dir)
    new_file = Path(to_absolute_path(new_att.file_path))

    assert not old_file.exists()
    assert new_file.is_file()
    stored = repo.list_attachments(item_id)
    assert len(stored) == 1
    assert stored[0].id == new_att.id


def test_replace_pdf_invalid_file_preserves_original(repo, tmp_path: Path) -> None:
    managed_dir = tmp_path / "attachments"
    pdf_v1 = _make_pdf(tmp_path / "v1.pdf")
    bad_file = tmp_path / "notes.txt"
    bad_file.write_text("not a pdf", encoding="utf-8")
    item_id = repo.add_item(Item("book", "Book"))

    old_att = attach_pdf_to_item(str(pdf_v1), item_id, repo, folder=managed_dir)
    old_file = Path(to_absolute_path(old_att.file_path))

    with pytest.raises(PdfImportError):
        replace_pdf_attachment(old_att, str(bad_file), repo, folder=managed_dir)

    assert old_file.is_file()
    assert len(repo.list_attachments(item_id)) == 1


def test_permanent_delete_and_empty_trash_clean_managed_files(
    repo, tmp_path: Path
) -> None:
    managed_dir = tmp_path / "attachments"
    p1 = _make_pdf(tmp_path / "one.pdf")
    p2 = _make_pdf(tmp_path / "two.pdf")
    p3 = _make_pdf(tmp_path / "keep.pdf")

    id1 = repo.add_item(Item("journalArticle", "One"))
    id2 = repo.add_item(Item("journalArticle", "Two"))
    id3 = repo.add_item(Item("journalArticle", "Keep"))

    a1 = attach_pdf_to_item(str(p1), id1, repo, folder=managed_dir)
    a2 = attach_pdf_to_item(str(p2), id2, repo, folder=managed_dir)
    a3 = attach_pdf_to_item(str(p3), id3, repo, folder=managed_dir)

    f1 = Path(to_absolute_path(a1.file_path))
    f2 = Path(to_absolute_path(a2.file_path))
    f3 = Path(to_absolute_path(a3.file_path))

    repo.delete_item(id1)
    assert permanently_delete_item_with_files(id1, repo, folder=managed_dir) == 1
    assert not f1.exists()

    repo.delete_item(id2)
    assert empty_trash_with_files(repo, folder=managed_dir) == 1
    assert not f2.exists()
    assert f3.is_file()