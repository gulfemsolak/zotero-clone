"""Note editor with bold, italic, underline, lists and links.

The rest of the app sees only the stored form of a note (see
app/services/note_format.py): ChangeValue() takes it and GetValue() returns it.
"""

from __future__ import annotations

import webbrowser

import wx
import wx.richtext as rt

from app.services import note_format
from app.services.note_format import BULLET, NUMBER, Paragraph, Run
from app.ui import theme

# Links read on the note background of each theme (notes_panel "surface").
LINK_COLOURS = {"light": wx.Colour(37, 83, 138), "dark": wx.Colour(124, 178, 245)}
LIST_INDENT = 60  # tenths of a millimetre, for the text after the bullet
_LIST_STYLES = {
    BULLET: wx.TEXT_ATTR_BULLET_STYLE_STANDARD,
    NUMBER: wx.TEXT_ATTR_BULLET_STYLE_ARABIC | wx.TEXT_ATTR_BULLET_STYLE_PERIOD,
}


class RichNoteEditor(rt.RichTextCtrl):
    """A rich text control that reads and writes stored notes."""

    def __init__(self, parent: wx.Window) -> None:
        super().__init__(parent, style=wx.BORDER_NONE | wx.VSCROLL | wx.WANTS_CHARS)
        self._link_colour = LINK_COLOURS[theme.current_mode()]
        self._text_colour = wx.SystemSettings.GetColour(wx.SYS_COLOUR_WINDOWTEXT)
        self._loading = False
        # The system menu offers fonts and colours that a note cannot store.
        self.SetContextMenu(None)
        self.Bind(wx.EVT_TEXT_URL, self._on_link_clicked)
        self.Bind(wx.EVT_CONTEXT_MENU, self._on_context_menu)
        self.Bind(wx.EVT_KEY_DOWN, self._on_key_down)

    # --- Colours ---------------------------------------------------------------

    def SetForegroundColour(self, colour: wx.Colour) -> bool:  # noqa: N802
        """Colour the whole note, including text that is already written.

        A rich text control keeps a colour per piece of text, so a new
        foreground colour alone (a theme change) would leave the old text in
        the old colour: black on a dark background. The note is shown again.
        """
        changed = super().SetForegroundColour(colour)
        self._text_colour = wx.Colour(colour)
        self._link_colour = LINK_COLOURS[theme.current_mode()]
        self.SetBasicStyle(self._plain_style())
        if not self._loading and self.GetLastPosition() > 0:
            position, modified = self.GetInsertionPoint(), self.IsModified()
            self.ChangeValue(self.GetValue())
            self.SetInsertionPoint(min(position, self.GetLastPosition()))
            if modified:
                self.MarkDirty()
        return changed

    def _plain_style(self) -> rt.RichTextAttr:
        style = rt.RichTextAttr()
        style.SetTextColour(self._text_colour)
        return style

    # --- Stored form ---------------------------------------------------------

    def is_loading(self) -> bool:
        """True while ChangeValue runs; its text events are not the user's."""
        return self._loading

    def ChangeValue(self, content: str) -> None:  # noqa: N802
        """Show a stored note. Does not count as an edit and cannot be undone."""
        self._loading = True
        self.Freeze()
        try:
            self._show(note_format.parse(content))
        finally:
            self.Thaw()
            self._loading = False

    def _show(self, paragraphs: list[Paragraph]) -> None:
        self.Clear()
        self.SetDefaultStyle(self._plain_style())
        kinds: list[tuple[int, int, str]] = []
        for index, paragraph in enumerate(paragraphs):
            if index:
                self.Newline()
            start = self.GetInsertionPoint()
            for run in paragraph.runs:
                self._write(run)
            kinds.append((start, self.GetInsertionPoint(), paragraph.list_kind))
        for start, end, kind in kinds:
            if kind:
                self._set_list_kind(start, end, kind)
        self._renumber()
        self.SetInsertionPoint(0)
        # Not ShowPosition: it crashes before the control has a size.
        self.SetupScrollbars(True)  # True: at the top
        self.GetCommandProcessor().ClearCommands()
        self.DiscardEdits()

    def _write(self, run: Run) -> None:
        if run.link:
            self.BeginURL(run.link)
            self.BeginTextColour(self._link_colour)
            self.BeginUnderline()
        if run.bold:
            self.BeginBold()
        if run.italic:
            self.BeginItalic()
        if run.underline and not run.link:
            self.BeginUnderline()
        self.WriteText(run.text)
        self.EndAllStyles()

    def GetValue(self) -> str:  # noqa: N802
        """The note in its stored form."""
        return note_format.serialize(self._paragraphs())

    def _paragraphs(self) -> list[Paragraph]:
        result = []
        for node in self.GetBuffer().GetChildren():
            paragraph = Paragraph(list_kind=self._list_kind_of(node))
            for piece in node.GetChildren():
                text = piece.GetText() if hasattr(piece, "GetText") else ""
                # Shift+Enter makes a line break inside a paragraph.
                text = text.replace(rt.RichTextLineBreakChar, " ") if text else ""
                style = piece.GetAttributes()
                link = style.GetURL() if style.HasURL() else ""
                paragraph.add(Run(
                    text,
                    bold=style.HasFontWeight() and style.GetFontWeight() >= wx.FONTWEIGHT_BOLD,
                    italic=style.HasFontItalic() and style.GetFontStyle() == wx.FONTSTYLE_ITALIC,
                    # Links are always underlined; that is not the user's choice.
                    underline=not link and style.HasFontUnderlined() and style.GetFontUnderlined(),
                    link=link,
                ))
            result.append(paragraph)
        return result

    @staticmethod
    def _list_kind_of(paragraph: rt.RichTextParagraph) -> str:
        style = paragraph.GetAttributes()
        if not style.HasBulletStyle():
            return ""
        if style.GetBulletStyle() & wx.TEXT_ATTR_BULLET_STYLE_ARABIC:
            return NUMBER
        return BULLET if style.GetBulletStyle() & wx.TEXT_ATTR_BULLET_STYLE_STANDARD else ""

    # --- Formatting commands -------------------------------------------------

    def toggle_list(self, kind: str) -> None:
        """Turn the selected lines into a list of this kind, or back into text."""
        if self.HasSelection():
            selection = self.GetSelectionRange()
            start, end = selection.GetStart(), selection.GetEnd()
        else:
            start = end = self.GetInsertionPoint()
        lines = [
            node for node in self.GetBuffer().GetChildren()
            if node.GetRange().GetEnd() >= start and node.GetRange().GetStart() <= max(start, end - 1)
        ]
        if not lines:
            return
        remove = all(self._list_kind_of(node) == kind for node in lines)
        first, last = lines[0].GetRange().GetStart(), lines[-1].GetRange().GetEnd()
        self._set_list_kind(first, last, "" if remove else kind)
        self._renumber()
        self._announce_edit()

    def _set_list_kind(self, start: int, end: int, kind: str) -> None:
        style = rt.RichTextAttr()
        style.SetBulletStyle(_LIST_STYLES.get(kind, wx.TEXT_ATTR_BULLET_STYLE_NONE))
        if kind == BULLET:
            style.SetBulletName("standard/circle")
        style.SetLeftIndent(0, LIST_INDENT if kind else 0)
        self.SetStyleEx(
            rt.RichTextRange(start, max(start, end) + 1), style,
            rt.RICHTEXT_SETSTYLE_WITH_UNDO | rt.RICHTEXT_SETSTYLE_PARAGRAPHS_ONLY)

    def _renumber(self) -> None:
        number = 0
        for node in self.GetBuffer().GetChildren():
            number = number + 1 if self._list_kind_of(node) == NUMBER else 0
            if number:
                node.GetAttributes().SetBulletNumber(number)
        self.LayoutContent()
        self.Refresh()

    def edit_link(self) -> None:
        """Ask for an address and link the selected text to it ("" removes the link)."""
        if self.HasSelection():
            chosen = self.GetSelectionRange()
        else:
            chosen = None
        current = ""
        if chosen is not None:
            style = rt.RichTextAttr()
            if self.GetStyle(chosen.GetStart(), style) and style.HasURL():
                current = style.GetURL()
        with wx.TextEntryDialog(
            self, "Web address (leave empty to remove the link):", "Link",
            value=current or "https://",
        ) as dialog:
            if dialog.ShowModal() != wx.ID_OK:
                return
            address = dialog.GetValue().strip()
        self.set_link(address)

    def set_link(self, address: str) -> None:
        """Link the selection to this address, or insert the address as a link."""
        if address in ("", "https://"):
            address = ""
        elif not note_format.LINK_PATTERN.fullmatch(address):
            address = "https://" + address
        if not self.HasSelection():
            if address:
                self._write(Run(address, link=address))
                self._announce_edit()
            return
        chosen = self.GetSelectionRange()
        style = rt.RichTextAttr()
        style.SetURL(address)
        style.SetTextColour(self._link_colour if address else self.GetForegroundColour())
        style.SetFontUnderlined(bool(address))
        if address:
            self.SetStyleEx(chosen, style, rt.RICHTEXT_SETSTYLE_WITH_UNDO)
        else:
            self.SetStyleEx(
                chosen, style, rt.RICHTEXT_SETSTYLE_WITH_UNDO | rt.RICHTEXT_SETSTYLE_REMOVE)
        self._announce_edit()

    def apply(self, command: str) -> None:
        """Run a toolbar command: "bold", "italic", "underline", BULLET, NUMBER or "link"."""
        if not self.IsEditable():
            return
        if command in (BULLET, NUMBER):
            self.toggle_list(command)
        elif command == "link":
            self.edit_link()
        else:
            {"bold": self.ApplyBoldToSelection, "italic": self.ApplyItalicToSelection,
             "underline": self.ApplyUnderlineToSelection}[command]()
            self._announce_edit()
        self.SetFocus()

    def _announce_edit(self) -> None:
        # Changing only the look sends no text event by itself.
        event = wx.CommandEvent(wx.wxEVT_TEXT, self.GetId())
        event.SetEventObject(self)
        self.GetEventHandler().ProcessEvent(event)

    # --- Events --------------------------------------------------------------

    def _on_key_down(self, event: wx.KeyEvent) -> None:
        command = {ord("B"): "bold", ord("I"): "italic", ord("U"): "underline",
                   ord("K"): "link"}.get(event.GetKeyCode())
        if command and event.GetModifiers() == wx.MOD_CONTROL:
            self.apply(command)
        else:
            event.Skip()

    def _on_link_clicked(self, event: wx.TextUrlEvent) -> None:
        address = event.GetString()
        if note_format.LINK_PATTERN.fullmatch(address):
            webbrowser.open(address)

    def _on_context_menu(self, _event: wx.ContextMenuEvent) -> None:
        menu = wx.Menu()
        for item_id, enabled in (
            (wx.ID_UNDO, self.CanUndo()), (wx.ID_REDO, self.CanRedo()), (0, False),
            (wx.ID_CUT, self.CanCut()), (wx.ID_COPY, self.CanCopy()),
            (wx.ID_PASTE, self.CanPaste()), (0, False), (wx.ID_SELECTALL, True),
        ):
            if item_id:
                menu.Append(item_id).Enable(enabled)
            else:
                menu.AppendSeparator()
        self.PopupMenu(menu)
        menu.Destroy()
