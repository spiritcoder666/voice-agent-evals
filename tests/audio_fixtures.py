"""Synthetic call recordings with known timing, for testing analyze_audio.py."""
import array
import math
import random
import struct

RATE = 8000

# (start, end) seconds per speaker. Designed answers:
#   latencies 1.4, 2.6, 0.4 s; one talk-over (agent keeps talking 2.0 s after caller cuts in);
#   one 4.5 s dead-air gap; agent cuts the caller off twice.
AGENT = [(0.5, 3.0), (6.0, 8.0), (12.6, 15.5), (21.4, 23.0), (25.5, 26.5), (29.0, 29.8)]
CALLER = [(3.6, 4.6), (8.5, 10.0), (13.5, 14.5), (20.0, 21.0), (24.0, 27.0), (28.0, 30.0)]
DURATION = 31.0


def speechlike(n, seed):
    rnd = random.Random(seed)
    f = [rnd.uniform(180, 320), rnd.uniform(600, 900), rnd.uniform(1400, 2200)]
    out = []
    for i in range(n):
        t = i / RATE
        env = 0.6 + 0.4 * math.sin(2 * math.pi * 4 * t)  # syllable-rate modulation
        v = sum(math.sin(2 * math.pi * fk * t) / (k + 1) for k, fk in enumerate(f))
        out.append(int(9000 * env * v / 1.8))
    return out


def track(segs, seed):
    rnd = random.Random(seed + 100)
    x = [int(rnd.gauss(0, 40)) for _ in range(int(DURATION * RATE))]  # line noise floor
    for i, (s, e) in enumerate(segs):
        a, b = int(s * RATE), int(e * RATE)
        sp = speechlike(b - a, seed * 10 + i)
        for j, v in enumerate(sp):
            x[a + j] = max(-32767, min(32767, x[a + j] + v))
    return x


def ulaw_encode(s):
    BIAS, CLIP = 0x84, 32635
    sign = 0x80 if s < 0 else 0
    s = min(CLIP, abs(s)) + BIAS
    exp = 7
    for e in range(7, -1, -1):
        if s & (0x4000 >> (7 - e)):
            exp = e
            break
    man = (s >> (exp + 3)) & 0x0F
    return ~(sign | (exp << 4) | man) & 0xFF


def wav_bytes(channels, fmt="pcm16"):
    n, ch = len(channels[0]), len(channels)
    if fmt == "mulaw":
        data = bytes(ulaw_encode(channels[c][i]) for i in range(n) for c in range(ch))
        tag, bits = 7, 8
    else:
        a = array.array("h", [channels[c][i] for i in range(n) for c in range(ch)])
        data, tag, bits = a.tobytes(), 1, 16
    block = ch * bits // 8
    fmt_chunk = struct.pack("<HHIIHH", tag, ch, RATE, RATE * block, block, bits)
    if tag == 7:
        fmt_chunk += struct.pack("<H", 0)
    body = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt_chunk)) + fmt_chunk + b"data" + struct.pack("<I", len(data)) + data
    return b"RIFF" + struct.pack("<I", len(body)) + body


def write_fixtures(folder):
    from pathlib import Path
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    agent, caller = track(AGENT, 1), track(CALLER, 2)
    (folder / "call_stereo_mulaw.wav").write_bytes(wav_bytes([agent, caller], "mulaw"))
    (folder / "call_stereo_pcm.wav").write_bytes(wav_bytes([caller, agent], "pcm16"))  # agent on channel 1
    (folder / "agent_only.wav").write_bytes(wav_bytes([agent]))
    (folder / "caller_only.wav").write_bytes(wav_bytes([caller]))
    mixed = [max(-32767, min(32767, a + c)) for a, c in zip(agent, caller)]
    (folder / "mixed_mono.wav").write_bytes(wav_bytes([mixed]))
    return folder
