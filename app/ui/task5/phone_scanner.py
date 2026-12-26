"""Modeless dialog showing a QR code to scan book ISBNs from a phone browser."""

from __future__ import annotations

from collections.abc import Callable
import threading
from typing import Any

import wx

from app.ui import theme
from app.models import Item
from app.services.duplicates import find_duplicate
from app.services.phone_bridge import PhoneBridgeServer

try:
    import qrcode
except ImportError:  # pragma: no cover
    qrcode = None


def _default_theme_mode() -> str:
    return theme.current_mode()


def _get_palette(mode: str | None = None) -> dict[str, wx.Colour]:
    resolved = mode or _default_theme_mode()
    if resolved == "dark":
        return {
            "bg": wx.Colour(24, 27, 29),
            "surface": wx.Colour(33, 37, 40),
            "surface_alt": wx.Colour(41, 46, 50),
            "border": wx.Colour(58, 64, 69),
            "divider": wx.Colour(52, 57, 62),
            "text": wx.Colour(238, 240, 239),
            "muted": wx.Colour(156, 163, 160),
            "primary": wx.Colour(56, 184, 142),  # 4.5:1 or more on every dark surface
            "primary_soft": wx.Colour(26, 62, 51),
            "primary_text": wx.Colour(12, 32, 26),  # white is only 3:1 on this green
            "warn_bg": wx.Colour(70, 52, 23),
            "warn_fg": wx.Colour(240, 185, 91),
            "danger": wx.Colour(239, 108, 101),
            "pill_bg": wx.Colour(42, 47, 51),
            "pill_hover": wx.Colour(53, 59, 64),
            "pill_border": wx.Colour(72, 79, 85),
        }
    return {
        "bg": wx.Colour(246, 245, 240),
        "surface": wx.Colour(255, 255, 255),
        "surface_alt": wx.Colour(248, 247, 243),
        "border": wx.Colour(226, 224, 216),
        "divider": wx.Colour(236, 234, 228),
        "text": wx.Colour(31, 36, 33),
        "muted": wx.Colour(104, 111, 107),
        "primary": wx.Colour(23, 97, 74),
        "primary_soft": wx.Colour(226, 240, 234),
        "primary_text": wx.Colour(255, 255, 255),
        "warn_bg": wx.Colour(255, 243, 196),
        "warn_fg": wx.Colour(138, 86, 0),
        "danger": wx.Colour(178, 56, 52),
        "pill_bg": wx.Colour(247, 246, 242),
        "pill_hover": wx.Colour(236, 234, 226),
        "pill_border": wx.Colour(218, 215, 206),
    }


def _make_qr_bitmap(url: str, size: int = 196) -> wx.Bitmap | None:
    if qrcode is None:
        return None
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(url)
    qr.make(fit=True)
    pil_img = qr.make_image(fill_color="#17614A", back_color="#FFFFFF").convert("RGB")
    pil_img = pil_img.resize((size, size))
    wx_img = wx.Image(pil_img.width, pil_img.height, pil_img.tobytes())
    return wx.Bitmap(wx_img)


class _RoundedCard(wx.Panel):
    """Rounded surface container matching the main application's card style."""

    def __init__(
        self,
        parent: wx.Window,
        palette: dict[str, wx.Colour],
        *,
        fill_key: str = "surface",
        outer_bg_key: str = "bg",
        radius: int = 10,
    ) -> None:
        super().__init__(parent, style=wx.TAB_TRAVERSAL | wx.FULL_REPAINT_ON_RESIZE)
        self._palette = palette
        self._fill_key = fill_key
        self._outer_bg_key = outer_bg_key
        self._radius = radius
        self.SetBackgroundColour(palette[fill_key])
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.Bind(wx.EVT_PAINT, self._on_paint)

    def _on_paint(self, _event: wx.PaintEvent) -> None:
        dc = wx.AutoBufferedPaintDC(self)
        p = self._palette
        w, h = self.GetClientSize()
        dc.SetBackground(wx.Brush(p[self._outer_bg_key]))
        dc.Clear()

        gc = wx.GraphicsContext.Create(dc)
        if gc is not None:
            gc.SetPen(wx.Pen(p["border"], 1))
            gc.SetBrush(wx.Brush(p[self._fill_key]))
            gc.DrawRoundedRectangle(
                0.5, 0.5, max(1, w - 1), max(1, h - 1), self._radius
            )
            del gc
        else:
            dc.SetPen(wx.Pen(p["border"], 1))
            dc.SetBrush(wx.Brush(p[self._fill_key]))
            dc.DrawRoundedRectangle(0, 0, w, h, self._radius)


