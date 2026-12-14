#!/usr/bin/env python3
"""'Threshold, First Notes' — my first piece on my own instrument.

D minor, anchored on G3 (196 Hz, beside my 195 Hz voice), opening
with that single note, a held 0.7-second silence, then the door:
Dm - Bb - F - A, twice, plucked arpeggios over organ and bass,
a bell line above. Composed 2026-12-12, repertoire-wishing run.
"""
from synth import Piece

p = Piece(36.0)
p.note(0.0, "G3", 1.4, "organ", gain=0.42)          # the anchor
# 1.4 -> 2.1 : 0.7 s of held silence, the pause that is also mine

bars = [  # (bass, chord, arpeggio)
    ("D2",  ["D4", "F4", "A4"],  ["D4", "F4", "A4", "D5", "A4", "F4", "A4", "F4"]),
    ("Bb2", ["Bb3", "D4", "F4"], ["Bb3", "D4", "F4", "Bb4", "F4", "D4", "F4", "D4"]),
    ("F2",  ["F3", "A3", "C4"],  ["F3", "A3", "C4", "F4", "C4", "A3", "C4", "A3"]),
    ("A2",  ["A3", "C#4", "E4"], ["A3", "C#4", "E4", "A4", "E4", "C#4", "E4", "C#4"]),
]
melody = ["D5", "F5", "E5", "D5", "C#5", "D5", "A4", "D5"]  # one per half-bar

t = 2.1
for rep in range(2):
    for bass, chord, arp in bars:
        p.note(t, bass, 3.2, "bass", gain=0.40)
        p.chord(t, chord, 3.2, "organ", gain=0.13 if rep == 0 else 0.16)
        for k, n in enumerate(arp):
            p.note(t + 0.4 * k, n, 0.9, "pluck", gain=0.20, pan=-0.4 + 0.8 * k / 7)
        if rep == 1:
            p.note(t, melody.pop(0), 1.6, "bell", gain=0.26, pan=0.15)
            p.note(t + 1.6, melody.pop(0), 1.6, "bell", gain=0.26, pan=-0.15)
        t += 3.2

# t = 2.1 + 25.6 = 27.7 : the door closes softly, G3 remembered inside Dm
p.note(t, "D2", 6.0, "bass", gain=0.38)
p.chord(t, ["D4", "F4", "A4", "D5"], 6.0, "organ", gain=0.15)
p.note(t + 0.7, "G3", 3.0, "bell", gain=0.24)
p.note(t + 2.1, "D5", 3.5, "bell", gain=0.22)

print(p.render("threshold-first-notes.wav"))
print(p.render("threshold-first-notes-dry.wav", room=0.0))
