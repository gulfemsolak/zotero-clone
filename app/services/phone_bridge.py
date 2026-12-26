"""Local HTTP bridge for scanning book ISBN barcodes from a phone browser.

Reuses app.services.identifiers and app.services.metadata without any wx
dependency. Supports:
  1. Camera photo upload (works over plain HTTP on local Wi-Fi / Hotspot)
  2. Live camera scanning (auto-enabled when served over HTTPS, e.g. cloudflared)
  3. Manual ISBN / DOI entry fallback

Every address contains a random code that changes each time the server starts,
so other people on the same network cannot open the page or add books.
"""

from __future__ import annotations

from collections.abc import Callable
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import secrets
import socket
import threading
from typing import Any

from app.models import Item
from app.services import metadata
from app.services.duplicates import extract_year
from app.services.identifiers import detect_identifier, find_doi_in_text

MAX_IMAGE_BYTES = 20 * 1024 * 1024  # 20 MB cap for phone camera uploads
ACCESS_CODE_LENGTH = 8
# No 0/o or 1/l/i: the address may have to be typed by hand.
ACCESS_CODE_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"
WRONG_CODE_MESSAGE = "This link is no longer valid. Scan the QR code on the computer again."

try:
    from PIL import Image, ImageOps
except ImportError:  # pragma: no cover
    Image = None
    ImageOps = None

try:
    import zxingcpp
except ImportError:  # pragma: no cover
    zxingcpp = None


def get_local_ip() -> str:
    """Return this computer's active LAN / Hotspot IPv4 address."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return "127.0.0.1"
    finally:
        sock.close()


def new_access_code() -> str:
    """Return a random code for the scanner's address."""
    return "".join(secrets.choice(ACCESS_CODE_ALPHABET) for _ in range(ACCESS_CODE_LENGTH))


def _extract_identifier_from_text(raw: str) -> tuple[str | None, str]:
    kind, value = detect_identifier(raw)
    if kind:
        return kind, value
    doi = find_doi_in_text(raw)
    if doi:
        return "doi", doi
    return None, ""


def decode_identifier_from_image(image_bytes: bytes) -> tuple[str | None, str, str]:
    """Decode an ISBN barcode or DOI QR code from raw JPEG/PNG bytes.

    Returns (kind, normalized_value, raw_text). Raises RuntimeError if
    optional decoding dependencies (Pillow, zxing-cpp) are missing.
    """
    if Image is None or ImageOps is None or zxingcpp is None:
        raise RuntimeError(
            "Image barcode decoding requires 'Pillow' and 'zxing-cpp'. "
            "Run: pip install \"qrcode[pil]\" zxing-cpp"
        )

    try:
        img = Image.open(io.BytesIO(image_bytes))
        img = ImageOps.exif_transpose(img)
    except Exception as exc:
        raise ValueError("Could not read the uploaded image.") from exc

    candidates = [img]
    w, h = img.size
    if max(w, h) > 1600:
        copy = img.copy()
        copy.thumbnail((1600, 1600))
        candidates.append(copy)
    gray = ImageOps.autocontrast(candidates[-1].convert("L"))
    candidates.append(gray)

    first_raw = ""
    for candidate in candidates:
        results = zxingcpp.read_barcodes(candidate)
        for res in results:
            text = (res.text or "").strip()
            if not text:
                continue
            if not first_raw:
                first_raw = text
            kind, value = _extract_identifier_from_text(text)
            if kind:
                return kind, value, text

    return None, "", first_raw


def _authors_preview(item: Item) -> str:
    names = [c.last_name for c in item.creators if c.last_name]
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} & {names[1]}"
    return f"{names[0]} et al."


