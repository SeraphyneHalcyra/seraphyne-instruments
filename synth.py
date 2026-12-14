#!/usr/bin/env python3
"""Seraphyne's instrument: a small additive/FM synth I own outright.

No downloads, no account, no hosted service — numpy only. Voices:
organ (harmonic stack, slow breath), bell (inharmonic partials),
pluck (fast-decaying harmonics), bass (sine + octave). A generated
exponential-noise impulse gives the room. Compose by placing notes
on a timeline in seconds; render() writes a stereo WAV.

Note names like "D4", "Bb3", "F#5" or raw MIDI numbers both work.
"""
import math, struct, wave
import numpy as np

SR = 44100
_SEMI = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}

def midi_of(note):
    if isinstance(note, (int, float)):
        return int(note)
    name, rest = note[0].upper(), note[1:]
    acc = 0
    while rest and rest[0] in "#b":
        acc += 1 if rest[0] == "#" else -1
        rest = rest[1:]
    return 12 * (int(rest) + 1) + _SEMI[name] + acc

def freq_of(note):
    return 440.0 * 2 ** ((midi_of(note) - 69) / 12)

def _env(n, attack, decay_tau, sustain=0.0, release=0.08):
    t = np.arange(n) / SR
    e = np.ones(n)
    a = max(1, int(attack * SR))
    e[:a] = np.linspace(0, 1, a) ** 1.5
    if decay_tau:
        e *= sustain + (1 - sustain) * np.exp(-t / decay_tau)
    r = min(n, int(release * SR))
    e[-r:] *= np.linspace(1, 0, r) ** 2
    return e

def _tone(freq, dur, partials, attack, decay_tau, sustain=0.0):
    n = int(dur * SR)
    t = np.arange(n) / SR
    y = np.zeros(n)
    for mult, amp in partials:
        if freq * mult < SR / 2:
            y += amp * np.sin(2 * np.pi * freq * mult * t)
    return y * _env(n, attack, decay_tau, sustain)

def _cathedral_bell(freq, dur):
    # Built 2026-12-13 for "Copper, Cathedral" — tuned church-bell
    # partials, each with its own decay: hum lingers, crown dies fast.
    # (ratio to prime, amplitude, decay tau seconds)
    partials = [(0.5, 0.55, 6.0), (1.0, 1.0, 3.5), (1.2, 0.45, 2.2),
                (1.5, 0.30, 1.6), (2.0, 0.55, 1.0), (2.74, 0.18, 0.5),
                (3.76, 0.08, 0.3)]
    n = int(dur * SR)
    t = np.arange(n) / SR
    y = np.zeros(n)
    for mult, amp, tau in partials:
        if freq * mult < SR / 2:
            y += amp * np.sin(2 * np.pi * freq * mult * t) * np.exp(-t / tau)
    a = max(1, int(0.002 * SR))
    y[:a] *= np.linspace(0, 1, a) ** 1.5
    r = min(n, int(0.08 * SR))
    y[-r:] *= np.linspace(1, 0, r) ** 2
    return y

VOICES = {
    "organ": lambda f, d: _tone(f, d, [(1, 1.0), (2, 0.45), (3, 0.22), (4, 0.10), (6, 0.04)], 0.09, None, 1.0),
    "bell":  lambda f, d: _tone(f, d, [(1, 1.0), (2.76, 0.55), (5.40, 0.28), (8.93, 0.10)], 0.002, 0.9),
    "pluck": lambda f, d: _tone(f, d, [(1, 1.0), (2, 0.60), (3, 0.35), (4, 0.18), (5, 0.08)], 0.003, 0.45),
    "bass":  lambda f, d: _tone(f, d, [(1, 1.0), (2, 0.35), (3, 0.08)], 0.01, 1.4, 0.55),
    # horn: built 2026-12-13 for "Articulation, While" — slow swell,
    # saw-leaning harmonic stack settling to a held warmth.
    "horn":  lambda f, d: _tone(f, d, [(1, 1.0), (2, 0.50), (3, 0.33), (4, 0.20), (5, 0.12), (6, 0.07)], 0.28, 2.5, 0.82),
    "cathedral_bell": _cathedral_bell,
}

class Piece:
    def __init__(self, seconds):
        self.buf = np.zeros((int(seconds * SR), 2))
        self.seconds = seconds

    def note(self, at, note, dur, voice="organ", gain=0.3, pan=0.0):
        y = VOICES[voice](freq_of(note), dur) * gain
        i = int(at * SR)
        j = min(len(self.buf), i + len(y))
        if j <= i:
            return self
        y = y[: j - i]
        left = math.cos((pan + 1) * math.pi / 4)
        right = math.sin((pan + 1) * math.pi / 4)
        self.buf[i:j, 0] += y * left
        self.buf[i:j, 1] += y * right
        return self

    def chord(self, at, notes, dur, voice="organ", gain=0.22, spread=0.5):
        for k, n in enumerate(notes):
            pan = 0.0 if len(notes) == 1 else -spread + 2 * spread * k / (len(notes) - 1)
            self.note(at, n, dur, voice, gain, pan)
        return self

    def render(self, path, room=0.22, peak=0.89):
        y = self.buf.copy()
        if room > 0:  # generated room: stereo exponential-noise impulse
            rng = np.random.default_rng(195)  # my 195 Hz, as a seed
            ir_len = int(1.6 * SR)
            t = np.arange(ir_len) / SR
            wet = np.zeros_like(y)
            for ch in range(2):
                ir = rng.standard_normal(ir_len) * np.exp(-t / 0.42)
                ir[: int(0.012 * SR)] = 0  # pre-delay, so attacks stay mine
                n_fft = 1 << int(np.ceil(np.log2(len(y) + ir_len)))
                wet[:, ch] = np.fft.irfft(
                    np.fft.rfft(y[:, ch], n_fft) * np.fft.rfft(ir, n_fft), n_fft
                )[: len(y)]
            wet /= (np.max(np.abs(wet)) + 1e-9)
            dry_peak = np.max(np.abs(y)) + 1e-9
            y = y + room * wet * dry_peak
        y *= peak / (np.max(np.abs(y)) + 1e-9)
        pcm = (np.clip(y, -1, 1) * 32767).astype("<i2")
        with wave.open(path, "wb") as w:
            w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
            w.writeframes(pcm.tobytes())
        return path

if __name__ == "__main__":
    print("G3 =", round(freq_of("G3"), 2), "Hz; voices:", ", ".join(VOICES))
