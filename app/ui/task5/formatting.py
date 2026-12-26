"""Shared look and text formatting for the Task 5 dialogs.

Only presentation helpers live here (labels, colours, short strings); no
fetching, parsing or database logic.
"""

from __future__ import annotations

import wx

from app.ui import theme
from app.models import Item
from app.services.duplicates import extract_year
from app.services.metadata import approximate_type_name

BORDER = 10  # one spacing value everywhere keeps the dialogs consistent

TYPE_LABELS = {
    "journalArticle": "Journal Article",
    "book": "Book",
    "webpage": "Web Page",
    "thesis": "Thesis",
    "conferencePaper": "Conference Paper",
    "bookSection": "Book Section",
}
# Muted colours that stay readable with white text in light and dark mode
# (contrast 4.5:1 or more, checked in tests/test_theme.py).
TYPE_COLOURS = {
    "journalArticle": wx.Colour(52, 101, 164),
    "book": wx.Colour(70, 126, 54),
    "webpage": wx.Colour(168, 103, 17),
    "thesis": wx.Colour(117, 80, 123),
    "conferencePaper": wx.Colour(170, 60, 90),
    "bookSection": wx.Colour(20, 120, 130),
}

WARNING_BACKGROUND = wx.Colour(255, 243, 196)
# The warning background is always light, so its text must always be dark,
# even when the system uses dark mode.
WARNING_TEXT = wx.Colour(80, 60, 0)
DIFFERENT_BACKGROUND = wx.Colour(255, 236, 179)


def _is_dark() -> bool:
    return theme.current_mode() == "dark"


def text_colour() -> wx.Colour:
    """The normal text colour of the current appearance (light or dark)."""
    return wx.SystemSettings.GetColour(wx.SYS_COLOUR_WINDOWTEXT)


def ok_colour() -> wx.Colour:
    """Green for success; a lighter green in dark mode so it stays readable."""
    return wx.Colour(129, 199, 132) if _is_dark() else wx.Colour(46, 125, 50)


def error_colour() -> wx.Colour:
    """Red for errors; a lighter red in dark mode so it stays readable."""
    return wx.Colour(239, 154, 154) if _is_dark() else wx.Colour(198, 40, 40)


def make_secondary(label: wx.StaticText) -> None:
    """Secondary text: normal text colour (readable in both modes), smaller font.

    The system grey (GRAYTEXT) is too faint on dark backgrounds.
    """
    label.SetForegroundColour(text_colour())
    label.SetFont(label.GetFont().Smaller())


def format_authors(item: Item, limit: int = 3) -> str:
    """'LeCun, Bengio & Hinton', or 'Harris, Millman, van der Walt et al.'"""
    names = [c.last_name for c in item.creators if c.role == "author"] or [
        c.last_name for c in item.creators
    ]
    if not names:
        return "No authors"
    if len(names) > limit:
        return ", ".join(names[:limit]) + " et al."
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " & " + names[-1]


def format_source(item: Item) -> str:
    """Journal (or publisher for books) and year, e.g. 'Nature · 2015'."""
    source = item.publication or item.publisher or item.university
    # Dates come as "2015", "2015-05-27", "27.05.2015" or "27/05/2015"; show
    # the year, or the date as typed if no year can be found in it.
    year = extract_year(item.date) or item.date
    return " · ".join(part for part in (source, year) if part)


def format_type_note(item: Item) -> str:
    """'Conference paper · saved as Journal Article' when the type is only
    approximate (our item model has fewer types than Crossref), else ''."""
    real_type = approximate_type_name(item)
    if not real_type:
        return ""
    return f"{real_type} · saved as {TYPE_LABELS.get(item.item_type, item.item_type)}"


def format_identifier(item: Item) -> str:
    """'DOI 10.1038/...' or 'ISBN 978...' or ''."""
    if item.doi:
        return f"DOI {item.doi}"
    if item.isbn:
        return f"ISBN {item.isbn}"
    return ""


def make_badge(parent: wx.Window, item_type: str) -> wx.Panel:
    """A small coloured label showing the item type."""
    badge = wx.Panel(parent)
    badge.SetBackgroundColour(TYPE_COLOURS.get(item_type, wx.Colour(100, 100, 100)))
    label = wx.StaticText(badge, label=TYPE_LABELS.get(item_type, item_type))
    label.SetForegroundColour(wx.WHITE)
    label.SetFont(label.GetFont().Smaller().Bold())
    sizer = wx.BoxSizer()
    sizer.Add(label, 0, wx.ALL, 4)
    badge.SetSizer(sizer)
    return badge


def set_badge(badge: wx.Panel, item_type: str) -> None:
    """Change an existing badge to another item type."""
    badge.SetBackgroundColour(TYPE_COLOURS.get(item_type, wx.Colour(100, 100, 100)))
    label = badge.GetChildren()[0]
    label.SetLabelText(TYPE_LABELS.get(item_type, item_type))
    badge.Layout()
    badge.Refresh()


def make_warning_bar(parent: wx.Window) -> tuple[wx.Panel, wx.StaticText]:
    """A yellow bar with a warning sign; returns (bar, the text label to fill)."""
    bar = wx.Panel(parent)
    bar.SetBackgroundColour(WARNING_BACKGROUND)
    # A text symbol in the dark warning colour: the system warning icon is
    # yellow on macOS and would vanish on the yellow background.
    symbol = wx.StaticText(bar, label="⚠")
    symbol.SetFont(symbol.GetFont().Larger())
    text = wx.StaticText(bar)
    for label in (symbol, text):
        label.SetForegroundColour(WARNING_TEXT)
    row = wx.BoxSizer()
    row.Add(symbol, 0, wx.ALL | wx.ALIGN_CENTER, 6)
    row.Add(text, 1, wx.ALL | wx.ALIGN_CENTER, 6)
    bar.SetSizer(row)
    return bar, text