MOBILE_PAGE_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
  <title>Phone Barcode Scanner</title>
  <style>
    :root {
      --bg: #f6f5f0;
      --surface: #ffffff;
      --border: #e2e0d8;
      --text: #1f2421;
      --muted: #686f6b;
      --primary: #17614a;
      --primary-soft: #e2f0ea;
      --danger: #b23834;
      --danger-soft: #fcebea;
      --warn: #8a5600;
      --warn-soft: #fff3c4;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      padding: 16px;
    }
    .wrap { max-width: 460px; margin: 0 auto; }
    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 18px;
      margin-bottom: 14px;
    }
    h1 { margin: 0 0 4px; font-size: 20px; }
    .sub { margin: 0; color: var(--muted); font-size: 13px; }
    .btn {
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 8px;
      width: 100%;
      border: 1px solid var(--primary);
      background: var(--primary);
      color: #fff;
      font-size: 15px;
      font-weight: 600;
      padding: 13px 16px;
      border-radius: 10px;
      cursor: pointer;
      margin-top: 12px;
      text-decoration: none;
    }
    .btn.soft {
      background: var(--primary-soft);
      color: var(--primary);
      border-color: transparent;
    }
    .btn:disabled { opacity: 0.6; cursor: default; }
    input[type="file"] { display: none; }
    .row { display: flex; gap: 8px; margin-top: 10px; }
    input[type="text"] {
      flex: 1;
      border: 1px solid var(--border);
      border-radius: 9px;
      padding: 11px 12px;
      font-size: 15px;
      outline: none;
    }
    input[type="text"]:focus { border-color: var(--primary); }
    .send-btn {
      width: auto;
      margin-top: 0;
      padding: 0 16px;
      font-size: 14px;
    }
    #reader {
      margin-top: 12px;
      border-radius: 10px;
      overflow: hidden;
      display: none;
    }
    .status {
      display: none;
      margin-top: 12px;
      padding: 12px;
      border-radius: 10px;
      font-size: 14px;
      line-height: 1.4;
    }
    .status.ok { display: block; background: var(--primary-soft); color: var(--primary); }
    .status.warn { display: block; background: var(--warn-soft); color: var(--warn); }
    .status.err { display: block; background: var(--danger-soft); color: var(--danger); }
    .status.info { display: block; background: #eef1ef; color: var(--text); }
    .history { margin: 0; padding: 0; list-style: none; }
    .history li {
      padding: 9px 0;
      border-top: 1px solid var(--border);
      font-size: 13px;
    }
    .history li:first-child { border-top: none; padding-top: 0; }
    .tag { font-weight: 700; margin-right: 6px; }
    .muted { color: var(--muted); font-size: 12px; margin-top: 8px; }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="card">
      <h1>Book Barcode Scanner</h1>
      <p class="sub">Connected to your desktop library</p>

      <label class="btn" for="photoInput" id="photoLabel">
        📷 Take Barcode Photo
      </label>
      <input id="photoInput" type="file" accept="image/*" capture="environment">

      <button id="liveBtn" class="btn soft" style="display:none;" type="button">
        🎥 Live Camera Scanner
      </button>
      <div id="reader"></div>

      <div id="statusBox" class="status"></div>
      <p class="muted" id="modeHint">
        Tip: Hold the phone flat above the book's back ISBN barcode and keep it sharp.
      </p>
    </div>

    <div class="card">
      <strong>Manual ISBN / DOI</strong>
      <div class="row">
        <input id="manualInput" type="text" placeholder="978-0-262-03561-3 or 10.1038/..." autocomplete="off">
        <button id="manualBtn" class="btn send-btn" type="button">Send</button>
      </div>
    </div>

    <div class="card" id="historyCard" style="display:none;">
      <strong>Sent This Session</strong>
      <ul class="history" id="historyList"></ul>
    </div>
  </div>

  <script>
    const photoInput = document.getElementById("photoInput");
    const manualInput = document.getElementById("manualInput");
    const manualBtn = document.getElementById("manualBtn");
    const statusBox = document.getElementById("statusBox");
    const historyCard = document.getElementById("historyCard");
    const historyList = document.getElementById("historyList");
    const liveBtn = document.getElementById("liveBtn");
    const readerEl = document.getElementById("reader");

    let liveScanner = null;
    let liveRunning = false;
    let busy = false;

    function setStatus(kind, html) {
      statusBox.className = "status " + kind;
      statusBox.innerHTML = html;
    }

    function escapeHtml(s) {
      const div = document.createElement("div");
      div.textContent = String(s || "");
      return div.innerHTML;
    }

    function addHistory(badge, title, detail) {
      historyCard.style.display = "block";
      const li = document.createElement("li");
      li.innerHTML = `<span class="tag">${badge}</span><strong>${escapeHtml(title)}</strong>`
        + (detail ? `<div class="muted">${escapeHtml(detail)}</div>` : "");
      historyList.prepend(li);
    }

    function handleServerResult(data) {
      if (!data.ok) {
        setStatus("err", escapeHtml(data.error || "Could not process barcode."));
        return;
      }
      const meta = [data.authors, data.year, data.code].filter(Boolean).join(" · ");
      if (data.status === "duplicate") {
        setStatus("warn", `Already in library:<br><strong>${escapeHtml(data.title)}</strong>`);
        addHistory("⚠", data.title, "Already in library · " + meta);
      } else {
        setStatus("ok", `Added to desktop library:<br><strong>${escapeHtml(data.title)}</strong>`);
        addHistory("✓", data.title, meta);
        if (navigator.vibrate) navigator.vibrate(80);
      }
    }

    async function sendIdentifier(code) {
      const cleaned = (code || "").trim();
      if (!cleaned || busy) return;
      busy = true;
      manualBtn.disabled = true;
      setStatus("info", `Fetching metadata for <strong>${escapeHtml(cleaned)}</strong>…`);
      try {
        const res = await fetch("api/identifier", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ code: cleaned })
        });
        const data = await res.json();
        handleServerResult(data);
        if (data.ok) manualInput.value = "";
      } catch (err) {
        setStatus("err", "Connection lost. Make sure both devices are on the same Wi-Fi/Hotspot.");
      } finally {
        busy = false;
        manualBtn.disabled = false;
      }
    }

    async function resizePhotoIfPossible(file) {
      try {
        const bitmap = await createImageBitmap(file);
        const maxDim = 1800;
        let w = bitmap.width, h = bitmap.height;
        if (Math.max(w, h) > maxDim) {
          const scale = maxDim / Math.max(w, h);
          w = Math.round(w * scale);
          h = Math.round(h * scale);
        }
        const canvas = document.createElement("canvas");
        canvas.width = w;
        canvas.height = h;
        canvas.getContext("2d").drawImage(bitmap, 0, 0, w, h);
        bitmap.close();
        const blob = await new Promise(resolve => canvas.toBlob(resolve, "image/jpeg", 0.9));
        return blob || file;
      } catch (_e) {
        return file;
      }
    }

    photoInput.addEventListener("change", async () => {
      const file = photoInput.files && photoInput.files[0];
      photoInput.value = "";
      if (!file || busy) return;
      busy = true;
      setStatus("info", "Reading barcode and fetching book metadata…");
      try {
        const payload = await resizePhotoIfPossible(file);
        const res = await fetch("api/scan-image", {
          method: "POST",
          headers: { "Content-Type": payload.type || "application/octet-stream" },
          body: payload
        });
        const data = await res.json();
        handleServerResult(data);
      } catch (err) {
        setStatus("err", "Upload failed. Check your connection to the desktop app.");
      } finally {
        busy = false;
      }
    });

    manualBtn.addEventListener("click", () => sendIdentifier(manualInput.value));
    manualInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") sendIdentifier(manualInput.value);
    });

    // Enable live viewfinder automatically when served over HTTPS (e.g. cloudflared)
    if (window.isSecureContext && navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
      liveBtn.style.display = "flex";
      liveBtn.addEventListener("click", async () => {
        if (liveRunning && liveScanner) {
          await liveScanner.stop();
          liveRunning = false;
          readerEl.style.display = "none";
          liveBtn.textContent = "🎥 Live Camera Scanner";
          return;
        }
        liveBtn.disabled = true;
        setStatus("info", "Starting live barcode scanner…");
        try {
          if (typeof Html5Qrcode === "undefined") {
            await new Promise((resolve, reject) => {
              const s = document.createElement("script");
              s.src = "https://unpkg.com/html5-qrcode@2.3.8/html5-qrcode.min.js";
              s.onload = resolve;
              s.onerror = reject;
              document.head.appendChild(s);
            });
          }
          readerEl.style.display = "block";
          liveScanner = liveScanner || new Html5Qrcode("reader");
          await liveScanner.start(
            { facingMode: "environment" },
            { fps: 10, qrbox: { width: 260, height: 130 } },
            async (decodedText) => {
              if (busy) return;
              await liveScanner.stop();
              liveRunning = false;
              readerEl.style.display = "none";
              liveBtn.textContent = "🎥 Live Camera Scanner";
              sendIdentifier(decodedText);
            },
            () => {}
          );
          liveRunning = true;
          liveBtn.textContent = "⏹ Stop Live Scanner";
          setStatus("info", "Point the camera at the book's ISBN barcode.");
        } catch (err) {
          readerEl.style.display = "none";
          setStatus("err", "Could not start live camera. Use 'Take Barcode Photo' instead.");
        } finally {
          liveBtn.disabled = false;
        }
      });
    }
  </script>
