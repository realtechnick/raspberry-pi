#!/usr/bin/env python3
"""lofi_christmas.py — synthesize the Christmas pack's background loop.

"Silent Night" (Franz Gruber, 1818 — public domain), arranged as a
warm lofi loop: detuned pads, a soft vibrato lead through a feedback
delay, sub bass, a brushed noise tick, and vinyl crackle throughout.
Pure standard library; renders a seamless-looping stereo WAV.

    python3 lofi_christmas.py [out.wav]

Default out: ~/board/themes/christmas/lofi_loop.wav
The loop is one full verse (23 bars of 3/4 at 72 BPM, ~57 s); the
last 1.2 s are crossfaded into the head so pw-play can loop it
without a click. Bake level is modest (peak ~0.8 pre-normalize,
RMS low) — it is meant to sit UNDER the room, and the PipeWire sink
volume governs how loud the panel actually gets.
"""
import math
import os
import random
import struct
import sys
import wave
from array import array

SR = 22050
BPM = 72.0
BEAT = 60.0 / BPM            # seconds per quarter
BAR = 3 * BEAT               # 3/4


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


def add_tone(buf, start_s, dur_s, freq, gain, attack=0.02, curve=1.0,
             detune=0.0, vibrato=0.0, harm=0.0):
    i0 = int(start_s * SR)
    i1 = min(len(buf), int((start_s + dur_s) * SR))
    if i0 >= i1:
        return
    f = freq * (1 + detune)
    ph = random.random() * 6.283
    for i in range(i0, i1):
        t = (i - i0) / SR
        env = min(1.0, t / attack) * (1 - (t / dur_s) ** 2 * 0.35)
        vib = 1 + vibrato * math.sin(6.283 * 5.0 * t) if vibrato else 1.0
        v = math.sin(6.283 * f * vib * t + ph)
        if harm:
            v += harm * math.sin(6.283 * f * 2 * vib * t + ph)
        buf[i] += gain * env * v


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser(
        "~/board/themes/christmas/lofi_loop.wav")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    mix = array("f", bytes(4 * N))
    rng = random.Random(1225)

    # pads: one chord per bar, tones bleed into the next bar
    for b, (root, tones) in enumerate(CHORDS):
        for tn in tones:
            add_tone(mix, b * BAR, BAR * 1.35, mf(tn), 0.045,
                     attack=0.45, detune=rng.uniform(-0.0015, 0.0015),
                     harm=0.25)
        # bass: root on 1, fifth on 3
        add_tone(mix, b * BAR, BEAT * 1.8, mf(root - 12), 0.14,
                 attack=0.03)
        add_tone(mix, b * BAR + 2 * BEAT, BEAT * 0.9,
                 mf(root - 12 + 7), 0.08, attack=0.03)
        # soft kick on 1 and 3
        for kb in (0, 2):
            i0 = int((b * BAR + kb * BEAT) * SR)
            for j in range(int(0.16 * SR)):
                tt = j / SR
                f = 120 - 700 * tt
                mix[i0 + j] += 0.20 * math.sin(6.283 * f * tt) * \
                    math.exp(-tt * 22)
        # brush tick on 2
        i0 = int((b * BAR + BEAT) * SR)
        for j in range(int(0.07 * SR)):
            mix[i0 + j] += 0.018 * (rng.random() * 2 - 1) * \
                (1 - j / (0.07 * SR))

    # lead melody on its own bus, through a feedback delay
    lead = array("f", bytes(4 * N))
    t = 0.0
    for midi, beats in MELODY:
        add_tone(lead, t, beats * BEAT * 1.15, mf(midi), 0.20,
                 attack=0.04, vibrato=0.0035, harm=0.18)
        t += beats * BEAT
    dly = int(0.28 * SR)
    for i in range(N):
        v = lead[i]
        if i >= dly:
            v += 0.32 * lead[i - dly]
            lead[i] = v
        mix[i] += v

    # vinyl crackle + brown-noise floor
    brown = 0.0
    for i in range(N):
        brown = 0.98 * brown + 0.02 * (rng.random() * 2 - 1)
        mix[i] += brown * 0.35
        if rng.random() < 0.00035:
            amp = rng.uniform(0.02, 0.09) * rng.choice([-1, 1])
            for j in range(min(90, N - i)):
                mix[i + j] += amp * (1 - j / 90)

    # warmth: one-pole lowpass; gentle soft clip
    a = 0.22
    y = 0.0
    peak = 0.0
    for i in range(N):
        y += a * (mix[i] - y)
        mix[i] = math.tanh(y * 1.15)
        peak = max(peak, abs(mix[i]))
    g = 0.82 / peak if peak else 1.0

    # seamless loop: crossfade the last 1.2 s (pad bleed + delay
    # tail) into the head, then drop it — the file ends where the
    # head began, so looping is click-free
    xf = int(1.2 * SR)
    for i in range(xf):
        wgt = i / xf
        mix[i] = mix[i] * wgt + mix[N - xf + i] * (1 - wgt)
    n_out = N - xf

    # stereo: right channel = slight delay + softer (cheap width)
    dsh = int(0.011 * SR)
    frames = bytearray()
    for i in range(n_out):
        l = mix[i] * g
        r = (mix[i - dsh] if i >= dsh else 0.0) * g * 0.9
        frames += struct.pack(
            "<hh", int(max(-1, min(1, l)) * 32767),
            int(max(-1, min(1, r)) * 32767))
    with wave.open(out, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(bytes(frames))
    print("wrote %s (%.1fs loop, peak %.2f)" % (out, n_out / SR, peak))


if __name__ == "__main__":
    main()