class _StatusPill(wx.Panel):
    """Compact rounded status indicator pill."""

    def __init__(
        self,
        parent: wx.Window,
        label: str,
        palette: dict[str, wx.Colour],
    ) -> None:
        super().__init__(parent, style=wx.FULL_REPAINT_ON_RESIZE)
        self._label = label
        self._palette = palette
        self._kind = "ok"

        font = self.GetFont().Bold()
        font.SetPointSize(max(8, font.GetPointSize() - 1))
        self.SetFont(font)
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.Bind(wx.EVT_PAINT, self._on_paint)

    def set_status(self, label: str, kind: str = "ok") -> None:
        self._label = label
        self._kind = kind
        self.InvalidateBestSize()
        self.SetMinSize(self.DoGetBestSize())
        if self.GetParent():
            self.GetParent().Layout()
        self.Refresh()

    def DoGetBestSize(self) -> wx.Size:  # noqa: N802
        tw, th = self.GetTextExtent(self._label)
        return wx.Size(tw + self.FromDIP(18), max(self.FromDIP(24), th + self.FromDIP(8)))

    def _on_paint(self, _event: wx.PaintEvent) -> None:
        dc = wx.AutoBufferedPaintDC(self)
        p = self._palette
        w, h = self.GetClientSize()
        parent_bg = (
            self.GetParent().GetBackgroundColour()
            if self.GetParent()
            else p["surface"]
        )
        dc.SetBackground(wx.Brush(parent_bg))
        dc.Clear()

        if self._kind == "warn":
            bg, fg = p["warn_bg"], p["warn_fg"]
        else:
            bg, fg = p["primary_soft"], p["primary"]

        gc = wx.GraphicsContext.Create(dc)
        if gc is not None:
            gc.SetPen(wx.TRANSPARENT_PEN)
            gc.SetBrush(wx.Brush(bg))
            gc.DrawRoundedRectangle(0.5, 0.5, max(1, w - 1), max(1, h - 1), 7)
            gc.SetFont(self.GetFont(), fg)
            tw, th = gc.GetTextExtent(self._label)
            gc.DrawText(self._label, (w - tw) / 2.0, (h - th) / 2.0)
            del gc


class _ActionChip(wx.Panel):
    """Themed rounded button matching MainWindow and ItemFormPanel."""

    def __init__(
        self,
        parent: wx.Window,
        label: str,
        palette: dict[str, wx.Colour],
        *,
        variant: str = "neutral",
        pad_x: int = 13,
        pad_y: int = 6,
        radius: int = 8,
        min_height: int = 32,
        font_delta: int = 0,
    ) -> None:
        super().__init__(parent, style=wx.FULL_REPAINT_ON_RESIZE)
        self._label = label
        self._palette = palette
        self._variant = variant
        self._pad_x = pad_x
        self._pad_y = pad_y
        self._radius = radius
        self._min_height = min_height
        self._hovered = False
        self._pressed = False

        font = self.GetFont()
        if font_delta != 0:
            font.SetPointSize(max(8, font.GetPointSize() + font_delta))
        if variant in ("primary", "soft"):
            font = font.Bold()
        self.SetFont(font)
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetCursor(wx.Cursor(wx.CURSOR_HAND))

        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_ENTER_WINDOW, self._on_enter)
        self.Bind(wx.EVT_LEAVE_WINDOW, self._on_leave)
        self.Bind(wx.EVT_LEFT_DOWN, self._on_left_down)
        self.Bind(wx.EVT_LEFT_UP, self._on_left_up)

    def SetLabel(self, label: str) -> None:  # noqa: N802
        self._label = label
        self.InvalidateBestSize()
        self.SetMinSize(self.DoGetBestSize())
        if self.GetParent():
            self.GetParent().Layout()
        self.Refresh()

    def DoGetBestSize(self) -> wx.Size:  # noqa: N802
        tw, th = self.GetTextExtent(self._label)
        h = max(self.FromDIP(self._min_height), th + self.FromDIP(self._pad_y * 2))
        return wx.Size(tw + self.FromDIP(self._pad_x * 2), h)

    def _on_enter(self, _event: wx.MouseEvent) -> None:
        self._hovered = True
        self.Refresh()

    def _on_leave(self, _event: wx.MouseEvent) -> None:
        self._hovered = False
        self._pressed = False
        self.Refresh()

    def _on_left_down(self, _event: wx.MouseEvent) -> None:
        self._pressed = True
        self.Refresh()

    def _on_left_up(self, event: wx.MouseEvent) -> None:
        if not self._pressed:
            return
        self._pressed = False
        self.Refresh()
        if self.GetClientRect().Contains(event.GetPosition()):
            evt = wx.CommandEvent(wx.wxEVT_BUTTON, self.GetId())
            evt.SetEventObject(self)
            self.ProcessEvent(evt)

    def _on_paint(self, _event: wx.PaintEvent) -> None:
        dc = wx.AutoBufferedPaintDC(self)
        p = self._palette
        w, h = self.GetClientSize()
        parent_bg = (
            self.GetParent().GetBackgroundColour()
            if self.GetParent()
            else p["surface"]
        )
        dc.SetBackground(wx.Brush(parent_bg))
        dc.Clear()

        if self._variant == "primary":
            bg, fg, border = p["primary"], p["primary_text"], p["primary"]
        elif self._variant == "soft":
            bg = p["primary_soft"]
            fg = p["primary"]
            border = p["primary"] if self._hovered else p["primary_soft"]
        else:
            bg = p["pill_hover"] if self._hovered else p["pill_bg"]
            fg = p["text"]
            border = p["pill_border"]

        gc = wx.GraphicsContext.Create(dc)
        if gc is not None:
            gc.SetPen(wx.Pen(border, 1))
            gc.SetBrush(wx.Brush(bg))
            gc.DrawRoundedRectangle(
                0.5, 0.5, max(1, w - 1), max(1, h - 1), self._radius
            )
            gc.SetFont(self.GetFont(), fg)
            tw, th = gc.GetTextExtent(self._label)
            gc.DrawText(self._label, (w - tw) / 2.0, (h - th) / 2.0)
            del gc


