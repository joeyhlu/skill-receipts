import io
import json
import threading
import time
import zipfile

import pytest

from skill_receipts import desktop, places


def catalog(built, listed=10, format_=1):
    return {"format": format_, "built": built, "listed": listed}


def zipped(built="2026-03-01", **extra):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("version.json", json.dumps(catalog(built)))
        archive.writestr("catalog.json", "{}")
        archive.writestr("skills/0.json", "{}")
        for name, body in extra.items():
            archive.writestr(name.replace("__", "/"), body)
    return out.getvalue()


@pytest.fixture
def folders(tmp_path):
    renewed, shipped = tmp_path / "mine" / "data", tmp_path / "app" / "data"
    shipped.mkdir(parents=True)
    (shipped / "version.json").write_text(json.dumps(catalog("2026-01-01")))
    return renewed, shipped


def test_unpacks_only_what_a_catalog_holds(folders):
    renewed, _ = folders
    desktop.unpack(zipped(**{"..__..__evil.json": "x", "skills__run.exe": "x", "app.js": "x"}), renewed)
    assert sorted(p.relative_to(renewed).as_posix() for p in renewed.rglob("*") if p.is_file()) == ["catalog.json", "skills/0.json", "version.json"]
    assert not list(renewed.parent.parent.glob("**/evil.json"))


def test_a_broken_download_leaves_the_catalog_alone(folders):
    renewed, _ = folders
    desktop.unpack(zipped("2026-03-01"), renewed)
    empty = io.BytesIO()
    zipfile.ZipFile(empty, "w").close()
    with pytest.raises(ValueError, match="not a complete catalog"):
        desktop.unpack(empty.getvalue(), renewed)
    assert desktop.read_json(renewed / "version.json")["built"] == "2026-03-01"


def test_a_catalog_someone_is_reading_is_replaced_when_they_are_done(folders):
    renewed, _ = folders
    desktop.unpack(zipped("2026-03-01"), renewed)
    reader = open(renewed / "version.json")
    threading.Timer(0.3, reader.close).start()
    desktop.unpack(zipped("2026-04-01"), renewed)
    assert desktop.read_json(renewed / "version.json")["built"] == "2026-04-01"
    assert [p.name for p in renewed.parent.iterdir()] == ["data"], "nothing is left lying around"


def test_a_catalog_that_cannot_be_replaced_stays_whole(folders):
    renewed, _ = folders
    desktop.unpack(zipped("2026-03-01"), renewed)
    with pytest.raises(OSError):
        places.replace_folder(renewed, renewed.with_name("missing"), patience=0)
    assert desktop.read_json(renewed / "version.json")["built"] == "2026-03-01"
    assert (renewed / "catalog.json").exists()


def test_a_newer_app_brings_its_own_catalog(folders):
    renewed, shipped = folders
    desktop.unpack(zipped("2026-03-01"), renewed)
    desktop.drop_outdated(renewed, shipped)
    assert renewed.exists(), "a catalog newer than the app's stays"
    (shipped / "version.json").write_text(json.dumps(catalog("2026-04-01")))
    desktop.drop_outdated(renewed, shipped)
    assert not renewed.exists()


def finish(api):
    for _ in range(200):
        status = api.status()
        if not status["job"]:
            return status
        time.sleep(0.01)
    raise AssertionError("the job never ended")


def serve(monkeypatch, files):
    def download(url, limit, progress=None):
        body = files[url.removeprefix(desktop.SITE)]
        if isinstance(body, Exception):
            raise body
        return body

    monkeypatch.setattr(desktop, "_download", download)


def test_update_replaces_an_older_catalog(folders, monkeypatch):
    api = desktop.Api(*folders)
    serve(monkeypatch, {"data/version.json": json.dumps(catalog("2026-03-01")).encode(), "data.zip": zipped("2026-03-01")})
    api.update()
    status = finish(api)
    assert (status["finished"], status["error"], status["built"]) == ("renewed", None, "2026-03-01")
    api.update()
    assert finish(api)["finished"] == "current"


def test_never_reports_the_end_of_an_update_with_the_old_date(folders, monkeypatch):
    renewed, shipped = folders
    api = desktop.Api(renewed, shipped)
    read = desktop.read_json

    def ends_meanwhile(path):
        body = read(path)
        api._state = api._state | {"job": None, "finished": "renewed"}
        return body

    api._state = api._state | {"job": "update"}
    monkeypatch.setattr(desktop, "read_json", ends_meanwhile)
    assert api.status()["job"] == "update", "the page asks again, and gets the new date"


def test_update_explains_what_went_wrong(folders, monkeypatch):
    api = desktop.Api(*folders)
    serve(monkeypatch, {"data/version.json": OSError("no network")})
    api.update()
    assert finish(api)["error"] == "no network"
    serve(monkeypatch, {"data/version.json": json.dumps(catalog("2027-01-01", format_=2)).encode()})
    api.update()
    assert "newer version of this app" in finish(api)["error"]
