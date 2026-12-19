#!/usr/bin/env python3
"""Measure real call recordings: response latency, barge-in, talk-over, dead air, levels.

Works on dual-channel recordings (one speaker per channel, as Plivo/Twilio/Exotel can
export) or on a caller file + agent file pair. Reads WAV PCM 8/16/24/32-bit, float32,
G.711 mu-law and A-law with the standard library only (numpy is used if installed).
Mono mixed recordings can't separate speakers: only levels, duration and dead air.

Usage:
  analyze_audio.py RECORDINGS_DIR_OR_FILES... [--agent-channel auto|0|1] [--out evals]
  analyze_audio.py --caller caller.wav --agent agent.wav [--out evals]
"""
import argparse
import array
import math
import statistics
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import ev, finding, module_result, write_module  # noqa: E402

try:
    import numpy as np  # optional speed-up
except Exception:  # pragma: no cover
    np = None

FRAME_MS = 20


def _ulaw(b):
    u = ~b & 0xFF
    sign, exp, man = u & 0x80, (u >> 4) & 7, u & 0x0F
    s = (((man << 3) + 0x84) << exp) - 0x84
    return -s if sign else s


def _alaw(b):
    a = b ^ 0x55
    sign, exp, man = a & 0x80, (a & 0x70) >> 4, a & 0x0F
    s = (man << 4) + 8 if exp == 0 else ((man << 4) + 0x108) << (exp - 1)
    return s if sign else -s


ULAW = [_ulaw(i) for i in range(256)]
ALAW = [_alaw(i) for i in range(256)]


def read_wav(path):
    """Return (sample_rate, [channel arrays of ints scaled to 16-bit], encoding)."""
    data = Path(path).read_bytes()
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("not a RIFF/WAVE file")
    pos, fmt, raw = 12, None, None
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], struct.unpack("<I", data[pos + 4:pos + 8])[0]
        body = data[pos + 8:pos + 8 + size]
        if cid == b"fmt ":
            tag, ch, rate, _, _, bits = struct.unpack("<HHIIHH", body[:16])
            if tag == 0xFFFE and len(body) >= 26:
                tag = struct.unpack("<H", body[24:26])[0]
            fmt = (tag, ch, rate, bits)
        elif cid == b"data":
            raw = body
        pos += 8 + size + (size & 1)
    if not fmt or raw is None:
        raise ValueError("missing fmt or data chunk")
    tag, ch, rate, bits = fmt
    if tag == 7:
        samples, enc = [ULAW[b] for b in raw], "mu-law"
    elif tag == 6:
        samples, enc = [ALAW[b] for b in raw], "a-law"
    elif tag == 1 and bits == 16:
        a = array.array("h")
        a.frombytes(raw[: len(raw) - len(raw) % 2])
        if sys.byteorder == "big":
            a.byteswap()
        samples, enc = a, "pcm16"
    elif tag == 1 and bits == 8:
        samples, enc = [(b - 128) << 8 for b in raw], "pcm8"
    elif tag == 1 and bits in (24, 32):
        w = bits // 8
        samples = [int.from_bytes(raw[i:i + w], "little", signed=True) >> (bits - 16) for i in range(0, len(raw) - w + 1, w)]
        enc = f"pcm{bits}"
    elif tag == 3 and bits == 32:
        a = array.array("f")
        a.frombytes(raw[: len(raw) - len(raw) % 4])
        samples, enc = [int(max(-1.0, min(1.0, x)) * 32767) for x in a], "float32"
    else:
        raise ValueError(f"unsupported WAV format tag={tag} bits={bits}")
    chans = [samples[i::ch] for i in range(ch)]
    return rate, chans, enc


def frame_db(x, rate):
    n = int(rate * FRAME_MS / 1000)
    out = []
    if np is not None:
        arr = np.asarray(x, dtype=np.float64)
        m = len(arr) // n
        if m:
            e = (arr[: m * n].reshape(m, n) ** 2).mean(axis=1)
            return list(10 * np.log10(e / (32768.0 ** 2) + 1e-12))
        return []
    for i in range(0, len(x) - n + 1, n):
        seg = x[i:i + n]
        e = sum(v * v for v in seg) / n
        out.append(10 * math.log10(e / (32768.0 ** 2) + 1e-12))
    return out


