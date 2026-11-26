"""Synthesized SFX, a royalty-free music bed, and the final mixer."""
from __future__ import annotations

import random
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import lfilter, resample_poly

from .config import ASSETS

SR = 48000


def _env(n, attack=0.002, decay=0.1):
    t = np.arange(n) / SR
    a = np.clip(t / max(attack, 1e-6), 0, 1)
    return a * np.exp(-t / decay)


def tick(high=False):
    n = int(0.06 * SR)
    t = np.arange(n) / SR
    f = 2100 if high else 1500
    tone = np.sin(2 * np.pi * f * t) * _env(n, 0.001, 0.012)
    click = np.random.randn(n) * _env(n, 0.0005, 0.003) * 0.4
    return (tone + click) * (0.9 if high else 0.6)


def ding():
    n = int(1.2 * SR)
    t = np.arange(n) / SR
    out = np.zeros(n)
    for f, delay, g in ((1318.5, 0.0, 1.0), (1975.5, 0.09, 0.8)):  # E6 then B6
        d = int(delay * SR)
        m = n - d
        tt = t[:m]
        out[d:] += g * (np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(2 * np.pi * 2 * f * tt)) * _env(m, 0.002, 0.35)
    return out * 0.45


def whoosh(dur=0.35):
    n = int(dur * SR)
    noise = np.random.randn(n)
    # sweep a one-pole low-pass from dark to bright and back
    x = np.linspace(0, np.pi, n)
    coef = 0.02 + 0.25 * np.sin(x)
    y = np.zeros(n)
    acc = 0.0
    for i in range(n):
        acc += coef[i] * (noise[i] - acc)
        y[i] = acc
    return y * np.sin(x) ** 2 * 0.9


def pop():
    n = int(0.07 * SR)
    t = np.arange(n) / SR
    f = np.linspace(700, 250, n)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 0.001, 0.025) * 0.5


def fanfare():
    out = np.zeros(int(1.0 * SR))
    for i, f in enumerate((523.25, 659.25, 783.99, 1046.5)):
        d = int(i * 0.09 * SR)
        n = len(out) - d
        t = np.arange(n) / SR
        out[d:] += (np.sin(2 * np.pi * f * t) + 0.25 * np.sin(4 * np.pi * f * t)) * _env(n, 0.003, 0.25)
    return out * 0.3


# ---------------------------------------------------------------------------------
def synth_music(seconds: float, seed: int = 0) -> np.ndarray:
    """A light, bouncy pad + pluck loop (I–vi–IV–V), ~104 bpm. Stereo (n, 2)."""
    rng = np.random.default_rng(seed)
    root = rng.choice([0, 2, 5, 7])  # random key per video
    bpm = 104
    beat = 60 / bpm
    prog = [[0, 4, 7], [-3, 0, 4], [-7, -3, 0], [-5, -1, 2]]
    n = int(seconds * SR)
    out = np.zeros((n, 2))

    def hz(semi):
        return 261.63 * 2 ** ((semi + root) / 12)

    bar = 4 * beat
    t_bar = 0.0
    k = 0
    while t_bar < seconds:
        chord = prog[k % 4]
        s0 = int(t_bar * SR)
        m = min(int(bar * SR), n - s0)
        if m <= 0:
            break
        t = np.arange(m) / SR
        pad_env = np.minimum(1, t / 0.4) * np.minimum(1, (bar - t) / 0.3)
        for semi in chord:
            f = hz(semi - 12)
            for det, ch in ((0.997, 0), (1.003, 1)):
                out[s0 : s0 + m, ch] += 0.05 * np.sin(2 * np.pi * f * det * t) * pad_env
        # bass on beats 1 and 3
        for b in (0, 2):
            bs = s0 + int(b * beat * SR)
            bm = min(int(beat * 1.5 * SR), n - bs)
            if bm > 0:
                tb = np.arange(bm) / SR
                v = 0.16 * np.sin(2 * np.pi * hz(chord[0] - 24) * tb) * _env(bm, 0.005, 0.25)
                out[bs : bs + bm] += v[:, None]
        # pluck arpeggio on eighth notes
        pattern = [0, 1, 2, 1, 0, 2, 1, 2]
        for i, p in enumerate(pattern):
            ps = s0 + int(i * beat / 2 * SR)
            pm = min(int(0.4 * SR), n - ps)
            if pm <= 0:
                continue
            tp = np.arange(pm) / SR
            f = hz(chord[p] + 12)
            v = (np.sin(2 * np.pi * f * tp) + 0.4 * np.sin(4 * np.pi * f * tp)) * _env(pm, 0.002, 0.09) * 0.07
            pan = 0.35 + 0.3 * (i % 2)
            out[ps : ps + pm, 0] += v * (1 - pan)
            out[ps : ps + pm, 1] += v * pan
        # soft hi-hat on offbeats
        for i in range(8):
            if i % 2 == 1:
                hs = s0 + int(i * beat / 2 * SR)
                hm = min(int(0.03 * SR), n - hs)
                if hm > 0:
                    h = np.diff(np.random.randn(hm + 1)) * _env(hm, 0.0005, 0.008) * 0.05
                    out[hs : hs + hm] += h[:, None]
        t_bar += bar
        k += 1
    return out


