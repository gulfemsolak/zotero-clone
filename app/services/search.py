"""Search, filtering, tag/collection assignment, and tree logic for Task 3.

Pure Python service layer: does not import wx and receives the repository
module as an argument so fake_repository and SQLite repository are interchangeable.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from app.db.text_search import fold_for_search
from app.models import Collection, Item, SavedSearch
from app.services.note_format import plain_text

_OP_PATTERN = re.compile(
    r'(?<!\S)(-?)(author|creator|title|tag|type|year|has|fulltext):(?:"([^"]+)"|(\S+))',
    re.IGNORECASE,
)
_YEAR_RE = re.compile(r"\b(\d{4})\b")


@dataclass
class CollectionNode:
    """Tree node wrapping a Collection and its nested child collections."""

    collection: Collection
    children: list[CollectionNode] = field(default_factory=list)


def build_collection_tree(collections: list[Collection]) -> list[CollectionNode]:
    """Convert a flat list of collections into a nested tree of CollectionNodes."""
    nodes_by_id: dict[int, CollectionNode] = {}
    for col in collections:
        if col.id is not None:
            nodes_by_id[col.id] = CollectionNode(collection=col)

    roots: list[CollectionNode] = []
    for col in collections:
        if col.id is None:
            continue
        node = nodes_by_id[col.id]
        if col.parent_id is not None and col.parent_id in nodes_by_id:
            nodes_by_id[col.parent_id].children.append(node)
        else:
            roots.append(node)

    return roots


def get_descendant_collection_ids(
    collections: list[Collection], collection_id: int
) -> set[int]:
    """Return collection_id together with all nested subcollection ids."""
    result = {collection_id}
    changed = True
    while changed:
        children = {
            c.id
            for c in collections
            if c.id is not None and c.parent_id in result
        }
        changed = not children <= result
        result |= children
    return result


def get_unfiled_items(repo: Any) -> list[Item]:
    """Return non-trashed items that do not belong to any collection."""
    filed_ids: set[int] = set()
    for col in repo.list_collections():
        if col.id is not None:
            for item in repo.list_items(collection_id=col.id):
                if item.id is not None:
                    filed_ids.add(item.id)

    return [
        item
        for item in repo.list_items()
        if item.id is not None and item.id not in filed_ids
    ]


def get_collection_item_counts(
    repo: Any, include_subcollections: bool = True
) -> dict[int, int]:
    """Return {collection_id: item_count} for all collections."""
    all_cols = repo.list_collections()
    direct_items: dict[int, set[int]] = {}
    for col in all_cols:
        if col.id is not None:
            direct_items[col.id] = {
                item.id
                for item in repo.list_items(collection_id=col.id)
                if item.id is not None
            }

    counts: dict[int, int] = {}
    for col in all_cols:
        if col.id is None:
            continue
        if include_subcollections:
            target_ids = get_descendant_collection_ids(all_cols, col.id)
            combined: set[int] = set()
            for cid in target_ids:
                combined |= direct_items.get(cid, set())
            counts[col.id] = len(combined)
        else:
            counts[col.id] = len(direct_items.get(col.id, set()))

    return counts


def get_tag_counts(items: list[Item]) -> dict[str, int]:
    """Return {tag: count} sorted alphabetically across the given items."""
    counts_by_lower: dict[str, int] = {}
    display_name: dict[str, str] = {}

    for item in items:
        for tag in item.tags:
            key = fold_for_search(tag.strip())
            if not key:
                continue
            counts_by_lower[key] = counts_by_lower.get(key, 0) + 1
            display_name.setdefault(key, tag.strip())

    return {
        display_name[key]: counts_by_lower[key]
        for key in sorted(counts_by_lower)
    }


def _extract_year_int(date_str: str | None) -> int | None:
    if not date_str:
        return None
    match = _YEAR_RE.search(date_str)
    return int(match.group(1)) if match else None


def _matches_year_spec(item: Item, spec: str) -> bool:
    year = _extract_year_int(item.date)
    cleaned = spec.strip().lower()
    if cleaned in ("none", "missing", "empty"):
        return year is None
    if year is None:
        return False

    range_match = re.fullmatch(r"(\d{4})-(\d{4})", cleaned)
    if range_match:
        low, high = int(range_match.group(1)), int(range_match.group(2))
        return min(low, high) <= year <= max(low, high)

    cmp_match = re.fullmatch(r"(>=|<=|>|<)?(\d{4})", cleaned)
    if not cmp_match:
        return False
    op, target_str = cmp_match.group(1), cmp_match.group(2)
    target = int(target_str)
    if op == ">":
        return year > target
    if op == ">=":
        return year >= target
    if op == "<":
        return year < target
    if op == "<=":
        return year <= target
    return year == target


def _item_has_pdf(repo: Any, item: Item) -> bool:
    if item.id is not None and hasattr(repo, "list_attachments"):
        try:
            attachments = repo.list_attachments(item.id)
            if attachments:
                return True
        except Exception:
            pass
    return bool(getattr(item, "pdf_path", None))


def _matches_has_spec(repo: Any, item: Item, spec: str) -> bool:
    kind = fold_for_search(spec.strip())
    if kind in ("note", "notes"):
        return bool(item.id is not None and repo.list_notes(item.id))
    if kind in ("tag", "tags"):
        return bool(item.tags)
    if kind == "pdf":
        return _item_has_pdf(repo, item)
    if kind == "doi":
        return bool((item.doi or "").strip())
    if kind == "isbn":
        return bool((item.isbn or "").strip())
    if kind == "url":
        return bool((getattr(item, "url", "") or "").strip())
    if kind == "year":
        return _extract_year_int(item.date) is not None
    if kind in ("author", "creator"):
        return bool(item.creators)
    return False


def _parse_search_query(query: str) -> tuple[list[tuple[bool, str, str]], str]:
    """Split smart operators (author:, year:, tag:, has:, etc.) from plain text."""
    operators: list[tuple[bool, str, str]] = []

    def _collect(match: re.Match[str]) -> str:
        negated = bool(match.group(1))
        op_name = match.group(2).lower()
        value = match.group(3) if match.group(3) is not None else match.group(4)
        operators.append((negated, op_name, value))
        return " "

    remainder = _OP_PATTERN.sub(_collect, query)
    free_text = " ".join(remainder.split())
    return operators, free_text


def _matches_operator(
    repo: Any, item: Item, op_name: str, value: str, find_in_pdfs: Callable[[str], set[int]]
) -> bool:
    needle = fold_for_search(value.strip())
    if not needle:
        return True

    if op_name in ("author", "creator"):
        names = (
            [f"{c.first_name} {c.last_name}".strip() for c in item.creators]
            + [c.last_name for c in item.creators]
            + [c.first_name for c in item.creators]
        )
        return any(needle in fold_for_search(n) for n in names if n)

    if op_name == "title":
        return needle in fold_for_search(item.title or "")

    if op_name == "tag":
        return any(needle in fold_for_search(t) for t in item.tags if t)

    if op_name == "type":
        return needle in fold_for_search(item.item_type or "")

    if op_name == "year":
        return _matches_year_spec(item, value)

    if op_name == "has":
        return _matches_has_spec(repo, item, value)

    if op_name == "fulltext":
        return item.id in find_in_pdfs(value)

    return True


def _matches_query(
    repo: Any,
    item: Item,
    query: str,
    include_notes: bool,
    find_in_pdfs: Callable[[str], set[int]],
) -> bool:
    """Check whether item fields, its PDFs (and optionally its notes) match query."""
    stripped = query.strip()
    if not stripped:
        return True

    operators, free_text = _parse_search_query(stripped)
    for negated, op_name, value in operators:
        matched = _matches_operator(repo, item, op_name, value, find_in_pdfs)
        if negated:
            matched = not matched
        if not matched:
            return False

    needle = fold_for_search(free_text)
    if not needle:
        return True

    searchable_fields = [
        item.title,
        item.publication,
        item.publisher,
        item.university,
        item.abstract,
        item.extra,
        item.date,
        item.doi,
        item.isbn,
        *item.tags,
    ]
    for creator in item.creators:
        searchable_fields.extend(
            [
                creator.first_name,
                creator.last_name,
                f"{creator.first_name} {creator.last_name}".strip(),
            ]
        )

    if include_notes and item.id is not None:
        for note in repo.list_notes(item.id):
            searchable_fields.append(plain_text(note.content))

    return (
        any(needle in fold_for_search(value) for value in searchable_fields if value)
        or item.id in find_in_pdfs(free_text)
    )


def filter_items(
    repo: Any,
    *,
    collection_id: int | None = None,
    include_subcollections: bool = False,
    unfiled_only: bool = False,
    tags: list[str] | None = None,
    item_type: str | None = None,
    search: str = "",
    include_notes: bool = True,
    in_trash: bool = False,
    saved_search: SavedSearch | None = None,
) -> list[Item]:
    """Return items filtered by scope, tags, type, search text, and trash.

    With saved_search the scope is what that search finds in the library; the
    other filters then narrow it down further.
    """
    # Cached for this call: the same words are looked up once, not per item.
    find_in_pdfs = lru_cache(maxsize=None)(repo.find_items_by_attachment_text)
    if in_trash:
        candidates = repo.list_trash()
    elif unfiled_only:
        candidates = get_unfiled_items(repo)
    elif collection_id is not None and include_subcollections:
        all_cols = repo.list_collections()
        target_ids = get_descendant_collection_ids(all_cols, collection_id)
        seen_ids: set[int] = set()
        candidates = []
        for cid in sorted(target_ids):
            for item in repo.list_items(collection_id=cid):
                if item.id is not None and item.id not in seen_ids:
                    seen_ids.add(item.id)
                    candidates.append(item)
        candidates.sort(key=lambda item: item.id or 0)
    else:
        candidates = repo.list_items(collection_id=collection_id)

    required_tags = {fold_for_search(t.strip()) for t in (tags or []) if t.strip()}
    filtered: list[Item] = []

    for item in candidates:
        if item_type and item.item_type != item_type:
            continue
        if saved_search is not None:
            if saved_search.item_type and item.item_type != saved_search.item_type:
                continue
            if not _matches_query(repo, item, saved_search.query, True, find_in_pdfs):
                continue
        if required_tags:
            item_tags_lower = {fold_for_search(t) for t in item.tags}
            if not required_tags <= item_tags_lower:
                continue
        if search and not _matches_query(
            repo, item, search, include_notes, find_in_pdfs
        ):
            continue
        filtered.append(item)

    return filtered


def query_with_tags(query: str, tags: list[str]) -> str:
    """Add the tags chosen in the sidebar to a query, to keep both in a saved search."""
    parts = [query.strip()] + [f'tag:"{tag}"' for tag in tags if '"' not in tag]
    return " ".join(part for part in parts if part)


def add_tag_to_item(repo: Any, item_id: int, tag: str) -> list[str]:
    """Add a tag to an item if not already present and persist via repo."""
    item = repo.get_item(item_id)
    if item is None:
        raise KeyError(f"Item {item_id} does not exist")

    cleaned = tag.strip()
    if not cleaned:
        return list(item.tags)

    existing_lower = {fold_for_search(t) for t in item.tags}
    if fold_for_search(cleaned) not in existing_lower:
        item.tags.append(cleaned)
        repo.update_item(item)

    return list(item.tags)


def remove_tag_from_item(repo: Any, item_id: int, tag: str) -> list[str]:
    """Remove a tag from an item (case-insensitive) and persist via repo."""
    item = repo.get_item(item_id)
    if item is None:
        raise KeyError(f"Item {item_id} does not exist")

    target = fold_for_search(tag.strip())
    updated_tags = [t for t in item.tags if fold_for_search(t) != target]
    if len(updated_tags) != len(item.tags):
        item.tags = updated_tags
        repo.update_item(item)

    return list(item.tags)


def get_item_collection_ids(repo: Any, item_id: int) -> list[int]:
    """Return sorted collection ids that currently contain item_id."""
    result: list[int] = []
    for col in repo.list_collections():
        if col.id is None:
            continue
        if any(it.id == item_id for it in repo.list_items(collection_id=col.id)):
            result.append(col.id)
    return sorted(result)


def set_item_collections(
    repo: Any, item_id: int, collection_ids: list[int]
) -> list[int]:
    """Sync an item's collection memberships to match collection_ids."""
    if repo.get_item(item_id) is None:
        raise KeyError(f"Item {item_id} does not exist")

    current = set(get_item_collection_ids(repo, item_id))
    desired = set(collection_ids)

    for cid in desired - current:
        repo.add_item_to_collection(item_id, cid)
    for cid in current - desired:
        repo.remove_item_from_collection(item_id, cid)

    return get_item_collection_ids(repo, item_id)