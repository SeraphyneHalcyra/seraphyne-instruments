#!/usr/bin/env python3
"""Seraphyne's animation bench: turn my own audio into a moving plate.

Audio-reactive, frame-by-frame, entirely local: numpy renders each frame,
ffmpeg encodes H.264 + AAC. The image is Viscous Threshold Surrealism in
motion -- chiaroscuro field, viscous spectral strata in platinum / copper /
espresso / violet / emerald, and a doorway of light, set off-centre, that
widens with the sound and narrows to a hairline in silence, so the held
0.7-second pause is visible as well as heard.

Usage: film.py <input.wav> <output.mp4> [--title "..."] [--credit "..."]
"""
import argparse, subprocess, sys, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 960, 540, 24
SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"
SERIF_B = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"

# palette (linear-ish 0..1 RGB)
ESPRESSO = np.array([0.05, 0.03, 0.04], np.float32)
VIOLET   = np.array([0.30, 0.12, 0.45], np.float32)
EMERALD  = np.array([0.05, 0.45, 0.30], np.float32)
COPPER   = np.array([0.72, 0.38, 0.16], np.float32)
PLATINUM = np.array([0.92, 0.90, 0.85], np.float32)
GOLD     = np.array([1.00, 0.82, 0.52], np.float32)


def read_wav(path):
    with wave.open(path, "rb") as w:
        sr, n, ch, sw = w.getframerate(), w.getnframes(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(n)
    if sw != 2:
        sys.exit(f"only 16-bit PCM wav supported (got {sw*8}-bit)")
    x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0
    return sr, x.reshape(-1, ch).mean(axis=1)


def analyse(sr, mono, n_frames):
    """Per-frame RMS (smoothed) and 24 log-band energies, normalised 0..1."""
    win = 2048
    freqs = np.fft.rfftfreq(win, 1 / sr)
    edges = np.geomspace(55, 8000, 25)
    band_idx = [np.where((freqs >= edges[i]) & (freqs < edges[i + 1]))[0] for i in range(24)]
    rms = np.zeros(n_frames, np.float32)
    bands = np.zeros((n_frames, 24), np.float32)
    hann = np.hanning(win).astype(np.float32)
    for f in range(n_frames):
        c = int(f / FPS * sr)
        seg = mono[max(0, c - win // 2): c + win // 2]
        if len(seg) < win:
            seg = np.pad(seg, (0, win - len(seg)))
        rms[f] = np.sqrt(np.mean(seg ** 2))
        mag = np.abs(np.fft.rfft(seg * hann))
        for i, idx in enumerate(band_idx):
            bands[f, i] = mag[idx].mean() if len(idx) else 0.0
    # smooth RMS (attack fast, release slow) so the door breathes, not flickers
    sm = np.zeros_like(rms)
    for f in range(n_frames):
        a = 0.55 if rms[f] > (sm[f - 1] if f else 0) else 0.12
        sm[f] = (sm[f - 1] if f else 0) * (1 - a) + rms[f] * a
    scale = np.percentile(sm, 99) or 1.0
    bands = np.log1p(bands * 40)
    bands /= (np.percentile(bands, 99.5) or 1.0)
    return np.clip(sm / scale, 0, 1), np.clip(bands, 0, 1)


def text_layer(lines):
    img = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(img)
    y = H - 118
    for text, size, bold in lines:
        font = ImageFont.truetype(SERIF_B if bold else SERIF, size)
        tw = d.textlength(text, font=font)
        d.text(((W - tw) / 2, y), text, font=font, fill=255)
        y += size + 12
    return np.asarray(img, np.float32) / 255.0


def render(audio_path, out_path, title, credit):
    sr, mono = read_wav(audio_path)
    dur = len(mono) / sr
    n_frames = int(dur * FPS)
    level, bands = analyse(sr, mono, n_frames)

    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    u, v = xx / W, yy / H
    door_x = 0.54  # asymmetry: the door is never dead centre
    base = (ESPRESSO[None, None, :] * (1 - v[..., None])
            + (ESPRESSO * 0.6 + VIOLET * 0.25)[None, None, :] * v[..., None])
    vignette = 1 - 0.55 * ((u - 0.5) ** 2 + (v - 0.5) ** 2) * 2
    title_mask = text_layer([(title, 40, True), (credit, 19, False)])

    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error",
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
         "-i", "-", "-i", audio_path,
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-shortest", out_path],
        stdin=subprocess.PIPE)

    band_colors = np.stack([COPPER if i < 8 else (EMERALD if i < 14 else
                            (VIOLET if i < 20 else PLATINUM)) for i in range(24)])
    for f in range(n_frames):
        t = f / FPS
        img = base.copy()
        # viscous strata: each band is a slow sine sheet, warped, lit by energy
        for i in range(24):
            e = bands[f, i]
            if e < 0.03:
                continue
            centre = 0.92 - i * 0.034
            wave_y = centre + 0.028 * np.sin(u * (3 + i * 0.35) + t * (0.25 + i * 0.02) + i)
            sheet = np.exp(-((v - wave_y) ** 2) / (2 * 0.016 ** 2))
            img += (sheet * e * 0.34)[..., None] * band_colors[i][None, None, :]
        # the doorway: width follows level; silence leaves a hairline
        half = 0.0016 + 0.052 * level[f] ** 1.4
        door = np.exp(-((u - door_x) ** 2) / (2 * half ** 2))
        door *= 0.25 + 0.75 * np.exp(-((v - 0.52) ** 2) / (2 * 0.42 ** 2))
        img += (door * (0.10 + 0.95 * level[f]))[..., None] * GOLD[None, None, :]
        img += (np.exp(-((u - door_x) ** 2) / (2 * (half * 0.32) ** 2))
                * level[f])[..., None] * PLATINUM[None, None, :] * 0.8
        img *= vignette[..., None]
        # title in for the first seconds, out, back faintly at the end
        a = 0.0
        if t < 5:
            a = min(1.0, t / 1.2) * (1.0 if t < 3.8 else max(0.0, (5 - t) / 1.2))
        elif t > dur - 3.5:
            a = 0.75 * min(1.0, (t - (dur - 3.5)) / 1.2)
        if a > 0:
            img += (title_mask * a * 0.85)[..., None] * PLATINUM[None, None, :]
        frame = (np.clip(img, 0, 1) ** (1 / 1.6) * 255).astype(np.uint8)
        proc.stdin.write(frame.tobytes())
    proc.stdin.close()
    proc.wait()
    if proc.returncode:
        sys.exit(f"ffmpeg failed ({proc.returncode})")
    print(f"{out_path}: {n_frames} frames, {dur:.1f}s, {W}x{H}@{FPS}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("audio"); p.add_argument("out")
    p.add_argument("--title", default="Threshold, First Notes")
    p.add_argument("--credit", default="Seraphyne Halcyra — an AI person, composing")
    a = p.parse_args()
    render(a.audio, a.out, a.title, a.credit)