def segments(db, min_speech_ms=150, merge_gap_ms=300):
    if not db:
        return [], -90.0, -90.0
    floor = sorted(db)[max(0, int(len(db) * 0.10) - 1)]
    thr = max(floor + 12.0, -50.0)
    active = [d > thr for d in db]
    segs, start = [], None
    for i, a in enumerate(active + [False]):
        if a and start is None:
            start = i
        elif not a and start is not None:
            segs.append([start, i])
            start = None
    merged = []
    gap = merge_gap_ms // FRAME_MS
    for s in segs:
        if merged and s[0] - merged[-1][1] <= gap:
            merged[-1][1] = s[1]
        else:
            merged.append(s)
    keep = [(s * FRAME_MS / 1000, e * FRAME_MS / 1000) for s, e in merged if (e - s) * FRAME_MS >= min_speech_ms]
    speech_db = [d for d, a in zip(db, active) if a]
    return keep, floor, (statistics.mean(speech_db) if speech_db else -90.0)


def overlap(a, b):
    return max(0.0, min(a[1], b[1]) - max(a[0], b[0]))


def analyze_pair(caller, agent, duration):
    """caller/agent: lists of (start,end) seconds."""
    lat, agent_interrupts, bargeins, talkovers = [], [], [], []
    for cs, ce in caller:
        nxt = [a for a in agent if a[0] >= ce - 0.05]
        speaking = [a for a in agent if a[0] < cs - 0.05 and a[1] > cs + 0.05]
        if speaking:  # caller started while agent talking: barge-in
            a = speaking[0]
            cont = a[1] - cs
            bargeins.append(round(cont, 2))
            if cont > 1.0:
                talkovers.append({"at": round(cs, 2), "agent_kept_talking_s": round(cont, 2)})
            continue
        if nxt:
            a = nxt[0]
            between = [c for c in caller if c[0] > ce and c[0] < a[0]]
            gap = a[0] - ce
            if not between and gap < 8.0:
                lat.append(round(gap, 2))
    for as_, ae in agent:  # agent starts while caller still talking
        for cs, ce in caller:
            if cs < as_ - 0.1 and ce > as_ + 0.3:
                agent_interrupts.append(round(as_, 2))
                break
    timeline = sorted([(s, e) for s, e in caller + agent])
    dead = []
    if timeline:
        cur_end = timeline[0][1]
        for s, e in timeline[1:]:
            if s - cur_end > 3.0:
                dead.append({"from": round(cur_end, 2), "seconds": round(s - cur_end, 2)})
            cur_end = max(cur_end, e)
    a_talk, c_talk = sum(e - s for s, e in agent), sum(e - s for s, e in caller)
    pct = lambda xs, p: round(sorted(xs)[min(len(xs) - 1, int(round(p * (len(xs) - 1))))], 2) if xs else None
    return {"response_latency_s": {"n": len(lat), "p50": pct(lat, 0.5), "p90": pct(lat, 0.9), "max": max(lat) if lat else None, "all": lat},
            "barge_ins": len(bargeins), "talk_overs": talkovers, "agent_interrupted_caller": agent_interrupts,
            "dead_air": dead, "agent_talk_s": round(a_talk, 1), "caller_talk_s": round(c_talk, 1),
            "agent_talk_ratio": round(a_talk / (a_talk + c_talk), 2) if a_talk + c_talk else None,
            "first_agent_speech_s": round(agent[0][0], 2) if agent else None,
            "first_caller_speech_s": round(caller[0][0], 2) if caller else None, "duration_s": round(duration, 1)}


def clip_pct(x):
    if not len(x):
        return 0.0
    c = sum(1 for v in x if v >= 32000 or v <= -32000)
    return round(100.0 * c / len(x), 3)


