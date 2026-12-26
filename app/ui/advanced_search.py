"""Advanced Search dialog generating smart-filter queries for the top search bar."""

from __future__ import annotations

import re
import shlex

import wx


def _quote_if_needed(value: str) -> str:
    value = value.strip()
    if " " in value and not (value.startswith('"') and value.endswith('"')):
        return f'"{value}"'
    return value


def build_smart_query(
    *,
    keywords: str = "",
    author: str = "",
    year_from: str = "",
    year_to: str = "",
    tag: str = "",
    has_pdf: bool = False,
    has_note: bool = False,
    has_doi: bool = False,
) -> str:
    """Build a smart-filter query string compatible with app.services.search."""
    parts: list[str] = []

    if keywords.strip():
        parts.append(keywords.strip())
    if author.strip():
        parts.append(f"author:{_quote_if_needed(author)}")

    yf = year_from.strip()
    yt = year_to.strip()
    if yf and yt:
        parts.append(f"year:{yf}" if yf == yt else f"year:{yf}-{yt}")
    elif yf:
        parts.append(f"year:>={yf}")
    elif yt:
        parts.append(f"year:<={yt}")

    if tag.strip():
        for raw_tag in tag.split(","):
            cleaned = raw_tag.strip()
            if cleaned:
                parts.append(f"tag:{_quote_if_needed(cleaned)}")

    if has_pdf:
        parts.append("has:pdf")
    if has_note:
        parts.append("has:note")
    if has_doi:
        parts.append("has:doi")

    return " ".join(parts)


def parse_smart_query(query: str) -> dict[str, object]:
    """Parse an existing smart-filter query back into dialog fields."""
    data: dict[str, object] = {
        "keywords": "",
        "author": "",
        "year_from": "",
        "year_to": "",
        "tag": "",
        "has_pdf": False,
        "has_note": False,
        "has_doi": False,
    }
    if not query.strip():
        return data

    try:
        tokens = shlex.split(query)
    except ValueError:
        tokens = query.split()

    keywords: list[str] = []
    tags: list[str] = []

    for tok in tokens:
        lower = tok.lower()
        if lower.startswith("author:"):
            data["author"] = tok[7:].strip('"')
        elif lower.startswith("tag:"):
            tags.append(tok[4:].strip('"'))
        elif lower.startswith("year:"):
            val = tok[5:].strip()
            m_range = re.match(r"^(\d{4})-(\d{4})$", val)
            m_ge = re.match(r"^>=?(\d{4})$", val)
            m_le = re.match(r"^<=?(\d{4})$", val)
            if m_range:
                data["year_from"], data["year_to"] = m_range.group(1), m_range.group(2)
            elif m_ge:
                data["year_from"] = m_ge.group(1)
            elif m_le:
                data["year_to"] = m_le.group(1)
            elif val.isdigit():
                data["year_from"] = val
                data["year_to"] = val
        elif lower == "has:pdf":
            data["has_pdf"] = True
        elif lower == "has:note":
            data["has_note"] = True
        elif lower == "has:doi":
            data["has_doi"] = True
        else:
            keywords.append(tok)

    data["keywords"] = " ".join(keywords)
    data["tag"] = ", ".join(tags)
    return data


