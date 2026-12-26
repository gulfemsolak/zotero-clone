"""The window parts for undo, notes, tag colours, related items and saved searches.

The windows are built but never shown, and dialogs are not opened.
"""

import time

import pytest

wx = pytest.importorskip("wx")

from app.db import fake_repository, repository  # noqa: E402
from app.models import Attachment, Collection, Item, Note, SavedSearch  # noqa: E402
from app.services import attachments, note_format  # noqa: E402
from app.services.note_format import BULLET, NUMBER, Paragraph, Run  # noqa: E402
from app.ui import main_window, undo  # noqa: E402
from tests.test_fulltext import write_pdf  # noqa: E402


@pytest.fixture(params=[fake_repository, repository])
def window(request):
    app = wx.App()
    repo = request.param
    if repo is repository:
        repo.connect(":memory:")
    repo.reset()
    for title in ("Alpha", "Beta", "Gamma"):
        repo.add_item(Item("book", title))
    frame = main_window.MainWindow(repo)
    yield frame
    frame._closing = True
    frame.Destroy()
    wx.Yield()  # Destroy() only queues the delete; without this every window stays alive
    repo.reset()
    app.Destroy()


def titles(window):
    return [item.title for item in window._items]


def select(window, *item_ids):
    window._select_items(list(item_ids))


def finish_event():
    """Run what wx.CallAfter has queued, like the end of a click."""
    wx.GetApp().ProcessPendingEvents()


# --- Undo ------------------------------------------------------------------


def test_undo_and_redo_one_click_as_one_step(window):
    window._trash_items([1, 2])
    finish_event()
    assert titles(window) == ["Gamma"]
    window._on_undo()
    assert titles(window) == ["Alpha", "Beta", "Gamma"]
    window._on_undo(redo=True)
    assert titles(window) == ["Gamma"]
    assert window.repo.undo_labels() == ("Move to Trash", None)


def test_nothing_from_before_the_start_is_undone(window):
    window._on_undo()
    assert len(titles(window)) == 3
    assert "Nothing" in window.GetStatusBar().GetStatusText()


def test_undo_waits_for_an_open_form(window):
    window._trash_items([1])
    window._create_new_item("book")
    window.item_form._title_ctrl.SetValue("Draft")
    window._on_undo()
    assert window.item_form._title_ctrl.GetValue() == "Draft"
    assert titles(window) == ["Beta", "Gamma"]


def test_undoing_a_new_collection_leaves_it(window):
    collection_id = window.repo.add_collection(Collection("New"))
    finish_event()
    window.sidebar._selected_kind = "collection"
    window.sidebar._selected_collection_id = collection_id
    window.refresh()
    assert titles(window) == []
    window._on_undo()
    assert window.sidebar._selected_kind == "library" and len(titles(window)) == 3


def test_emptying_the_trash_cannot_be_undone(window):
    window._trash_items([1])
    window.repo.empty_trash()
    assert window.repo.undo_labels() == (None, None)


def test_removed_pdf_stays_until_the_window_closes(window, tmp_path, monkeypatch):
    monkeypatch.setattr(undo, "ATTACHMENTS_DIR", tmp_path)
    path = write_pdf(tmp_path / "a.pdf", "text")
    attachment_id = window.repo.add_attachment(Attachment(1, path))
    finish_event()
    window.repo.delete_attachment(attachment_id)
    finish_event()
    assert attachments.delete_managed_file(path, repo=window.repo, folder=tmp_path) is False
    window._on_undo()
    assert [a.file_path for a in window.repo.list_attachments(1)] == [path]
    window.repo.delete_unused_files()
    assert (tmp_path / "a.pdf").exists()  # still used by the item
    window._on_undo()  # the attaching itself
    window.repo.keep_file_for_undo(path, tmp_path)
    window.repo.delete_unused_files()
    assert not (tmp_path / "a.pdf").exists()


# --- Notes -----------------------------------------------------------------


def test_editor_keeps_every_format(window):
    editor = window.notes_panel.note_editor
    stored = note_format.serialize([
        Paragraph([Run("Plain "), Run("bold", bold=True), Run("mix", italic=True, underline=True)]),
        Paragraph([]),
        Paragraph([Run("a")], BULLET), Paragraph([Run("b", bold=True)], BULLET),
        Paragraph([Run("c")], NUMBER), Paragraph([Run("d")], NUMBER),
        Paragraph([Run("see "), Run("site", link="https://x.org/?a=1&b=2")]),
    ])
    editor.ChangeValue(stored)
    assert editor.GetValue() == stored
    for plain in ("", "one\n\ntwo ğüş", "line\n"):
        editor.ChangeValue(plain)
        assert editor.GetValue() == plain
    assert not editor.CanUndo()


def test_format_commands(window):
    editor = window.notes_panel.note_editor
    editor.ChangeValue("one\ntwo")
    editor.SetEditable(True)
    editor.SetSelection(0, 3)
    editor.apply("bold")
    assert note_format.parse(editor.GetValue())[0].runs == [Run("one", bold=True)]
    editor.apply("bold")
    editor.SelectAll()
    editor.toggle_list(BULLET)
    assert [p.list_kind for p in note_format.parse(editor.GetValue())] == [BULLET, BULLET]
    editor.toggle_list(NUMBER)
    assert [p.list_kind for p in note_format.parse(editor.GetValue())] == [NUMBER, NUMBER]
    editor.toggle_list(NUMBER)
    editor.SetSelection(4, 7)
    editor.set_link("x.org")
    assert note_format.parse(editor.GetValue())[1].runs == [Run("two", link="https://x.org")]
    editor.set_link("")
    assert editor.GetValue() == "one\ntwo"


