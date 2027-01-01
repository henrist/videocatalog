"""What is said on a tape, with times. Uses Nordlyd, the National Library of Norway's speech model.

Needs the `ai` extra: uv sync --extra ai
"""

import json
import re
import subprocess
from collections.abc import Iterator
from pathlib import Path

MODEL = "NbAiLab/nordlyd-asr-qwen1.7b-dec26preview"
# Trained from this model, which has the files that transformers needs to run it.
BASE = "Qwen/Qwen3-ASR-1.7B-hf"
NEW_NAMES = {
    r"^thinker\.model\.": "model.language_model.",
    r"^thinker\.lm_head\.": "lm_head.",
    r"^thinker\.audio_tower\.proj1\.": "model.multi_modal_projector.linear_1.",
    r"^thinker\.audio_tower\.proj2\.": "model.multi_modal_projector.linear_2.",
    r"^thinker\.": "model.",
}
# Write every word that is said, instead of a tidied text that leaves out more than it should.
# The base model has another name for the token Nordlyd knows as <verbatim>.
VERBATIM = "\n<blank1>"
HESITATION = re.compile(r"(?<!\w)(?:ee+h*m*|ehm*|øø+|øhm*)(?![\w?])[.,…]*\s*(\w?)", re.IGNORECASE)
RATE = 16000
MAX_SECS = 15.0  # longer pieces make the model skip speech
JOIN_GAP = 1.2
PAD = 0.35
BATCH = 8
MIN_CONFIDENCE = 0.5

STUCK = re.compile(r"\b(\w.{0,40}?)(?:\W+\1\b){4,}", re.IGNORECASE)

Piece = tuple[float, float]  # start and end in seconds


