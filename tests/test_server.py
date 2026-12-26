import http.client
import threading

import pytest

from skill_receipts.server import find, make_server


@pytest.fixture
def folders(tmp_path):
    newer, shipped = tmp_path / "newer", tmp_path / "shipped"
    (newer / "data").mkdir(parents=True)
    (shipped / "data").mkdir(parents=True)
    (tmp_path / "secret.txt").write_text("secret")
    (shipped / "index.html").write_text("<h1>hi</h1>")
    (shipped / "data" / "a.json").write_text('"shipped"')
    (shipped / "data" / "b.json").write_text('"shipped"')
    (newer / "data" / "a.json").write_text('"newer"')
    return [newer, shipped]


def test_newer_files_cover_shipped_ones(folders):
    assert find(folders, "/").name == "index.html"
    assert find(folders, "/data/a.json").read_text() == '"newer"'
    assert find(folders, "/data/b.json?v=2").read_text() == '"shipped"'


@pytest.mark.parametrize("path", ["/../secret.txt", "/%2e%2e/secret.txt", "/data/..%2f..%2f..%2fsecret.txt", "/..%5csecret.txt", "/C:/Windows/win.ini", "/data", "/none"])
def test_nothing_outside_the_folders_is_served(folders, path):
    assert find(folders, path) is None


def ask(server, path, host=None, method="GET"):
    link = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
    link.request(method, path, headers={"Host": host or f"127.0.0.1:{server.server_address[1]}"})
    answer = link.getresponse()
    body = answer.read()
    link.close()
    return answer, body


def test_serves_this_computer_only(folders):
    server = make_server(folders)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        assert server.server_address[0] == "127.0.0.1"
        answer, body = ask(server, "/")
        assert (answer.status, body) == (200, b"<h1>hi</h1>")
        assert answer.headers["Content-Type"].startswith("text/html")
        assert ask(server, "/", method="HEAD")[1] == b""
        # A page elsewhere that points its own name at 127.0.0.1 gets nothing.
        assert ask(server, "/data/a.json", host="evil.example:80")[0].status == 404
        assert ask(server, "/", method="POST")[0].status == 501
    finally:
        server.shutdown()
        server.server_close()
