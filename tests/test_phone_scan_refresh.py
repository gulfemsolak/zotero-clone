"""Books arriving from the phone must not disturb an open edit form.

The scanner dialog is modeless, so the user can be typing in the main window.
"""

import pytest

wx = pytest.importorskip("wx")

from app.db import fake_repository as repo  # noqa: E402
from app.models import Item  # noqa: E402
from app.ui import main_window  # noqa: E402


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


@pytest.fixture
def scan_book(window, monkeypatch):
    """Adds a book the way the scanner dialog does and returns its id."""
    callbacks = []
    monkeypatch.setattr(main_window, "open_phone_scanner",
                        lambda parent, repo, on_added, theme_mode: callbacks.append(on_added))
    window._on_phone_scan(None)

    def scan():
        item_id = repo.add_item(Item("book", "From the phone"))
        callbacks[0](item_id)
        return item_id

    return scan


def listed_ids(window):
    return [item.id for item in window._items]


def test_scanned_book_is_selected(window, scan_book):
    book_id = scan_book()
    assert [item.id for item in window._get_selected_row_items()] == [book_id]


def test_scanned_book_keeps_an_unsaved_new_item(window, scan_book):
    window._create_new_item("book")
    window.item_form._title_ctrl.SetValue("Half-written title")

    book_id = scan_book()

    assert window.item_form.is_editing()
    assert window.item_form._title_ctrl.GetValue() == "Half-written title"
    assert book_id in listed_ids(window)


def test_scanned_book_keeps_unsaved_edits_of_an_item(window, scan_book):
    edited_id = listed_ids(window)[0]
    window.refresh(select_item_id=edited_id)
    window.item_form._editing = True
    window.item_form._title_ctrl.SetValue("Changed title")

    book_id = scan_book()

    assert window.item_form.is_editing()
    assert window.item_form._title_ctrl.GetValue() == "Changed title"
    assert [item.id for item in window._get_selected_row_items()] == [edited_id]
    assert book_id in listed_ids(window)
