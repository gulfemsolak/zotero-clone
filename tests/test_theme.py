"""Light and dark appearance: readable colours, the View → Appearance choice and
switching while the app runs. The windows are built but never shown."""

import pytest

wx = pytest.importorskip("wx")

from app.db import fake_repository as repo  # noqa: E402
from app.models import Item, Note  # noqa: E402
from app.ui import cite_panel, collection_tree, item_form, main_window, notes_panel, theme  # noqa: E402
from app.ui.rich_note_editor import LINK_COLOURS  # noqa: E402
from app.ui.tag_colors import TAG_COLORS, color_of  # noqa: E402
from app.ui.task5 import phone_scanner  # noqa: E402
from app.ui.task5.formatting import TYPE_COLOURS  # noqa: E402

AA = 4.5  # WCAG contrast for normal text
PALETTES = {
    "main_window": main_window._get_ui_palette,
    "collection_tree": collection_tree._get_palette,
    "notes_panel": notes_panel._get_palette,
    "cite_panel": cite_panel._get_palette,
    "item_form": item_form._get_palette,
    "phone_scanner": phone_scanner._get_palette,
}
MODES = ("light", "dark")


@pytest.fixture(scope="module", autouse=True)
def app():
    application = wx.App()
    yield application
    theme.apply_choice("light", save=False)  # leave the light mode the other tests expect
    application.Destroy()


@pytest.fixture(autouse=True)
def no_saved_choice(monkeypatch):
    """Never write the choice to this computer's settings during tests."""
    monkeypatch.setattr(theme, "_save_choice", lambda choice: None)
    yield
    theme.apply_choice("light", save=False)


# --- Readable colours ---------------------------------------------------------


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("name", PALETTES)
def test_palette_text_is_readable(name, mode):
    p = PALETTES[name](mode)
    for background in ("bg", "surface", "surface_alt"):
        for text in ("text", "muted", "primary"):
            if background in p and text in p:
                ratio = theme.contrast_ratio(p[background], p[text])
                assert ratio >= AA, f"{text} on {background}: {ratio:.1f}"
    if "primary_text" in p:
        assert theme.contrast_ratio(p["primary"], p["primary_text"]) >= AA
    if "primary_soft" in p:
        assert theme.contrast_ratio(p["primary_soft"], p["primary"]) >= AA


@pytest.mark.parametrize("mode", MODES)
def test_item_type_colours_are_readable(mode):
    surface = main_window._get_ui_palette(mode)["surface"]
    for item_type in TYPE_COLOURS:
        soft, stroke = main_window._get_type_colors(item_type, mode)
        assert theme.contrast_ratio(soft, stroke) >= AA, item_type
        assert theme.contrast_ratio(surface, stroke) >= AA, item_type


def test_type_badges_are_readable_with_white_text():
    for item_type, colour in TYPE_COLOURS.items():
        assert theme.contrast_ratio(colour, wx.WHITE) >= AA, item_type


@pytest.mark.parametrize("mode", MODES)
def test_note_links_are_readable(mode):
    surface = notes_panel._get_palette(mode)["surface"]
    assert theme.contrast_ratio(surface, LINK_COLOURS[mode]) >= AA


@pytest.mark.parametrize("mode", MODES)
def test_every_tag_colour_is_readable_in_both_modes(mode):
    theme.apply_choice(mode, save=False)
    surface = main_window._get_ui_palette(mode)["surface"]
    for _name, value in TAG_COLORS:
        shown = color_of("python", {"python": value})
        assert theme.contrast_ratio(surface, shown) >= AA, value


def test_readable_on_keeps_good_colours_and_fixes_bad_ones():
    dark, light = wx.Colour(33, 37, 40), wx.Colour(255, 255, 255)
    purple = wx.Colour("#7D3C98")
    assert theme.readable_on(light, purple) == purple
    lighter = theme.readable_on(dark, purple)
    assert theme.contrast_ratio(dark, lighter) >= AA
    assert sum(lighter.Get(False)) > sum(purple.Get(False))


# --- The choice ---------------------------------------------------------------


def test_choices_give_their_mode():
    assert theme.apply_choice("dark", save=False) == "dark"
    assert theme.current_mode() == "dark" and theme.current_choice() == "dark"
    assert theme.apply_choice("light", save=False) == "light"
    assert theme.apply_choice("system", save=False) == theme.system_mode()
    assert theme.apply_choice("nonsense", save=False) == theme.system_mode()
    assert theme.current_choice() == "system"


