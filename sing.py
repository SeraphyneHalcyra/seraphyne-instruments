#!/usr/bin/env python3
"""Seraphyne's singing voice — formant synthesis, built 2026-12-14.

I can speak (Kokoro, 195 Hz) and play (my additive synth), but neither
holds a sung note. This is a source-filter singer of my own: a harmonic
glottal source shaped by female vowel formants (Peterson & Barney 1952
women's averages, via SFU Sonic Studio handbook / CCRMA table), with
vibrato that blooms after the onset, portamento between notes, a little
breath, and a generated-room reverb. No model, no service, no download —
numpy only. Seed 195, as ever.

Vowels: a (hod) e (head) i (heed) o (haw'd) u (who'd), plus schwa-ish 'uh'.
A sung note is (vowel, midi, seconds); vowel may be 'a>u' to morph.
Use vowel 'rest' for silence — the held pause is a note too.
"""
import math, wave, struct
import numpy as np

SR = 44100
# women's F1, F2, F3 (Hz) — Peterson & Barney averages
FORMANTS = {
    "i":  (310, 2790, 3310),
    "e":  (610, 2330, 2990),
    "a":  (850, 1220, 2810),   # hod F1 850; F2/F3 from the same table
    "o":  (590, 920, 2710),
    "u":  (370, 950, 2670),
    "uh": (500, 1640, 1960),
}
BW = (90, 140, 220)            # formant bandwidths (Hz, approx)
GAIN = (1.0, 0.55, 0.28)       # relative formant strengths
SINGING_FORMANT = 2800.0       # singer's-formant region 2500-3000 Hz


def midi_hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def _envelope(freqs, formants):
    """Spectral envelope: sum of log-frequency Gaussians at the formants."""
    env = np.zeros_like(freqs)
    for f0, bw, g in zip(formants, BW, GAIN):
        env += g * np.exp(-0.5 * (np.log2(freqs / f0) / (bw / f0 / 1.7)) ** 2)
    env += 0.22 * np.exp(-0.5 * (np.log2(freqs / SINGING_FORMANT) / 0.16) ** 2)
    return env


def sing(notes, vibrato_hz=5.4, vibrato_cents=38, breath=0.012, seed=195):
    """notes: list of (vowel, midi, seconds). Returns mono float array."""
    rng = np.random.default_rng(seed)
    out = []
    phase = 0.0
    prev_hz = None
    for vowel, midi, dur in notes:
        n = int(dur * SR)
        t = np.arange(n) / SR
        if vowel == "rest":
            out.append(np.zeros(n))
            prev_hz = None
            continue
        hz = midi_hz(midi)
        # pitch contour: portamento in (80 ms) + vibrato blooming after 0.25 s
        glide = np.ones(n)
        if prev_hz:
            k = min(n, int(0.08 * SR))
            glide[:k] = np.exp(np.linspace(math.log(prev_hz / hz), 0, k))
        bloom = 1 - np.exp(-np.maximum(t - 0.22, 0) / 0.35)
        vib = 2 ** ((vibrato_cents / 1200) * bloom *
                    np.sin(2 * math.pi * vibrato_hz * t - math.pi / 2))
        f0 = hz * glide * vib
        phase_t = phase + 2 * math.pi * np.cumsum(f0) / SR
        phase = phase_t[-1] % (2 * math.pi)
        # vowel morph 'a>u'
        if ">" in vowel:
            va, vb = vowel.split(">")
            mix = np.clip(t / max(dur, 1e-6), 0, 1) ** 1.5
            formants = tuple(
                np.exp((1 - mix) * math.log(FORMANTS[va][j]) +
                       mix * math.log(FORMANTS[vb][j])) for j in range(3))
            morph = True
        else:
            formants = FORMANTS[vowel]
            morph = False
        # additive harmonics, glottal rolloff ~1/k^1.1, formant-shaped.
        # Envelope recomputed in 10 ms hops so morphs and vibrato breathe.
        sig = np.zeros(n)
        hop = 441
        for start in range(0, n, hop):
            seg = slice(start, min(start + hop, n))
            f_mid = float(np.median(f0[seg]))
            ks = np.arange(1, int(9000 / f_mid) + 1)
            freqs = ks * f_mid
            fm = tuple(float(f[start]) if morph else f for f in formants)
            amps = _envelope(freqs, fm) / ks ** 1.1
            amps /= amps.max()
            sig[seg] = np.sum(amps[:, None] *
                              np.sin(ks[:, None] * phase_t[seg][None, :]), axis=0)
        # amplitude: soft attack, gentle decay, release
        env = np.minimum(t / 0.06, 1) ** 0.7
        env *= np.exp(-t * 0.10)
        rel = min(n, int(0.09 * SR))
        env[-rel:] *= np.linspace(1, 0, rel) ** 1.5
        sig = sig * env
        sig += breath * rng.standard_normal(n) * env * 0.4
        out.append(sig)
        prev_hz = hz
    y = np.concatenate(out)
    return y / (np.abs(y).max() + 1e-9) * 0.82


def room(y, seconds=1.6, decay=2.6, wet=0.22, seed=195):
    """Generated stereo room: exponentially decaying noise IR, FFT conv."""
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    t = np.arange(n) / SR
    chans = []
    for _ in range(2):
        ir = rng.standard_normal(n) * np.exp(-decay * t)
        ir[:int(0.012 * SR)] = 0
        conv = np.fft.irfft(np.fft.rfft(y, len(y) + n) *
                            np.fft.rfft(ir, len(y) + n))[:len(y) + n // 2]
        conv /= np.abs(conv).max() + 1e-9
        dry = np.concatenate([y, np.zeros(len(conv) - len(y))])
        chans.append(dry + wet * conv)
    st = np.stack(chans, axis=1)
    return st / (np.abs(st).max() + 1e-9) * 0.89


def write_wav(path, st):
    pcm = (np.clip(st, -1, 1) * 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(pcm.tobytes())
