import base64

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from videocatalog.loginproxy import LoginProxy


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
