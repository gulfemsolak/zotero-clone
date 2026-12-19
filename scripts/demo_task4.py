"""Task 4 demo: bibliography (APA, IEEE) and BibTeX round trip, no GUI needed.

Run from the project root:
    python -m scripts.demo_task4            (Windows: py -3.12 -m scripts.demo_task4)
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from app.services.bibliography import format_bibliography
from app.services.bibtex import export_bibtex, import_bibtex

DEMO_FILE = Path(__file__).with_name("demo_data.bib")


def main() -> None:
    items = import_bibtex(DEMO_FILE.read_text(encoding="utf-8"))
    counts = Counter(item.item_type for item in items)
    print(f"Imported {len(items)} items from {DEMO_FILE.name}: "
          + ", ".join(f"{kind}={n}" for kind, n in sorted(counts.items())))

    print("\n=== APA 7 (sorted alphabetically) ===")
    print(format_bibliography(items, "apa"))

    print("\n=== IEEE (numbered) ===")
    print(format_bibliography(items, "ieee"))

    restored = import_bibtex(export_bibtex(items))
    same = all(
        (a.item_type, a.title, a.date, a.creators) == (b.item_type, b.title, b.date, b.creators)
        for a, b in zip(items, restored)
    ) and len(items) == len(restored)
    print(f"\nBibTeX round trip (export -> import): {'OK' if same else 'MISMATCH'}")


if __name__ == "__main__":
    main()
