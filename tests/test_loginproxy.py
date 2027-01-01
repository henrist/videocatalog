import base64

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from videocatalog.loginproxy import LoginProxy
from videocatalog.server import Config, run_server


@pytest.fixture
def ask(tmp_path):
    (tmp_path / "password").write_text("secret\n")
    app = FastAPI()
    LoginProxy("10.0.0.8", "video.example.org", str(tmp_path / "password")).protect(app)
    app.get("/")(lambda: "in")

    def ask(address, password=None, host="video.example.org"):
        headers = {"host": host}
        if password is not None:
            headers["authorization"] = "Basic " + base64.b64encode(password.encode()).decode()
        return TestClient(app, client=(address, 1234)).get("/", headers=headers).status_code

    return ask


def test_only_this_machine_and_the_proxy_get_in(ask):
    assert ask("127.0.0.1", host="localhost:8000") == 200
    assert ask("10.0.0.8", "me@example.org:secret") == 200
    assert ask("10.0.0.9", "me@example.org:secret") == 403


@pytest.mark.parametrize("password", [None, "", "me:", "me:wrong", "secret"])
def test_the_proxy_must_send_the_password(ask, password):
    assert ask("10.0.0.8", password) == 403


def test_other_names_are_refused(ask):
    assert ask("127.0.0.1", host="evil.example.org") == 400


def test_an_empty_password_file_is_refused(tmp_path):
    (tmp_path / "password").write_text("\n")
    with pytest.raises(ValueError):
        LoginProxy("10.0.0.8", "video.example.org", str(tmp_path / "password"))


def test_the_server_uses_it(tmp_path, monkeypatch):
    started = {}
    monkeypatch.setattr("uvicorn.run", lambda app, **kw: started.update(kw, app=app))
    (tmp_path / "password").write_text("secret")
    proxy = LoginProxy("10.0.0.8", "video.example.org", str(tmp_path / "password"))
    config = Config(output_dir=tmp_path, data_dir=tmp_path, tapes_dir=None)
    run_server(config, host="127.0.0.1", port=8000, proxy=proxy)
    for address, answer in (("127.0.0.1", 200), ("10.0.0.9", 403)):
        client = TestClient(started["app"], base_url="http://localhost", client=(address, 1234))
        assert client.get("/api/library").status_code == answer
