"""Uploads stay in their folder, and replies use the conversation so far."""
from types import SimpleNamespace

import pytest

import main
from services import stt
from utils import security


@pytest.mark.parametrize("name", ["../escaped.wav", "..\\escaped.wav", "/escaped.wav", "clip.wav"])
def test_uploads_get_a_generated_name_inside_the_folder(client, name):
    response = client.post("/upload-audio", files={"file": (name, b"audio", "audio/wav")})
    assert response.status_code == 200
    assert response.json()["size"] == 5

    saved = list(main.UPLOAD_DIR.iterdir())
    assert len(saved) == 1
    assert saved[0].read_bytes() == b"audio"
    assert "escaped" not in saved[0].name and "clip" not in saved[0].name
    assert not (main.UPLOAD_DIR.parent / "escaped.wav").exists()


def test_non_audio_upload_is_rejected(client):
    response = client.post("/upload-audio", files={"file": ("main.py", b"code", "audio/wav")})
    assert response.status_code == 415
    assert not list(main.UPLOAD_DIR.iterdir())


def test_oversized_upload_is_rejected_and_removed(client, monkeypatch):
    monkeypatch.setattr(security, "MAX_UPLOAD_BYTES", 10)
    response = client.post("/upload-audio", files={"file": ("clip.wav", b"x" * 11, "audio/wav")})
    assert response.status_code == 413
    assert not list(main.UPLOAD_DIR.iterdir())


def test_uploaded_audio_is_transcribed(client, monkeypatch):
    result = SimpleNamespace(text="hello there", status="completed")
    monkeypatch.setattr(stt, "get_api_key", lambda name: "fake-key")
    monkeypatch.setattr(stt, "STT_AVAILABLE", True)
    monkeypatch.setattr(stt, "_transcriber", SimpleNamespace(transcribe=lambda audio: result))
    response = client.post("/transcribe/file", files={"file": ("clip.wav", b"audio", "audio/wav")})
    assert response.json() == {"transcript": "hello there", "status": "completed"}


def test_text_chat_includes_earlier_messages(client, gemini):
    client.post("/agent/chat/s1", data={"prompt": "My favourite colour is teal"})
    client.post("/agent/chat/s1", data={"prompt": "Which colour did I mention?"})
    assert "User: My favourite colour is teal\nAssistant: Noted." in gemini[-1]
    assert gemini[-1].endswith("User: Which colour did I mention?\nAssistant:")


def test_sessions_do_not_share_history(client, gemini):
    client.post("/agent/chat/s1", data={"prompt": "My favourite colour is teal"})
    client.post("/agent/chat/s2", data={"prompt": "Which colour did I mention?"})
    assert "teal" not in gemini[-1]


def test_voice_replies_include_earlier_messages(client, gemini, monkeypatch):
    class FakeTranscriber:
        """Treats each audio frame as the text that was spoken."""

        def __init__(self, on_transcript):
            self.on_transcript = on_transcript

        async def send_audio(self, frame):
            await self.on_transcript(frame.decode(), True)

        async def close(self):
            pass

    async def fake_stream(on_transcript, loop=None):
        return FakeTranscriber(on_transcript)

    monkeypatch.setattr(stt, "stream_transcribe", fake_stream)

    with client.websocket_connect("/ws/audio?session=voice") as ws:
        for spoken in (b"My favourite colour is teal", b"Hey which colour did I mention?"):
            ws.send_bytes(spoken)
            while ws.receive_json()["type"] != "llm_complete":
                pass
        ws.send_text("EOF")

    assert len(gemini) == 2
    assert "User: My favourite colour is teal\nAssistant: Noted." in gemini[-1]
    assert gemini[-1].count("Hey which colour did I mention?") == 1
