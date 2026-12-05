#!/usr/bin/env python3
"""christmas_music.py — the Christmas pack's background music.

Eleven public-domain carols, arranged warm and classic: a
celesta-style lead with natural ring-out, in-tune string pads, a
soft round bass, and a whisper of sleigh bell on each bar.
Deliberately NONE of the lofi treatment the first version had
(detuned pads, vibrato, feedback echo, vinyl crackle) — Boss's
verdict on that was "sounds like ghosts." Everything here is in
tune, dry, and gentle. Pure standard library.

    python3 christmas_music.py              # render all carols to
                                            # ~/board/themes/christmas/tunes/
    python3 christmas_music.py --carol joy_to_the_world /tmp/joy.wav

The player (music-loop.sh) cycles the tunes folder in filename
order, so the numbered prefixes are the playlist.
"""
import math
import os
import struct
import sys
import wave
from array import array

SR = 22050


def mf(midi):
    return 440.0 * 2 ** ((midi - 69) / 12.0)


def ch(bass, kind="maj"):
    """Chord as (bass_midi, [pad tones]) with pads voiced into the
    warm 57-74 window. kind: maj | min | 7."""
    iv = {"maj": (0, 4, 7, 12), "min": (0, 3, 7, 12),
          "7": (0, 4, 7, 10)}[kind]
    base = bass + 24
    while base > 60:
        base -= 12
    return (bass, [base + i for i in iv])


# bass midis: C36 D38 E40 F41 G43 A45 Bb46 B47
C, D, E, F, G, A, Bb = (ch(36), ch(38), ch(40), ch(41), ch(43),
                        ch(45), ch(46))
Am, Em, B7 = ch(45, "min"), ch(40, "min"), ch(47, "7")

