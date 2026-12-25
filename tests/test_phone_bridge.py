"""Tests for the phone barcode bridge. The server only listens on this computer
(127.0.0.1) and no metadata is looked up online."""

import io

import pytest
import requests

from app.models import Creator, Item
from app.services import metadata, phone_bridge
from app.services.phone_bridge import PhoneBridgeServer, decode_identifier_from_image

ISBN = "9780262035613"
DOI = "10.1038/nature14539"


@pytest.fixture
def bridge(monkeypatch):
    """A running server; bridge.received lists the (item, code) pairs it saved."""
    received = []

    def save(item, code):
        received.append((item, code))
        return {"ok": True, "status": "added", "title": item.title}

    monkeypatch.setattr(metadata, "fetch", lambda code: Item(
        "book", "Deep Learning", creators=[Creator("Goodfellow"), Creator("Bengio")],
        date="2016"))
    server = PhoneBridgeServer(save, preferred_port=0, bind_address="127.0.0.1")
    server.received = received
    server.start()
    yield server
    server.stop()


def root_url(bridge):
    return f"http://127.0.0.1:{bridge.port}"


def send_code(base_url, code):
    return requests.post(f"{base_url}api/identifier", json={"code": code}, timeout=5)


# --- Access code -------------------------------------------------------------


def test_address_contains_the_access_code(bridge):
    assert bridge.url == f"{root_url(bridge)}/{bridge.access_code}/"
    assert len(bridge.access_code) == phone_bridge.ACCESS_CODE_LENGTH


def test_every_start_has_a_new_code(bridge):
    old_code = bridge.access_code
    bridge.stop()
    bridge.start()
    assert bridge.access_code != old_code


def test_page_opens_with_the_code(bridge):
    response = requests.get(bridge.url, timeout=5)
    assert response.status_code == 200
    assert "Book Barcode Scanner" in response.text


def test_missing_final_slash_is_added(bridge):
    response = requests.get(bridge.url.rstrip("/"), timeout=5)
    assert response.status_code == 200
    assert response.url == bridge.url


@pytest.mark.parametrize("path", ["/", "/index.html", "/wrongcod/", "/api/ping", "/%C3%BC/"])
def test_page_is_refused_without_the_code(bridge, path):
    response = requests.get(root_url(bridge) + path, timeout=5)
    assert response.status_code == 403
    assert "Scan the QR code" in response.text
    assert bridge.access_code not in response.text


@pytest.mark.parametrize("prefix", ["/", "/wrongcod/"])
def test_books_are_refused_without_the_code(bridge, prefix):
    response = send_code(root_url(bridge) + prefix, ISBN)
    assert response.status_code == 403
    assert response.json() == {"ok": False, "error": phone_bridge.WRONG_CODE_MESSAGE}
    assert bridge.received == []


def test_large_photo_with_an_old_code_still_gets_the_message(bridge):
    response = requests.post(f"{root_url(bridge)}/wrongcod/api/scan-image",
                             data=b"x" * 3_000_000, timeout=10)
    assert response.json()["error"] == phone_bridge.WRONG_CODE_MESSAGE


# --- Sending an ISBN or DOI ----------------------------------------------------


def test_isbn_is_fetched_and_saved(bridge):
    response = send_code(bridge.url, "978-0-262-03561-3")
    assert response.json() == {
        "ok": True, "status": "added", "code": ISBN, "title": "Deep Learning",
        "authors": "Goodfellow & Bengio", "year": "2016"}
    assert [code for _item, code in bridge.received] == [ISBN]


def test_text_that_is_not_an_identifier(bridge):
    response = send_code(bridge.url, "hello")
    assert response.status_code == 400
    assert response.json()["error"] == "'hello' is not a valid ISBN or DOI."
    assert bridge.received == []


def test_metadata_problem_is_reported(bridge, monkeypatch):
    def fail(_code):
        raise metadata.NetworkError("The server took too long to answer.")

    monkeypatch.setattr(metadata, "fetch", fail)
    response = send_code(bridge.url, ISBN)
    assert response.status_code == 400
    assert response.json()["error"] == "The server took too long to answer."
    assert bridge.received == []


@pytest.mark.parametrize("body", [b"{", b"\xff", b"[]", b'"text"'])
def test_invalid_json_is_refused(bridge, body):
    response = requests.post(f"{bridge.url}api/identifier", data=body, timeout=5)
    assert response.status_code == 400
    assert response.json()["error"] == "Invalid JSON."


def test_empty_request_is_refused(bridge):
    response = requests.post(f"{bridge.url}api/identifier", data=b"", timeout=5)
    assert response.status_code == 413


def test_unknown_address_with_the_code(bridge):
    assert requests.get(f"{bridge.url}nothing", timeout=5).status_code == 404
    assert requests.post(f"{bridge.url}nothing", data=b"x", timeout=5).status_code == 404


# --- Reading photos ------------------------------------------------------------


def png(image):
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def ean13_photo(digits):
    """Draw an EAN-13 barcode, the kind printed on the back of books."""
    image_module = pytest.importorskip("PIL.Image")
    left = ("0001101", "0011001", "0010011", "0111101", "0100011",
            "0110001", "0101111", "0111011", "0110111", "0001011")
    parity = ("LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG",
              "LGGLLG", "LGGGLL", "LGLGLG", "LGLGGL", "LGGLGL")[int(digits[0])]
    invert = str.maketrans("01", "10")
    right = [code.translate(invert) for code in left]
    bars = "101"
    for digit, kind in zip(digits[1:7], parity):
        bars += left[int(digit)] if kind == "L" else right[int(digit)][::-1]
    bars += "01010" + "".join(right[int(digit)] for digit in digits[7:]) + "101"

    image = image_module.new("L", (len(bars) + 24, 60), 255)
    for x, bar in enumerate(bars, start=12):
        if bar == "1":
            image.paste(0, (x, 8, x + 1, 52))
    return png(image.resize((image.width * 4, image.height * 4), image_module.NEAREST))


def qr_photo(text):
    qrcode = pytest.importorskip("qrcode")
    return png(qrcode.make(text).convert("RGB"))


@pytest.fixture
def needs_reader():
    pytest.importorskip("zxingcpp")


def test_isbn_barcode_is_read(needs_reader):
    assert decode_identifier_from_image(ean13_photo(ISBN)) == ("isbn", ISBN, ISBN)


def test_doi_qr_code_is_read(needs_reader):
    kind, value, _raw = decode_identifier_from_image(qr_photo(f"https://doi.org/{DOI}"))
    assert (kind, value) == ("doi", DOI)


def test_photo_is_scanned_and_saved(bridge, needs_reader):
    response = requests.post(f"{bridge.url}api/scan-image", data=ean13_photo(ISBN), timeout=10)
    assert response.json()["ok"]
    assert [code for _item, code in bridge.received] == [ISBN]


def test_other_barcodes_are_named_in_the_message(bridge, needs_reader):
    response = requests.post(f"{bridge.url}api/scan-image", data=qr_photo("hello"), timeout=10)
    assert response.status_code == 400
    assert response.json()["error"] == "Found barcode 'hello', which is not an ISBN or DOI."


def test_photo_without_a_barcode(bridge, needs_reader):
    image_module = pytest.importorskip("PIL.Image")
    photo = png(image_module.new("RGB", (200, 200), "white"))
    response = requests.post(f"{bridge.url}api/scan-image", data=photo, timeout=10)
    assert response.json()["error"].startswith("No ISBN barcode detected")


def test_file_that_is_not_a_photo(needs_reader):
    with pytest.raises(ValueError, match="Could not read"):
        decode_identifier_from_image(b"not an image")
