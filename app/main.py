"""Application entry point. Run with: python -m app.main"""

from __future__ import annotations
import wx

from app.db import repository as repo
from app.db.demo_library import load_demo_library
from app.ui.main_window import MainWindow


def main() -> None:
    """Start the application."""
    load_demo_library(repo)
    app = wx.App(False)
    # The main window always starts in its light theme, so native controls must
    # not follow a dark system theme. Older wxPython versions lack this call.
    if hasattr(app, "SetAppearance"):
        app.SetAppearance(wx.App.Appearance.Light)
    window = MainWindow(repo)
    window.Show()
    app.MainLoop()


if __name__ == "__main__":
    main()
