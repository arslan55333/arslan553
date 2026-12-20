"""Free text-to-speech for the video audit voice-over (no paid service, works offline).

Windows: the built-in Windows voices (System.Speech, via PowerShell). macOS: ``say``. Linux: ``espeak-ng``.
The voice is a computer voice - fine for a quick audit, and it is optional ([video] voice = true).
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Callable

Speaker = Callable[[str, Path], Path]


def engine() -> str | None:
    if os.name == "nt" and shutil.which("powershell"):
        return "windows"
    if shutil.which("say"):
        return "say"
    if shutil.which("espeak-ng") or shutil.which("espeak"):
        return "espeak"
    return None


def _ps_quote(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def speak(text: str, out_wav: Path, *, voice: str = "", rate: int = 0) -> Path:
    """Write ``text`` as a WAV file and return its path."""
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    eng = engine()
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if eng == "windows":
        txt = out_wav.with_suffix(".txt")
        txt.write_text(text, encoding="utf-8")
        pick = f"$s.SelectVoice({_ps_quote(voice)});" if voice else ""
        script = ("Add-Type -AssemblyName System.Speech;"
                  "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
                  f"{pick}$s.Rate = {int(rate)};"
                  f"$s.SetOutputToWaveFile({_ps_quote(str(out_wav))});"
                  f"$s.Speak([IO.File]::ReadAllText({_ps_quote(str(txt))}));$s.Dispose()")
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], check=True, timeout=60,
                       creationflags=flags)
        txt.unlink(missing_ok=True)
        return out_wav
    if eng == "say":
        aiff = out_wav.with_suffix(".aiff")
        subprocess.run(["say", "-o", str(aiff), *(["-v", voice] if voice else []), text], check=True, timeout=60)
        from leadengine.media.ffmpeg import run
        run(["-i", str(aiff), str(out_wav)])
        aiff.unlink(missing_ok=True)
        return out_wav
    if eng == "espeak":
        exe = shutil.which("espeak-ng") or shutil.which("espeak")
        subprocess.run([exe, "-w", str(out_wav), text], check=True, timeout=60)
        return out_wav
    raise RuntimeError("no free voice engine on this computer")
