"""Which appearance the app uses (light or dark), and the user's choice of it.

The choice is "system", "light" or "dark" (View → Appearance) and is
remembered between runs. The mode is what is actually shown: "light" or
"dark". Every window asks current_mode() for its colours, so they all agree.

Windows and macOS differ here:
- macOS follows the system appearance by itself.
- Windows shows dark native controls (title bar, menus, scroll bars, dialogs)
  only if the app asks for it. wx.App.SetAppearance() does that (wxPython 4.3+).
"""

from __future__ import annotations

import wx

CHOICES: tuple[str, ...] = ("system", "light", "dark")
_CONFIG_APP_NAME = "ZoteroClone"
_CONFIG_KEY = "appearance"

_choice = "system"
_mode = "light"  # tests and previews that never call apply_choice() stay light


def current_mode() -> str:
    """The mode the windows use now: "light" or "dark"."""
    return _mode


def current_choice() -> str:
    """The user's choice: "system", "light" or "dark"."""
    return _choice


def system_mode() -> str:
    """"dark" if the app now looks dark (with "system": if the system does)."""
    try:
        return "dark" if wx.SystemSettings.GetAppearance().IsDark() else "light"
    except Exception:
        return "light"


def apply_choice(choice: str, save: bool = True) -> str:
    """Use this appearance for the whole app and return the mode it gives.

    Needs a wx.App. Native controls change at once; the app's own coloured
    panels change when the main window calls apply_theme() with the result.
    """
    global _choice, _mode
    if choice not in CHOICES:
        choice = "system"
    _choice = choice
    app = wx.GetApp()
    if app is not None and hasattr(app, "SetAppearance"):
        appearance = {
            "system": wx.App.Appearance.System,
            "light": wx.App.Appearance.Light,
            "dark": wx.App.Appearance.Dark,
        }[choice]
        app.SetAppearance(appearance)
    _mode = choice if choice != "system" else system_mode()
    if save:
        _save_choice(choice)
    return _mode


def follow_system() -> bool:
    """Re-read the system appearance when the choice is "system".

    Returns True if the mode changed, so the windows must be recoloured.
    """
    global _mode
    if _choice != "system":
        return False
    new_mode = system_mode()
    changed = new_mode != _mode
    _mode = new_mode
    return changed


def saved_choice() -> str:
    """The choice remembered from the last run ("system" the first time)."""
    try:
        value = wx.Config(_CONFIG_APP_NAME).Read(_CONFIG_KEY, "system")
    except Exception:
        return "system"
    return value if value in CHOICES else "system"


def _save_choice(choice: str) -> None:
    try:
        config = wx.Config(_CONFIG_APP_NAME)
        config.Write(_CONFIG_KEY, choice)
        config.Flush()
    except Exception:
        pass  # not remembering the choice is not worth an error message


def readable_on(background: wx.Colour, colour: wx.Colour) -> wx.Colour:
    """colour, made lighter or darker until text in it reads on background.

    Used for colours the user picks (tag colours), which are chosen to read
    on a light background. Aims at a contrast ratio of 4.5 (WCAG AA).
    """
    if contrast_ratio(background, colour) >= 4.5:
        return colour
    white, black = wx.Colour(255, 255, 255), wx.Colour(0, 0, 0)
    target = 255 if contrast_ratio(background, white) >= contrast_ratio(background, black) else 0
    for step in range(1, 11):
        share = step / 10
        mixed = wx.Colour(*(round(c + (target - c) * share) for c in colour.Get(False)))
        if contrast_ratio(background, mixed) >= 4.5:
            return mixed
    return wx.Colour(target, target, target)


def contrast_ratio(a: wx.Colour, b: wx.Colour) -> float:
    """WCAG contrast ratio between two colours, from 1 (same) to 21."""
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _luminance(colour: wx.Colour) -> float:
    def channel(value: int) -> float:
        c = value / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = colour.Get(False)
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)
