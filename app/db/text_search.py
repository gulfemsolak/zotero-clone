"""Text matching rule shared by every search in the app.

Python's str.lower() is not enough for Turkish: "İstanbul".lower() gives
"i̇stanbul" (an "i" plus a combining dot), so a search for "istanbul" would not
find it, and "Yılmaz" would not match "yilmaz" because "ı" and "i" differ.

fold_for_search() turns text into a simple form in which these all match:
- upper and lower case: "ISTANBUL", "İstanbul", "istanbul"
- dotted and dotless i: "Yılmaz", "Yilmaz", "YILMAZ"
- letters with marks:   "Şahin" / "Sahin", "Stéfan" / "Stefan", "Gödel" / "Godel"

This matches the APA sorting of Task 4, which also puts Ş with S and Ö with O.
Search compares fold_for_search(needle) in fold_for_search(text).
"""

from __future__ import annotations

import unicodedata


def fold_for_search(text: str) -> str:
    """Return text without case differences, Turkish i differences or accent marks."""
    # casefold() is a stronger lower(); NFD splits "ş" into "s" + cedilla mark.
    decomposed = unicodedata.normalize("NFD", text.casefold())
    without_marks = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return without_marks.replace("ı", "i")


def text_matches(needle: str, text: str) -> bool:
    """True if needle appears in text, using fold_for_search on both."""
    return fold_for_search(needle) in fold_for_search(text)
