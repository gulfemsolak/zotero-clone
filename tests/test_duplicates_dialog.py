"""Tests for the Duplicate Items dialog. The dialog is built but never shown."""

import pytest

wx = pytest.importorskip("wx")

from app.db import fake_repository as repo  # noqa: E402
from app.models import Item  # noqa: E402
from app.ui.task5.duplicates_dialog import DuplicatesDialog  # noqa: E402


@pytest.fixture
def dialog_for():
    app = wx.App()
    repo.seed_sample_data()  # 8 items, no duplicates
    dialogs = []

    def build():
        dialogs.append(DuplicatesDialog(None, repo))
        return dialogs[-1]

    yield build
    for dialog in dialogs:
        dialog.Destroy()
        wx.Yield()
    repo.reset()
    app.Destroy()


def test_no_duplicates_shows_only_the_message(dialog_for):
    dialog = dialog_for()

    assert dialog.empty_label.IsShown()
    assert not dialog.group_list.IsShown()
    assert not dialog.table.IsShown()
    assert not dialog.merge_button.IsShown()


def test_duplicates_show_the_panes_and_hide_the_message(dialog_for):
    repo.add_item(Item("journalArticle", "Deep learning.", date="2015"))
    dialog = dialog_for()

    assert not dialog.empty_label.IsShown()
    assert dialog.group_list.IsShown() and dialog.table.IsShown()
    assert dialog.table.GetItemCount() > 0


def test_merging_the_last_group_leaves_only_the_message(dialog_for):
    repo.add_item(Item("journalArticle", "Deep learning.", date="2015"))
    dialog = dialog_for()

    dialog.on_merge(None)

    assert dialog.merged_count == 1
    assert dialog.empty_label.IsShown() and not dialog.table.IsShown()
