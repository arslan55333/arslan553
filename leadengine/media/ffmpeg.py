"""Find a full ffmpeg: $LEADENGINE_FFMPEG, then one on PATH, then the one bundled with ``imageio-ffmpeg``
(installed by setup.bat - works on Windows without installing anything else)."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path


def ffmpeg_exe() -> str | None:
    env = os.environ.get("LEADENGINE_FFMPEG")
    if env and Path(env).exists():
        return env
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:              # noqa: BLE001 - not installed / no binary for this platform
        return None


def run(args: list[str], *, timeout: int = 300) -> None:
    exe = ffmpeg_exe()
    if not exe:
        raise RuntimeError("ffmpeg not found (run setup.bat again)")
    subprocess.run([exe, "-y", "-loglevel", "error", *args], check=True, timeout=timeout,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def duration(path: Path) -> float:
    """Length in seconds (wav via the wave module, anything else via ffmpeg's stderr)."""
    import re
    import wave

    if path.suffix.lower() == ".wav":
        try:
            with wave.open(str(path)) as w:
                return w.getnframes() / float(w.getframerate())
        except wave.Error:
            pass
    exe = ffmpeg_exe()
    if not exe:
        return 0.0
    out = subprocess.run([exe, "-i", str(path)], capture_output=True, encoding="utf-8", errors="replace",
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stderr
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", out)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0