def load_music(seconds: float, seed: int) -> np.ndarray:
    files = sorted(p for p in (ASSETS / "music").glob("*") if p.suffix.lower() in (".wav", ".mp3", ".flac", ".ogg"))
    if not files:
        return synth_music(seconds, seed)
    audio, sr = sf.read(random.Random(seed).choice(files), dtype="float32", always_2d=True)
    if audio.shape[1] == 1:
        audio = np.repeat(audio, 2, axis=1)
    audio = to_sr(audio, sr)
    reps = int(np.ceil(seconds * SR / len(audio)))
    audio = np.tile(audio, (reps, 1))[: int(seconds * SR)]
    return audio / (np.abs(audio).max() + 1e-9) * 0.5


def to_sr(audio: np.ndarray, sr: int) -> np.ndarray:
    if sr == SR:
        return audio
    from math import gcd

    g = gcd(SR, sr)
    return resample_poly(audio, SR // g, sr // g, axis=0).astype(np.float32)


class Mixer:
    def __init__(self, seconds: float):
        self.n = int(seconds * SR) + SR
        self.voice = np.zeros(self.n)
        self.sfx = np.zeros(self.n)

    def _add(self, track, clip, at):
        s = int(at * SR)
        e = min(self.n, s + len(clip))
        if e > s:
            track[s:e] += clip[: e - s]

    def add_voice(self, clip, sr, at):
        self._add(self.voice, to_sr(clip, sr), at)

    def add_sfx(self, clip, at):
        self._add(self.sfx, clip, at)

    def voice_envelope(self, fps: int) -> np.ndarray:
        """Per-video-frame loudness 0..1 of the voice track (drives the owl's beak)."""
        hop = SR // fps
        frames = self.n // hop
        v = self.voice[: frames * hop].reshape(frames, hop)
        rms = np.sqrt((v**2).mean(axis=1))
        return np.clip(rms / (np.percentile(rms[rms > 1e-4], 90) + 1e-9 if (rms > 1e-4).any() else 1), 0, 1)

    def render(self, path: Path, music: np.ndarray | None, music_vol: float, sfx_vol: float):
        mix = np.zeros((self.n, 2))
        mix += self.voice[:, None]
        mix += sfx_vol * self.sfx[:, None]
        if music is not None:
            m = np.zeros((self.n, 2))
            m[: min(self.n, len(music))] = music[: self.n]
            # duck the music under the voice
            env = np.abs(self.voice)
            env = lfilter([0.002], [1, -0.998], env)
            duck = 1 - 0.55 * np.clip(env / 0.05, 0, 1)
            # fade out the last second
            fade = np.ones(self.n)
            fade[-SR:] = np.linspace(1, 0, SR)
            mix += music_vol / 0.25 * m * (duck * fade)[:, None]
        peak = np.abs(mix).max()
        if peak > 0.98:
            mix *= 0.98 / peak
        sf.write(path, mix.astype(np.float32), SR, subtype="FLOAT")
