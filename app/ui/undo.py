"""Undo for the whole window: a thin layer between the UI and the repository.

UndoableRepository behaves like the repository it wraps. After a function that
changes data, it closes the undo step as soon as the current event is handled,
so everything one click does ("Move 5 items to trash") is undone together.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import wx

from app.services.attachments import ATTACHMENTS_DIR, delete_managed_file

# What the menu calls each change. The first change of a step gives its name.
CHANGE_LABELS = {
    "add_item": "Add Item",
    "update_item": "Edit Item",
    "delete_item": "Move to Trash",
    "restore_item": "Restore from Trash",
    "add_collection": "New Collection",
    "rename_collection": "Rename Collection",
    "move_collection": "Move Collection",
    "delete_collection": "Delete Collection",
    "add_item_to_collection": "Add to Collection",
    "remove_item_from_collection": "Remove from Collection",
    "add_note": "New Note",
    "update_note": "Edit Note",
    "delete_note": "Delete Note",
    "add_attachment": "Attach PDF",
    "delete_attachment": "Remove PDF",
    "set_tag_color": "Tag Colour",
    "add_saved_search": "Save Search",
    "update_saved_search": "Edit Saved Search",
    "delete_saved_search": "Delete Saved Search",
    "add_relation": "Add Related Item",
    "remove_relation": "Remove Related Item",
}
# The app promises that these cannot be undone, so they end the history.
FINAL_CHANGES = ("permanently_delete_item", "empty_trash")


class UndoableRepository:
    """The repository with an undo history that starts when this is created."""

    def __init__(self, repo: Any) -> None:
        self._repo = repo
        self._label = ""  # of the step being made; "" if there is none
        # (stored path, folder) of files that may be left without a record.
        self._files_to_check: list[tuple[str, Path]] = []
        repo.clear_undo()

    def __getattr__(self, name: str) -> Any:
        attribute = getattr(self._repo, name)
        if name in CHANGE_LABELS:
            return self._recorded(attribute, CHANGE_LABELS[name])
        if name in FINAL_CHANGES:
            return self._final(attribute)
        return attribute

    def _recorded(self, function: Any, label: str) -> Any:
        def call(*args: Any, **kwargs: Any) -> Any:
            result = function(*args, **kwargs)
            if not self._label:
                self._label = label
                if wx.GetApp() is not None:
                    wx.CallAfter(self.close_step)
            if function.__name__ == "add_attachment":
                # Undoing this leaves the copied file without a record.
                attachment = args[0] if args else kwargs["attachment"]
                self._files_to_check.append((attachment.file_path, ATTACHMENTS_DIR))
            return result
        return call

    def _final(self, function: Any) -> Any:
        def call(*args: Any, **kwargs: Any) -> Any:
            self.close_step()
            result = function(*args, **kwargs)
            self._repo.clear_undo()
            self.delete_unused_files()
            return result
        return call

    def close_step(self) -> None:
        """End the current undo step, if there is one."""
        if self._label:
            label, self._label = self._label, ""
            self._repo.finish_undo_step(label)

    def undo(self) -> str | None:
        """Reverse the last step; returns its label, or None if there is none."""
        self.close_step()
        return self._repo.undo()

    def redo(self) -> str | None:
        """Do the last undone step again; returns its label or None."""
        self.close_step()
        return self._repo.redo()

    def undo_labels(self) -> tuple[str | None, str | None]:
        self.close_step()
        return self._repo.undo_labels()

    def keep_file_for_undo(self, stored_path: str, folder: Path) -> bool:
        """Called before a file is deleted. True: leave it, undo may need it."""
        if self.undo_labels() == (None, None):
            return False
        self._files_to_check.append((stored_path, folder))
        return True

    def delete_unused_files(self) -> None:
        """Delete the kept files that no item uses. Call when the history ends."""
        files, self._files_to_check = self._files_to_check, []
        for stored_path, folder in files:
            delete_managed_file(stored_path, repo=self._repo, folder=folder)
