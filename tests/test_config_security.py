"""Only an admin, or someone on this machine, may change API keys."""
import asyncio

import httpx
import pytest

import api_config
import main
from services import llm

BODY = {"api_keys": {"GEMINI_API_KEY": "fake-gemini-key-1234"}}
PROTECTED = [
    ("POST", "/config/save"),
    ("POST", "/config/validate"),
    ("DELETE", "/config/clear"),
]


def send(method, path, client_ip="127.0.0.1", host="localhost:8000", **kwargs):
    """Send a request that appears to come from `client_ip`."""

    async def run():
        transport = httpx.ASGITransport(app=main.app, client=(client_ip, 5000))
        async with httpx.AsyncClient(transport=transport, base_url=f"http://{host}") as http:
            return await http.request(method, path, **kwargs)

    return asyncio.run(run())


@pytest.mark.parametrize("method,path", PROTECTED)
def test_remote_requests_are_refused_without_a_token(method, path):
    response = send(method, path, client_ip="203.0.113.5", host="arcnova.example.com")
    assert response.status_code == 403


@pytest.mark.parametrize("method,path", PROTECTED)
def test_wrong_token_is_refused_even_locally(method, path, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "correct-token")
    assert send(method, path).status_code == 401
    assert send(method, path, headers={"X-Admin-Token": "wrong"}).status_code == 401


def test_correct_token_allows_remote_changes(monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "correct-token")
    response = send(
        "POST",
        "/config/save",
        client_ip="203.0.113.5",
        host="arcnova.example.com",
        json=BODY,
        headers={"X-Admin-Token": "correct-token"},
    )
    assert response.json()["success"] is True


def test_another_website_cannot_change_keys_through_the_browser():
    response = send("POST", "/config/save", json=BODY, headers={"Origin": "https://evil.example"})
    assert response.status_code == 403
    assert not api_config.CONFIG_FILE.exists()


def test_local_tunnel_hostname_is_refused():
    assert send("POST", "/config/save", host="demo.tunnel.example", json=BODY).status_code == 403


def test_saved_and_cleared_keys_take_effect_without_a_restart():
    assert main.llm_service.LLM_AVAILABLE is False
    response = send("POST", "/config/save", json=BODY, headers={"Origin": "http://localhost:8000"})
    assert response.json()["success"] is True
    assert llm.LLM_AVAILABLE is True

    assert send("DELETE", "/config/clear").json()["success"] is True
    assert llm.LLM_AVAILABLE is False


def test_status_does_not_reveal_any_part_of_a_key():
    send("POST", "/config/save", json=BODY)
    response = send("GET", "/config/status", client_ip="203.0.113.5", host="arcnova.example.com")
    assert response.json()["config"]["GEMINI_API_KEY"]["configured"] is True
    assert "1234" not in response.text
    assert "fake" not in response.text
