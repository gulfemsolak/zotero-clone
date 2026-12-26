"""The format of notes: bold, italic, underline, lists and links.

A note without formatting is stored as the plain text it is, exactly like the
notes made before formatting existed. A formatted note is stored as a small
piece of HTML inside HTML_START ... HTML_END. Pure functions: no wx.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

# Marks a note as HTML, so plain text such as "<b> is a tag" is never misread.
HTML_START = '<div class="zotero-clone-note">'
HTML_END = "</div>"

BULLET = "ul"
NUMBER = "ol"

# Only these links can be opened from a note.
LINK_PATTERN = re.compile(r"(?:https?://|mailto:)\S+", re.IGNORECASE)


@dataclass
class Run:
    """A piece of text in which every character looks the same."""

    text: str
    bold: bool = False
    italic: bool = False
    underline: bool = False
    link: str = ""

    def same_look(self, other: Run) -> bool:
        return (self.bold, self.italic, self.underline, self.link) == (
            other.bold, other.italic, other.underline, other.link)


@dataclass
class Paragraph:
    """One line of a note; list_kind is "", BULLET or NUMBER."""

    runs: list[Run] = field(default_factory=list)
    list_kind: str = ""

    @property
    def text(self) -> str:
        return "".join(run.text for run in self.runs)

    def add(self, run: Run) -> None:
        """Append a run, joining it with the last one if they look the same."""
        if not run.text:
            return
        if self.runs and self.runs[-1].same_look(run):
            self.runs[-1].text += run.text
        else:
            self.runs.append(run)


def is_formatted(content: str) -> bool:
    """True if this note is stored as HTML."""
    return content.startswith(HTML_START)


def parse(content: str) -> list[Paragraph]:
    """Turn a stored note into paragraphs."""
    if not is_formatted(content):
        return [Paragraph([Run(line)] if line else []) for line in content.split("\n")]
    parser = _NoteParser()
    parser.feed(content[len(HTML_START):].removesuffix(HTML_END))
    parser.close()
    return parser.paragraphs or [Paragraph()]


def serialize(paragraphs: list[Paragraph]) -> str:
    """Turn paragraphs into the text to store: plain text if nothing is formatted."""
    if not any(p.list_kind or any(not r.same_look(Run("")) for r in p.runs) for p in paragraphs):
        return "\n".join(p.text for p in paragraphs)
    parts = [HTML_START]
    open_list = ""
    for paragraph in paragraphs:
        if paragraph.list_kind != open_list:
            if open_list:
                parts.append(f"</{open_list}>")
            if paragraph.list_kind:
                parts.append(f"<{paragraph.list_kind}>")
            open_list = paragraph.list_kind
        tag = "li" if paragraph.list_kind else "p"
        parts.append(f"<{tag}>{''.join(_run_to_html(r) for r in paragraph.runs)}</{tag}>")
    if open_list:
        parts.append(f"</{open_list}>")
    parts.append(HTML_END)
    return "".join(parts)


def plain_text(content: str) -> str:
    """The text of a stored note without any formatting, for searching and previews."""
    return "\n".join(p.text for p in parse(content)) if is_formatted(content) else content


def _run_to_html(run: Run) -> str:
    text = html.escape(run.text, quote=False)
    for tag, active in (("u", run.underline), ("i", run.italic), ("b", run.bold)):
        if active:
            text = f"<{tag}>{text}</{tag}>"
    return f'<a href="{html.escape(run.link)}">{text}</a>' if run.link else text


class _NoteParser(HTMLParser):
    """Reads the HTML written by serialize(); unknown tags are skipped."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.paragraphs: list[Paragraph] = []
        self._list_kind = ""
        self._open = {"b": 0, "i": 0, "u": 0}
        self._link = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in (BULLET, NUMBER):
            self._list_kind = tag
        elif tag in ("p", "li"):
            self.paragraphs.append(Paragraph(list_kind=self._list_kind if tag == "li" else ""))
        elif tag in self._open:
            self._open[tag] += 1
        elif tag == "a":
            self._link = dict(attrs).get("href") or ""

    def handle_endtag(self, tag: str) -> None:
        if tag in (BULLET, NUMBER):
            self._list_kind = ""
        elif tag in self._open:
            self._open[tag] = max(0, self._open[tag] - 1)
        elif tag == "a":
            self._link = ""

    def handle_data(self, data: str) -> None:
        if not self.paragraphs:
            self.paragraphs.append(Paragraph())
        self.paragraphs[-1].add(Run(
            data, bool(self._open["b"]), bool(self._open["i"]), bool(self._open["u"]), self._link))
