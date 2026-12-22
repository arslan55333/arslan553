"""A natural, free voice on your own computer: Kokoro-82M (Apache-2.0 weights, no internet after the first download,
no cost per video). About 350 MB is downloaded once into data/voices/kokoro.

Voices with the best published grades (hexgrad/Kokoro-82M VOICES.md): af_heart A, af_bella A-; the best men are
am_michael, am_fenrir and am_puck (C+). Your own cloned voice can replace this later."""

from __future__ import annotations

import re
import threading
import wave
from collections.abc import Callable
from pathlib import Path

import httpx

BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
FILES = {"full": ("kokoro-v1.0.onnx", 325532387), "small": ("kokoro-v1.0.int8.onnx", 92361271)}
VOICES_FILE = ("voices-v1.0.bin", 28214398)
VOICES = {"am_michael": "Michael (man, calm)", "am_fenrir": "Fenrir (man, deeper)", "am_puck": "Puck (man, lively)",
          "af_heart": "Heart (woman, most natural)", "af_bella": "Bella (woman)", "bm_george": "George (man, British)",
          "bf_emma": "Emma (woman, British)"}
_lock = threading.Lock()
_engine: dict[str, object] = {}


def installed() -> bool:
    try:
        import kokoro_onnx  # noqa: F401
    except Exception:                     # noqa: BLE001 - not installed or a broken install
        return False
    return True


def model_paths(root: Path, size: str = "full") -> tuple[Path, Path]:
    folder = root / "data" / "voices" / "kokoro"
    return folder / FILES[size][0], folder / VOICES_FILE[0]


def pick_size(root: Path, wanted: str | None) -> str:
    """full | small | auto (= full, but small when the disk is nearly full and the big one isn't there yet)."""
    import shutil

    if wanted in FILES:
        return str(wanted)
    if ready(root, "full"):
        return "full"
    return "full" if shutil.disk_usage(root).free > 3_000_000_000 else "small"


def ready(root: Path, size: str = "full") -> bool:
    a, b = model_paths(root, size)
    return a.exists() and b.exists() and a.stat().st_size == FILES[size][1] and b.stat().st_size == VOICES_FILE[1]


def download(root: Path, size: str = "full", say: Callable[[str], None] = lambda m: None) -> None:
    """Fetch the model once; continues where a broken download stopped."""
    for (name, total), path in zip((FILES[size], VOICES_FILE), model_paths(root, size), strict=True):
        if path.exists() and path.stat().st_size == total:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(path.suffix + ".part")
        say(f"    downloading the voice ({total // 1_000_000} MB, only once)")
        for _ in range(6):
            have = part.stat().st_size if part.exists() else 0
            if have >= total:
                break
            try:
                with httpx.stream("GET", BASE + name, headers={"Range": f"bytes={have}-"} if have else {},
                                  follow_redirects=True, timeout=60) as r:
                    r.raise_for_status()
                    with open(part, "ab" if r.status_code == 206 else "wb") as f:
                        for chunk in r.iter_bytes(1 << 20):
                            f.write(chunk)
            except httpx.HTTPError as exc:
                say(f"    download interrupted ({type(exc).__name__}) - continuing")
        if not part.exists() or part.stat().st_size != total:
            raise RuntimeError("the voice download did not finish - check the internet and try again")
        part.replace(path)


def spoken(text: str) -> str:
    """Written text -> how a person says it."""
    t = re.sub(r",?\s+(LLC|L\.L\.C\.|Inc|Ltd|Corp)\b\.?", "", text)
    t = t.replace("&", " and ").replace("★", " stars").replace("24/7", "twenty-four seven").replace("#", "number ")
    t = re.sub(r"\bA/C\b", "A C", t)
    t = re.sub(r"\b([A-Z]{2,4})\b", lambda m: m.group(1) if m.group(1) in ("HVAC", "FAQ") else " ".join(m.group(1)), t)
    t = re.sub(r"\bHVAC\b", "H-vack", t)
    t = re.sub(r"(\d),(\d{3})\b", r"\1\2", t)
    return re.sub(r"\s+", " ", t).strip()


def _short_data_path():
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


def speak(root: Path, text: str, out: Path, *, voice: str = "am_michael", speed: float = 1.0, size: str = "full") -> Path:
    """One sentence (or a few) -> a 24 kHz WAV."""
    import numpy as np

    with _lock:
        key = f"{root}|{size}"
        if key not in _engine:
            from kokoro_onnx import Kokoro

            _engine[key] = Kokoro(*map(str, model_paths(root, size)), espeak_config=_short_data_path())
        audio, rate = _engine[key].create(spoken(text), voice=voice if voice in VOICES else "am_michael", speed=speed,
                                          lang="en-gb" if voice[:1] == "b" else "en-us")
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
