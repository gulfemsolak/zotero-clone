"""Search, filtering, tag/collection assignment, and tree logic for Task 3.

Pure Python service layer: does not import wx and receives the repository
module as an argument so fake_repository and SQLite repository are interchangeable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.models import Collection, Item

def normalize_search_text(text: str) -> str:
    """Lowercase text while folding Turkish 'İ' cleanly to ASCII 'i'."""
    return text.replace("\u0130", "i").replace("\u0307", "").lower()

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
            key = normalize_search_text(tag.strip())
            if not key:
                continue
            counts_by_lower[key] = counts_by_lower.get(key, 0) + 1
            display_name.setdefault(key, tag.strip())

    return {
        display_name[key]: counts_by_lower[key]
        for key in sorted(counts_by_lower)
    }


def _matches_query(
    repo: Any, item: Item, query: str, include_notes: bool = True
) -> bool:
    """Check whether item fields (and optionally its notes) match query."""
    needle = normalize_search_text(query.strip())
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
            searchable_fields.append(note.content)

    return any(needle in normalize_search_text(value) for value in searchable_fields if value)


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
) -> list[Item]:
    """Return items filtered by scope, tags, type, search text, and trash."""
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

    required_tags = {normalize_search_text(t.strip()) for t in (tags or []) if t.strip()}
    filtered: list[Item] = []

    for item in candidates:
        if item_type and item.item_type != item_type:
            continue
        if required_tags:
            item_tags_lower = {normalize_search_text(t) for t in item.tags}
            if not required_tags <= item_tags_lower:
                continue
        if search and not _matches_query(
            repo, item, search, include_notes=include_notes
        ):
            continue
        filtered.append(item)

    return filtered


def add_tag_to_item(repo: Any, item_id: int, tag: str) -> list[str]:
    """Add a tag to an item if not already present and persist via repo."""
    item = repo.get_item(item_id)
    if item is None:
        raise KeyError(f"Item {item_id} does not exist")

    cleaned = tag.strip()
    if not cleaned:
        return list(item.tags)

    existing_lower = {normalize_search_text(t) for t in item.tags}
    if normalize_search_text(cleaned) not in existing_lower:
        item.tags.append(cleaned)
        repo.update_item(item)

    return list(item.tags)


def remove_tag_from_item(repo: Any, item_id: int, tag: str) -> list[str]:
    """Remove a tag from an item (case-insensitive) and persist via repo."""
    item = repo.get_item(item_id)
    if item is None:
        raise KeyError(f"Item {item_id} does not exist")

    target = normalize_search_text(tag.strip())
    updated_tags = [t for t in item.tags if normalize_search_text(t) != target]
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