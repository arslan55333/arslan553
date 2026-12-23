"""A natural, free voice on your own computer: Kokoro-82M (Apache-2.0 weights, no internet after the first download,
no cost per video). About 350 MB is downloaded once into data/voices/kokoro.
When the voice engine does not exist yet for the Python on this computer, it gets a small Python of its own (install).

Voices with the best published grades (hexgrad/Kokoro-82M VOICES.md): af_heart A, af_bella A-; the best men are
am_michael, am_fenrir and am_puck (C+). Your own cloned voice can replace this later."""

from __future__ import annotations

import atexit
import importlib
import importlib.util
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

import httpx

from leadengine.media import voice_worker
from leadengine.media.voice_worker import spoken  # noqa: F401 - part of this module's public names

BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
FILES = {"full": ("kokoro-v1.0.onnx", 325532387), "small": ("kokoro-v1.0.int8.onnx", 92361271)}
VOICES_FILE = ("voices-v1.0.bin", 28214398)
VOICES = {"am_michael": "Michael (man, calm)", "am_fenrir": "Fenrir (man, deeper)", "am_puck": "Puck (man, lively)",
          "af_heart": "Heart (woman, most natural)", "af_bella": "Bella (woman)", "bm_george": "George (man, British)",
          "bf_emma": "Emma (woman, British)"}
ENGINE = "kokoro-onnx>=0.4.9"
OWN_PYTHON = "3.12"                       # the voice engine is always there for this one
_lock = threading.Lock()
_engine: dict[str, object] = {}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _here() -> bool:
    """Can the voice engine run inside the tool's own Python?"""
    if os.environ.get("LEADENGINE_VOICE_OWN_PYTHON"):                # for tests
        return False
    try:
        import kokoro_onnx  # noqa: F401
    except Exception:                     # noqa: BLE001 - not installed or a broken install
        return False
    return True


def own_folder() -> Path:
    """A short path outside of the tool: it stays when a new version is unpacked into a new folder."""
    base = os.environ.get("LEADENGINE_VOICE_DIR") or os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share"
    return Path(base) / "LeadEngine" / "voice"


def own_python() -> Path | None:
    """The voice's own small Python, when it is complete."""
    env = own_folder() / "env"
    exe = next((p for p in (env / "Scripts" / "python.exe", env / "bin" / "python") if p.exists()), None)
    return exe if exe and (own_folder() / "ok.txt").exists() else None


def installed() -> bool:
    return _here() or own_python() is not None


def _run(*args: str, env: dict[str, str] | None = None, minutes: float = 15) -> None:
    out = subprocess.run(list(args), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace", timeout=minutes * 60, env=env, creationflags=NO_WINDOW)
    if out.returncode:
        raise RuntimeError((out.stdout or "").strip().splitlines()[-1][:200] if (out.stdout or "").strip() else f"error {out.returncode}")


def install(say: Callable[[str], None] = lambda m: None, *, again: bool = False) -> bool:
    """The voice engine (once): inside the tool when it exists for this Python, else with a small Python of its own.
    The engine always comes some months later than a new Python; without this, a new laptop would get silent videos."""
    if installed():
        return True
    if sys.version_info < (3, 14) and not os.environ.get("LEADENGINE_VOICE_OWN_PYTHON"):
        try:
            _run(sys.executable, "-m", "pip", "install", "-qq", "--disable-pip-version-check", ENGINE)
            importlib.invalidate_caches()
            if _here():
                return True
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            say(f"    ({exc})")
    folder = own_folder()
    failed = folder / "failed.txt"
    if not again and failed.exists() and time.time() - failed.stat().st_mtime < 6 * 3600:        # not three lost minutes for every video
        say(f"    the voice could not be installed earlier today: {failed.read_text('utf-8')}")
        return False
    try:
        if importlib.util.find_spec("uv") is None:
            _run(sys.executable, "-m", "pip", "install", "-qq", "--disable-pip-version-check", "uv")
        for name in ("env", "ok.txt"):
            path = folder / name
            shutil.rmtree(path, ignore_errors=True) if path.is_dir() else path.unlink(missing_ok=True)
        folder.mkdir(parents=True, exist_ok=True)
        env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "PYTHONPATH", "PYTHONHOME")}
        env |= {"UV_PYTHON_INSTALL_DIR": str(folder / "python"), "UV_CACHE_DIR": str(folder / "cache"), "UV_NO_PROGRESS": "1", "UV_NO_CONFIG": "1", "UV_LINK_MODE": "copy"}
        uv = (sys.executable, "-m", "uv")
        which = os.environ.get("LEADENGINE_VOICE_PYTHON")            # a Python that is already here (tests)
        _run(*uv, "venv", *(("--python", which) if which else ("--managed-python", "--python", OWN_PYTHON)), str(folder / "env"), env=env)
        exe = next(p for p in (folder / "env" / "Scripts" / "python.exe", folder / "env" / "bin" / "python") if p.exists())
        _run(*uv, "pip", "install", "--python", str(exe), ENGINE, env=env)
        _run(str(exe), "-c", "import kokoro_onnx", env=env)
        (folder / "ok.txt").write_text(ENGINE, encoding="utf-8")
        shutil.rmtree(folder / "cache", ignore_errors=True)
        failed.unlink(missing_ok=True)
        return True
    except (OSError, RuntimeError, StopIteration, subprocess.SubprocessError) as exc:
        why = str(exc)[:160] or type(exc).__name__
        say(f"    the voice could not be installed: {why}")
        try:
            folder.mkdir(parents=True, exist_ok=True)
            failed.write_text(why, encoding="utf-8")
        except OSError:
            pass
        return False


