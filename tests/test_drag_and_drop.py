"""Tests for dragging items onto the collection tree and PDFs onto items.

The windows are built but never shown. The system's drag itself cannot run in a
test, so the drop targets and their callbacks are called directly.
"""

import pytest

wx = pytest.importorskip("wx")

from app.db import fake_repository as repo  # noqa: E402
from app.models import Collection, Item  # noqa: E402
from app.services.pdf import PdfImportError  # noqa: E402
from app.ui import main_window  # noqa: E402
from app.ui.item_drag import (  # noqa: E402
    ItemTreeDropTarget, decode_item_ids, drop_action, encode_item_ids)
from app.ui.task5 import attach_pdf, pdf_drop  # noqa: E402
from app.ui.task5.pdf_drop import PdfDropTarget  # noqa: E402


@pytest.fixture
def window():
    app = wx.App()
    repo.seed_sample_data()
    frame = main_window.MainWindow(repo)
    yield frame
    frame.Destroy()
    wx.Yield()  # Destroy() only queues the delete; without this every window stays alive
    repo.reset()
    app.Destroy()


def listed_ids(window):
    return [item.id for item in window._items]


def selected_ids(window):
    return [item.id for item in window._get_selected_row_items()]


def tree_row(window, kind, collection_id=None):
    """The tree row holding this (kind, collection_id)."""
    tree = window.sidebar.tree

    def search(parent):
        row, cookie = tree.GetFirstChild(parent)
        while row.IsOk():
            if tree.GetItemData(row) == (kind, collection_id):
                return row
            found = search(row)
            if found:
                return found
            row, cookie = tree.GetNextChild(parent, cookie)
        return None

    return search(tree.GetRootItem())


def open_trash(window):
    window.sidebar.tree.SelectItem(tree_row(window, "trash"))


# --- Rules -----------------------------------------------------------------


@pytest.mark.parametrize("kind, in_trash, expected", [
    ("collection", False, "collect"),
    ("trash", False, "trash"),
    ("library", False, None),
    ("unfiled", False, None),
    ("library", True, "restore"),
    ("collection", True, None),
    ("trash", True, None),
    ("unfiled", True, None),
])
def test_drop_action(kind, in_trash, expected):
    assert drop_action(kind, in_trash) == expected


def test_item_ids_survive_the_round_trip():
    assert decode_item_ids(encode_item_ids([3, 1, 2])) == [3, 1, 2]


@pytest.mark.parametrize("data", [b"", b"\xff", b"{", b"5", b'["1"]', b"[true]"])
def test_invalid_drag_data_gives_no_ids(data):
    assert decode_item_ids(data) == []


# --- Items onto a collection -------------------------------------------------


def test_dropping_items_on_a_collection_adds_them(window):
    target = repo.add_collection(Collection("Target"))
    ids = listed_ids(window)[:2]

    window._on_items_dropped("collect", ids, target)

    assert [item.id for item in repo.list_items(collection_id=target)] == sorted(ids)
    assert window.sidebar.tree.GetItemText(
        tree_row(window, "collection", target)) == "Target (2)"
    assert sorted(selected_ids(window)) == sorted(ids)  # still selected for the next drag
    assert 'Added 2 item(s) to "Target".' in window.GetStatusBar().GetStatusText()


def test_items_already_in_the_collection_are_reported(window):
    target = repo.add_collection(Collection("Target"))
    first, second = listed_ids(window)[:2]
    repo.add_item_to_collection(first, target)

    window._on_items_dropped("collect", [first, second], target)

    assert len(repo.list_items(collection_id=target)) == 2
    assert window.GetStatusBar().GetStatusText() == 'Added 1 item(s) to "Target". 1 already there.'


def test_dropping_on_a_collection_keeps_an_open_draft(window):
    target = repo.add_collection(Collection("Target"))
    window._create_new_item("book")

    window._on_items_dropped("collect", listed_ids(window)[:1], target)

    assert window.item_form.is_editing()


# --- Items onto Trash and back -------------------------------------------------


def test_dropping_items_on_trash_and_restoring_them(window):
    ids = listed_ids(window)[:2]

    window._on_items_dropped("trash", ids, None)
    assert [item.id for item in repo.list_trash()] == ids
    assert not set(ids) & set(listed_ids(window))

    open_trash(window)
    window._on_items_dropped("restore", ids, None)
    assert repo.list_trash() == []
    assert listed_ids(window) == []


def test_trashing_another_item_keeps_an_open_draft(window):
    window._create_new_item("book")
    window._on_items_dropped("trash", listed_ids(window)[:1], None)
    assert window.item_form.is_editing()