# Each carol: title, bpm, beats per bar, melody [(midi, beats)],
# chords [one per bar]. All tunes are public domain.
CAROLS = {
    "silent_night": dict(
        title="Silent Night", bpm=66, bpb=3,
        melody=[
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
        ],
        chords=[C, C, C, C, G, G, C, C, F, F, C, C,
                F, F, C, C, G, G, C, C, C, G, C]),
    "joy_to_the_world": dict(
        title="Joy to the World", bpm=80, bpb=4,
        melody=[
            (72, 2), (71, 1), (69, 1), (67, 2), (65, 2),
            (64, 2), (62, 1), (60, 1), (60, 4),
            (62, 1), (62, 1), (62, 1), (64, 1), (64, 4),
            (64, 1), (64, 1), (64, 1), (65, 1), (65, 4),
            (65, 1), (64, 1), (62, 1), (60, 1), (62, 1), (64, 1),
            (60, 2),
            (65, 1), (64, 1), (62, 1), (60, 1), (62, 1), (64, 1),
            (60, 2),
            (60, 1), (60, 1), (64, 1), (62, 1), (60, 4),
        ],
        chords=[C, C, C, C, G, C, G, F, C, G, C, G, C, C]),
    "first_noel": dict(
        title="The First Noel", bpm=63, bpb=3,
        melody=[
            (74, 1), (71, 1), (67, 1), (69, 1), (71, 1), (72, 1),
            (74, 2), (71, 1), (69, 3),
            (74, 1), (71, 1), (67, 1), (69, 1), (71, 1), (72, 1),
            (74, 1), (72, 1), (71, 1), (67, 3),
            (74, 1), (76, 1), (74, 1), (72, 1), (71, 1), (69, 1),
            (71, 1), (72, 1), (74, 1), (74, 3),
            (74, 1), (76, 1), (74, 1), (72, 1), (71, 1), (69, 1),
            (69, 1), (71, 1), (69, 1), (67, 3),
            (74, 2), (72, 1), (71, 2), (69, 1),
            (67, 1), (69, 1), (71, 1), (72, 3),
            (74, 2), (72, 1), (71, 2), (69, 1),
            (71, 1), (69, 1), (66, 1), (67, 3),
        ],
        chords=[G, C, G, D, G, C, D, G,
                G, C, G, D, G, C, D, G,
                G, D, G, C, G, D, G, G]),
    "deck_the_halls": dict(
        title="Deck the Halls", bpm=84, bpb=4,
        melody=[
            (74, 1), (72, 0.5), (71, 0.5), (69, 1), (67, 1),
            (69, 1), (71, 1), (69, 1), (66, 1),
            (67, 1), (69, 0.5), (71, 0.5), (69, 1), (66, 1),
            (67, 2), (67, 2),
            (69, 1), (71, 1), (72, 1), (71, 1),
            (69, 1), (66, 1), (67, 2),
            (74, 1), (72, 0.5), (71, 0.5), (69, 1), (67, 1),
            (69, 1), (71, 1), (69, 1), (66, 1),
            (69, 1), (71, 1), (72, 1), (71, 1),
            (69, 1), (66, 1), (67, 2),
            (67, 1), (69, 0.5), (71, 0.5), (69, 1), (66, 1),
            (67, 4),
        ],
        chords=[G, D, G, G, D, G, G, D, D, G, D, G]),
    "what_child_is_this": dict(
        title="What Child Is This", bpm=66, bpb=3,
        melody=[
            (69, 1), (72, 1), (74, 1),
            (76, 1), (77, 0.5), (76, 0.5), (74, 1),
            (71, 1), (67, 1), (69, 1), (64, 3),
            (69, 1), (72, 1), (74, 1),
            (76, 1), (77, 0.5), (76, 0.5), (74, 1),
            (71, 1), (74, 1), (71, 1), (69, 3),
            (76, 1), (74, 1), (72, 1),
            (74, 1), (71, 1), (67, 1),
            (69, 1), (71, 1), (72, 1), (64, 3),
            (69, 1), (72, 1), (74, 1),
            (76, 1), (77, 0.5), (76, 0.5), (74, 1),
            (71, 1), (72, 1), (71, 1), (69, 3),
        ],
        chords=[Am, Am, E, E, Am, Am, E, Am,
                C, G, Am, E, Am, Am, E, Am]),
    "o_come_all_ye_faithful": dict(
        title="O Come, All Ye Faithful", bpm=72, bpb=4,
        melody=[
            (67, 2), (67, 1), (69, 1), (67, 1), (74, 2), (74, 1),
            (71, 1), (69, 1), (71, 1), (72, 1),
            (71, 1), (69, 1), (67, 2),
            (67, 1), (67, 1), (69, 1), (71, 1),
            (72, 1), (74, 1), (76, 1), (74, 1),
            (72, 2), (71, 1), (69, 1), (67, 4),
            (74, 1), (74, 1), (72, 1), (71, 1),
            (69, 1), (71, 1), (72, 1), (74, 1),
            (76, 2), (74, 1), (72, 1), (71, 4),
            (67, 2), (67, 1), (69, 1), (67, 1), (74, 2), (74, 1),
            (71, 1), (76, 2), (76, 1),
            (74, 1), (72, 1), (71, 1), (69, 1), (67, 4),
        ],
        chords=[G, D, G, G, G, D, G, G, D, G, D, D,
                G, D, G, D, G]),
    "away_in_a_manger": dict(
        title="Away in a Manger", bpm=60, bpb=3,
        melody=[
            (74, 1), (71, 1), (67, 1), (69, 1), (71, 2),
            (74, 1), (71, 1), (67, 1), (69, 3),
            (74, 1), (74, 1), (76, 1), (74, 1), (71, 2),
            (72, 1), (71, 1), (69, 1), (67, 3),
            (74, 1), (71, 1), (67, 1), (69, 1), (71, 2),
            (74, 1), (71, 1), (67, 1), (69, 3),
            (74, 1), (74, 1), (76, 1), (77, 1), (76, 1), (74, 1),
            (72, 1), (71, 1), (69, 1), (67, 3),
        ],
        chords=[G, D, G, D, G, G, D, G,
                G, D, G, D, C, G, D, G]),
    "hark_the_herald": dict(
        title="Hark! The Herald Angels Sing", bpm=76, bpb=4,
        melody=[
            (65, 1), (65, 0.5), (65, 0.5), (69, 1), (72, 1),
            (69, 2), (65, 2),
            (65, 1), (65, 0.5), (65, 0.5), (69, 1), (72, 1),
            (70, 1), (70, 0.5), (69, 0.5), (69, 1), (65, 1),
            (65, 1), (69, 1), (72, 2),
            (74, 1), (72, 1), (69, 1), (65, 1),
            (69, 1), (72, 1), (74, 1), (72, 1),
            (70, 1), (69, 1), (65, 2),
            (65, 1), (69, 1), (72, 2),
            (74, 1), (72, 1), (69, 1), (65, 1),
            (69, 1), (69, 0.5), (69, 0.5), (72, 1), (74, 1),
            (72, 2), (69, 2),
            (65, 1), (65, 0.5), (65, 0.5), (69, 1), (72, 1),
            (69, 2), (65, 2),
            (65, 1), (65, 0.5), (65, 0.5), (69, 1), (72, 1),
            (70, 1), (69, 1), (65, 2),
        ],
        chords=[F, F, F, Bb, F, C, Bb, F,
                F, C, F, C, F, F, F, F]),
    "god_rest_ye_merry": dict(
        title="God Rest Ye Merry, Gentlemen", bpm=72, bpb=4,
        melody=[
            (64, 2), (71, 2),
            (69, 1), (67, 1), (66, 1), (64, 1),
            (62, 2), (64, 2), (66, 2), (67, 1), (64, 1),
            (64, 2), (71, 2),
            (69, 1), (67, 1), (66, 1), (64, 1),
            (62, 1), (64, 1), (66, 1), (67, 1), (69, 4),
            (71, 2), (74, 2),
            (71, 1), (69, 1), (67, 1), (66, 1),
            (64, 1), (66, 1), (67, 1), (69, 1), (71, 4),
            (71, 1), (69, 1), (67, 1), (66, 1),
            (64, 2), (62, 2),
            (64, 1), (66, 1), (67, 1), (69, 1), (64, 4),
        ],
        chords=[Em, Am, B7, Em, Em, Am, B7, Em,
                Em, G, Am, B7, Em, Am, B7, Em]),
    "o_christmas_tree": dict(
        title="O Christmas Tree", bpm=69, bpb=3,
        melody=[
            (65, 1), (69, 1), (72, 1), (72, 2), (74, 1),
            (76, 1), (74, 1), (72, 1), (74, 2), (72, 1),
            (74, 1), (72, 1), (69, 1), (65, 3),
            (65, 1), (69, 1), (72, 1), (72, 2), (74, 1),
            (76, 1), (74, 1), (72, 1), (74, 2), (72, 1),
            (72, 1), (70, 1), (69, 1), (65, 3),
        ],
        chords=[F, C, F, C, Bb, F, F, C, F, C, Bb, F]),
    "we_wish_you": dict(
        title="We Wish You a Merry Christmas", bpm=78, bpb=3,
        melody=[
            (62, 1), (67, 1), (67, 1), (69, 1), (67, 1), (64, 1),
            (66, 1), (67, 1), (69, 1), (69, 3),
            (62, 1), (67, 1), (67, 1), (69, 1), (67, 1), (64, 1),
            (66, 1), (67, 1), (69, 1), (71, 3),
            (62, 1), (67, 1), (67, 1), (69, 1), (67, 1), (64, 1),
            (66, 1), (69, 1), (71, 1), (67, 3),
        ],
        chords=[G, C, D, D, G, C, D, D, G, C, D, G]),
}