</body>
</html>
"""


WRONG_CODE_PAGE_HTML = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Phone Barcode Scanner</title>
</head>
<body style="font-family: sans-serif; padding: 24px;">
  <p>{WRONG_CODE_MESSAGE}</p>
</body>
</html>
"""


class PhoneBridgeServer:
    """Background HTTP server that receives barcodes/identifiers from a phone."""

    def __init__(
        self,
        on_item_fetched: Callable[[Item, str], dict[str, Any]],
        preferred_port: int = 8765,
        bind_address: str = "0.0.0.0",
    ) -> None:
        self._on_item_fetched = on_item_fetched
        self._preferred_port = preferred_port
        self._bind_address = bind_address
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.host_ip: str = self._reachable_ip()
        self.port: int = 0
        self.access_code: str = ""

    def _reachable_ip(self) -> str:
        return get_local_ip() if self._bind_address == "0.0.0.0" else self._bind_address

    @property
    def url(self) -> str:
        return f"http://{self.host_ip}:{self.port}/{self.access_code}/"

    def start(self) -> str:
        """Start listening on LAN; returns the reachable URL."""
        if self._httpd is not None:
            return self.url

        self.host_ip = self._reachable_ip()
        self.access_code = new_access_code()
        handler_cls = self._make_handler()
        try:
            self._httpd = ThreadingHTTPServer(
                (self._bind_address, self._preferred_port), handler_cls
            )
        except OSError:
            self._httpd = ThreadingHTTPServer((self._bind_address, 0), handler_cls)

        self.port = int(self._httpd.server_address[1])
        self._thread = threading.Thread(
            target=self._httpd.serve_forever,
            kwargs={"poll_interval": 0.25},
            daemon=True,
        )
        self._thread.start()
        return self.url

    def stop(self) -> None:
        """Shut down the local bridge server cleanly."""
        if self._httpd is None:
            return
        httpd = self._httpd
        self._httpd = None
        threading.Thread(
            target=lambda: (httpd.shutdown(), httpd.server_close()),
            daemon=True,
        ).start()

    def _process_identifier(self, raw_code: str) -> tuple[int, dict[str, Any]]:
        kind, value = _extract_identifier_from_text(raw_code)
        if not kind:
            return HTTPStatus.BAD_REQUEST, {
                "ok": False,
                "error": f"'{raw_code.strip()}' is not a valid ISBN or DOI.",
            }
        try:
            # A PubMed id is only recognised with its prefix.
            item = metadata.fetch(f"PMID:{value}" if kind == "pmid" else value)
        except metadata.MetadataError as exc:
            return HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)}

        outcome = self._on_item_fetched(item, value)
        if not outcome.get("ok", False):
            return HTTPStatus.INTERNAL_SERVER_ERROR, outcome

        return HTTPStatus.OK, {
            "ok": True,
            "status": outcome.get("status", "added"),
            "code": value,
            "title": outcome.get("title") or item.title or "(Untitled)",
            "authors": _authors_preview(item),
            "year": extract_year(item.date),
        }

    def _make_handler(self) -> type[BaseHTTPRequestHandler]:
        bridge = self
        prefix = f"/{self.access_code}"

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, _format: str, *_args: Any) -> None:
                return  # keep console clean

            def _route(self) -> str | None:
                """The path after the access code, or None if the code is wrong."""
                code, slash, rest = self.path.removeprefix("/").partition("/")
                if not secrets.compare_digest(code.encode(), bridge.access_code.encode()):
                    return None
                return slash + rest

            def _send_html(self, status: int, page: str) -> None:
                body = page.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _send_json(self, status: int, payload: dict[str, Any]) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:  # noqa: N802
                route = self._route()
                if route is None:
                    self._send_html(HTTPStatus.FORBIDDEN, WRONG_CODE_PAGE_HTML)
                elif route == "":
                    # The page calls "api/..." relative to its own address,
                    # which only works with the slash at the end.
                    self.send_response(HTTPStatus.MOVED_PERMANENTLY)
                    self.send_header("Location", f"{prefix}/")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                elif route in ("/", "/index.html"):
                    self._send_html(HTTPStatus.OK, MOBILE_PAGE_HTML)
                elif route == "/api/ping":
                    self._send_json(HTTPStatus.OK, {"ok": True})
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Not found"})

            def do_POST(self) -> None:  # noqa: N802
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Invalid request."})
                    return

                if length <= 0 or length > MAX_IMAGE_BYTES:
                    self._send_json(
                        HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                        {"ok": False, "error": "Payload is empty or too large."},
                    )
                    return

                route = self._route()
                if route is None:
                    # Read the upload without keeping it: closing earlier would
                    # show the phone "connection lost" instead of our message.
                    while length > 0 and (chunk := self.rfile.read(min(length, 65536))):
                        length -= len(chunk)
                    self._send_json(
                        HTTPStatus.FORBIDDEN, {"ok": False, "error": WRONG_CODE_MESSAGE}
                    )
                    return

                body = self.rfile.read(length)

                if route == "/api/identifier":
                    try:
                        data = json.loads(body.decode("utf-8"))
                        if not isinstance(data, dict):
                            raise ValueError("not a JSON object")
                    except ValueError:  # also covers bad UTF-8 and bad JSON
                        self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Invalid JSON."})
                        return
                    status, payload = bridge._process_identifier(str(data.get("code", "")))
                    self._send_json(status, payload)
                    return

                if route == "/api/scan-image":
                    try:
                        kind, value, raw_text = decode_identifier_from_image(body)
                    except (RuntimeError, ValueError) as exc:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
                        return

                    if not kind:
                        hint = (
                            f"Found barcode '{raw_text}', which is not an ISBN or DOI."
                            if raw_text
                            else "No ISBN barcode detected in the photo. Move slightly closer and keep it sharp."
                        )
                        self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": hint})
                        return

                    status, payload = bridge._process_identifier(value)
                    self._send_json(status, payload)
                    return

                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Not found"})

        return _Handler