"""Load the demo library into the real database (data/zotero.db).

Run from the project root:
    python -m scripts.seed_demo            only fills an empty library
    python -m scripts.seed_demo --reset    deletes ALL data first, then loads the demo
"""

from __future__ import annotations

import argparse

from app.db import repository as repo
from app.db.demo_library import load_demo_library


def main() -> None:
    parser = argparse.ArgumentParser(description="Load the demo library into the database.")
    parser.add_argument("--reset", action="store_true",
                        help="delete all existing data first (asks for confirmation)")
    args = parser.parse_args()

    if args.reset:
        answer = input(f"This deletes ALL data in {repo.DEFAULT_DB_PATH}. Type 'yes' to continue: ")
        if answer.strip().lower() != "yes":
            print("Cancelled, nothing was changed.")
            return

    added = load_demo_library(repo, reset=args.reset)
    if added:
        print(f"Added {added} demo items to {repo.DEFAULT_DB_PATH}.")
    else:
        print("The library already has data, nothing was changed. "
              "Use --reset to replace it with the demo library.")


if __name__ == "__main__":
    main()