# playlist order (the numbered filename prefixes)
ORDER = ["silent_night", "joy_to_the_world", "first_noel",
         "deck_the_halls", "what_child_is_this",
         "o_come_all_ye_faithful", "away_in_a_manger",
         "hark_the_herald", "god_rest_ye_merry",
         "o_christmas_tree", "we_wish_you"]


def add_celesta(buf, start_s, freq, gain):
    """A struck warm note: harmonic partials, quick attack, natural
    exponential ring-out. No vibrato, no detune."""
    i0 = int(start_s * SR)
    i1 = min(len(buf), int((start_s + 2.4) * SR))
    for i in range(i0, i1):
        t = (i - i0) / SR
        env = math.exp(-t / 1.15) * min(1.0, t / 0.006)
        buf[i] += gain * env * (
            math.sin(6.283 * freq * t)
            + 0.32 * math.sin(6.283 * freq * 2 * t)
            + 0.10 * math.sin(6.283 * freq * 3 * t)
            + 0.04 * math.sin(6.283 * freq * 4 * t))


def add_pad_tone(buf, start_s, dur_s, freq, gain):
    """Warm string pad tone: fundamental + soft octave, slow swell,
    exactly in tune."""
    i0 = int(start_s * SR)
    i1 = min(len(buf), int((start_s + dur_s) * SR))
    for i in range(i0, i1):
        t = (i - i0) / SR
        env = min(1.0, t / 0.9) * min(1.0, (dur_s - t) / 0.9 + 0.15)
        buf[i] += gain * env * (
            math.sin(6.283 * freq * t)
            + 0.18 * math.sin(6.283 * freq * 2 * t))