class AdvancedSearchDialog(wx.Dialog):
    """Modal dialog for constructing structured library search filters."""

    def __init__(self, parent: wx.Window, initial_query: str = "") -> None:
        super().__init__(
            parent,
            title="Advanced Search",
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        parsed = parse_smart_query(initial_query)

        root = wx.BoxSizer(wx.VERTICAL)
        grid = wx.FlexGridSizer(cols=2, vgap=10, hgap=12)
        grid.AddGrowableCol(1, 1)

        # Keywords / Title
        grid.Add(wx.StaticText(self, label="Keywords / Title:"), 0, wx.ALIGN_CENTER_VERTICAL)
        self._kw_ctrl = wx.TextCtrl(self, value=str(parsed["keywords"]))
        self._kw_ctrl.SetHint("e.g. neural networks")
        grid.Add(self._kw_ctrl, 1, wx.EXPAND)

        # Author
        grid.Add(wx.StaticText(self, label="Author:"), 0, wx.ALIGN_CENTER_VERTICAL)
        self._author_ctrl = wx.TextCtrl(self, value=str(parsed["author"]))
        self._author_ctrl.SetHint("e.g. Shannon")
        grid.Add(self._author_ctrl, 1, wx.EXPAND)

        # Year range
        grid.Add(wx.StaticText(self, label="Year Range:"), 0, wx.ALIGN_CENTER_VERTICAL)
        year_row = wx.BoxSizer(wx.HORIZONTAL)
        self._year_from_ctrl = wx.TextCtrl(
            self, value=str(parsed["year_from"]), size=(80, -1)
        )
        self._year_from_ctrl.SetHint("From")
        self._year_to_ctrl = wx.TextCtrl(
            self, value=str(parsed["year_to"]), size=(80, -1)
        )
        self._year_to_ctrl.SetHint("To")
        year_row.Add(self._year_from_ctrl, 0)
        year_row.Add(
            wx.StaticText(self, label="–"),
            0,
            wx.ALIGN_CENTER_VERTICAL | wx.LEFT | wx.RIGHT,
            8,
        )
        year_row.Add(self._year_to_ctrl, 0)
        grid.Add(year_row, 0)

        # Tag(s)
        grid.Add(wx.StaticText(self, label="Tag(s):"), 0, wx.ALIGN_CENTER_VERTICAL)
        self._tag_ctrl = wx.TextCtrl(self, value=str(parsed["tag"]))
        self._tag_ctrl.SetHint("Comma-separated, e.g. python, ml")
        grid.Add(self._tag_ctrl, 1, wx.EXPAND)

        # Flags
        grid.Add(wx.StaticText(self, label="Must Have:"), 0, wx.ALIGN_CENTER_VERTICAL)
        flags_row = wx.BoxSizer(wx.HORIZONTAL)
        self._cb_pdf = wx.CheckBox(self, label="PDF")
        self._cb_note = wx.CheckBox(self, label="Note")
        self._cb_doi = wx.CheckBox(self, label="DOI")
        self._cb_pdf.SetValue(bool(parsed["has_pdf"]))
        self._cb_note.SetValue(bool(parsed["has_note"]))
        self._cb_doi.SetValue(bool(parsed["has_doi"]))
        flags_row.Add(self._cb_pdf, 0, wx.RIGHT, 14)
        flags_row.Add(self._cb_note, 0, wx.RIGHT, 14)
        flags_row.Add(self._cb_doi, 0)
        grid.Add(flags_row, 0)

        root.Add(grid, 1, wx.EXPAND | wx.ALL, 16)

        # Bottom buttons
        btn_row = wx.BoxSizer(wx.HORIZONTAL)
        clear_btn = wx.Button(self, label="Clear All")
        clear_btn.Bind(wx.EVT_BUTTON, self._on_clear)

        save_btn = wx.Button(self, wx.ID_SAVE, "Save Search...")
        save_btn.SetToolTip("Search and keep this search in the sidebar")
        save_btn.Bind(wx.EVT_BUTTON, lambda _e: self.EndModal(wx.ID_SAVE))

        cancel_btn = wx.Button(self, wx.ID_CANCEL, "Cancel")
        search_btn = wx.Button(self, wx.ID_OK, "Search")
        search_btn.SetDefault()

        btn_row.Add(clear_btn, 0)
        btn_row.Add(save_btn, 0, wx.LEFT, 8)
        btn_row.AddStretchSpacer(1)
        btn_row.Add(cancel_btn, 0, wx.RIGHT, 8)
        btn_row.Add(search_btn, 0)

        root.Add(wx.StaticLine(self), 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 12)
        root.Add(btn_row, 0, wx.EXPAND | wx.ALL, 12)

        self.SetSizerAndFit(root)
        self.SetMinSize((420, self.GetSize().height))
        self.CentreOnParent()
        self._kw_ctrl.SetFocus()

    def _on_clear(self, _event: wx.CommandEvent) -> None:
        self._kw_ctrl.SetValue("")
        self._author_ctrl.SetValue("")
        self._year_from_ctrl.SetValue("")
        self._year_to_ctrl.SetValue("")
        self._tag_ctrl.SetValue("")
        self._cb_pdf.SetValue(False)
        self._cb_note.SetValue(False)
        self._cb_doi.SetValue(False)
        self._kw_ctrl.SetFocus()

    def get_query(self) -> str:
        """Return the assembled smart-filter query string."""
        return build_smart_query(
            keywords=self._kw_ctrl.GetValue(),
            author=self._author_ctrl.GetValue(),
            year_from=self._year_from_ctrl.GetValue(),
            year_to=self._year_to_ctrl.GetValue(),
            tag=self._tag_ctrl.GetValue(),
            has_pdf=self._cb_pdf.GetValue(),
            has_note=self._cb_note.GetValue(),
            has_doi=self._cb_doi.GetValue(),
        )