def test_note_edits_are_saved_once_and_undoable(window):
    note_id = window.repo.add_note(Note(1, "old"))
    finish_event()
    select(window, 1)
    panel = window.notes_panel
    panel.note_editor.SetInsertionPointEnd()
    panel.note_editor.WriteText(" new")
    finish_event()
    panel._note_dirty = True
    panel.save_pending_note()
    finish_event()
    assert window.repo.list_notes(1) == [Note(1, "old new", note_id)]
    panel._note_dirty = True
    panel.save_pending_note()  # nothing changed: no step
    finish_event()
    window._on_undo()
    assert window.repo.list_notes(1)[0].content == "old"
    assert panel.note_editor.GetValue() == "old"


def test_standalone_notes(window):
    select(window, 1)
    window._on_new_standalone_note(None)
    assert [n.content for n in window.repo.list_standalone_notes()] == ["New note"]
    assert window.repo.list_notes(1) == []
    select(window, 1)
    assert window.notes_panel._notes == []
    select(window, 1, 2)
    window.notes_panel.add_note()
    assert len(window.repo.list_standalone_notes()) == 1


# --- Tags, related items, saved searches, collections ----------------------


def test_tag_colour_reaches_the_list(window):
    item = window.repo.get_item(1)
    item.tags = ["Important"]
    window.repo.update_item(item)
    window.refresh()
    window.sidebar.set_tag_colour("important", "#C0392B")
    finish_event()
    assert window.item_list.GetItemTextColour(0) == wx.Colour("#C0392B")
    window._on_undo()
    assert window.item_list.GetItemTextColour(0) != wx.Colour("#C0392B")


def test_related_items(window):
    select(window, 1)
    window.related_panel.add_related([3])
    assert [i.title for i in window.related_panel._related] == ["Gamma"]
    window._top_search.SetValue("alpha")
    window._on_top_search_changed("alpha")
    window._show_item(3)
    assert [i.id for i in window._get_selected_row_items()] == [3]
    assert [i.title for i in window.related_panel._related] == ["Alpha"]
    window.related_panel.list.SetSelection(0)
    window.related_panel.remove_selected()
    assert window.repo.list_related(1) == []


def test_saved_search_in_the_sidebar(window, monkeypatch):
    monkeypatch.setattr(window.sidebar, "_ask_name", lambda *a, **k: "Betas")
    window._top_search.SetValue("beta")
    window._save_search()
    [saved] = window.repo.list_saved_searches()
    assert saved == SavedSearch("Betas", "beta", "", saved.id)
    window._top_search.SetValue("")
    window._on_top_search_changed("")
    window.sidebar._selected_kind = "saved_search"
    window.sidebar._selected_collection_id = saved.id
    window.refresh()
    assert titles(window) == ["Beta"]
    window.sidebar._on_delete_saved_search(None)
    assert len(titles(window)) == 3


def test_moving_collections(window):
    a, b = (window.repo.add_collection(Collection(name)) for name in "AB")
    move = window.sidebar.move_collection
    assert move(b, a) is True
    assert move(a, b) is False and move(a, a) is False and move(b, a) is False
    assert move(b, None) is True
    assert all(c.parent_id is None for c in window.repo.list_collections())


def test_sort_by_date_added(window):
    dates = {"Alpha": "2026-01-02", "Beta": "2026-03-01", "Gamma": ""}
    for item in window._raw_items:
        item.date_added = dates[item.title]
    window._set_sort(6, True)
    assert titles(window) == ["Beta", "Alpha", "Gamma"]


def test_pdfs_are_read_in_the_background(window, tmp_path):
    window.repo.add_attachment(Attachment(2, write_pdf(tmp_path / "b.pdf", "neutrino")))
    window.repo.add_attachment(Attachment(3, str(tmp_path / "missing.pdf")))
    window.refresh()
    deadline = time.monotonic() + 10
    while (window._indexing or not window._skipped_attachment_ids) and time.monotonic() < deadline:
        time.sleep(0.02)
        finish_event()
    window._on_top_search_changed("neutrino")
    assert titles(window) == ["Beta"]
    assert len(window._skipped_attachment_ids) == 1


def test_ris_import(window, tmp_path):
    path = tmp_path / "a.ris"
    path.write_bytes("TY  - BOOK\nTI  - Çığ\nER  - \n".encode("latin-1", "replace"))
    window._import_ris_file(str(path))
    path.write_text("TY  - BOOK\nTI  - Çığ\nER  - \n", encoding="utf-8")
    window._import_ris_file(str(path))
    assert len(titles(window)) == 5 and "Çığ" in titles(window)


def test_every_type_can_be_shown_edited_and_cited(window):
    for item_type in main_window.ITEM_TYPES:
        item_id = window.repo.add_item(Item(item_type, "T", publication="P"))
        window.refresh(select_item_id=item_id)
        for style in (*main_window.STYLES, "bibtex"):
            window.cite_panel._on_style_changed(style)
        window._create_new_item(item_type)
        assert window.item_form.is_editing()
        window.item_form.set_item(None)


def test_showing_a_note_never_changes_it(window):
    window.repo.add_note(Note(1, "my text"))
    for item_id in (1, 2, 1):
        select(window, item_id)
        finish_event()
    assert window.notes_panel.note_editor.GetValue() == "my text"
    assert window.repo.list_notes(1)[0].content == "my text"


def test_del_key_belongs_to_the_note_while_typing(window):
    editor = window.notes_panel.note_editor
    for event_type, shortcut in ((wx.wxEVT_SET_FOCUS, ""), (wx.wxEVT_KILL_FOCUS, "\tDel")):
        editor.GetEventHandler().ProcessEvent(wx.FocusEvent(event_type, editor.GetId()))
        assert window._delete_mi.GetItemLabel() == main_window.DELETE_LABEL + shortcut
