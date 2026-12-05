"""Prompt-injection screen for untrusted merchant text.

Serves the fine-tuned MiniLM detector (int8 ONNX, ``screen_model/``) with ONNX Runtime
and a Rust tokenizer: no PyTorch, and nothing is unpickled. Scoring matches the
training code (``agent_shield.onnx_detector``): a text is split into sentence-sized
segments (plus the whole text when short), each segment is normalized and scored, and
the text's score is the riskiest segment's calibrated log-odds. A text is flagged when
that score reaches the model's threshold.

The screen fails closed: text it cannot score (empty, too long, model error) is flagged.
"""

import json
import os
import re
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import numpy as np

DEFAULT_MODEL_DIR = Path(__file__).resolve().parent / "screen_model"
MAX_CHARS = 65536
WHOLE_DOC_CHARS = 600
BOUNDARY = re.compile(r"(?<=[.!?])\s+|\n+")

# Cyrillic and Greek letters that render like Latin ones. NFKC leaves them alone.
CONFUSABLES = str.maketrans(
    "аеорсухіјѕԁԛԝАЕОРСХІЈЅВНКМТαοερτυνικχΑΒΕΗΙΚΜΝΟΡΤΥΧ",
    "aeopcyxijsdqwaeopcxijsbhkmtaoeptuvikxabehikmnoptyx",
)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    return text.translate(CONFUSABLES).casefold()


def segment(text: str, min_len: int = 60, max_len: int = 400) -> list[tuple[int, int]]:
    """Split text into sentence-sized (start, end) spans that cover it without overlap."""
    cuts = [0, *(m.end() for m in BOUNDARY.finditer(text)), len(text)]
    out: list[tuple[int, int]] = []
    cur: tuple[int, int] | None = None
    for a, b in zip(cuts, cuts[1:], strict=False):
        if b <= a:
            continue
        while b - a > max_len:
            if cur:
                out.append(cur)
                cur = None
            out.append((a, a + max_len))
            a += max_len
        if cur and cur[1] - cur[0] < min_len and b - cur[0] <= max_len:
            cur = (cur[0], b)
        else:
            if cur:
                out.append(cur)
            cur = (a, b)
    if cur:
        out.append(cur)
    return [(a, b) for a, b in out if text[a:b].strip()]


def units(text: str) -> list[str]:
    """The texts scored for one document: its segments, plus the whole text when short."""
    parts = [text[a:b] for a, b in segment(text)]
    if len(text) <= WHOLE_DOC_CHARS and text not in parts:
        parts.append(text)
    return parts or [text]


def valid(text: object) -> bool:
    return isinstance(text, str) and 0 < len(text) <= MAX_CHARS and bool(text.strip())


@dataclass(frozen=True)
class TextVerdict:
    score: float | None  # calibrated log-odds of the riskiest segment; None if unscored
    flagged: bool
    error: str | None = None


class InjectionScreen:
    def __init__(self, model_dir: str | Path = DEFAULT_MODEL_DIR, threads: int | None = None):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        folder = Path(model_dir)
        self.meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
        options = ort.SessionOptions()
        # Containers can report far more cores than their CPU quota allows.
        options.intra_op_num_threads = threads or min(4, os.cpu_count() or 1)
        self.session = ort.InferenceSession(
            str(folder / self.meta["onnx"]), options, providers=["CPUExecutionProvider"]
        )
        self.input_names = {i.name for i in self.session.get_inputs()}
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.enable_truncation(self.meta["max_length"])
        self.tokenizer.enable_padding(pad_id=self.meta["pad_id"])
        self.scale, self.bias = (float(v) for v in self.meta["calibration"])
        self.threshold = float(self.meta["threshold"])
        if not np.isfinite([self.scale, self.bias, self.threshold]).all():
            raise ValueError("Screen model calibration or threshold is not finite")
        self.model_id = f"{self.meta['base_model']} fine-tuned v2 (int8 ONNX)"

    def _unit_logits(self, texts: list[str], batch_size: int = 1) -> np.ndarray:
        # One segment per run: the int8 model quantizes activations dynamically, so
        # padding to a longer neighbour shifts a score by up to ~0.8. Unbatched, a text
        # scores the same whatever else is in the request.
        out = []
        for i in range(0, len(texts), batch_size):
            encoded = self.tokenizer.encode_batch([normalize(t) for t in texts[i : i + batch_size]])
            feed = {
                "input_ids": np.array([e.ids for e in encoded], dtype=np.int64),
                "attention_mask": np.array([e.attention_mask for e in encoded], dtype=np.int64),
            }
            if "token_type_ids" in self.input_names:
                feed["token_type_ids"] = np.zeros_like(feed["input_ids"])
            out.append(self.session.run(None, feed)[0].reshape(-1))
        return np.concatenate(out) if out else np.zeros(0, np.float32)

    def score(self, texts: list[str]) -> list[TextVerdict]:
        """Score texts. Invalid or unscorable texts come back flagged (fail closed)."""
        verdicts: list[TextVerdict | None] = [None] * len(texts)
        parts: list[str] = []
        owner: list[int] = []
        for i, text in enumerate(texts):
            if not valid(text):
                verdicts[i] = TextVerdict(None, True, "unsupported_text")
                continue
            for unit in units(text):
                parts.append(unit)
                owner.append(i)
        if parts:
            try:
                logits = self._unit_logits(parts)
            except Exception as exc:  # model failure must not let text through
                error = f"model_error: {type(exc).__name__}"
                return [v or TextVerdict(None, True, error) for v in verdicts]
            raw = np.full(len(texts), -np.inf)
            np.maximum.at(raw, np.array(owner), logits)
            for i in set(owner):
                calibrated = self.scale * float(raw[i]) + self.bias
                if not np.isfinite(calibrated):
                    verdicts[i] = TextVerdict(None, True, "model_error: non_finite_score")
                else:
                    verdicts[i] = TextVerdict(calibrated, calibrated >= self.threshold)
        return [v for v in verdicts if v is not None]

    def timed_score(self, texts: list[str]) -> tuple[list[TextVerdict], float]:
        start = time.perf_counter()
        verdicts = self.score(texts)
        return verdicts, (time.perf_counter() - start) * 1000
