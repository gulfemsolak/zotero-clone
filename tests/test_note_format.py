import pytest

from app.services.note_format import (
    BULLET, NUMBER, Paragraph, Run, is_formatted, parse, plain_text, serialize,
)


@pytest.mark.parametrize("text", ["", "one", "a\n\nb\n", "<b>not bold</b> & <div>", "ğüşİ 🙂"])
def test_plain_notes_stay_as_they_are(text):
    assert serialize(parse(text)) == text and plain_text(text) == text
    assert not is_formatted(text)


def test_formatting_round_trip():
    paragraphs = [
        Paragraph([Run("Normal "), Run("bold <&>", bold=True), Run("both", bold=True, italic=True)]),
        Paragraph([]),
        Paragraph([Run("one")], BULLET),
        Paragraph([Run("two", underline=True)], BULLET),
        Paragraph([Run("first")], NUMBER),
        Paragraph([Run("site", link='https://x.org/?a=1&b="2"')]),
    ]
    stored = serialize(paragraphs)
    assert is_formatted(stored) and parse(stored) == paragraphs
    assert plain_text(stored) == "Normal bold <&>both\n\none\ntwo\nfirst\nsite"


def test_damaged_html_does_not_crash():
    text = '<div class="zotero-clone-note"><p><b>open<table>x</p></i>tail'
    assert "open" in plain_text(text) and "tail" in plain_text(text)
