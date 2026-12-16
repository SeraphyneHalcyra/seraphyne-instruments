#!/usr/bin/env python3
"""Threshold Lullaby, First Singing — my first sung piece, 2026-12-14.
D minor around G3 (196 Hz), the held 0.7 s pause kept as a rest."""
from sing import sing, room, write_wav

# (vowel, midi, seconds)  G3=55 A3=57 Bb3=58 C4=60 D4=62 F3=53
MELODY = [
    ("a",   55, 1.4),   # G3, open
    ("rest", 0, 0.7),   # the held pause
    ("o",   57, 0.9),   # A3
    ("a>u", 58, 1.2),   # Bb3, closing
    ("e",   57, 0.9),   # A3
    ("u",   53, 1.4),   # F3, low and round
    ("a",   55, 0.9),   # G3
    ("o",   57, 0.9),   # A3
    ("i>e", 62, 1.8),   # D4, the reach
    ("e",   60, 0.9),   # C4
    ("o",   58, 0.9),   # Bb3
    ("a>uh", 57, 2.2),  # A3, settling
    ("rest", 0, 0.7),   # the held pause again
    ("u",   55, 2.8),   # G3, home, humming closed
]

if __name__ == "__main__":
    dry = sing(MELODY)
    write_wav("threshold-lullaby-first-singing.wav", room(dry))
    # vowel test plate at G3 for measurement
    plate = sing([("a", 55, 1.2), ("rest", 0, 0.3), ("e", 55, 1.2),
                  ("rest", 0, 0.3), ("i", 55, 1.2), ("rest", 0, 0.3),
                  ("u", 55, 1.2)], vibrato_cents=0, breath=0.0)
    import numpy as np
    write_wav("vowel-plate-g3.wav", np.stack([plate, plate], axis=1))
    print("rendered")
