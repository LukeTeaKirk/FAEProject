"""Local four-speaker inference with the published MultiDecoderDPRNN checkpoint."""
import base64
import hashlib
import io
import ipaddress
import os
import tempfile
import threading
import urllib.request
import wave
from functools import lru_cache
from pathlib import Path

import numpy as np
from flask import Blueprint, current_app, jsonify, request

from .audio import MAX_SECONDS
from .refine import DEFAULT_STRICTNESS, STRICTNESS, gate, level, refine, resample

separator = Blueprint("separator", __name__)
RATE = 8000                      # what the model works at
MIN_RATE, MAX_RATE = 8000, 48000  # sample rates the page may send (it sends the recording at its own quality)
MODEL_URL = ("https://huggingface.co/JunzheJosephZhu/MultiDecoderDPRNN/resolve/"
             "cc9bb5b89e258919fa7893add25113e5552d849e/pytorch_model.bin")
MODEL_HASH = "ad367460c6641c6cd9441ada692c1e28fd9431525f52071f03851b928f659efb"
inference_lock = threading.Lock()


def model_path():
    return Path(current_app.instance_path) / "separator" / "pytorch_model.bin"


def check_hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() != MODEL_HASH:
        raise ValueError("The model download is incomplete or has an unexpected checksum.")


def download_model(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        staged = Path(temp.name)
    try:
        with urllib.request.urlopen(MODEL_URL, timeout=45) as response, staged.open("wb") as dest:
            for block in iter(lambda: response.read(1024 * 1024), b""):
                dest.write(block)
        check_hash(staged)
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)


class _TrainingCallback:
    """Inert stand-in for training-only callback keys in the published checkpoint."""


@lru_cache(maxsize=1)
def load_model(path):
    try:
        import torch
        from .vendor.multidecoder.model import MultiDecoderDPRNN
    except (ImportError, OSError) as exc:
        raise RuntimeError("Install the local runtime with python -m pip install -r "
                           "requirements-separator.txt, then restart Roundtable.") from exc
    if not path.is_file():
        try:
            download_model(path)
        except (OSError, ValueError) as exc:
            raise RuntimeError("Could not download the speech model. Connect once and retry, "
                               "or copy the checkpoint to the location in the README.") from exc
    check_hash(path)
    # Lightning stored callback classes as dictionary keys. Inference reads only
    # model_args and state_dict, so these legacy references need no implementation.
    callback_keys = [
        (_TrainingCallback, "pytorch_lightning.callbacks.model_checkpoint.ModelCheckpoint"),
        (_TrainingCallback, "pytorch_lightning.callbacks.early_stopping.EarlyStopping"),
    ]
    with torch.serialization.safe_globals(callback_keys):
        checkpoint = torch.load(path, map_location="cpu", weights_only=True)
    model = MultiDecoderDPRNN(checkpoint["model_args"])
    model.load_published_weights(checkpoint["state_dict"])
    return model.eval()


def separate(samples, path):
    model = load_model(path)
    import torch
    # A single forward pass keeps all four estimates on the same timeline.
    # The learned encoder has an eight-sample kernel and a stride of four.
    padded = np.pad(samples, (0, max(8, (len(samples) + 3) // 4 * 4) - len(samples)))
    with torch.inference_mode():
        estimates = model(torch.from_numpy(padded)[None, :])
    tracks = estimates[0, :, :len(samples)].cpu().numpy()
    if tracks.shape != (4, len(samples)) or not np.isfinite(tracks).all():
        raise RuntimeError("The model returned invalid audio. Try another recording.")
    return tracks / max(1.0, float(np.max(np.abs(tracks))))


def encode_track(samples, rate=RATE):
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, 2, rate, len(samples), "NONE", "not compressed"))
        wav.writeframes(np.rint(np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
    return base64.b64encode(out.getvalue()).decode("ascii")


def runtime_ready():
    """True when the optional speech runtime (PyTorch) is installed, so live separation can run at all."""
    try:
        import torch  # noqa: F401
        return True
    except (ImportError, OSError):
        return False


def split(samples, rate, path, strictness=DEFAULT_STRICTNESS):
    """Separate a mono recording at `rate` into four full-bandwidth, equally loud voices at that same rate.

    The model listens at 8 kHz. Its decisions about who speaks when are applied, more or less strictly, to the
    full-bandwidth original, so the voices keep their top end. In "strict" mode a voice is also hushed while its
    speaker pauses, when leftovers of the others would otherwise stand out."""
    small = resample(samples, max(1, round(len(samples) * RATE / rate))) if rate != RATE else np.asarray(samples, dtype=np.float64)
    voices = refine(samples, separate(small.astype(np.float32), path), rate, RATE, STRICTNESS[strictness])
    if strictness == "strict":
        voices = gate(voices, rate)
    return level(voices)


@separator.get("/api/separate/status")
def separator_status():
    ready = runtime_ready()
    cached = False
    if ready:
        try:
            cached = model_path().is_file()
        except RuntimeError:
            cached = False
    return jsonify(runtime=ready, model_cached=cached, seconds=MAX_SECONDS)


@separator.post("/api/separate")
def split_recording():
    if not ipaddress.ip_address(request.remote_addr or "0.0.0.0").is_loopback:
        return jsonify(error="Open Roundtable on localhost to separate audio on this computer."), 403
    if request.mimetype != "application/octet-stream":
        return jsonify(error="Send mono signed 16-bit PCM audio."), 415
    try:
        rate = int(request.headers.get("X-Sample-Rate", RATE))
    except ValueError:
        rate = 0
    if not MIN_RATE <= rate <= MAX_RATE:
        return jsonify(error=f"Send audio between {MIN_RATE} and {MAX_RATE} Hz."), 400
    strictness = request.headers.get("X-Strictness", DEFAULT_STRICTNESS)
    if strictness not in STRICTNESS:
        return jsonify(error="Strictness must be natural, clear or strict."), 400
    limit = MAX_SECONDS * rate * 2
    raw = request.stream.read(limit + 1)
    if len(raw) < rate * 2 // 2 or len(raw) % 2 or len(raw) > limit:
        return jsonify(error=f"Choose a recording between half a second and {MAX_SECONDS} seconds long."), 400
    if not inference_lock.acquire(blocking=False):
        return jsonify(error="Another recording is being separated. Try again when it finishes."), 409
    try:
        samples = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768
        tracks = split(samples, rate, model_path(), strictness)
        response = jsonify(tracks=[encode_track(track, rate) for track in tracks], rate=rate)
        response.headers["Cache-Control"] = "no-store"
        return response
    except (RuntimeError, ValueError) as exc:
        return jsonify(error=str(exc)), 503
    except Exception:
        current_app.logger.exception("Local speech separation failed")
        return jsonify(error="Local inference failed. See the Roundtable server log."), 500
    finally:
        inference_lock.release()
