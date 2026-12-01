"""Bring the separator's voices back to full bandwidth, and match their loudness.

The speech model works at 8 kHz, so everything it returns is missing the top half of the spectrum (above 4 kHz):
the "air" and the s and t sounds that make a voice sound present. That is what makes separated voices sound
hollow or muffled. This module keeps the model's decision about *who is speaking when* and applies it to the
original full-bandwidth recording instead.

For each time-frequency cell it gives every voice a share (a soft mask) that matches how loud the model heard that
voice there. Above 4 kHz the model heard nothing, so each voice takes the share it had just below 4 kHz in the same
instant. The shares of the four voices always add up to one, so the four tracks add back up to the original
recording: nothing is lost, only divided. Numpy only.
"""
import numpy as np

FFT = 2048
HOP = FFT // 4
TARGET_RMS = 0.05            # about -26 dBFS, the same level as the speech clips
BAND_LOW, BAND_HIGH = 2800.0, 3800.0   # Hz: the model's top usable band, copied upwards
EPS = 1e-10


def resample(x, count):
    """Change a signal to `count` samples by cutting or padding its spectrum (a brick-wall resampler)."""
    x = np.asarray(x, dtype=np.float64)
    if count == len(x):
        return x.copy()
    spectrum = np.fft.rfft(x)
    out = np.zeros(count // 2 + 1, dtype=np.complex128)
    keep = min(len(spectrum), len(out))
    out[:keep] = spectrum[:keep]
    return np.fft.irfft(out, count) * (count / len(x))


def _window():
    return np.sqrt(np.hanning(FFT + 1)[:-1])


def stft(x):
    pad = FFT
    padded = np.pad(x, (pad, pad + (-len(x)) % HOP))
    frames = np.lib.stride_tricks.sliding_window_view(padded, FFT)[::HOP] * _window()
    return np.fft.rfft(frames, axis=1)


def istft(spec, length):
    window = _window()
    frames = np.fft.irfft(spec, FFT, axis=1) * window
    total = HOP * (len(frames) - 1) + FFT
    out = np.zeros(total)
    norm = np.zeros(total)
    for i, frame in enumerate(frames):
        out[i * HOP:i * HOP + FFT] += frame
        norm[i * HOP:i * HOP + FFT] += window ** 2
    out /= np.maximum(norm, 1e-8)
    return out[FFT:FFT + length]


# How hard each voice is separated from the others. A higher number makes every decision more all-or-nothing: less of
# the other voices stays in, at the price of a slightly rougher, more "processed" sound. "strict" also hushes a voice
# while its speaker pauses (see gate). Measured on six different overlap patterns of the demo voices.
STRICTNESS = {"natural": 1.0, "clear": 3.0, "strict": 5.0}
DEFAULT_STRICTNESS = "strict"


def masks(estimates, rate, strictness=3.0):
    """Soft masks (voices x frames x bins) from estimates already at `rate`. They add up to one in every cell.

    `strictness` sharpens each share (1 is plain, 3 clear, 5 strict): a voice that is only slightly stronger in a cell
    takes more of it, and the others take less."""
    power = (np.stack([np.abs(stft(e)) ** 2 for e in estimates]) + EPS) ** strictness
    share = power / power.sum(axis=0, keepdims=True)
    freqs = np.fft.rfftfreq(FFT, 1 / rate)
    low = freqs <= BAND_LOW
    high = freqs >= BAND_HIGH
    if not high.any() or not low.any():
        return share
    band = (freqs >= BAND_LOW) & (freqs <= BAND_HIGH)
    top = share[:, :, band].mean(axis=2, keepdims=True)           # each voice's share just below 4 kHz
    top = (np.roll(top, 1, axis=1) + top + np.roll(top, -1, axis=1)) / 3   # a little smoothing over time
    top /= top.sum(axis=0, keepdims=True)
    blend = np.clip((freqs - BAND_LOW) / (BAND_HIGH - BAND_LOW), 0, 1)[None, None, :]
    return share * (1 - blend) + top * blend


def refine(mix, estimates, rate, model_rate=8000, strictness=3.0):
    """Split `mix` (at `rate`) using the model's estimates (at `model_rate`). Returns voices x samples at `rate`."""
    mix = np.asarray(mix, dtype=np.float64)
    if rate <= model_rate:
        return np.stack([resample(e, len(mix)) for e in estimates])
    shares = masks(np.stack([resample(e, len(mix)) for e in estimates]), rate, strictness)
    spectrum = stft(mix)
    return np.stack([istft(spectrum * shares[i], len(mix)) for i in range(len(shares))])


def level(tracks, peak=0.97):
    """Give every voice the same loudness (measured while it is actually speaking), then keep the loudest peak legal."""
    tracks = np.asarray(tracks, dtype=np.float64)
    out = []
    for t in tracks:
        active = t[np.abs(t) > 0.1 * max(np.abs(t).max(), EPS)]
        rms = np.sqrt(np.mean(active ** 2)) if len(active) else 0.0
        out.append(t * (TARGET_RMS / rms) if rms > 1e-6 else t)
    out = np.stack(out)
    top = float(np.abs(out).max())
    return out * (peak / top) if top > peak else out


def gate(tracks, rate, quiet=0.15, depth=0.08):
    """Hush a voice while it is not the one talking.

    Even after masking, a little of the loudest other speaker stays inside a voice, and it is most noticeable in the
    pauses of the wanted speaker, when nothing else covers it. In every short moment where a voice carries less than
    `quiet` of the sound of all four, and is also well below its own usual speaking level, that voice is turned down
    to `depth` of its level. The gain glides, quickly down and slowly up, so it does not click or chop words."""
    tracks = np.asarray(tracks, dtype=np.float64)
    size, hop = int(rate * 0.032), int(rate * 0.008)
    count = 1 + max(0, (tracks.shape[1] - size) // hop)
    energy = np.stack([[np.mean(t[i * hop:i * hop + size] ** 2) for i in range(count)] for t in tracks]) + 1e-12
    share = energy / energy.sum(axis=0, keepdims=True)
    out = []
    for t, e, s in zip(tracks, energy, share):
        usual = np.percentile(e, 85)
        want = np.where((s < quiet) & (e < 0.2 * usual), depth, 1.0)
        # Smooth the gain: fall within about 12 ms, recover over about 100 ms.
        gain = np.empty_like(want)
        current = 1.0
        down, up = np.exp(-hop / (rate * 0.012)), np.exp(-hop / (rate * 0.1))
        for i, w in enumerate(want):
            coef = down if w < current else up
            current = w + (current - w) * coef
            gain[i] = current
        curve = np.interp(np.arange(tracks.shape[1]), np.arange(count) * hop + size / 2, gain)
        out.append(t * curve)
    return np.stack(out)
