import pytest

from videocatalog import transcription
from videocatalog.transcription import (
    Transcriber,
    halves,
    join_speech,
    split_lines,
    unstuck,
    without_hesitation,
)


def test_joins_speech_close_together_up_to_a_limit():
    speech = [(0.0, 2.0), (3.0, 8.0), (12.0, 14.0), (14.5, 20.0), (20.5, 28.0)]
    assert join_speech(speech) == [(0.0, 8.0), (12.0, 20.0), (20.5, 28.0)]


def test_sentences_share_the_time():
    lines = split_lines("Klokka er 12. Vi går. og så videre", 10, 20)
    assert [line["text"] for line in lines] == ["Klokka er 12.", "Vi går. og så videre"]
    assert lines[0]["start"] == 10
    assert lines[-1]["end"] == 20
    assert lines[0]["end"] == lines[1]["start"]


def test_cuts_a_piece_where_it_is_quiet():
    np = pytest.importorskip("numpy")
    audio = np.ones(16000 * 9, np.float32)
    audio[16000 * 5 : 16000 * 5 + 8000] = 0
    (start, at), (_, end) = halves(audio, (0.0, 9.0))
    assert (start, end) == (0.0, 9.0)
    assert 5 <= at <= 5.5


def test_words_the_model_gets_stuck_on_are_kept_once():
    assert unstuck("Se her, i og i og i og i og i og Så gikk vi.") == "Se her, i og Så gikk vi."
    assert unstuck("Nei, nei, nei! Ikke gjør det.") == "Nei, nei, nei! Ikke gjør det."


def test_hesitation_is_left_out():
    assert (
        without_hesitation("Ee…, så lenge han… ehm, ja, får lov.") == "Så lenge han… ja, får lov."
    )
    assert without_hesitation("Eventyr på en øy, mm, eh? Eh…") == "Eventyr på en øy, mm, eh?"


@pytest.mark.parametrize(
    ("confidence", "expected"),
    [(0.9, ["Hei du.", "Nå drar vi."]), (0.1, ["Hei du ja"])],
)
def test_a_piece_the_model_gets_stuck_on_is_heard_again(monkeypatch, confidence, expected):
    np = pytest.importorskip("numpy")
    monkeypatch.setattr(transcription, "find_speech", lambda audio: [(0.0, 4.0)])

    def recognize(self, pieces):
        if len(pieces) == 1:
            return [("Hei du ja ja ja ja ja", 0.9)]
        return [("Hei du.", confidence), ("Nå drar vi.", confidence)]

    monkeypatch.setattr(Transcriber, "_recognize", recognize)
    lines = Transcriber.__new__(Transcriber).transcribe(np.ones(16000 * 5, np.float32))
    assert [line["text"] for line in lines] == expected