class OwnVoice:
    """The voice running in its own Python: sentences go in and answers come back, one JSON line each."""

    def __init__(self, exe: Path, model: Path, voices: Path) -> None:
        env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "PYTHONPATH", "PYTHONHOME")}
        self.p = subprocess.Popen([str(exe), "-u", str(Path(voice_worker.__file__).resolve()), str(model), str(voices)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, encoding="utf-8", env=env | {"PYTHONUTF8": "1"}, creationflags=NO_WINDOW)
        self.lines: queue.Queue[str] = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        atexit.register(self.close)
        self._answer(240)

    def _read(self) -> None:
        for line in self.p.stdout or ():
            self.lines.put(line)
        self.lines.put("")

    def _answer(self, secs: float) -> None:
        try:
            line = self.lines.get(timeout=secs)
        except queue.Empty:
            line = ""
        got = json.loads(line) if line.strip() else {"error": "the voice stopped"}
        if got.get("error"):
            self.close()
            raise RuntimeError(got["error"])

    def alive(self) -> bool:
        return self.p.poll() is None

    def say(self, text: str, out: Path, voice: str, speed: float) -> None:
        assert self.p.stdin is not None
        self.p.stdin.write(json.dumps({"text": text, "out": str(out), "voice": voice, "speed": speed}) + "\n")
        self.p.stdin.flush()
        self._answer(180)

    def close(self) -> None:
        if self.alive():
            self.p.kill()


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


def speak(root: Path, text: str, out: Path, *, voice: str = "am_michael", speed: float = 1.0, size: str = "full") -> Path:
    """One sentence (or a few) -> a 24 kHz WAV."""
    voice = voice if voice in VOICES else "am_michael"
    paths = model_paths(root, size)
    with _lock:
        if _here():
            key = f"{root}|{size}"
            if key not in _engine:
                _engine[key] = voice_worker.load(*map(str, paths))
            return voice_worker.say(_engine[key], text, out, voice, speed)
        exe = own_python()
        if exe is None:
            raise RuntimeError("the voice is not installed")
        key = f"own|{root}|{size}"
        for turn in (1, 2):                                          # it closes itself after some quiet minutes: then a new one
            mine = _engine.get(key)
            if not isinstance(mine, OwnVoice) or not mine.alive():
                mine = _engine[key] = OwnVoice(exe, *paths)
            try:
                mine.say(text, out.resolve(), voice, speed)
                return out
            except (OSError, RuntimeError, ValueError):
                mine.close()
                if turn == 2:
                    raise
                time.sleep(0.5)
    return out
