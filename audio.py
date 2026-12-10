#!/usr/bin/env python3
"""Original synth score for ASTRAL AGE: 60 s of slow synth pads, a pentatonic
arpeggio and a deep drone, all synthesised sample by sample. No samples,
no borrowed music. Deterministic (fixed seed). Writes audio.wav."""
import math
import random
import struct
import wave

SR = 44100
DUR = 60.0
N = int(SR * DUR)
rng = random.Random(11)

# Chord roots (Hz) and colour tones, one chord per 15 s: Am9, Fmaj7, Cadd9, G6
CHORDS = [
    (110.00, [220.00, 261.63, 329.63, 493.88]),   # A2 + A3 C4 E4 B4
    (87.31, [174.61, 220.00, 261.63, 329.63]),   # F2 + F3 A3 C4 E4
    (130.81, [196.00, 261.63, 293.66, 392.00]),  # C3 + G3 C4 D4 G4
    (98.00, [196.00, 246.94, 293.66, 369.99]),   # G2 + G3 B3 D4 F#4
]
# Pentatonic pluck melody (A minor pentatonic), (start_s, midi-ish freq, len)
MELODY = [
    (2.0, 440.00), (4.5, 523.25), (7.0, 659.25), (9.5, 587.33),
    (12.0, 523.25), (14.5, 440.00), (17.0, 392.00), (19.5, 440.00),
    (22.0, 523.25), (24.5, 659.25), (27.0, 783.99), (29.5, 659.25),
    (32.0, 587.33), (34.5, 523.25), (37.0, 440.00), (39.5, 523.25),
    (42.0, 659.25), (44.5, 587.33), (47.0, 523.25), (49.5, 440.00),
    (52.0, 392.00), (54.5, 440.00), (56.5, 523.25), (58.0, 659.25),
]
# Sparkle pings, high and quiet
PINGS = [(t, f) for t, f in
         [(5.2, 1760.0), (11.3, 2093.0), (15.8, 1567.98), (21.4, 2349.32),
          (26.1, 1760.0), (31.7, 2093.0), (36.2, 2637.02), (41.9, 1760.0),
          (46.6, 2093.0), (51.3, 2349.32), (55.9, 2637.02), (58.6, 3135.96)]]

out = [0.0] * N


def add_sine(freq, t0, t1, amp, attack=0.02, decay=0.0, detune=0.0, trem=0.0):
    """Add a sine voice between t0 and t1 seconds."""
    i0 = max(0, int(t0 * SR))
    i1 = min(N, int(t1 * SR))
    ph = rng.uniform(0, 2 * math.pi)
    for i in range(i0, i1):
        t = i / SR - t0
        dur = t1 - t0
        env = min(1.0, t / attack) if attack > 0 else 1.0
        if decay > 0:
            env *= math.exp(-t / decay)
        else:
            # gentle release over the last 10 percent
            rel = max(0.0, (t - dur * 0.9) / (dur * 0.1))
            env *= 1.0 - rel * rel
        if trem:
            env *= 0.85 + 0.15 * math.sin(2 * math.pi * trem * (i / SR))
        v = math.sin(2 * math.pi * (freq + detune) * (i / SR) + ph) * amp * env
        out[i] += v


# Pads: each chord 15 s, crossfaded 3 s at the edges
for ci, (root, tones) in enumerate(CHORDS):
    t0 = ci * 15.0 - (3.0 if ci else 0.0)
    t1 = (ci + 1) * 15.0 + (3.0 if ci < 3 else 0.0)
    add_sine(root, t0, t1, 0.16, attack=2.5, trem=0.11)
    add_sine(root / 2, t0, t1, 0.10, attack=3.0, trem=0.07)
    for tone in tones:
        add_sine(tone, t0, t1, 0.055, attack=2.0, detune=1.5, trem=0.13)
        add_sine(tone * 2, t0, t1, 0.018, attack=2.0, detune=-1.2)

# Plucked melody: sine with fast decay plus a soft octave
for (t, f) in MELODY:
    add_sine(f, t, t + 2.4, 0.11, attack=0.005, decay=0.55)
    add_sine(f * 2, t, t + 1.2, 0.03, attack=0.005, decay=0.30)

# Sparkle pings
for (t, f) in PINGS:
    add_sine(f, t, t + 1.8, 0.035, attack=0.005, decay=0.45)

# Wind: filtered noise swell, slow in and out
noise = [rng.uniform(-1, 1) for _ in range(N)]
smooth = 0.0
for i in range(N):
    smooth = smooth * 0.998 + noise[i] * 0.002
    t = i / SR
    env = min(1.0, t / 8.0) * min(1.0, max(0.0, (DUR - t) / 6.0))
    out[i] += smooth * 0.05 * env

# Master fade in/out and soft-clip normalise
peak = max(abs(v) for v in out) or 1.0
gain = 0.85 / peak
with wave.open("audio.wav", "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    frames = bytearray()
    for i in range(N):
        t = i / SR
        env = min(1.0, t / 1.5) * min(1.0, max(0.0, (DUR - t) / 3.0))
        v = int(max(-32767, min(32767, out[i] * gain * env * 32767)))
        # gentle stereo width: right channel delayed 9 ms on the melody band
        j = max(0, i - int(0.009 * SR))
        vr = int(max(-32767, min(32767, out[j] * gain * env * 32767)))
        frames += struct.pack("<hh", v, vr)
    w.writeframes(bytes(frames))
print("wrote audio.wav")
