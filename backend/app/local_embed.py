"""Meaning search on THIS server — no Gemini / OpenAI call, no quota, no cost (user's choice, 13 Dec 2026).

Model: multilingual-e5-small (Bangla + English + 100 languages), int8 ONNX export by Xenova, pinned to one revision
and checked by sha256 when the Docker image is built (`python -m app.local_embed --download`). It runs with
onnxruntime on the CPU: ~120 MB file, ~250 MB memory per worker that uses it, a query in tens of milliseconds.
Loaded on first use, once per process. e5 wants the prefix "query: " for a question and "passage: " for a document.
"""
from __future__ import annotations

import hashlib
import logging
import os
import sys
import threading
import urllib.request
from typing import Any

logger = logging.getLogger(__name__)

MODEL = "multilingual-e5-small"
DIM = 384
REPO = "Xenova/multilingual-e5-small"
REVISION = "761b726dd34fb83930e26aab4e9ac3899aa1fa78"
FILES = {  # served name → (path in the repo, sha256)
    "model.onnx": ("onnx/model_quantized.onnx", "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193"),
    "tokenizer.json": ("tokenizer.json", "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39"),
}
MODEL_DIR = os.environ.get("LOCAL_EMBED_DIR", "/opt/models/multilingual-e5-small")
MAX_TOKENS = 384
BATCH = 4  # small batches: peak memory ~560 MB instead of ~1 GB (measured 13 Dec 2026)
IDLE_UNLOAD_SECONDS = 15 * 60  # each web worker loads its own copy: let it go when nobody searched for a while

_lock = threading.Lock()
_state: dict[str, Any] = {"session": None, "tokenizer": None, "inputs": [], "timer": None}


class LocalEmbedError(Exception):
    pass


def available() -> bool:
    """The model files are on this server and the libraries are installed."""
    if not all(os.path.isfile(os.path.join(MODEL_DIR, name)) for name in FILES):
        return False
    try:
        import numpy  # noqa: F401
        import onnxruntime  # noqa: F401
        import tokenizers  # noqa: F401
    except ImportError:
        return False
    return True


def _load() -> None:
    if _state["session"] is not None:
        return
    with _lock:
        if _state["session"] is not None:
            return
        if not available():
            raise LocalEmbedError("এই সার্ভারে লোকাল মডেল নেই (ডকার ইমেজ আবার বানাতে হবে)")
        import onnxruntime as ort
        from tokenizers import Tokenizer

        tok = Tokenizer.from_file(os.path.join(MODEL_DIR, "tokenizer.json"))
        tok.enable_truncation(max_length=MAX_TOKENS)
        tok.enable_padding(pad_id=tok.token_to_id("<pad>") or 1, pad_token="<pad>")
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2  # the server also answers requests: never take every core
        opts.inter_op_num_threads = 1
        opts.enable_cpu_mem_arena = False  # the arena kept the indexing peak (1.4 GB in a worker) for good
        opts.enable_mem_pattern = False
        session = ort.InferenceSession(os.path.join(MODEL_DIR, "model.onnx"), opts, providers=["CPUExecutionProvider"])
        _state.update(tokenizer=tok, session=session, inputs=[i.name for i in session.get_inputs()])
        logger.info("local embedding model loaded (%s)", MODEL)


def unload() -> None:
    """Free the model's memory (it is loaded again on the next search)."""
    with _lock:
        _state.update(session=None, tokenizer=None, inputs=[], timer=None)
    import gc

    gc.collect()


def _touch() -> None:
    """Restart the idle countdown after each use."""
    old = _state.get("timer")
    if old is not None:
        old.cancel()
    timer = threading.Timer(IDLE_UNLOAD_SECONDS, unload)
    timer.daemon = True
    timer.start()
    _state["timer"] = timer


def embed(texts: list[str], query: bool = False) -> list[list[float]]:
    """One unit vector (DIM floats) per text. Raises LocalEmbedError."""
    import numpy as np

    _load()
    _touch()
    prefix = "query: " if query else "passage: "
    out: list[list[float]] = []
    try:
        for i in range(0, len(texts), BATCH):
            enc = _state["tokenizer"].encode_batch([prefix + (t or " ")[:4000] for t in texts[i:i + BATCH]])
            ids = np.array([e.ids for e in enc], dtype=np.int64)
            mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
            feed = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in _state["inputs"]:
                feed["token_type_ids"] = np.zeros_like(ids)
            hidden = _state["session"].run(None, {k: v for k, v in feed.items() if k in _state["inputs"]})[0]
            weights = mask[:, :, None].astype(np.float32)
            pooled = (hidden * weights).sum(axis=1) / np.clip(weights.sum(axis=1), 1e-9, None)  # mean over real tokens
            pooled /= np.clip(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-12, None)
            out.extend(pooled.astype(np.float32).tolist())
    except LocalEmbedError:
        raise
    except Exception as exc:  # noqa: BLE001 - the caller treats it like an unreachable API
        raise LocalEmbedError(f"লোকাল মডেল চালানো যায়নি: {type(exc).__name__}") from exc
    return out


def download(target: str = MODEL_DIR) -> None:
    """At image build time: fetch the pinned files and check their sha256 (a changed file stops the build)."""
    os.makedirs(target, exist_ok=True)
    for name, (path, digest) in FILES.items():
        dest = os.path.join(target, name)
        if os.path.isfile(dest) and _sha256(dest) == digest:
            continue
        url = f"https://huggingface.co/{REPO}/resolve/{REVISION}/{path}"
        urllib.request.urlretrieve(url, dest + ".part")  # noqa: S310 - fixed https URL
        got = _sha256(dest + ".part")
        if got != digest:
            os.remove(dest + ".part")
            raise SystemExit(f"{name}: sha256 {got} != {digest}")
        os.replace(dest + ".part", dest)
        print(f"{name}: ok")


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


if __name__ == "__main__" and "--download" in sys.argv:
    download()
