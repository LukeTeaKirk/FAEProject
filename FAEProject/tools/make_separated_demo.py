"""Build the saved result of separating the four-voice demo mix, so the page and the tour can show it instantly.

Runs the real separator once (needs `pip install -r requirements-separator.txt`, and the model downloads the first
time), then writes one 48 kHz clip per seat to spatial_audio/static/voices/separated/ and a report with honest quality
numbers measured against the true recordings (dB, higher is better):

  SIR  how much louder the wanted voice is than the other three left inside it (the "background voices" you can hear)
  SAR  how clean the wanted voice is of processing artefacts (low means a rougher, more processed sound)

    .venv/bin/python tools/make_separated_demo.py
"""
import itertools
import json
import sys
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from spatial_audio import create_app  # noqa: E402
from spatial_audio.refine import DEFAULT_STRICTNESS, STRICTNESS, level, refine, resample  # noqa: E402
from spatial_audio.separation import RATE, model_path, separate, split  # noqa: E402

VOICES = ROOT / "spatial_audio" / "static" / "voices"
IDS = ["aarav", "diya", "kabir", "meera"]


def read(path):
    with wave.open(str(path)) as w:
        assert w.getnchannels() == 1 and w.getsampwidth() == 2
        return np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float64) / 32768, w.getframerate()


def write(path, x, rate):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, rate, len(x), "NONE", "not compressed"))
        w.writeframes(np.rint(np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def measure(tracks, truth):
    """Match each track to the speaker it resembles most, then split it into target, interference and artefacts."""
    score = np.array([[abs(np.corrcoef(tracks[a], truth[b])[0, 1]) for b in range(4)] for a in range(4)])
    order = max(itertools.permutations(range(4)), key=lambda p: sum(score[a, p[a]] for a in range(4)))
    rows = []
    for a in range(4):
        t = order[a]
        c = np.linalg.lstsq(truth.T, tracks[a], rcond=None)[0]
        target = c[t] * truth[t]
        interference = sum(c[j] * truth[j] for j in range(4) if j != t)
        artefacts = tracks[a] - truth.T @ c
        sir = 10 * np.log10((target @ target) / (interference @ interference + 1e-12))
        sar = 10 * np.log10(((target + interference) @ (target + interference)) / (artefacts @ artefacts + 1e-12))
        rows.append((float(sir), float(sar)))
    return order, rows


def main():
    mix, rate = read(VOICES / "four-demo-voices-mono.wav")
    truth = np.stack([read(VOICES / f"chat_{i}.wav")[0][:len(mix)] for i in IDS])
    app = create_app()
    with app.app_context():
        path = model_path()
        small = resample(mix, round(len(mix) * RATE / rate)).astype(np.float32)
        first = separate(small, path)
        results = {name: split(mix, rate, path, name) for name in STRICTNESS}
    report = {"engine": "MultiDecoderDPRNN (8 kHz) + full-bandwidth masks (+ pause gate in strict mode)", "rate": rate,
              "seconds": len(mix) / rate, "saved_strictness": DEFAULT_STRICTNESS, "measured_against": "the true recordings",
              "sir_db_per_voice": {}, "sar_db_per_voice": {}}
    candidates = {"model only": np.stack([resample(e, len(mix)) for e in first]),
                  "first pass, plain masks": refine(mix, first, rate, RATE, STRICTNESS["natural"]), **results}
    for name, tracks in candidates.items():
        _, rows = measure(tracks, truth)
        report["sir_db_per_voice"][name] = [round(r[0], 1) for r in rows]
        report["sar_db_per_voice"][name] = [round(r[1], 1) for r in rows]
    saved = results[DEFAULT_STRICTNESS]
    order, _ = measure(saved, truth)
    seat = {IDS[order[a]]: a for a in range(4)}       # seat id -> index of the model voice
    for i in IDS:
        write(VOICES / "separated" / f"{i}.wav", saved[seat[i]], rate)
    report["voice_order"] = {i: seat[i] for i in IDS}
    (VOICES / "separated" / "report.json").write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
