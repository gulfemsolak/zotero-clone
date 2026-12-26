"""BibTeX import and export for ``app.models.Item`` (Task 4).

* ``import_bibtex(text)`` parses with ``bibtexparser`` (1.x or 2.x API, whichever
  is installed). If the package is missing, a small built-in parser is used, so
  the app never crashes on import.
* ``export_bibtex(items)`` writes the BibTeX itself (no bibtexparser needed):
  UTF-8 text (Turkish letters stay as they are), LaTeX special characters
  escaped, and unique citation keys (kara2023yazilim, kara2023yazilima, ...).

Pure functions: no wx, no database access. The caller reads/writes files with
``encoding="utf-8"``.
"""
from __future__ import annotations

import dataclasses
import re
import unicodedata

from app.models import CREATOR_ROLES, Creator, Item
from app.services.bibliography import (
    BOOK,
    BOOK_SECTION,
    CONFERENCE_PAPER,
    JOURNAL_ARTICLE,
    MONTH_NAMES,
    THESIS,
    WEB_PAGE,
    creators_by_role,
    field_text,
    normalize_doi,
    normalize_item_type,
    parse_date,
)

try:  # optional dependency (listed in requirements.txt)
    import bibtexparser as _bibtexparser
except ImportError:  # pragma: no cover - depends on the environment
    _bibtexparser = None

# Fields written/read verbatim (no LaTeX escaping or decoding).
_RAW_FIELDS = {"url", "doi", "urldate", "isbn", "date", "year", "month"}
# Fields whose line breaks are kept (paragraphs in abstracts and notes).
_MULTILINE_FIELDS = {"abstract", "note"}
# BibTeX name fields we read; a role the team's model does not support
# (see app.models.CREATOR_ROLES) is kept as a line in Item.extra instead.
_NAME_FIELDS = ("author", "editor", "translator")

_DEFAULT_THESIS_TYPE = {"phdthesis": "Doctoral dissertation", "mastersthesis": "Master's thesis"}

_MONTH_MACROS = {name[:3].lower(): name for name in MONTH_NAMES}


