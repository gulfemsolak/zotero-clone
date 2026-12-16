"""Application entry point. Run with: python -m app.main"""

from __future__ import annotations

# This one import line chooses the database. Until Task 1 is done we use the
# in-memory fake. To switch to the real SQLite database, change it to:
#     from app.db import repository as repo
from app.db import fake_repository as repo


def main() -> None:
    """Start the application."""
    repo.seed_sample_data()  # demo data for the fake repository; remove with the real DB
    print(f"Zotero clone started with {len(repo.list_items())} items.")
    # TODO(Task 2): create the wx.App and show the main window here, passing `repo`.


if __name__ == "__main__":
    main()
