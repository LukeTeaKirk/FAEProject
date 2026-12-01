"""Build the saved result of separating the four-voice demo mix, so the page and the tour can show it instantly.

Runs the real separator once (needs `pip install -r requirements-separator.txt`, and the model downloads the first
time), then writes one 48 kHz clip per seat to spatial_audio/static/voices/separated/ and a small report with
honest quality numbers (scale-invariant SDR against the true recordings, in dB: higher is better).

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
from spatial_audio.refine import level, resample  # noqa: E402
from spatial_audio.separation import RATE, model_path, separate  # noqa: E402
from spatial_audio.refine import refine  # noqa: E402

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


def si_sdr(estimate, reference):
    n = min(len(estimate), len(reference))
    e, r = estimate[:n] - estimate[:n].mean(), reference[:n] - reference[:n].mean()
    target = (e @ r) / (r @ r + 1e-12) * r
    return float(10 * np.log10((target @ target + 1e-12) / (((e - target) @ (e - target)) + 1e-12)))


def main():
    mix, rate = read(VOICES / "four-demo-voices-mono.wav")
    truth = [read(VOICES / f"chat_{i}.wav")[0] for i in IDS]
    app = create_app()
    with app.app_context():
        path = model_path()
        estimates = separate(resample(mix, round(len(mix) * RATE / rate)).astype(np.float32), path)
    raw = [resample(e, len(mix)) for e in estimates]       # what the model alone gives, just made 48 kHz
    refined = refine(mix, estimates, rate, RATE)
    # The model's voices come in no particular order: match each to the true speaker it resembles most.
    score = np.array([[abs(np.corrcoef(refined[a], truth[b][:len(mix)])[0, 1]) for b in range(4)] for a in range(4)])
    order = max(itertools.permutations(range(4)), key=lambda p: sum(score[a, p[a]] for a in range(4)))
    seat = {IDS[order[a]]: a for a in range(4)}              # seat id -> index of the model voice
    leveled = level(np.stack([refined[seat[i]] for i in IDS]))
    report = {"engine": "MultiDecoderDPRNN (8 kHz) + full-bandwidth mask refinement", "rate": rate, "seconds": len(mix) / rate,
              "si_sdr_db": {}, "sum_of_voices_vs_mix_db": None}
    for k, i in enumerate(IDS):
        write(VOICES / "separated" / f"{i}.wav", leveled[k], rate)
        report["si_sdr_db"][i] = {"model_only": round(si_sdr(raw[seat[i]], truth[IDS.index(i)]), 1),
                                  "refined": round(si_sdr(refined[seat[i]], truth[IDS.index(i)]), 1)}
    err = refined.sum(axis=0) - mix
    report["sum_of_voices_vs_mix_db"] = round(float(10 * np.log10((mix @ mix) / (err @ err + 1e-18))), 1)
    (VOICES / "separated" / "report.json").write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