def test_trashing_the_edited_item_closes_its_form(window):
    window._select_items(listed_ids(window)[:1])
    window.item_form._editing = True
    window._on_items_dropped("trash", listed_ids(window)[:1], None)
    assert not window.item_form.is_editing()


# --- Tree drop target ----------------------------------------------------------


def tree_target(window, dropped=None):
    return ItemTreeDropTarget(
        window.sidebar.tree, window.sidebar._drop_action_for,
        lambda *args: dropped.append(args) if dropped is not None else None)


def row_point(window, row):
    rect = window.sidebar.tree.GetBoundingRect(row, textOnly=True)
    return rect.x + rect.width // 2, rect.y + rect.height // 2


def test_only_the_collection_under_the_mouse_is_highlighted(window):
    window._add_items_to_collection([], repo.add_collection(Collection("Target")))
    target_id = repo.list_collections()[-1].id
    tree = window.sidebar.tree
    collection, library = tree_row(window, "collection", target_id), tree_row(window, "library")
    target = tree_target(window)
    highlighted = []
    target._tree = type("Tree", (), {
        "SetItemDropHighlight": lambda self, row, on: highlighted.append((row, on)),
        "__getattr__": lambda self, name: getattr(tree, name)})()

    assert target.OnDragOver(*row_point(window, collection), wx.DragMove) == wx.DragCopy
    assert highlighted == [(collection, True)]
    assert target.OnDragOver(*row_point(window, library), wx.DragMove) == wx.DragNone
    assert highlighted[-1] == (collection, False)


# --- PDFs onto an item ---------------------------------------------------------


@pytest.fixture
def pdf_calls(monkeypatch):
    """Records what a drop leads to, and runs CallAfter immediately."""
    calls = []
    monkeypatch.setattr(pdf_drop.wx, "CallAfter", lambda function, *args: function(*args))
    monkeypatch.setattr(pdf_drop, "import_pdfs_with_progress",
                        lambda window, repo, paths, on_added: calls.append(("import", paths)))
    return calls


def pdf_target(calls, item_id):
    return PdfDropTarget(None, repo, find_item=lambda x, y: item_id,
                         on_attach=lambda item, paths: calls.append(("attach", item, paths)))


def test_pdf_on_an_item_is_attached_to_it(window, pdf_calls):
    assert pdf_target(pdf_calls, 7).OnDropFiles(1, 1, ["a.pdf", "x.txt", "B.PDF"])
    assert pdf_calls == [("attach", 7, ["a.pdf", "B.PDF"])]


def test_pdf_on_empty_space_is_imported(window, pdf_calls):
    assert pdf_target(pdf_calls, None).OnDropFiles(1, 1, ["a.pdf"])
    assert pdf_calls == [("import", ["a.pdf"])]


def test_pdf_target_without_find_item_still_imports(window, pdf_calls):
    assert PdfDropTarget(None, repo).OnDropFiles(1, 1, ["a.pdf"])
    assert pdf_calls == [("import", ["a.pdf"])]


def test_other_files_are_refused(window, pdf_calls):
    assert not pdf_target(pdf_calls, 7).OnDropFiles(1, 1, ["x.txt"])
    assert pdf_calls == []


def test_item_under_the_mouse(window):
    rect = window.item_list.GetItemRect(1)
    x, y = rect.x + 5, rect.y + rect.height // 2
    assert window._item_id_at(x, y) == listed_ids(window)[1]
    last = window.item_list.GetItemRect(window.item_list.GetItemCount() - 1)
    assert window._item_id_at(x, last.bottom + 50) is None


def test_items_in_the_trash_do_not_take_pdfs(window):
    window._on_items_dropped("trash", listed_ids(window)[:1], None)
    open_trash(window)
    rect = window.item_list.GetItemRect(0)
    assert window._item_id_at(rect.x + 5, rect.y + 5) is None


def test_attach_pdfs_continues_after_a_bad_file(window, monkeypatch):
    attached, messages = [], []

    def fake_attach(path, item_id, _repo):
        if path == "bad.pdf":
            raise PdfImportError("bad.pdf is damaged")
        attached.append((path, item_id))

    monkeypatch.setattr(attach_pdf, "attach_pdf_to_item", fake_attach)
    monkeypatch.setattr(attach_pdf.wx, "MessageBox", lambda text, *args: messages.append(text))

    assert attach_pdf.attach_pdfs(None, repo, 3, ["a.pdf", "bad.pdf", "b.pdf"]) == 2
    assert attached == [("a.pdf", 3), ("b.pdf", 3)]
    assert messages == ["bad.pdf is damaged"]
