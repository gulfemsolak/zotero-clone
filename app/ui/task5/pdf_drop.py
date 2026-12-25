"""Create items by dropping PDFs, with a step-by-step progress dialog.

Task 2 usage (one line, e.g. for the item list):
    self.item_list.SetDropTarget(PdfDropTarget(self, repo, on_added=self.refresh))
With find_item and on_attach, PDFs dropped on an existing item are attached to it.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

import wx

from app.services.pdf import (
    STEP_FETCH, STEP_NO_DOI, STEP_OWN_INFO, STEP_SAVE, STEP_SEARCH, STEPS, PdfAddOutcome,
    PdfImportError, PdfImportResult, import_pdf, save_imported_pdf)
from app.ui.task5.formatting import BORDER, ok_colour, text_colour


class PdfDropTarget(wx.FileDropTarget):
    """Accepts dropped files and imports the PDFs among them.

    find_item(x, y) returns the id of the item at that point, or None. PDFs
    dropped on an item go to on_attach(item_id, paths) instead of becoming new
    items. on_hover(item_id) is called when the item under the mouse changes.
    """

    def __init__(self, window: wx.Window, repo, on_added: Callable[[], None] | None = None,
                 find_item: Callable[[int, int], int | None] | None = None,
                 on_attach: Callable[[int, list[str]], None] | None = None,
                 on_hover: Callable[[int | None], None] | None = None):
        super().__init__()
        self.window = window
        self.repo = repo
        self.on_added = on_added
        self.find_item = find_item
        self.on_attach = on_attach
        self.on_hover = on_hover
        self._hovered: int | None = None

    def _item_at(self, x: int, y: int) -> int | None:
        if self.find_item is None or self.on_attach is None:
            return None
        return self.find_item(x, y)

    def _hover(self, item_id: int | None) -> None:
        if item_id != self._hovered:
            self._hovered = item_id
            if self.on_hover:
                self.on_hover(item_id)

    def OnEnter(self, x: int, y: int, default: int) -> int:
        return self.OnDragOver(x, y, default)

    def OnDragOver(self, x: int, y: int, default: int) -> int:
        self._hover(self._item_at(x, y))
        return default

    def OnLeave(self) -> None:
        self._hover(None)

    def OnDropFiles(self, x: int, y: int, filenames: list[str]) -> bool:
        self._hover(None)
        pdfs = [name for name in filenames if name.lower().endswith(".pdf")]
        if not pdfs:
            return False
        # We are still inside the operating system's drag-and-drop call.
        # Opening a dialog here would keep Finder/Explorer waiting, so we
        # return first and open it a moment later.
        item_id = self._item_at(x, y)
        if item_id is not None:
            wx.CallAfter(self.on_attach, item_id, pdfs)
            return True
        wx.CallAfter(import_pdfs_with_progress, self.window, self.repo, pdfs, self.on_added)
        return True


def import_pdfs_with_progress(parent: wx.Window, repo, paths: list[str],
                              on_added: Callable[[], None] | None = None) -> None:
    """Show the progress dialog for these PDFs (used by drop and 'Import PDF…')."""
    dialog = PdfImportDialog(parent, repo, paths)
    dialog.ShowModal()
    added = dialog.added_count
    dialog.Destroy()
    if added and on_added:
        on_added()


class PdfImportDialog(wx.Dialog):
    """Imports PDFs one by one and ticks off each step as it finishes."""

    def __init__(self, parent: wx.Window | None, repo, paths: list[str]):
        super().__init__(parent, title="Importing PDFs")
        self.repo = repo
        self.paths = paths
        self.added_count = 0
        self.existing_count = 0
        self.failed: list[str] = []
        self._running = True
        self._build()
        self.Bind(wx.EVT_CLOSE, self.on_close)
        threading.Thread(target=self._import_all_in_background, daemon=True).start()

    def _build(self) -> None:
        self.file_label = wx.StaticText(self, label="Starting…")
        self.file_label.SetFont(self.file_label.GetFont().Bold())
        self.gauge = wx.Gauge(self, range=len(self.paths), size=(340, -1))
        steps = wx.FlexGridSizer(cols=2, vgap=6, hgap=8)
        self.step_marks, self.step_labels = [], []
        for step in STEPS:
            # Text marks instead of icons: the system tick icon is black and
            # disappears in dark mode, while coloured text works in both.
            mark = wx.StaticText(self, size=(18, -1), style=wx.ALIGN_CENTER_HORIZONTAL)
            label = wx.StaticText(self, label=step)
            steps.Add(mark, 0, wx.ALIGN_CENTER)
            steps.Add(label, 0, wx.ALIGN_CENTER_VERTICAL)
            self.step_marks.append(mark)
            self.step_labels.append(label)
        self.summary = wx.StaticText(self, label="")
        self.close_button = wx.Button(self, wx.ID_CLOSE)
        self.close_button.Disable()
        self.close_button.Bind(wx.EVT_BUTTON, lambda event: self.EndModal(wx.ID_CLOSE))

        main = wx.BoxSizer(wx.VERTICAL)
        main.Add(self.file_label, 0, wx.ALL, BORDER)
        main.Add(self.gauge, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, BORDER)
        main.Add(steps, 0, wx.ALL, BORDER)
        main.Add(self.summary, 0, wx.LEFT | wx.RIGHT, BORDER)
        main.Add(self.close_button, 0, wx.ALIGN_RIGHT | wx.ALL, BORDER)
        self.SetSizerAndFit(main)

    # --- Worker thread: reading PDFs and calling Crossref -----------------

    def _import_all_in_background(self) -> None:
        # No wx calls in this thread; every UI update goes through
        # wx.CallAfter. CallAfter runs calls in the order they were queued,
        # so the GUI sees the files and steps in the right order.
        for number, path in enumerate(self.paths, start=1):
            wx.CallAfter(self._start_file, number, path)
            try:
                result = import_pdf(path, on_step=lambda step: wx.CallAfter(self._show_step, step))
            except PdfImportError:
                wx.CallAfter(self._record_failure, path)
                continue
            wx.CallAfter(self._save, result)
        wx.CallAfter(self._finish)

    # --- GUI thread ----------------------------------------------------------

    def _start_file(self, number: int, path: str) -> None:
        if not self:
            return
        self.file_label.SetLabelText(f"File {number} of {len(self.paths)}: {Path(path).name}")
        self._show_step(None)

    def _show_step(self, current: str | None) -> None:
        """Tick every step before `current`, mark `current`, clear the rest."""
        if not self:
            return
        index = STEPS.index(current) if current else -1
        for position in range(len(STEPS)):
            state = "done" if position < index else "current" if position == index else "todo"
            self._set_step_state(position, state)
        self.Layout()

    def _show_finished_steps(self, result: PdfImportResult) -> None:
        for position, (text, state) in enumerate(finished_checklist(result)):
            self._set_step_state(position, state, text)
        self.Layout()

    def _set_step_state(self, position: int, state: str, text: str = "") -> None:
        """state: "done" (green tick), "skipped" (dash), "current" or "todo"."""
        mark, label = self.step_marks[position], self.step_labels[position]
        label.SetLabelText(text or STEPS[position])
        mark.SetLabelText({"done": "✔", "skipped": "–", "current": "→", "todo": ""}[state])
        colour = {"done": ok_colour(), "skipped": text_colour()}
        mark.SetForegroundColour(colour.get(state, label.GetForegroundColour()))
        font = label.GetFont()
        font.SetWeight(wx.FONTWEIGHT_BOLD if state == "current" else wx.FONTWEIGHT_NORMAL)
        label.SetFont(font)

    def _save(self, result: PdfImportResult) -> None:
        # Saving uses the database, so it happens here in the GUI thread.
        if not self:
            return
        self._show_step(STEP_SAVE)
        try:
            outcome: PdfAddOutcome = save_imported_pdf(result, self.repo)
        except OSError:  # e.g. the attachments folder is not writable
            self._record_failure(result.source_path)
            return
        if outcome.added:
            self.added_count += 1
        else:
            self.existing_count += 1
        self._show_finished_steps(result)
        self.gauge.SetValue(self.added_count + self.existing_count + len(self.failed))

    def _record_failure(self, path: str) -> None:
        if not self:
            return
        self.failed.append(Path(path).name)
        self.gauge.SetValue(self.added_count + self.existing_count + len(self.failed))

    def _finish(self) -> None:
        if not self:
            return
        self._running = False
        # The checklist keeps showing how the last file went.
        self.file_label.SetLabelText("Done")
        self.summary.SetLabelText(summary_text(self.added_count, self.existing_count, self.failed))
        self.gauge.SetValue(len(self.paths))
        self.close_button.Enable()
        self.close_button.SetDefault()
        self.Fit()

    def on_close(self, event: wx.CloseEvent) -> None:
        # Closing mid-import would leave half-saved work; wait for the end.
        if self._running and event.CanVeto():
            event.Veto()
            return
        self.EndModal(wx.ID_CLOSE)


def finished_checklist(result: PdfImportResult) -> list[tuple[str, str]]:
    """(text, state) for each step after a PDF was imported and saved.

    Steps that could not do their job are "skipped" with an honest text
    instead of a green tick: no DOI in the PDF, or no Crossref metadata.
    """
    checklist = [(step, "done") for step in STEPS]
    if not result.found_doi:
        checklist[STEPS.index(STEP_SEARCH)] = (STEP_NO_DOI, "skipped")
    if not result.used_crossref:
        checklist[STEPS.index(STEP_FETCH)] = (STEP_OWN_INFO, "skipped")
    return checklist


def summary_text(added: int, existing: int, failed: list[str]) -> str:
    """'2 items added, 1 already existed' (+ which files could not be read)."""
    parts = [f"{added} item{'s' if added != 1 else ''} added"]
    if existing:
        parts.append(f"{existing} already existed")
    text = ", ".join(parts)
    if failed:
        text += "\nCould not read: " + ", ".join(failed)
    return text
