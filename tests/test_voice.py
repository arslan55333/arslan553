"""The voice of the videos: also on a computer whose Python is newer than the voice engine."""

import sys
import wave
from pathlib import Path

import pytest

from leadengine.media import kokoro, voice_worker

FAKE = '''
import numpy as np
class EspeakConfig:
    def __init__(self, **kw): pass
class Kokoro:
    def __init__(self, model, voices, espeak_config=None):
        if "missing" in model: raise FileNotFoundError(model)
    def create(self, text, voice, speed, lang):
        print("a library that talks on stdout")
        if "boom" in text: raise ValueError("boom")
        if "die" in text:
            import os; os._exit(3)
        quiet, loud = np.zeros(2400), np.sin(np.arange(12000) / 9) * .5
        return np.concatenate([quiet, loud, quiet]).astype("float32"), 24000
'''


@pytest.fixture
def own(tmp_path, monkeypatch):
    """The voice engine is not there for this Python, but the voice has a Python of its own."""
    libs = tmp_path / "libs"
    libs.mkdir()
    (libs / "kokoro_onnx.py").write_text(FAKE, "utf-8")
    (libs / "espeakng_loader.py").write_text(f"get_data_path = lambda: {str(libs)!r}[:20]\nget_library_path = lambda: ''\n", "utf-8")
    start = tmp_path / "start.py"
    start.write_text(f"import runpy, sys\nsys.path.insert(0, {str(libs)!r})\nrunpy.run_path({voice_worker.__file__!r}, run_name='__main__')\n", "utf-8")
    monkeypatch.setenv("LEADENGINE_VOICE_OWN_PYTHON", "1")
    monkeypatch.setenv("LEADENGINE_VOICE_DIR", str(tmp_path / "v"))
    monkeypatch.setattr(voice_worker, "__file__", str(start))
    monkeypatch.setattr(kokoro, "_engine", {})
    return tmp_path


def test_speaking_through_its_own_python(own, monkeypatch):
    monkeypatch.setattr(kokoro, "own_python", lambda: Path(sys.executable))
    assert kokoro.installed()
    out = kokoro.speak(own, "Hallo, das ist ein Test. 3,784 Bewertungen für Müller", own / "ö" / "a.wav")
    with wave.open(str(out)) as w:
        assert w.getframerate() == 24000 and .5 < w.getnframes() / 24000 < .7                # the silence at both ends is cut
    first = next(iter(kokoro._engine.values()))
    kokoro.speak(own, "Second sentence.", own / "b.wav", voice="nobody")
    assert next(iter(kokoro._engine.values())) is first and first.alive()                    # the model is loaded only once
    with pytest.raises(RuntimeError, match="boom"):
        kokoro.speak(own, "boom", own / "c.wav")
    with pytest.raises(RuntimeError, match="stopped"):
        kokoro.speak(own, "die", own / "d.wav")
    assert kokoro.speak(own, "And it goes on.", own / "e.wav").exists()                      # a new one is started by itself
    next(iter(kokoro._engine.values())).close()


def test_no_voice_is_said_once_and_the_video_goes_on(own, monkeypatch, settings):
    from leadengine.preview.video import natural_voice

    calls, said = [], []

    def no(*args, **kw):
        calls.append(args)
        raise RuntimeError("no internet")
    monkeypatch.setattr(kokoro, "_run", no)
    assert natural_voice(settings, said.append) is None and any("no internet" in x for x in said) and any("captions only" in x for x in said)
    n = len(calls)
    assert natural_voice(settings, said.append) is None and len(calls) == n                  # not three lost minutes for every video
    assert kokoro.install(again=True) is False and len(calls) > n
    with pytest.raises(RuntimeError, match="not installed"):
        kokoro.speak(own, "Hello", own / "x.wav")


def test_a_new_python_gets_the_voice_with_uv(own, monkeypatch):
    calls = []

    def run(*args, env=None, **kw):
        calls.append(args)
        if "venv" in args:
            exe = Path(args[-1]) / "bin" / "python"
            exe.parent.mkdir(parents=True)
            exe.write_text("")
            assert "VIRTUAL_ENV" not in env and str(own / "v") in env["UV_PYTHON_INSTALL_DIR"]
    monkeypatch.setenv("VIRTUAL_ENV", "/tool/.venv")
    monkeypatch.setattr(kokoro, "_run", run)
    assert kokoro.own_python() is None and kokoro.install() and kokoro.own_python().name == "python" and kokoro.installed()
    assert any("3.12" in a for a in calls) and any(kokoro.ENGINE in a for a in calls)
