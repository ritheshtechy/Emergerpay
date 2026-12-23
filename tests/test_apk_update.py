"""One-tap update: the download is checked before Android's installer sees it."""
import hashlib
import io
import os
import zipfile

import pytest

from emergerpay.core import apk_update as U
from emergerpay.core.updates import UpdateChecker, release_from_row


def _apk_bytes(size=1_200_000) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        z.writestr("AndroidManifest.xml", b"manifest")
        z.writestr("classes.dex", os.urandom(size))
    return buf.getvalue()


class _Resp(io.BytesIO):
    def __init__(self, data, url="https://objects.githubusercontent.com/x", length=True):
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data))} if length else {}
        self._url = url

    def geturl(self):
        return self._url


def _opener(data, **kw):
    return lambda url: _Resp(data, **kw)


URL = "https://github.com/ritheshtechy/Emergerpay/releases/latest/download/EMerger.apk"


def test_good_download_with_matching_hash(tmp_path):
    data = _apk_bytes()
    seen = []
    dest = U.apk_path(tmp_path, "0.0.5")
    out = U.download(URL, dest, hashlib.sha256(data).hexdigest(), lambda d, t: seen.append((d, t)),
                     opener=_opener(data))
    assert out == dest and out.read_bytes() == data
    assert seen[-1] == (len(data), len(data))
    assert not dest.with_suffix(".part").exists()
    assert dest.name == "EMerger-0.0.5.apk" and dest.parent.name == "updates"


def test_wrong_hash_is_refused_and_nothing_kept(tmp_path):
    data = _apk_bytes()
    dest = U.apk_path(tmp_path, "0.0.5")
    with pytest.raises(ValueError, match="official"):
        U.download(URL, dest, "0" * 64, opener=_opener(data))
    assert not dest.exists() and not dest.with_suffix(".part").exists()


@pytest.mark.parametrize("data,msg", [(b"x" * 2_000_000, "damaged"), (b"PK" * 10, "incomplete")])
def test_not_an_apk_is_refused(tmp_path, data, msg):
    with pytest.raises(ValueError, match=msg):
        U.download(URL, U.apk_path(tmp_path, "0.0.5"), opener=_opener(data))


def test_zip_without_manifest_is_refused(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        z.writestr("a.bin", os.urandom(1_100_000))
    with pytest.raises(ValueError, match="not an Android app"):
        U.download(URL, U.apk_path(tmp_path, "1.0.0"), opener=_opener(buf.getvalue()))


def test_cut_off_download_is_refused(tmp_path):
    data = _apk_bytes()

    class Short(_Resp):
        def __init__(self):
            super().__init__(data[:500_000])
            self.headers = {"Content-Length": str(len(data))}

    with pytest.raises(ValueError, match="stopped early"):
        U.download(URL, U.apk_path(tmp_path, "0.0.5"), opener=lambda u: Short())


def test_cancel(tmp_path):
    with pytest.raises(U.Cancelled):
        U.download(URL, U.apk_path(tmp_path, "0.0.5"), opener=_opener(_apk_bytes()), cancelled=lambda: True)


def test_only_https(tmp_path):
    with pytest.raises(ValueError):
        U.download("http://example.com/a.apk", U.apk_path(tmp_path, "0.0.5"), opener=_opener(_apk_bytes()))
    with pytest.raises(ValueError, match="https"):
        U.download(URL, U.apk_path(tmp_path, "0.0.5"), opener=_opener(_apk_bytes(), url="http://evil/x"))


def test_already_downloaded_file_is_reused(tmp_path):
    data = _apk_bytes()
    dest = U.apk_path(tmp_path, "0.0.5")
    U.download(URL, dest, opener=_opener(data))

    def boom(url):
        raise AssertionError("should not download again")

    assert U.download(URL, dest, hashlib.sha256(data).hexdigest(), opener=boom) == dest


def test_remove_old_keeps_only_the_new_one(tmp_path):
    d = U.updates_dir(tmp_path)
    d.mkdir(parents=True)
    (d / "EMerger-0.0.3.apk").write_bytes(b"x")
    keep = d / "EMerger-0.0.5.apk"
    keep.write_bytes(b"y")
    U.remove_old(tmp_path, keep=keep)
    assert [p.name for p in d.iterdir()] == ["EMerger-0.0.5.apk"]


def test_apk_path_is_safe():
    p = U.apk_path("/c", "../../etc/0.0.5")
    assert str(p.parent) == "/c/updates" and "/" not in p.name


def test_release_reads_the_hash():
    row = {"latest_version": "0.0.5", "min_version": "0.0.0", "apk_url": URL, "apk_sha256": "AB" * 32}
    assert release_from_row(row).apk_sha256 == "ab" * 32
    row["apk_sha256"] = "not a hash"
    assert release_from_row(row).apk_sha256 == ""
    del row["apk_sha256"]
    assert release_from_row(row).apk_sha256 == ""


def test_old_supabase_table_without_the_column_still_works(tmp_path, monkeypatch):
    from emergerpay.core import remote as R

    calls = []

    def fake(remote, table, select):
        calls.append(select)
        if "apk_sha256" in select:
            raise ValueError("column app_release.apk_sha256 does not exist")
        return [{"latest_version": "0.0.5", "min_version": "0.0.0", "apk_url": URL}]

    monkeypatch.setattr(R, "fetch_rows", fake)
    rel = UpdateChecker(tmp_path, remote=object()).check_now()
    assert rel.latest == "0.0.5" and rel.apk_sha256 == "" and len(calls) == 2
    assert UpdateChecker(tmp_path, remote=object()).cached() == rel