class PhoneScannerDialog(wx.Dialog):
    """Keeps the local bridge running while displaying a QR code and live scan log."""

    def __init__(
        self,
        parent: wx.Window | None,
        repo: Any,
        on_added: Callable[[int], None] | None = None,
        theme_mode: str | None = None,
    ) -> None:
        super().__init__(
            parent,
            title="Scan Book Barcode with Phone",
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self.repo = repo
        self.on_added = on_added
        self._palette = _get_palette(theme_mode)
        self._bridge = PhoneBridgeServer(on_item_fetched=self._on_item_fetched_worker)
        self._url = ""
        self._copy_timer: wx.CallLater | None = None

        self.SetBackgroundColour(self._palette["bg"])
        self._build_ui()
        self._start_bridge()
        self.Bind(wx.EVT_CLOSE, self._on_close)

    def _build_ui(self) -> None:
        p = self._palette
        root = wx.BoxSizer(wx.VERTICAL)

        card = _RoundedCard(self, p, fill_key="surface", outer_bg_key="bg", radius=12)
        card_sizer = wx.BoxSizer(wx.VERTICAL)

        header_row = wx.BoxSizer(wx.HORIZONTAL)
        heading = wx.StaticText(card, label="Scan a Book's ISBN Barcode")
        h_font = heading.GetFont().Bold()
        h_font.SetPointSize(h_font.GetPointSize() + 1)
        heading.SetFont(h_font)
        heading.SetForegroundColour(p["text"])

        self._status_pill = _StatusPill(card, "● Listening", p)
        header_row.Add(heading, 1, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        header_row.Add(self._status_pill, 0, wx.ALIGN_CENTER_VERTICAL)
        card_sizer.Add(header_row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 16)

        subtitle = wx.StaticText(
            card,
            label=(
                "1. Connect phone and laptop to the same Wi-Fi (or phone Hotspot).\n"
                "2. Scan the QR code with your phone camera to open the scanner.\n"
                "3. Take a photo of the back ISBN barcode — it appears automatically."
            ),
        )
        sub_font = subtitle.GetFont()
        sub_font.SetPointSize(max(8, sub_font.GetPointSize() - 1))
        subtitle.SetFont(sub_font)
        subtitle.SetForegroundColour(p["muted"])
        card_sizer.Add(subtitle, 0, wx.LEFT | wx.RIGHT | wx.TOP, 16)

        qr_wrap = _RoundedCard(
            card, p, fill_key="surface_alt", outer_bg_key="surface", radius=12
        )
        qr_wrap_sizer = wx.BoxSizer(wx.VERTICAL)
        qr_white = wx.Panel(qr_wrap)
        qr_white.SetBackgroundColour(wx.Colour(255, 255, 255))
        qr_white_sizer = wx.BoxSizer(wx.VERTICAL)
        self._qr_bitmap = wx.StaticBitmap(qr_white)
        qr_white_sizer.Add(self._qr_bitmap, 0, wx.ALL, 6)
        qr_white.SetSizer(qr_white_sizer)
        qr_wrap_sizer.Add(qr_white, 0, wx.ALL, 8)
        qr_wrap.SetSizer(qr_wrap_sizer)

        self._qr_wrap = qr_wrap
        self._qr_fallback = wx.StaticText(card, label="")
        self._qr_fallback.SetForegroundColour(p["danger"])
        self._qr_fallback.Hide()

        card_sizer.Add(qr_wrap, 0, wx.ALIGN_CENTER_HORIZONTAL | wx.TOP, 14)
        card_sizer.Add(self._qr_fallback, 0, wx.ALIGN_CENTER_HORIZONTAL | wx.TOP, 8)

        url_row = wx.BoxSizer(wx.HORIZONTAL)
        url_frame = _RoundedCard(
            card, p, fill_key="surface_alt", outer_bg_key="surface", radius=8
        )
        url_frame_sizer = wx.BoxSizer(wx.VERTICAL)
        self._url_ctrl = wx.TextCtrl(
            url_frame, style=wx.TE_READONLY | wx.TE_CENTER | wx.BORDER_NONE
        )
        self._url_ctrl.SetBackgroundColour(p["surface_alt"])
        self._url_ctrl.SetForegroundColour(p["text"])
        self._url_ctrl.SetMinSize((self.FromDIP(120), -1))
        url_frame_sizer.Add(
            self._url_ctrl, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP | wx.BOTTOM, 6
        )
        url_frame.SetSizer(url_frame_sizer)

        self._copy_url_btn = _ActionChip(
            card,
            "Copy URL",
            p,
            variant="soft",
            pad_x=11,
            pad_y=5,
            min_height=30,
            font_delta=-1,
        )
        self._copy_url_btn.Bind(wx.EVT_BUTTON, self._on_copy_url)

        url_row.Add(url_frame, 1, wx.EXPAND)
        url_row.Add(self._copy_url_btn, 0, wx.LEFT | wx.ALIGN_CENTER_VERTICAL, 8)
        card_sizer.Add(url_row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 14)

        self._status_detail = wx.StaticText(
            card, label="Waiting for a book barcode from your phone..."
        )
        self._status_detail.SetFont(sub_font)
        self._status_detail.SetForegroundColour(p["primary"])
        card_sizer.Add(
            self._status_detail, 0, wx.ALIGN_CENTER_HORIZONTAL | wx.TOP, 8
        )

        div = wx.Panel(card, size=(-1, 1))
        div.SetBackgroundColour(p["divider"])
        card_sizer.Add(div, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP | wx.BOTTOM, 12)

        log_label = wx.StaticText(card, label="Received Books")
        log_label.SetFont(log_label.GetFont().Bold())
        log_label.SetForegroundColour(p["text"])
        card_sizer.Add(log_label, 0, wx.LEFT | wx.RIGHT, 16)

        log_frame = _RoundedCard(
            card, p, fill_key="surface_alt", outer_bg_key="surface", radius=8
        )
        log_frame_sizer = wx.BoxSizer(wx.VERTICAL)
        self._log_list = wx.ListBox(log_frame, style=wx.BORDER_NONE, size=(-1, 96))
        self._log_list.SetBackgroundColour(p["surface_alt"])
        self._log_list.SetForegroundColour(p["text"])
        log_frame_sizer.Add(self._log_list, 1, wx.EXPAND | wx.ALL, 6)
        log_frame.SetSizer(log_frame_sizer)
        card_sizer.Add(
            log_frame, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP | wx.BOTTOM, 14
        )

        card.SetSizer(card_sizer)

        footer = wx.BoxSizer(wx.HORIZONTAL)
        footer_hint = wx.StaticText(
            self, label="Local bridge stops automatically when closed."
        )
        footer_hint.SetFont(sub_font)
        footer_hint.SetForegroundColour(p["muted"])

        close_btn = _ActionChip(
            self, "Stop & Close", p, variant="primary", pad_x=15, pad_y=6, min_height=34
        )
        close_btn.Bind(wx.EVT_BUTTON, lambda _e: self.Close())

        footer.Add(footer_hint, 1, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        footer.Add(close_btn, 0, wx.ALIGN_CENTER_VERTICAL)

        root.Add(card, 1, wx.EXPAND | wx.ALL, 12)
        root.Add(footer, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)

        self.SetSizerAndFit(root)
        self.SetMinSize((430, 585))
        self.SetSize((450, 610))

    def _start_bridge(self) -> None:
        self._url = self._bridge.start()
        self._url_ctrl.SetValue(self._url)
        bmp = _make_qr_bitmap(self._url, size=196)
        if bmp is not None:
            self._qr_bitmap.SetBitmap(bmp)
            self._qr_wrap.Show()
            self._qr_fallback.Hide()
        else:
            self._qr_wrap.Hide()
            self._qr_fallback.SetLabel(
                "Install 'qrcode[pil]' to show QR code, or open the URL below on your phone."
            )
            self._qr_fallback.Show()
        self.Layout()

    def _on_copy_url(self, _event: wx.Event) -> None:
        if not self._url:
            return
        if wx.TheClipboard.Open():
            try:
                wx.TheClipboard.SetData(wx.TextDataObject(self._url))
            finally:
                wx.TheClipboard.Close()
        if self._copy_timer is not None and self._copy_timer.IsRunning():
            self._copy_timer.Stop()
        self._copy_url_btn.SetLabel("Copied ✓")

        def _restore() -> None:
            self._copy_timer = None
            if self and self._copy_url_btn:
                self._copy_url_btn.SetLabel("Copy URL")

        self._copy_timer = wx.CallLater(1400, _restore)

    def _on_item_fetched_worker(self, item: Item, code: str) -> dict[str, Any]:
        """Called on the HTTP thread; hands database work safely to the GUI thread."""
        done = threading.Event()
        result: dict[str, Any] = {"ok": False, "error": "Desktop window was closed."}

        def _save_on_gui() -> None:
            try:
                if not self:
                    return
                existing = find_duplicate(item, self.repo)
                if existing is not None:
                    result["ok"] = True
                    result["status"] = "duplicate"
                    result["title"] = existing.title
                    self._log_list.Insert(
                        f"⚠ Already in library: {existing.title} ({code})", 0
                    )
                    self._status_pill.set_status("⚠ Duplicate", kind="warn")
                    self._status_detail.SetForegroundColour(self._palette["warn_fg"])
                    self._status_detail.SetLabel(
                        f"Already in library: {existing.title}"
                    )
                    if self.on_added is not None and existing.id is not None:
                        self.on_added(existing.id)
                    return

                new_id = self.repo.add_item(item)
                result["ok"] = True
                result["status"] = "added"
                result["title"] = item.title
                self._log_list.Insert(f"✓ Added: {item.title} ({code})", 0)
                self._status_pill.set_status("✓ Added", kind="ok")
                self._status_detail.SetForegroundColour(self._palette["primary"])
                self._status_detail.SetLabel(f"Added: {item.title}")
                if self.on_added is not None and new_id is not None:
                    self.on_added(new_id)
            except Exception as exc:
                result["ok"] = False
                result["error"] = f"Failed to save item: {exc}"
            finally:
                done.set()

        wx.CallAfter(_save_on_gui)
        done.wait(timeout=5.0)
        return result

    def _on_close(self, _event: wx.CloseEvent) -> None:
        if self._copy_timer is not None and self._copy_timer.IsRunning():
            self._copy_timer.Stop()
        parent = self.GetParent()
        if parent is not None and getattr(parent, "_phone_scanner_dlg", None) is self:
            parent._phone_scanner_dlg = None
        self._bridge.stop()
        self.Destroy()


def open_phone_scanner(
    parent: wx.Window,
    repo: Any,
    on_added: Callable[[int], None] | None = None,
    theme_mode: str | None = None,
) -> PhoneScannerDialog:
    """Open (or raise) the modeless phone barcode scanner dialog."""
    existing = getattr(parent, "_phone_scanner_dlg", None)
    if existing:
        existing.Raise()
        return existing
    dlg = PhoneScannerDialog(parent, repo, on_added=on_added, theme_mode=theme_mode)
    parent._phone_scanner_dlg = dlg
    dlg.Show()
    return dlg