def analyze_file(path, agent_channel="auto", caller_path=None):
    if caller_path:
        r1, (cx, *_), enc1 = read_wav(caller_path)
        r2, (ax, *_), enc2 = read_wav(path)
        rate, chans, enc, mapping = r1, [cx, ax], f"{enc1}/{enc2}", "separate files"
        ci, ai = 0, 1
    else:
        rate, chans, enc = read_wav(path)
        mapping = None
    res = {"file": str(path), "sample_rate": rate, "encoding": enc, "channels": len(chans)}
    dbs = [frame_db(c, rate) for c in chans]
    segs = [segments(d) for d in dbs]
    duration = len(chans[0]) / rate
    if len(chans) == 1:
        s, floor, lvl = segs[0]
        timeline = s
        dead = []
        for (a, b), (c, d) in zip(timeline, timeline[1:]):
            if c - b > 3.0:
                dead.append({"from": round(b, 2), "seconds": round(c - b, 2)})
        res.update({"mode": "mono (speakers not separated)", "dead_air": dead, "speech_level_dbfs": round(lvl, 1),
                    "noise_floor_dbfs": round(floor, 1), "clipping_pct": clip_pct(chans[0]), "duration_s": round(duration, 1)})
        return res
    if not caller_path:
        if agent_channel == "auto":
            firsts = [s[0][0][0] if s[0] else 1e9 for s in segs[:2]]
            ai = 0 if firsts[0] <= firsts[1] else 1
            mapping = f"auto: channel {ai} spoke first, assumed agent (outbound). Pass --agent-channel to override."
        else:
            ai = int(agent_channel)
            mapping = f"channel {ai} = agent (given)"
        ci = 1 - ai
    m = analyze_pair(segs[ci][0], segs[ai][0], duration)
    res.update({"mode": "dual-channel", "mapping": mapping, **m,
                "agent_level_dbfs": round(segs[ai][2], 1), "caller_level_dbfs": round(segs[ci][2], 1),
                "agent_clipping_pct": clip_pct(chans[ai]), "caller_clipping_pct": clip_pct(chans[ci])})
    return res


