"""Shared fixtures. No test calls a real API or touches real keys."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)  # the app loads templates/ and static/ from the working directory

# Blank values stop load_dotenv() from reading keys out of a developer's .env
KEY_NAMES = (
    "GEMINI_API_KEY",
    "ASSEMBLYAI_API_KEY",
    "MURF_API_KEY",
    "NEWS_API_KEY",
    "OPENWEATHER_API_KEY",
)
for name in (*KEY_NAMES, "ADMIN_TOKEN", "GEMINI_MODEL"):
    os.environ[name] = ""

import pytest
from fastapi.testclient import TestClient

import api_config
import main


@pytest.fixture(autouse=True)
def isolated_app(tmp_path, monkeypatch):
    """Give each test its own key file, uploads folder and chat history."""
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    monkeypatch.setattr(api_config, "CONFIG_FILE", tmp_path / "user_config.json")
    monkeypatch.setattr(api_config.api_config, "_user_keys", {})
    monkeypatch.setattr(main, "UPLOAD_DIR", uploads)
    main.CHAT_HISTORY.clear()
    main._reload_services()
    yield
    api_config.api_config._user_keys = {}
    main._reload_services()


@pytest.fixture
def client():
    return TestClient(main.app)


@pytest.fixture
def gemini(monkeypatch):
    """Replace Gemini with a fake that records each prompt it receives."""
    import google.generativeai as genai

    from services import llm

    prompts = []

    class Reply:
        text = "Noted."

    class FakeModel:
        def __init__(self, name):
            self.name = name

        def generate_content(self, prompt, stream=False):
            prompts.append(prompt)
            return [Reply()] if stream else Reply()

    monkeypatch.setattr(genai, "GenerativeModel", FakeModel)
    monkeypatch.setattr(llm, "LLM_AVAILABLE", True)
    return prompts
