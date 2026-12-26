"""Application entry point. Run with: python -m app.main"""

from __future__ import annotations
import wx

from app.db import repository as repo
from app.db.demo_library import load_demo_library
from app.ui import theme
from app.ui.main_window import MainWindow


def main() -> None:
    """Start the application."""
    load_demo_library(repo)
    app = wx.App(False)
    # Light, dark or the system's (View → Appearance), before any window exists:
    # on Windows, native controls are dark only if the app asks for it.
    theme.apply_choice(theme.saved_choice(), save=False)
    window = MainWindow(repo)
    window.Show()
    app.MainLoop()


if __name__ == "__main__":
    main()