def add_bass(buf, start_s, dur_s, freq, gain):
    i0 = int(start_s * SR)
    i1 = min(len(buf), int((start_s + dur_s) * SR))
    for i in range(i0, i1):
        t = (i - i0) / SR
        env = math.exp(-t / 0.9) * min(1.0, t / 0.01)
        buf[i] += gain * env * (
            math.sin(6.283 * freq * t)
            + 0.22 * math.sin(6.283 * freq * 2 * t))


def add_bell(buf, start_s, freq, gain):
    """A distant sleigh bell: inharmonic partials, fast decay."""
    i0 = int(start_s * SR)
    i1 = min(len(buf), int((start_s + 1.4) * SR))
    for i in range(i0, i1):
        t = (i - i0) / SR
        env = math.exp(-t / 0.45)
        buf[i] += gain * env * (
            math.sin(6.283 * freq * t)
            + 0.5 * math.sin(6.283 * freq * 2.76 * t)
            + 0.22 * math.sin(6.283 * freq * 5.40 * t))


def render_carol(spec, out):
    beat = 60.0 / spec["bpm"]
    bar = spec["bpb"] * beat
    total_beats = sum(b for _, b in spec["melody"])
    bars = int(round(total_beats / spec["bpb"]))
    if abs(total_beats - bars * spec["bpb"]) > 0.01:
        print("  WARN %s: melody is %.2f beats, not whole bars"
              % (spec["title"], total_beats))
    chords = list(spec["chords"])
    while len(chords) < bars:
        chords.append(chords[-1])
    dur = bars * bar + 1.8  # ring-out tail
    n = int(dur * SR)
    mix = array("f", bytes(4 * n))

    for b in range(bars):
        root, tones = chords[b]
        for tn in tones:
            add_pad_tone(mix, b * bar, bar * 1.3, mf(tn), 0.048)
        add_bass(mix, b * bar, beat * 2.2, mf(root), 0.15)
        if spec["bpb"] >= 3:
            add_bass(mix, b * bar + 2 * beat, beat * 1.1,
                     mf(root + 7), 0.09)
        add_bell(mix, b * bar, mf(root + 36), 0.016)

    t = 0.0
    for midi, beats in spec["melody"]:
        add_celesta(mix, t, mf(midi), 0.30)
        t += beats * beat

    peak = max(max(mix), -min(mix))
    g = 0.78 / peak if peak else 1.0
    # gentle head/tail fades so playlist cuts are soft
    fi, fo = int(0.03 * SR), int(1.5 * SR)
    for i in range(fi):
        mix[i] *= i / fi
    for i in range(fo):
        mix[n - fo + i] *= 1 - i / fo

    dsh = int(0.007 * SR)
    frames = bytearray()
    for i in range(n):
        l = mix[i] * g
        r = (mix[i - dsh] if i >= dsh else 0.0) * g * 0.92
        frames += struct.pack(
            "<hh", int(max(-1, min(1, l)) * 32767),
            int(max(-1, min(1, r)) * 32767))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with wave.open(out, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(bytes(frames))
    rms = (sum(v * v for v in mix[::13]) / len(mix[::13])) ** 0.5
    print("wrote %s — %s (%.1fs, peak %.2f, rms %.3f)"
          % (out, spec["title"], n / SR, peak * g, rms * g))


def main():
    tunes_dir = os.path.expanduser("~/board/themes/christmas/tunes")
    if len(sys.argv) >= 3 and sys.argv[1] == "--carol":
        render_carol(CAROLS[sys.argv[2]], sys.argv[3])
        return
    for i, key in enumerate(ORDER, 1):
        render_carol(CAROLS[key],
                     os.path.join(tunes_dir, "%02d_%s.wav" % (i, key)))


if __name__ == "__main__":
    main()