def read_audio(path: Path):
    import numpy as np

    cmd = ["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(RATE)]
    pcm = subprocess.run([*cmd, "-f", "s16le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(pcm, np.int16).astype(np.float32) / 32768


def join_speech(speech: list[Piece]) -> list[Piece]:
    """Join bits of speech close to each other, so each piece has some context."""
    pieces: list[Piece] = []
    for start, end in speech:
        if pieces and start - pieces[-1][1] <= JOIN_GAP and end - pieces[-1][0] <= MAX_SECS:
            pieces[-1] = (pieces[-1][0], end)
        else:
            pieces.append((start, end))
    return pieces


def halves(audio, piece: Piece) -> list[Piece]:
    """Cut a piece at the quietest moment near its middle."""
    import numpy as np

    start, end = piece
    third = (end - start) / 3
    window = RATE // 5
    middle = np.abs(audio[int((start + third) * RATE) : int((end - third) * RATE)])
    blocks = middle[: len(middle) // window * window].reshape(-1, window).mean(1)
    at = start + third + (int(blocks.argmin()) + 0.5) * window / RATE
    return [(start, at), (at, end)]


def find_speech(audio) -> list[Piece]:
    import torch
    from silero_vad import get_speech_timestamps, load_silero_vad

    found = get_speech_timestamps(
        torch.from_numpy(audio),
        load_silero_vad(onnx=True),
        threshold=0.3,
        min_silence_duration_ms=400,
        speech_pad_ms=150,
        max_speech_duration_s=MAX_SECS,
    )
    return [(s["start"] / RATE, s["end"] / RATE) for s in found]


def unstuck(text: str) -> str:
    """Keep words that are repeated over and over only once."""
    return STUCK.sub(r"\1", text)


def without_hesitation(text: str) -> str:
    return HESITATION.sub(lambda m: m[1].upper() if m[0][0].isupper() else m[1], text).strip()


def usable(text: str, confidence: float) -> str:
    return without_hesitation(unstuck(text)) if confidence >= MIN_CONFIDENCE else ""


def split_lines(text: str, start: float, end: float) -> list[dict]:
    """One line per sentence, sharing the time by length."""
    sentences = re.split(r"(?<=[.!?…])\s+(?=[^\W\d_a-zæøå])", text)
    per_char = (end - start) / sum(map(len, sentences))
    lines = []
    for sentence in sentences:
        stop = start + len(sentence) * per_char
        lines.append({"start": round(start, 2), "end": round(stop, 2), "text": sentence})
        start = stop
    return lines


class Transcriber:
    def __init__(self) -> None:
        import torch
        from transformers import AutoConfig, AutoModelForMultimodalLM, AutoProcessor

        device = "cuda:0" if torch.cuda.is_available() else "cpu"
        if torch.backends.mps.is_available():
            device = "mps"
        self.model = AutoModelForMultimodalLM.from_pretrained(
            MODEL,
            config=AutoConfig.from_pretrained(BASE),
            key_mapping=NEW_NAMES,
            dtype=torch.bfloat16,
            device_map=device,
        ).eval()
        self.processor = AutoProcessor.from_pretrained(BASE)
        self.processor.tokenizer.padding_side = "left"

    def _recognize(self, pieces: list) -> Iterator[tuple[str, float]]:
        """Text and confidence for each piece of audio."""
        import torch

        prompt = self.processor.apply_chat_template(
            [
                {"role": "system", "content": ""},
                {"role": "user", "content": [{"type": "audio", "audio": None}]},
            ],
            tokenize=False,
            add_generation_prompt=True,
        ).replace("<|audio_end|>", f"<|audio_end|>{VERBATIM}")
        tokenizer = self.processor.tokenizer
        batch = self.processor(
            text=[f"{prompt}language Norwegian<asr_text>"] * len(pieces),
            audio=pieces,
            sampling_rate=RATE,
            return_tensors="pt",
            padding=True,
            truncation=False,
        ).to(self.model.device)
        batch["input_features"] = batch["input_features"].to(self.model.dtype)
        with torch.inference_mode():
            out = self.model.generate(
                **batch,
                do_sample=False,
                max_new_tokens=200,
                eos_token_id=tokenizer.eos_token_id,
                pad_token_id=tokenizer.pad_token_id,
                output_scores=True,
                return_dict_in_generate=True,
            )
        tokens = out.sequences[:, batch["input_ids"].shape[1] :]
        chances = torch.stack(
            [
                s.float().softmax(-1).gather(1, tokens[:, i : i + 1])[:, 0]
                for i, s in enumerate(out.scores)
            ],
            1,
        )
        for row, chance in zip(tokens, chances, strict=True):
            real = (row != tokenizer.pad_token_id) & (row != tokenizer.eos_token_id)
            text = tokenizer.decode(row[real], skip_special_tokens=True).strip()
            confidence = chance[real].log().mean().exp().item() if real.any() else 0.0
            yield text, confidence

    def _listen(self, audio, pieces: list[Piece]) -> dict[Piece, tuple[str, float]]:
        by_length = sorted(pieces, key=lambda p: p[1] - p[0])
        heard = {}
        for i in range(0, len(by_length), BATCH):
            batch = by_length[i : i + BATCH]
            clips = [audio[int(max(0, a - PAD) * RATE) : int((b + PAD) * RATE)] for a, b in batch]
            heard |= zip(batch, self._recognize(clips), strict=True)
        return heard

    def transcribe(self, audio) -> list[dict]:
        heard = self._listen(audio, join_speech(find_speech(audio)))
        # With little text for its length, a piece often has more speech than the model wrote down.
        # It may also get stuck on a few words, and miss everything after them.
        thin = {
            piece: halves(audio, piece)
            for piece, (text, _) in heard.items()
            if (piece[1] - piece[0] > 5 and len(text) < 6 * (piece[1] - piece[0]))
            or (piece[1] - piece[0] > 2 and STUCK.search(text))
        }
        again = self._listen(audio, [half for both in thin.values() for half in both])
        for piece, both in thin.items():
            if sum(len(usable(*again[h])) for h in both) > len(usable(*heard[piece])):
                del heard[piece]
                heard |= {h: again[h] for h in both}
        return [
            {**line, "confidence": round(confidence, 2)}
            for (start, end), (text, confidence) in sorted(heard.items())
            if usable(text, confidence)
            for line in split_lines(usable(text, confidence), start, end)
        ]


def write_transcript(path: Path, lines: list[dict]) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"model": MODEL, "segments": lines}, ensure_ascii=False, indent=1))
    tmp.replace(path)