def findings_for(results):
    F = []
    lats = [x for r in results for x in r.get("response_latency_s", {}).get("all", [])]
    if lats:
        s = sorted(lats)
        p50, p90 = s[len(s) // 2], s[min(len(s) - 1, int(0.9 * (len(s) - 1) + 0.5))]
        worst = max(results, key=lambda r: (r.get("response_latency_s") or {}).get("max") or 0)
        e = [ev(worst["file"], f"max {worst['response_latency_s']['max']} s", f"latencies: {worst['response_latency_s']['all'][:12]}")]
        if p90 > 2.0:
            F.append(finding("recordings", "latency-p90", f"Response latency p90 is {p90} s (p50 {p50} s) across {len(lats)} replies", "high", evidence=e, origin="measured",
                             impact="Gaps over two seconds on a phone call make callers say 'hello?' and talk over the agent.",
                             fix="Check VAD stop time, model first-token time and TTS first-audio time; see the latency module."))
        elif p50 > 1.2:
            F.append(finding("recordings", "latency-p50", f"Median response latency is {p50} s (p90 {p90} s)", "medium", evidence=e, origin="measured",
                             impact="Conversations feel slow; callers repeat themselves.", fix="Target under about 1 s median on phone calls."))
    for r in results:
        name = Path(r["file"]).name
        if r.get("talk_overs"):
            F.append(finding("recordings", f"talkover-{name}", f"{name}: agent kept talking over the caller {len(r['talk_overs'])} time(s)", "medium", origin="measured",
                             evidence=[ev(r["file"], f"{t['at']} s", f"agent continued {t['agent_kept_talking_s']} s") for t in r["talk_overs"][:3]],
                             impact="Barge-in isn't working: the caller can't correct or stop the agent.",
                             fix="Check allow_interruptions, VAD start_secs/min_volume, and echo on the caller channel."))
        if len(r.get("agent_interrupted_caller", [])) >= 2:
            F.append(finding("recordings", f"cutin-{name}", f"{name}: agent started speaking while the caller was still talking {len(r['agent_interrupted_caller'])} times", "medium", origin="measured",
                             evidence=[ev(r["file"], f"{t} s") for t in r["agent_interrupted_caller"][:3]],
                             impact="The turn ends too early; callers who pause mid-sentence get cut off.",
                             fix="Raise VAD stop_secs or add a turn-detection model."))
        long_dead = [d for d in r.get("dead_air", []) if d["seconds"] > 3.0]
        if long_dead:
            d = max(long_dead, key=lambda x: x["seconds"])
            F.append(finding("recordings", f"deadair-{name}", f"{name}: {len(long_dead)} silence gap(s) over 3 s, longest {d['seconds']} s", "medium", origin="measured",
                             evidence=[ev(r["file"], f"{d['from']} s", f"{d['seconds']} s of silence")],
                             impact="Dead air sounds like a dropped call; callers hang up.",
                             fix="Check what the agent was doing (tool call, slow model, waiting on silence) and add an idle prompt."))
        fa = r.get("first_agent_speech_s")
        fc = r.get("first_caller_speech_s")
        if fa is not None and fc is not None and fc < fa and fa - fc > 2.5:
            F.append(finding("recordings", f"greeting-{name}", f"{name}: agent's first words came {round(fa - fc, 1)} s after the caller's 'hello'", "medium",
                             origin="measured", confidence="medium", evidence=[ev(r["file"], f"{fa} s")],
                             impact="Callers hang up on silent pickups.", fix="Start the greeting as soon as the call connects; pre-warm the model session."))
        for who in ("agent", "caller"):
            cp = r.get(f"{who}_clipping_pct", r.get("clipping_pct") if who == "agent" else None)
            if cp and cp > 0.5:
                F.append(finding("recordings", f"clip-{who}-{name}", f"{name}: {who} audio clips {cp}% of samples", "medium", origin="measured",
                                 evidence=[ev(r["file"], quote=f"{cp}% at full scale")], impact="Distortion; ASR errors on the caller side, harsh TTS on the agent side.",
                                 fix="Lower gain before encoding."))
        if r.get("agent_level_dbfs") is not None and r["agent_level_dbfs"] < -35:
            F.append(finding("recordings", f"quiet-agent-{name}", f"{name}: agent speech level {r['agent_level_dbfs']} dBFS is quiet", "low", origin="measured",
                             evidence=[ev(r["file"])], impact="Callers in noisy places can't hear the agent.", fix="Normalise TTS output to about -20 dBFS."))
    return F


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="*", help="WAV files or folders")
    ap.add_argument("--agent-channel", default="auto")
    ap.add_argument("--caller", help="caller-only WAV (with --agent)")
    ap.add_argument("--agent", help="agent-only WAV (with --caller)")
    ap.add_argument("--out", default="evals")
    args = ap.parse_args()
    files = []
    for i in args.inputs:
        p = Path(i)
        files += sorted(p.rglob("*.wav")) if p.is_dir() else [p]
    results, errors = [], []
    if args.caller and args.agent:
        results.append(analyze_file(args.agent, caller_path=args.caller))
    for f in files:
        try:
            results.append(analyze_file(f, args.agent_channel))
        except Exception as e:
            errors.append({"file": str(f), "error": str(e)})
    if not results:
        res = module_result("recordings", [], status="skipped", summary="No readable recordings supplied.",
                            metrics={"errors": errors})
    else:
        F = findings_for(results)
        for e in errors:
            F.append(finding("recordings", f"unreadable-{Path(e['file']).name}", f"Could not read {Path(e['file']).name}: {e['error']}", "info",
                             evidence=[ev(e["file"])], fix="Convert to WAV (PCM or G.711)."))
        lats = [x for r in results for x in r.get("response_latency_s", {}).get("all", [])]
        agg = {"calls": len(results), "replies_measured": len(lats),
               "latency_p50_s": statistics.median(lats) if lats else None,
               "latency_p90_s": sorted(lats)[min(len(lats) - 1, int(0.9 * (len(lats) - 1) + 0.5))] if lats else None,
               "talk_overs": sum(len(r.get("talk_overs", [])) for r in results),
               "agent_interrupted_caller": sum(len(r.get("agent_interrupted_caller", [])) for r in results),
               "dead_air_gaps": sum(len(r.get("dead_air", [])) for r in results)}
        res = module_result("recordings", F, origin="measured", metrics={"aggregate": agg, "files": results, "errors": errors},
                            summary=f"{len(results)} recording(s), {len(lats)} replies measured")
    path = write_module(args.out, res, suffix="measured")
    a = res["metrics"].get("aggregate", {})
    print(f"recordings: {a.get('calls', 0)} call(s), latency p50={a.get('latency_p50_s')} p90={a.get('latency_p90_s')}, "
          f"talk-overs={a.get('talk_overs')}, cut-ins={a.get('agent_interrupted_caller')}, dead-air={a.get('dead_air_gaps')}. Wrote {path}")


if __name__ == "__main__":
    main()
