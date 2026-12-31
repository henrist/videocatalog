import pytest

from videocatalog.transcription import halves, join_speech, split_lines, unstuck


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
    assert (
        unstuck("Se her, i og i og i og i og i og i og Så gikk vi.") == "Se her, i og Så gikk vi."
    )
    assert unstuck("Nei, nei, nei! Ikke gjør det.") == "Nei, nei, nei! Ikke gjør det."
