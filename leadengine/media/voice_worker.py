"""The voice itself, in one file that needs nothing else from LeadEngine. It runs inside the tool, or in a small Python
of its own when the voice engine does not exist yet for the Python on this computer (see kokoro.py):

    python voice_worker.py model.onnx voices.bin      one JSON line in (a sentence), one JSON line out
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
import wave
from pathlib import Path

IDLE = 300                                  # seconds without a sentence: it closes itself and gives the memory back


def spoken(text: str) -> str:
    """Written text -> how a person says it."""
    t = re.sub(r",?\s+(LLC|L\.L\.C\.|Inc|Ltd|Corp)\b\.?", "", text)
    t = t.replace("&", " and ").replace("★", " stars").replace("24/7", "twenty-four seven").replace("#", "number ")
    t = re.sub(r"\bA/C\b", "A C", t)
    t = re.sub(r"\b([A-Z]{2,4})\b", lambda m: m.group(1) if m.group(1) in ("HVAC", "FAQ") else " ".join(m.group(1)), t)
    t = re.sub(r"\bHVAC\b", "H-vack", t)
    t = re.sub(r"(\d),(\d{3})\b", r"\1\2", t)
    return re.sub(r"\s+", " ", t).strip()


def short_data_path():
    """The pronunciation data in a short folder without special letters: the library behind it stops at about 150
    characters, and a ZIP unpacked in Downloads can be longer than that."""
    import shutil
    import tempfile

    import espeakng_loader
    from kokoro_onnx import EspeakConfig

    src = Path(espeakng_loader.get_data_path())
    if len(str(src)) < 140 and str(src).isascii():
        return None
    dest = Path(tempfile.gettempdir()) / "le-espeak" / "espeak-ng-data"
    if not dest.exists():
        shutil.copytree(src, dest)
    return EspeakConfig(lib_path=espeakng_loader.get_library_path(), data_path=str(dest))


def load(model: str, voices: str):
    from kokoro_onnx import Kokoro

    return Kokoro(model, voices, espeak_config=short_data_path())


def say(engine, text: str, out: Path, voice: str, speed: float) -> Path:
    """One sentence (or a few) -> a 24 kHz WAV."""
    import numpy as np

    audio, rate = engine.create(spoken(text), voice=voice, speed=speed, lang="en-gb" if voice[:1] == "b" else "en-us")
    # cut the silence at both ends (the video adds its own pauses)
    loud = np.flatnonzero(np.abs(audio) > 0.012)
    if loud.size:
        audio = audio[max(0, loud[0] - int(0.03 * rate)):loud[-1] + int(0.10 * rate)]
    peak = float(np.abs(audio).max()) or 1.0
    pcm = (np.clip(audio * min(1.6, 0.82 / peak), -1, 1) * 32767).astype("<i2")
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(rate))
        w.writeframes(pcm.tobytes())
    return out


def serve(model: str, voices: str) -> None:
    answers = os.fdopen(os.dup(1), "w", encoding="utf-8")        # what a library prints must not get between the answers
    os.dup2(2, 1)
    last = [time.monotonic()]

    def answer(**kw) -> None:
        answers.write(json.dumps(kw) + "\n")
        answers.flush()

    def close_when_idle() -> None:
        while time.monotonic() - last[0] < IDLE:
            time.sleep(5)
        os._exit(0)
    try:
        engine = load(model, voices)
    except Exception as exc:                                     # noqa: BLE001 - told to the tool
        answer(error=f"{type(exc).__name__}: {exc}"[:300])
        return
    answer(ready=True)
    threading.Thread(target=close_when_idle, daemon=True).start()
    for line in sys.stdin:
        try:
            job = json.loads(line)
            last[0] = time.monotonic() + 600                     # busy: not idle
            say(engine, job["text"], Path(job["out"]), job["voice"], float(job["speed"]))
            answer(ok=True)
        except Exception as exc:                                 # noqa: BLE001
            answer(error=f"{type(exc).__name__}: {exc}"[:300])
        last[0] = time.monotonic()


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8")
    serve(sys.argv[1], sys.argv[2])