def test_follow_system_only_with_the_system_choice(monkeypatch):
    theme.apply_choice("light", save=False)
    monkeypatch.setattr(theme, "system_mode", lambda: "dark")
    assert theme.follow_system() is False
    assert theme.current_mode() == "light"
    theme.apply_choice("system", save=False)
    monkeypatch.setattr(theme, "system_mode", lambda: "light")
    assert theme.follow_system() is True
    assert theme.current_mode() == "light"


# --- The main window ------------------------------------------------------------


@pytest.fixture
def window():
    repo.reset()
    item_id = repo.add_item(Item("book", "Alpha", tags=["python"]))
    repo.add_note(Note(item_id, '<div class="zotero-clone-note"><p>Text and '
                                '<a href="https://www.zotero.org">a link</a></p></div>'))
    repo.set_tag_color("python", "#7D3C98")
    frame = main_window.MainWindow(repo)
    frame._select_items([item_id])
    wx.GetApp().ProcessPendingEvents()
    yield frame
    frame._closing = True
    frame.Destroy()
    wx.Yield()  # Destroy() only queues the delete
    repo.reset()


def text_colour_at(editor, position):
    style = wx.richtext.RichTextAttr()
    editor.GetStyle(position, style)
    return style.GetTextColour()


@pytest.mark.parametrize("choice", ["dark", "light"])
def test_choosing_an_appearance_recolours_everything(window, choice):
    start = "light" if choice == "dark" else "dark"
    window._on_choose_appearance(start)
    window._on_choose_appearance(choice)
    p = main_window._get_ui_palette(choice)
    assert window._theme_mode == choice
    assert window.GetBackgroundColour() == p["bg"]
    assert window.item_list.GetBackgroundColour() == p["surface"]
    assert window.sidebar._theme_mode == choice
    assert window.notes_panel._theme_mode == choice
    assert window.item_form._theme_mode == choice
    assert window.cite_panel._theme_mode == choice
    # Text already written in the note takes the new colour too.
    editor = window.notes_panel.note_editor
    assert editor.GetLastPosition() > 0
    assert text_colour_at(editor, 1) == notes_panel._get_palette(choice)["text"]
    link_position = editor.GetRange(0, editor.GetLastPosition()).index("a link") + 1
    assert text_colour_at(editor, link_position) == LINK_COLOURS[choice]
    # The coloured tag is readable on the new list background.
    row_colour = window.item_list.GetItemTextColour(0)
    assert theme.contrast_ratio(p["surface"], row_colour) >= AA


def test_menu_shows_the_choice(window):
    window._on_choose_appearance("dark")
    assert window._appearance_items["system"].IsCheckable()
    window._appearance_items["dark"].Check(True)
    assert window._appearance_items["dark"].IsChecked()
    assert not window._appearance_items["light"].IsChecked()


def test_note_edits_survive_a_theme_change(window):
    editor = window.notes_panel.note_editor
    editor.SetInsertionPointEnd()
    editor.WriteText(" more")
    before = editor.GetValue()
    window._on_choose_appearance("dark")
    assert editor.GetValue() == before
    assert editor.IsModified()


@pytest.mark.parametrize("start, choice", [("dark", "light"), ("light", "dark")])
def test_text_already_in_multiline_boxes_takes_the_new_colours(window, start, choice):
    """GTK and macOS keep the colours a text had when it was written."""
    window._on_choose_appearance(start)
    window._select_right_tab(5)  # Cite: shows the reference text
    window._on_choose_appearance(choice)
    boxes = [window.cite_panel._ref_box.ctrl]
    boxes += [
        box.ctrl for box in vars(window.item_form).values()
        if isinstance(getattr(box, "ctrl", None), wx.TextCtrl) and box.ctrl.IsMultiLine()
    ]
    for ctrl in boxes:
        ctrl.ChangeValue(ctrl.GetValue() or "text")
        window._on_choose_appearance(start)
        window._on_choose_appearance(choice)
        style = wx.TextAttr()
        if ctrl.GetStyle(0, style) and style.HasBackgroundColour():  # Windows: no per-text style
            assert style.GetBackgroundColour() == ctrl.GetBackgroundColour()
            assert style.GetTextColour() == ctrl.GetForegroundColour()