# --------------------------------------------------------------------------- #
# LaTeX escaping / decoding
# --------------------------------------------------------------------------- #
_ESCAPES = {
    "\\": r"\textbackslash{}",
    "{": r"\textbraceleft{}",
    "}": r"\textbraceright{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}


def latex_escape(text: str) -> str:
    """Escape BibTeX/LaTeX special characters; non-ASCII letters are kept."""
    return "".join(_ESCAPES.get(ch, ch) for ch in text)


_COMBINING = {
    '"': "\u0308", "'": "\u0301", "`": "\u0300", "^": "\u0302", "~": "\u0303",
    "=": "\u0304", ".": "\u0307", "u": "\u0306", "v": "\u030C", "H": "\u030B",
    "c": "\u0327", "k": "\u0328", "r": "\u030A",
}
_SYMBOL_COMMANDS = {
    "ss": "ß", "o": "ø", "O": "Ø", "ae": "æ", "AE": "Æ", "oe": "œ", "OE": "Œ",
    "aa": "å", "AA": "Å", "l": "ł", "L": "Ł", "i": "ı", "j": "ȷ",
}
_PLACEHOLDERS = {
    r"\textbackslash": "\x00", r"\textbraceleft": "\x01", r"\textbraceright": "\x02",
    r"\textasciitilde": "\x03", r"\textasciicircum": "\x04",
    r"\{": "\x01", r"\}": "\x02",
}
_RESTORE = {"\x00": "\\", "\x01": "{", "\x02": "}", "\x03": "~", "\x04": "^"}

# \"o  \"{o}  \'{\i}  \.I   (symbol accents: letter may follow directly)
_SYMBOL_ACCENT = re.compile(r"""\\(["'`^~=.])\s*(?:\{\s*(\\[ij]|[A-Za-z])\s*\}|(\\[ij]|[A-Za-z]))""")
# \c{c}  \c c  \u{g}  \v{s}  (letter accents: need braces or a space)
_LETTER_ACCENT = re.compile(r"\\([uvHckr])(?:\s*\{\s*(\\[ij]|[A-Za-z])\s*\}|\s+(\\[ij]|[A-Za-z]))")


def _apply_accent(match: re.Match) -> str:
    base = match.group(2) or match.group(3)
    if base in ("\\i", "\\j"):
        base = base[1]  # an accented dotless i is just i + accent
    return unicodedata.normalize("NFC", base + _COMBINING[match.group(1)])


_LOGOS = {"LaTeXe": "LaTeX2e", "LaTeX": "LaTeX", "BibTeX": "BibTeX", "XeTeX": "XeTeX", "TeX": "TeX"}


def latex_decode(text: str, keep_newlines: bool = False) -> str:
    """Turn BibTeX/LaTeX markup into plain Unicode text.

    With keep_newlines=True (abstracts, notes) line breaks are kept, so
    paragraphs survive; otherwise all whitespace collapses to single spaces.
    """
    if not text:
        return ""
    text = re.sub(
        r"\\(LaTeXe|LaTeX|BibTeX|XeTeX|TeX)(?![A-Za-z])(?:\{\})?",
        lambda m: _LOGOS[m.group(1)],
        text,
    )
    for command, placeholder in _PLACEHOLDERS.items():
        if command.endswith(("{", "}")):
            text = text.replace(command, placeholder)
        else:
            text = re.sub(re.escape(command) + r"(?![A-Za-z])(?:\{\})?", placeholder, text)
    text = re.sub(r"\\ ", " ", text)  # LaTeX control space "\ "
    text = _SYMBOL_ACCENT.sub(_apply_accent, text)
    text = _LETTER_ACCENT.sub(_apply_accent, text)
    text = re.sub(
        r"\\(ss|ae|AE|oe|OE|aa|AA|o|O|l|L|i|j)(?![A-Za-z])(?:\{\})?\s?",
        lambda m: _SYMBOL_COMMANDS[m.group(1)],
        text,
    )
    text = re.sub(r"\\([&%$#_])", r"\1", text)
    # \textit{x}, \emph{x}, \url{x}, ... -> x  (repeat for nesting)
    previous = None
    while previous != text:
        previous = text
        text = re.sub(r"\\[A-Za-z]+\*?\s*\{([^{}]*)\}", r"\1", text)
    text = re.sub(r"\\[A-Za-z]+\*?", "", text)  # drop unknown bare commands
    text = text.replace("{", "").replace("}", "")
    text = text.replace("~", " ")
    for placeholder, char in _RESTORE.items():
        text = text.replace(placeholder, char)
    if keep_newlines:
        return _tidy_lines(text)
    return re.sub(r"\s+", " ", text).strip()


def _tidy_lines(text: str) -> str:
    """Collapse spaces inside lines, keep line breaks, allow at most one blank line."""
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.replace("\r\n", "\n").split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _strip_outer(value: str) -> str:
    """Remove one pair of enclosing braces/quotes if they wrap the whole value."""
    value = value.strip()
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return value[1:-1]
    if len(value) >= 2 and value[0] == "{" and value[-1] == "}":
        depth = 0
        for index, ch in enumerate(value):
            depth += ch == "{"
            depth -= ch == "}"
            if depth == 0 and index < len(value) - 1:
                return value  # e.g. "{A} and {B}"
        return value[1:-1]
    return value


# --------------------------------------------------------------------------- #
# Names
# --------------------------------------------------------------------------- #
def _split_top_level(text: str, pattern: str) -> list[str]:
    """Split on a regex, but only outside braces."""
    parts, depth, start, index = [], 0, 0, 0
    regex = re.compile(pattern, re.IGNORECASE)
    while index < len(text):
        ch = text[index]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth = max(depth - 1, 0)
        elif depth == 0:
            match = regex.match(text, index)
            if match and match.end() > index:
                parts.append(text[start:index])
                start = index = match.end()
                continue
        index += 1
    parts.append(text[start:])
    return [p.strip() for p in parts if p.strip()]


def _parse_name(raw: str, role: str) -> Creator | None:
    raw = raw.strip()
    if not raw or raw.lower() == "others":
        return None
    if _strip_outer(raw) != raw and raw.startswith("{"):  # {World Health Organization}
        return Creator(last_name=latex_decode(raw), first_name="", role=role)
    parts = _split_top_level(raw, r",")
    if len(parts) >= 3:  # von Last, Jr, First
        return Creator(latex_decode(f"{parts[0]} {parts[1]}"), latex_decode(parts[2]), role)
    if len(parts) == 2:  # von Last, First
        return Creator(latex_decode(parts[0]), latex_decode(parts[1]), role)
    tokens = _split_top_level(raw, r"\s+")
    if len(tokens) == 1:
        return Creator(last_name=latex_decode(tokens[0]), first_name="", role=role)
    last_start = len(tokens) - 1  # First von Last: lowercase particles join the last name
    while last_start > 1 and tokens[last_start - 1][:1].islower():
        last_start -= 1
    return Creator(
        last_name=latex_decode(" ".join(tokens[last_start:])),
        first_name=latex_decode(" ".join(tokens[:last_start])),
        role=role,
    )


def _parse_names(value: str, role: str) -> list[Creator]:
    names = _split_top_level(value, r"\s+and\s+")
    return [c for c in (_parse_name(n, role) for n in names) if c is not None]


def _format_name(creator: Creator) -> str:
    last = (creator.last_name or "").strip()
    first = (creator.first_name or "").strip()
    if not first:
        return "{" + latex_escape(last) + "}" if re.search(r"[\s,]", last) else latex_escape(last)
    last_text = latex_escape(last)
    if "," in last or re.search(r"\band\b", last, re.IGNORECASE):
        last_text = "{" + last_text + "}"
    return f"{last_text}, {latex_escape(first)}"


# --------------------------------------------------------------------------- #
# Parsing: bibtexparser 2.x / 1.x / built-in fallback
# --------------------------------------------------------------------------- #
def _parse_with_bibtexparser(text: str) -> list[tuple[str, dict[str, str]]]:
    lib = _bibtexparser
    if hasattr(lib, "parse_string"):  # bibtexparser >= 2.0
        # Empty parse stack: take raw values and resolve braces, quotes, @string
        # macros and '#' concatenation ourselves (v2 does not concatenate and
        # would strip the protective braces of {{Corporate Author}} twice).
        library = lib.parse_string(text, parse_stack=[])
        strings = dict(_MONTH_MACROS)
        for string in library.strings:
            strings[string.key.lower()] = _read_value(str(string.value), 0, strings)[0]
        return [
            (
                entry.entry_type.lower(),
                {f.key.lower(): _read_value(str(f.value), 0, strings)[0] for f in entry.fields},
            )
            for entry in library.entries
        ]
    from bibtexparser.bparser import BibTexParser  # bibtexparser 1.x

    parser = BibTexParser(common_strings=True, ignore_nonstandard_types=False)
    database = lib.loads(text, parser=parser)
    result = []
    for entry in database.entries:
        # 1.x already removed the enclosing braces/quotes
        fields = {k.lower(): str(v) for k, v in entry.items() if k not in ("ENTRYTYPE", "ID")}
        result.append((entry["ENTRYTYPE"].lower(), fields))
    return result


def _matching_close(text: str, open_index: int) -> int:
    open_ch = text[open_index]
    close_ch = "}" if open_ch == "{" else ")"
    depth, in_quotes = 0, False
    for index in range(open_index, len(text)):
        ch = text[index]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if close_ch == "}" and depth == 0:
                return index
        elif ch == '"' and depth == (1 if close_ch == "}" else 0):
            in_quotes = not in_quotes
        elif ch == ")" and close_ch == ")" and depth == 0 and not in_quotes:
            return index
    return -1


def _read_value(text: str, index: int, strings: dict[str, str]) -> tuple[str, int]:
    pieces = []
    while index < len(text):
        while index < len(text) and text[index].isspace():
            index += 1
        if index >= len(text):
            break
        ch = text[index]
        if ch == "{":
            end = _matching_close(text, index)
            end = len(text) - 1 if end < 0 else end
            pieces.append(text[index + 1:end])
            index = end + 1
        elif ch == '"':
            depth, end = 0, index + 1
            while end < len(text) and not (text[end] == '"' and depth == 0):
                depth += text[end] == "{"
                depth -= text[end] == "}"
                end += 1
            pieces.append(text[index + 1:end])
            index = end + 1
        else:
            match = re.compile(r"[^\s,#}]+").match(text, index)
            if not match:
                break
            word = match.group(0)
            pieces.append(strings.get(word.lower(), word))
            index = match.end()
        while index < len(text) and text[index].isspace():
            index += 1
        if index < len(text) and text[index] == "#":
            index += 1
            continue
        break
    return "".join(pieces), index


def _parse_fields(body: str, strings: dict[str, str]) -> dict[str, str]:
    fields: dict[str, str] = {}
    index = 0
    name_re = re.compile(r"\s*,?\s*([A-Za-z0-9_\-:.+]+)\s*=\s*")
    while index < len(body):
        match = name_re.match(body, index)
        if not match:
            next_comma = body.find(",", index + 1)
            if next_comma < 0:
                break
            index = next_comma
            continue
        value, index = _read_value(body, match.end(), strings)
        fields[match.group(1).lower()] = value
    return fields


def _parse_fallback(text: str) -> list[tuple[str, dict[str, str]]]:
    entries: list[tuple[str, dict[str, str]]] = []
    strings = dict(_MONTH_MACROS)
    start_re = re.compile(r"@\s*([A-Za-z]+)\s*([{(])")
    index = 0
    while True:
        at = text.find("@", index)
        if at < 0:
            break
        match = start_re.match(text, at)
        if not match:
            index = at + 1
            continue
        entry_type = match.group(1).lower()
        open_index = match.end() - 1
        close_index = _matching_close(text, open_index)
        if close_index < 0:
            break  # unterminated entry: stop instead of crashing
        body = text[open_index + 1:close_index]
        index = close_index + 1
        if entry_type in ("comment", "preamble"):
            continue
        if entry_type == "string":
            for key, value in _parse_fields(body, strings).items():
                strings[key] = value
            continue
        _, _, rest = body.partition(",")
        entries.append((entry_type, _parse_fields(rest, strings)))
    return entries


def _parse(text: str) -> list[tuple[str, dict[str, str]]]:
    if _bibtexparser is not None:
        try:
            entries = _parse_with_bibtexparser(text)
            if entries or "@" not in text:
                return entries
        except Exception:  # malformed input or API mismatch -> built-in parser
            pass
    return _parse_fallback(text)


# --------------------------------------------------------------------------- #
# Import
# --------------------------------------------------------------------------- #
def _item_field_names() -> set[str] | None:
    return {f.name for f in dataclasses.fields(Item)} if dataclasses.is_dataclass(Item) else None


def _make_item(**values) -> Item:
    """Build an Item, silently dropping keys the team's model doesn't have."""
    names = _item_field_names()
    if names is not None:
        values = {k: v for k, v in values.items() if k in names}
    return Item(**values)


def _import_date(fields: dict[str, str]) -> str:
    if fields.get("date"):
        return latex_decode(fields["date"])
    year = re.search(r"\d{4}", fields.get("year", ""))
    if not year:
        return ""
    month_raw = latex_decode(fields.get("month", "")).lower()
    month = None
    if month_raw.isdigit() and 1 <= int(month_raw) <= 12:
        month = int(month_raw)
    elif month_raw[:3] in _MONTH_MACROS:
        month = list(_MONTH_MACROS).index(month_raw[:3]) + 1
    return f"{year.group(0)}-{month:02d}" if month else year.group(0)


def _entry_to_item(entry_type: str, raw_fields: dict[str, str]) -> Item:
    fields = {
        key: (re.sub(r"\s+", " ", value.replace("{", "").replace("}", "")).strip()
              if key in _RAW_FIELDS else latex_decode(value, keep_newlines=key in _MULTILINE_FIELDS))
        for key, value in raw_fields.items()
    }
    get = fields.get
    if entry_type == "article":
        item_type = JOURNAL_ARTICLE
    elif entry_type in ("inproceedings", "conference"):
        item_type = CONFERENCE_PAPER
    elif entry_type == "incollection":
        item_type = BOOK_SECTION
    elif entry_type in ("book", "inbook", "booklet", "techreport", "manual", "unpublished"):
        item_type = BOOK
    elif entry_type in ("misc", "online", "electronic", "www", "webpage"):
        item_type = WEB_PAGE
    elif entry_type in ("phdthesis", "mastersthesis", "thesis"):
        item_type = THESIS
    else:
        item_type = WEB_PAGE if get("url") else BOOK

    url = get("url", "")
    howpublished = get("howpublished", "")
    if not url and re.match(r"https?://", howpublished):
        url, howpublished = howpublished, ""

    if item_type == JOURNAL_ARTICLE:
        publication = get("journal") or get("journaltitle") or get("booktitle", "")
    elif item_type in (CONFERENCE_PAPER, BOOK_SECTION):
        publication = get("booktitle") or get("journal", "")
    elif item_type == WEB_PAGE:
        publication = howpublished or get("organization") or get("journal", "")
    elif item_type == BOOK:
        publication = get("series", "")
    else:
        publication = ""

    thesis_type = ""
    if item_type == THESIS:
        thesis_type = get("type") or _DEFAULT_THESIS_TYPE.get(entry_type, "")

    creators: list[Creator] = []
    extra_lines = [get("note", "")]
    for role in _NAME_FIELDS:
        people = _parse_names(raw_fields.get(role, ""), role)
        if not people:
            continue
        if role in CREATOR_ROLES:
            creators += people
        else:  # e.g. translators: the item form only knows CREATOR_ROLES
            names = "; ".join(
                f"{p.last_name}, {p.first_name}" if p.first_name else p.last_name for p in people
            )
            extra_lines.append(f"{role.capitalize()}: {names}")
    tags = [t.strip() for t in re.split(r"[,;]", get("keywords", "")) if t.strip()]

    return _make_item(
        item_type=item_type,
        title=get("title", ""),
        date=_import_date(raw_fields),
        publication=publication,
        volume=get("volume", ""),
        issue=get("number") or get("issue", ""),
        pages=re.sub(r"\s*(?:--|—|–)\s*", "-", get("pages", "")),
        publisher=get("publisher") or (get("institution", "") if item_type == BOOK else ""),
        place=get("address") or get("location", ""),
        university=(get("school") or get("institution", "")) if item_type == THESIS else "",
        thesis_type=thesis_type,
        doi=normalize_doi(get("doi", "")),
        isbn=get("isbn", ""),
        url=url,
        access_date=get("urldate", ""),
        abstract=get("abstract", ""),
        extra="\n".join(line for line in extra_lines if line),
        creators=creators,
        tags=tags,
    )


def import_bibtex(text: str) -> list[Item]:
    """Parse BibTeX text into new (unsaved, id=None) Items.

    Maps @article, @book, @misc/@online, @phdthesis/@mastersthesis,
    @inproceedings and @incollection to our item types. Never raises on malformed input; unreadable entries are skipped.
    """
    if not text or not text.strip():
        return []
    text = text.lstrip("\ufeff")
    items = []
    for entry_type, fields in _parse(text):
        try:
            items.append(_entry_to_item(entry_type, fields))
        except Exception:  # one bad entry must not lose the whole file
            continue
    return items


# --------------------------------------------------------------------------- #
# Export
# --------------------------------------------------------------------------- #
_KEY_STOPWORDS = {"a", "an", "the", "on", "of", "in", "and", "for", "to", "bir", "ve", "ile", "bu"}


def _ascii_slug(text: str) -> str:
    text = text.replace("ı", "i").replace("İ", "I")
    text = unicodedata.normalize("NFKD", text)
    return re.sub(r"[^a-z0-9]", "", text.encode("ascii", "ignore").decode().lower())


def _base_key(item: Item) -> str:
    creators = getattr(item, "creators", None) or []
    named = [c for c in creators if (c.last_name or c.first_name or "").strip()]
    last = _ascii_slug(named[0].last_name or named[0].first_name) if named else ""
    year = parse_date(field_text(item, "date"))[0]
    words = [_ascii_slug(w) for w in field_text(item, "title").split()]
    word = next((w for w in words if w and w not in _KEY_STOPWORDS), "")
    return (last or "anon") + (str(year) if year else "") + word


def _unique_key(base: str, used: set[str]) -> str:
    if base not in used:
        used.add(base)
        return base
    for suffix in "abcdefghijklmnopqrstuvwxyz":
        if base + suffix not in used:
            used.add(base + suffix)
            return base + suffix
    number = 2
    while f"{base}_{number}" in used:
        number += 1
    used.add(f"{base}_{number}")
    return f"{base}_{number}"


def _entry_type_for(item: Item) -> str:
    kind = normalize_item_type(getattr(item, "item_type", ""))
    if kind == JOURNAL_ARTICLE:
        return "article"
    if kind == BOOK:
        return "book"
    if kind == CONFERENCE_PAPER:
        return "inproceedings"
    if kind == BOOK_SECTION:
        return "incollection"
    if kind == THESIS:
        thesis_type = field_text(item, "thesis_type").lower()
        is_master = re.search(r"master|yüksek\s*lisans|\bm\.?\s?sc?\b|\bm\.?a\b", thesis_type)
        return "mastersthesis" if is_master else "phdthesis"
    return "misc"


def _multiline_text(item: Item, name: str) -> str:
    value = getattr(item, name, None)
    return _tidy_lines(str(value)) if value else ""


def _entry_fields(item: Item, entry_type: str) -> list[tuple[str, str]]:
    fields: list[tuple[str, str]] = []

    def add(name: str, value: str) -> None:
        value = (value or "").strip()
        if value:
            fields.append((name, value))

    known_roles = [r for r in CREATOR_ROLES if r in _NAME_FIELDS]
    for role in known_roles:
        people = creators_by_role(item, role)
        if role == "author":  # roles BibTeX has no field for are exported as authors
            people += [
                c for c in (getattr(item, "creators", None) or [])
                if (c.role or "author").strip().lower() not in known_roles
                and (c.last_name or c.first_name or "").strip()
            ]
        if people:
            add(role, " and ".join(_format_name(c) for c in people))

    add("title", latex_escape(field_text(item, "title")))
    publication = latex_escape(field_text(item, "publication"))
    if entry_type == "article":
        add("journal", publication)
    elif entry_type in ("inproceedings", "incollection"):
        add("booktitle", publication)
    elif entry_type == "misc":
        add("howpublished", publication)
    elif entry_type == "book":
        add("series", publication)

    raw_date = field_text(item, "date")
    year, month, _ = parse_date(raw_date)
    if year:
        add("year", str(year))
    if month:
        add("month", MONTH_NAMES[month - 1])
    if raw_date and raw_date != str(year):
        add("date", raw_date)

    add("volume", latex_escape(field_text(item, "volume")))
    add("number", latex_escape(field_text(item, "issue")))
    add("pages", re.sub(r"\s*(?:--|—|–|-)\s*", "--", latex_escape(field_text(item, "pages"))))
    add("publisher", latex_escape(field_text(item, "publisher")))
    add("address", latex_escape(field_text(item, "place")))
    if entry_type in ("phdthesis", "mastersthesis"):
        add("school", latex_escape(field_text(item, "university")))
        thesis_type = field_text(item, "thesis_type")
        if thesis_type and thesis_type != _DEFAULT_THESIS_TYPE[entry_type]:
            add("type", latex_escape(thesis_type))
    add("doi", normalize_doi(field_text(item, "doi")).replace("{", "%7B").replace("}", "%7D"))
    add("isbn", field_text(item, "isbn"))
    add("url", field_text(item, "url").replace("{", "%7B").replace("}", "%7D"))
    add("urldate", field_text(item, "access_date"))
    add("abstract", latex_escape(_multiline_text(item, "abstract")))
    add("note", latex_escape(_multiline_text(item, "extra")))
    tags = [str(t).strip() for t in (getattr(item, "tags", None) or []) if str(t).strip()]
    add("keywords", latex_escape(", ".join(tags)))
    return fields


def export_bibtex(items: list[Item]) -> str:
    """Serialize items to BibTeX (UTF-8 text, unique citation keys)."""
    used: set[str] = set()
    blocks = []
    for item in items or []:
        entry_type = _entry_type_for(item)
        key = _unique_key(_base_key(item), used)
        lines = [f"@{entry_type}{{{key},"]
        lines += [f"  {name} = {{{value}}}," for name, value in _entry_fields(item, entry_type)]
        if len(lines) > 1:
            lines[-1] = lines[-1].rstrip(",")
        lines.append("}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + ("\n" if blocks else "")
