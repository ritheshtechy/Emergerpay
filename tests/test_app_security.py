"""App-side security rules that don't need a phone."""
import pytest

from emergerpay.core.receipt import parse_receipt
from emergerpay.core.sync import APIClient, APIError, check_server_url


@pytest.mark.parametrize("url", ["https://api.example.com", "https://api.example.com/", "http://127.0.0.1:8000",
                                 "http://localhost:8000", "http://10.0.2.2:8000"])
def test_allowed_server_addresses(url):
    assert check_server_url(url) == url.rstrip("/")


@pytest.mark.parametrize("url", ["http://api.example.com", "file:///etc/passwd", "ftp://x.com", "javascript:1",
                                 "https://user:pw@api.example.com", "https://api.example.com?x=1", "", "api",
                                 "http://192.168.1.5:8000"])
def test_refused_server_addresses(url):
    with pytest.raises(ValueError):
        check_server_url(url)


def test_client_never_sends_over_plain_http():
    c = APIClient("http://evil.example.com", token="secret")
    with pytest.raises(APIError, match="https"):
        c.pull()


def test_parser_bounds_untrusted_text():
    huge = ("Paid to Shop ₹10\n" * 100_000)
    r = parse_receipt(huge)
    assert len(r.raw_text) <= 20_000 and r.amount is not None


def test_image_checks(tmp_path):
    from PIL import Image

    from emergerpay.core.service import save_receipt_image

    small = tmp_path / "ok.png"
    Image.new("RGB", (100, 100)).save(small)
    assert save_receipt_image(str(small), tmp_path / "r", "a").endswith(".jpg")
    fake = tmp_path / "not_an_image.png"
    fake.write_bytes(b"\x00" * 100)
    assert save_receipt_image(str(fake), tmp_path / "r", "b") == ""
    bomb = tmp_path / "bomb.png"
    Image.new("1", (9000, 9000)).save(bomb)              # 81 MP, tiny file
    assert save_receipt_image(str(bomb), tmp_path / "r", "c") == ""
