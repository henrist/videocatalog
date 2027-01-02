"""When each word of a transcript is said, with Nordlyd's model for that.

Needs the `ai` extra: uv sync --extra ai
"""

import json
from pathlib import Path

from .transcription import BATCH, NEW_NAMES, PAD, RATE

MODEL = "NbAiLab/nordlyd-forcedaligner-qwen0.6B-dec26preview"
# Trained from this model, which has the files that transformers needs to run it.
BASE = "Qwen/Qwen3-ForcedAligner-0.6B-hf"
SAME_PIECE = 0.02
SHORTEST = 0.3  # the model may end a short word when it starts


def join_lines(lines: list[dict]) -> list[list[dict]]:
    """Lines heard as one piece only have guessed times between them, so find their words together."""
    pieces: list[list[dict]] = []
    for line in lines:
        if pieces and abs(line["start"] - pieces[-1][-1]["end"]) <= SAME_PIECE:
            pieces[-1].append(line)
        else:
            pieces.append([line])
    return pieces


def has_times(path: Path) -> bool:
    return all("words" in line for line in json.loads(path.read_text())["segments"])


class WordTimer:
    def __init__(self) -> None:
        import torch
        from transformers import AutoConfig, AutoModelForTokenClassification, AutoProcessor

        device = "cuda:0" if torch.cuda.is_available() else "cpu"
        if torch.backends.mps.is_available():
            device = "mps"
        self.processor = AutoProcessor.from_pretrained(BASE)
        self.model = AutoModelForTokenClassification.from_pretrained(
            MODEL,
            config=AutoConfig.from_pretrained(BASE),
            key_mapping={**NEW_NAMES, r"^thinker\.lm_head\.": "score."},
            dtype=torch.bfloat16,
            device_map=device,
        ).eval()

    def _times(self, clips: list, words: list[list[str]]) -> list[list[tuple[float, float]]]:
        import torch

        talk = [
            [
                {
                    "role": "user",
                    "content": [
                        {"type": "audio", "audio": clip},
                        *({"type": "text", "text": word} for word in said),
                    ],
                }
            ]
            for clip, said in zip(clips, words, strict=True)
        ]
        inputs = self.processor.apply_chat_template(
            talk,
            tokenize=True,
            return_dict=True,
            processor_kwargs={"return_tensors": "pt", "padding": True},
        ).to(self.model.device, self.model.dtype)
        with torch.inference_mode():
            logits = self.model(**inputs).logits
        found = self.processor.decode_forced_alignment(
            logits, inputs["input_ids"], words, self.model.config.timestamp_token_id
        )
        return [[(w["start_time"], w["end_time"]) for w in piece] for piece in found]

    def add_times(self, audio, lines: list[dict]) -> None:
        """Give each line `words`, the start of every word in its text, and better ends."""
        pieces = sorted(join_lines(lines), key=lambda p: p[-1]["end"] - p[0]["start"])
        for i in range(0, len(pieces), BATCH):
            batch = pieces[i : i + BATCH]
            starts = [max(0.0, piece[0]["start"] - PAD) for piece in batch]
            clips = [
                audio[int(start * RATE) : int((piece[-1]["end"] + PAD) * RATE)]
                for start, piece in zip(starts, batch, strict=True)
            ]
            words = [[w for line in piece for w in line["text"].split()] for piece in batch]
            for start, piece, found in zip(starts, batch, self._times(clips, words), strict=True):
                left = iter(found)
                for line in piece:
                    own = [next(left) for _ in line["text"].split()]
                    line["words"] = [round(start + a, 2) for a, _ in own]
                    line["start"] = line["words"][0]
                    line["end"] = round(max(start + own[-1][1], line["words"][-1] + SHORTEST), 2)
