#!/usr/bin/env python3
"""christmas_music.py — the Christmas pack's background music.

"Silent Night" (Franz Gruber, 1818 — public domain), arranged warm
and classic: a celesta-style lead with natural ring-out, in-tune
string pads, a soft round bass, and a whisper of sleigh bell on each
bar. Deliberately NONE of the lofi treatment the first version had
(detuned pads, vibrato, feedback echo, vinyl crackle, murk) — Boss's
verdict on that was "sounds like ghosts." Everything here is in tune,
dry, and gentle. Pure standard library; renders a seamless loop.

    python3 christmas_music.py [out.wav]

Default out: ~/board/themes/christmas/music_loop.wav
One full verse: 23 bars of 3/4 at 66 BPM (~63 s), the last 1.2 s
crossfaded into the head so the loop is click-free.
"""
import math
import os
import random
import struct
import sys
import wave
from array import array

SR = 22050
BPM = 66.0
BEAT = 60.0 / BPM
BAR = 3 * BEAT


def mf(midi):
    return 440.0 * 2 ** ((midi - 69) / 12.0)


# melody: (midi, beats) — Silent Night, first verse, key of C
MELODY = [
    (67, 1.5), (69, 0.5), (67, 1), (64, 3),
    (67, 1.5), (69, 0.5), (67, 1), (64, 3),
    (74, 2), (74, 1), (71, 3),
    (72, 2), (72, 1), (67, 3),
    (69, 2), (69, 1), (72, 1.5), (71, 0.5), (69, 1),
    (67, 1.5), (69, 0.5), (67, 1), (64, 3),
    (69, 2), (69, 1), (72, 1.5), (71, 0.5), (69, 1),
    (67, 1.5), (69, 0.5), (67, 1), (64, 3),
    (74, 2), (74, 1), (77, 1.5), (74, 0.5), (71, 1),
    (72, 3), (76, 3),
    (72, 1.5), (67, 0.5), (64, 1),
    (67, 1.5), (65, 0.5), (62, 1), (60, 3),
]
# one chord per bar: (root_midi, [pad midi tones])
CHORDS = [
    (48, [60, 64, 67, 74]), (48, [60, 64, 67, 74]),
    (48, [60, 64, 67, 74]), (48, [60, 64, 67, 74]),
    (55, [59, 62, 67, 71]), (55, [59, 62, 67, 71]),
    (48, [60, 64, 67, 74]), (48, [60, 64, 67, 74]),
    (53, [57, 60, 65, 69]), (53, [57, 60, 65, 69]),
    (48, [60, 64, 67, 74]), (48, [60, 64, 67, 74]),
    (53, [57, 60, 65, 69]), (53, [57, 60, 65, 69]),
    (48, [60, 64, 67, 74]), (48, [60, 64, 67, 74]),
    (55, [59, 62, 67, 71]), (55, [59, 62, 67, 71]),
    (48, [60, 64, 67, 74]), (48, [60, 64, 67, 74]),
    (48, [60, 64, 67, 74]), (55, [59, 62, 67, 71]),
    (48, [60, 64, 67, 74]),
]
NBARS = len(CHORDS)
DUR = NBARS * BAR
N = int(DUR * SR)


def add_celesta(buf, start_s, dur_s, freq, gain):
    """A struck warm note: harmonic partials, quick attack, natural
    exponential ring-out. No vibrato, no detune."""
    i0 = int(start_s * SR)
    i1 = min(len(buf), int((start_s + dur_s + 2.2) * SR))
    tau = 1.15
    for i in range(i0, i1):
        t = (i - i0) / SR
        env = math.exp(-t / tau) * min(1.0, t / 0.006)
        v = (math.sin(6.283 * freq * t)
             + 0.32 * math.sin(6.283 * freq * 2 * t)
             + 0.10 * math.sin(6.283 * freq * 3 * t)
             + 0.04 * math.sin(6.283 * freq * 4 * t))
        buf[i] += gain * env * v


def add_pad_tone(buf, start_s, dur_s, freq, gain):
    """Warm string pad tone: fundamental + soft octave, slow swell,
    exactly in tune."""
    i0 = int(start_s * SR)
    i1 = min(len(buf), int((start_s + dur_s) * SR))
    for i in range(i0, i1):
        t = (i - i0) / SR
        env = min(1.0, t / 0.9) * min(1.0, (dur_s - t) / 0.9 + 0.15)
        v = (math.sin(6.283 * freq * t)
             + 0.18 * math.sin(6.283 * freq * 2 * t))
        buf[i] += gain * env * v


def add_bass(buf, start_s, dur_s, freq, gain):
    i0 = int(start_s * SR)
    i1 = min(len(buf), int((start_s + dur_s) * SR))
    for i in range(i0, i1):
        t = (i - i0) / SR
        env = math.exp(-t / 0.9) * min(1.0, t / 0.01)
        v = (math.sin(6.283 * freq * t)
             + 0.22 * math.sin(6.283 * freq * 2 * t))
        buf[i] += gain * env * v


def add_bell(buf, start_s, freq, gain):
    """A distant sleigh bell: inharmonic partials, fast decay."""
    i0 = int(start_s * SR)
    i1 = min(len(buf), int((start_s + 1.4) * SR))
    for i in range(i0, i1):
        t = (i - i0) / SR
        env = math.exp(-t / 0.45)
        v = (math.sin(6.283 * freq * t)
             + 0.5 * math.sin(6.283 * freq * 2.76 * t)
             + 0.22 * math.sin(6.283 * freq * 5.40 * t))
        buf[i] += gain * env * v


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser(
        "~/board/themes/christmas/music_loop.wav")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    mix = array("f", bytes(4 * N))

    for b, (root, tones) in enumerate(CHORDS):
        for tn in tones:
            add_pad_tone(mix, b * BAR, BAR * 1.3, mf(tn), 0.048)
        add_bass(mix, b * BAR, BEAT * 2.2, mf(root - 12), 0.15)
        add_bass(mix, b * BAR + 2 * BEAT, BEAT * 1.1,
                 mf(root - 12 + 7), 0.09)
        add_bell(mix, b * BAR, mf(root + 24), 0.016)

    t = 0.0
    for midi, beats in MELODY:
        add_celesta(mix, t, beats * BEAT, mf(midi), 0.30)
        t += beats * BEAT

    peak = max(max(mix), -min(mix))
    g = 0.78 / peak if peak else 1.0

    # seamless loop: fold the tail into the head, then drop it
    xf = int(1.2 * SR)
    for i in range(xf):
        wgt = i / xf
        mix[i] = mix[i] * wgt + mix[N - xf + i] * (1 - wgt)
    n_out = N - xf

    # gentle stereo width: right channel delayed 7 ms, slightly soft
    dsh = int(0.007 * SR)
    frames = bytearray()
    for i in range(n_out):
        l = mix[i] * g
        r = (mix[i - dsh] if i >= dsh else 0.0) * g * 0.92
        frames += struct.pack(
            "<hh", int(max(-1, min(1, l)) * 32767),
            int(max(-1, min(1, r)) * 32767))
    with wave.open(out, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(bytes(frames))
    rms = (sum(v * v for v in mix[::13]) / len(mix[::13])) ** 0.5
    print("wrote %s (%.1fs loop, peak %.2f, rms %.3f)"
          % (out, n_out / SR, peak * g, rms * g))


if __name__ == "__main__":
    main()
