"""Text-to-speech backends. Each returns (mono float32 samples, sample_rate)."""
from __future__ import annotations

import hashlib
import io
import os
import urllib.request
from pathlib import Path

import numpy as np
import soundfile as sf

from .config import CACHE
from .speech import speakable

KOKORO_DIR = CACHE / "kokoro"
KOKORO_FILES = {
    "kokoro-v1.0.onnx": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx",
    "voices-v1.0.bin": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin",
}


class TTS:
    def __init__(self, cfg: dict, engine: str | None = None, pronounce: dict | None = None):
        self.pronounce = pronounce or {}
        self.engine = engine or cfg["tts"]["engine"]
        self.opts = cfg["tts"][self.engine]
        self._kokoro_model = None
        (CACHE / "tts").mkdir(parents=True, exist_ok=True)

    def say(self, text: str) -> tuple[np.ndarray, int]:
        text = speakable(text, self.pronounce)  # fix pronunciation (see ytauto/speech.py)
        key = hashlib.sha1(f"{self.engine}|{sorted(self.opts.items())}|{text}".encode()).hexdigest()
        path = CACHE / "tts" / f"{key}.wav"
        if not path.exists():
            audio, sr = getattr(self, f"_{self.engine}")(text)
            sf.write(path, audio, sr)
        audio, sr = sf.read(path, dtype="float32")
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        return _trim_silence(audio, sr), sr

    # --- Kokoro (local, free, CPU) -------------------------------------------------
    def _kokoro(self, text):
        if self._kokoro_model is None:
            from kokoro_onnx import Kokoro

            KOKORO_DIR.mkdir(parents=True, exist_ok=True)
            for name, url in KOKORO_FILES.items():
                if not (KOKORO_DIR / name).exists():
                    print(f"downloading {name} ...")
                    urllib.request.urlretrieve(url, KOKORO_DIR / name)
            self._kokoro_model = Kokoro(str(KOKORO_DIR / "kokoro-v1.0.onnx"), str(KOKORO_DIR / "voices-v1.0.bin"))
        return self._kokoro_model.create(
            text, voice=self.opts["voice"], speed=self.opts.get("speed", 1.0), lang=self.opts.get("lang", "en-us")
        )

    # --- Fish.audio (cloud API) ----------------------------------------------------
    def _fish(self, text):
        import requests

        # In the cloud environment the network proxy injects the real key for api.fish.audio.
        key = os.environ.get("FISH_API_KEY", "proxy-injected")
        r = requests.post(
            "https://api.fish.audio/v1/tts",
            headers={"Authorization": f"Bearer {key}", "model": self.opts.get("model", "s1")},
            json={"text": text, "reference_id": self.opts["reference_id"], "format": "wav", "normalize": True},
            timeout=120,
        )
        if r.status_code != 200:
            raise RuntimeError(f"Fish.audio TTS failed: HTTP {r.status_code} {r.text[:300]}")
        audio, sr = sf.read(io.BytesIO(r.content), dtype="float32")
        return audio, sr


def _trim_silence(audio: np.ndarray, sr: int, thresh: float = 0.01) -> np.ndarray:
    idx = np.where(np.abs(audio) > thresh)[0]
    if len(idx) == 0:
        return audio
    pad = int(0.04 * sr)
    return audio[max(0, idx[0] - pad) : min(len(audio), idx[-1] + pad)]
