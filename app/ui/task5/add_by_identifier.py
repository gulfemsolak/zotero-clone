"""'Add Item by Identifier' dialog: paste a DOI, ISBN, arXiv id or PMID, preview, add.

Task 2 usage (one line):  new_id = add_item_by_identifier(self, repo)
"""

from __future__ import annotations

import threading

import wx

from app.models import Item
from app.services import metadata
from app.services.duplicates import find_duplicate
from app.services.identifiers import detect_identifier
from app.ui.task5.formatting import (
    BORDER,
    error_colour,
    make_warning_bar,
    ok_colour,
    text_colour,
)
from app.ui.task5.preview_card import PreviewCard

KIND_LABELS = {"doi": "DOI", "isbn": "ISBN", "arxiv": "arXiv id", "pmid": "PubMed id"}


def add_item_by_identifier(parent: wx.Window, repo) -> int | None:
    """Show the dialog; return the new item's id, or None if nothing was added."""
    dialog = AddByIdentifierDialog(parent, repo)
    dialog.ShowModal()
    new_id = dialog.new_item_id
    dialog.Destroy()
    return new_id


class AddByIdentifierDialog(wx.Dialog):
    """Like Zotero's magic wand: one text field that understands every identifier."""

    def __init__(self, parent: wx.Window | None, repo):
        super().__init__(parent, title="Add Item by Identifier",
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.repo = repo
        self.new_item_id: int | None = None
        self._item: Item | None = None
        # Counts fetches, so a slow old answer cannot overwrite a newer one.
        self._fetch_number = 0
        self._create_controls()
        self._build_layout()
        self._bind_events()
        self.text.SetFocus()

    # --- Building the window ---------------------------------------------

    def _create_controls(self) -> None:
        self.text = wx.TextCtrl(self, style=wx.TE_PROCESS_ENTER, size=(380, -1))
        self.text.SetHint("e.g. 10.1038/nature14539, 978-0-262-03561-3, arXiv:1706.03762")
        self.fetch_button = wx.Button(self, label="Fetch")
        self.spinner = wx.ActivityIndicator(self)
        self.spinner.Hide()
        self.detected = wx.StaticText(self, label=" ")
        self.error = wx.StaticText(self)
        self.error.SetForegroundColour(error_colour())

        self.warning, self.warning_text = make_warning_bar(self)
        self.preview = PreviewCard(self)
        self.add_button = wx.Button(self, wx.ID_OK, label="Add to Library")
        self.add_button.Disable()
        self.cancel_button = wx.Button(self, wx.ID_CANCEL)
        for widget in (self.error, self.warning, self.preview):
            widget.Hide()

    def _build_layout(self) -> None:
        prompt = wx.StaticText(self, label="Enter a DOI, ISBN, arXiv id or PubMed id (PMID: 26017442):")
        input_row = wx.BoxSizer()
        input_row.Add(self.text, 1, wx.RIGHT | wx.ALIGN_CENTER, BORDER // 2)
        input_row.Add(self.fetch_button, 0, wx.ALIGN_CENTER)
        input_row.Add(self.spinner, 0, wx.LEFT | wx.ALIGN_CENTER, BORDER // 2)

        buttons = wx.StdDialogButtonSizer()
        buttons.AddButton(self.add_button)
        buttons.AddButton(self.cancel_button)
        buttons.Realize()

        main = wx.BoxSizer(wx.VERTICAL)
        main.Add(prompt, 0, wx.ALL, BORDER)
        main.Add(input_row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, BORDER)
        main.Add(self.detected, 0, wx.LEFT | wx.TOP, BORDER)
        main.Add(self.error, 0, wx.LEFT | wx.TOP, BORDER)
        main.Add(self.warning, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, BORDER)
        main.Add(self.preview, 1, wx.EXPAND | wx.ALL, BORDER)
        main.Add(buttons, 0, wx.EXPAND | wx.ALL, BORDER)
        self.SetSizerAndFit(main)
        self.SetMinSize(self.GetSize())

    def _bind_events(self) -> None:
        self.text.Bind(wx.EVT_TEXT, self.on_text_changed)
        self.text.Bind(wx.EVT_TEXT_ENTER, self.on_fetch)
        self.fetch_button.Bind(wx.EVT_BUTTON, self.on_fetch)
        self.add_button.Bind(wx.EVT_BUTTON, self.on_add)

    # --- Events ------------------------------------------------------------

    def on_text_changed(self, event: wx.CommandEvent) -> None:
        """Live feedback while typing: what kind of identifier is this?"""
        text = self.text.GetValue().strip()
        kind, _ = detect_identifier(text)
        # A preview that no longer matches the text could be added by
        # mistake, so editing the text clears it.
        if self._item is not None:
            self._clear_result()
        if not text:
            self._set_detected(" ", text_colour())
        elif kind:
            self._set_detected(f"✔ {KIND_LABELS[kind]} detected", ok_colour())
        else:
            self._set_detected("Not a valid DOI, ISBN, arXiv id or PMID", error_colour())

    def on_fetch(self, event: wx.CommandEvent) -> None:
        """Start fetching in a background thread so the window never freezes."""
        text = self.text.GetValue()
        if detect_identifier(text)[0] is None:
            self._show_error("Please enter a valid DOI, ISBN, arXiv id or PMID.")
            return
        self._fetch_number += 1
        self._set_busy(True)
        # A network request can take up to 10 s. If we waited for it here,
        # in the GUI thread, the window could not redraw or react to clicks
        # ("Not Responding"). So a worker thread does the waiting instead.
        worker = threading.Thread(
            target=self._fetch_in_background, args=(text, self._fetch_number), daemon=True)
        worker.start()

    def _fetch_in_background(self, text: str, fetch_number: int) -> None:
        # Runs in the worker thread: network only, NO wx calls here, because
        # wx widgets may only be touched from the GUI thread.
        item, cover, error = None, None, ""
        try:
            item = metadata.fetch(text)
            if item.item_type == "book" and item.isbn:
                cover = metadata.fetch_cover_image(item.isbn)
        except metadata.MetadataError as problem:
            error = str(problem)
        # wx.CallAfter queues the call; the GUI thread runs it as soon as it
        # is free. This is the safe way to hand the result back to the UI.
        wx.CallAfter(self._on_fetch_done, fetch_number, item, cover, error)

    def _on_fetch_done(self, fetch_number: int, item: Item | None,
                       cover: bytes | None, error: str) -> None:
        # Back in the GUI thread. The dialog may have been closed meanwhile
        # (then `self` is a dead wx object and is False), or the user may
        # have started a newer fetch; in both cases this answer is ignored.
        if not self or fetch_number != self._fetch_number:
            return
        self._set_busy(False)
        if error:
            self._show_error(error)
            return
        self._item = item
        self.error.Hide()
        self.preview.show_item(item, cover)
        self.preview.Show()
        # The database is used here, in the GUI thread, not in the worker.
        self._show_duplicate_warning(find_duplicate(item, self.repo))
        self.add_button.Enable()
        self.add_button.SetDefault()
        self._refit()

    def on_add(self, event: wx.CommandEvent) -> None:
        """Save the previewed item and close the dialog."""
        if self._item is None:
            return
        self.new_item_id = self.repo.add_item(self._item)
        self.EndModal(wx.ID_OK)

    # --- Small UI helpers --------------------------------------------------

    def _set_detected(self, label: str, colour: wx.Colour) -> None:
        self.detected.SetLabelText(label)
        self.detected.SetForegroundColour(colour)

    def _set_busy(self, busy: bool) -> None:
        self.fetch_button.Enable(not busy)
        self.add_button.Disable()
        self.spinner.Show(busy)
        if busy:
            self.spinner.Start()
        else:
            self.spinner.Stop()
        self.Layout()

    def _show_error(self, message: str) -> None:
        self._clear_result()
        self.error.SetLabelText(message)
        self.error.Show()
        self._refit()

    def _clear_result(self) -> None:
        self._item = None
        self.error.Hide()
        self.preview.Hide()
        self.warning.Hide()
        self.add_button.Disable()
        # Shrink back to the height of what is still visible, keeping the
        # width the user may have chosen.
        self.Layout()
        fitting = self.GetSizer().ComputeFittingWindowSize(self)
        self.SetSize(self.GetSize().width, fitting.height)

    def _show_duplicate_warning(self, existing: Item | None) -> None:
        if existing:
            self.warning_text.SetLabelText(
                f"Already in your library: {existing.title}\nYou can still add it.")
        self.warning.Show(existing is not None)

    def _refit(self) -> None:
        # Grow the dialog to fit the newly shown parts, but never shrink it
        # below what the user has resized it to.
        self.Layout()
        best = self.GetSizer().CalcMin()
        width, height = self.GetClientSize()
        self.SetClientSize(max(width, best.width), max(height, best.height))
