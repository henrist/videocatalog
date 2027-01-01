"""Clips as files in folders."""

import time

from videocatalog.folders import NOT_USED, FolderFile, Folders


def run(root, files):
    made = []

    def make(file, out):
        made.append(file.start)
        out.write_text(str(file.start))

    folders = Folders(root, make)
    assert folders.start(files)
    while folders.progress.running:
        time.sleep(0.01)
    assert folders.progress.failed == 0
    assert folders.progress.done == folders.progress.total
    return made


def tree(root):
    files = (p for p in root.rglob("*") if p.is_file())
    return {str(p.relative_to(root)): p.read_text() for p in files}


def clip(start, *folders, title=None):
    return FolderFile(folders=list(folders), tape="T_1", start=start, end=start + 5, title=title)


def name(start, title=""):
    return f"T_1_00h00m{start:02d}.00s-00h00m{start + 5:02d}.00s{title}.mp4"


def test_a_changed_name_moves_the_file(tmp_path):
    assert run(tmp_path, [clip(0, "1993", "1993 Tape 1"), clip(5, "1993", "1993 Tape 1")]) == [0, 5]
    renamed = [clip(0, "1994", "1994-06-18 Bursdag", title="Kake?"), clip(5, "1993", "1993 Tape 1")]
    assert run(tmp_path, renamed) == []
    assert tree(tmp_path) == {
        f"1994/1994-06-18 Bursdag/{name(0, ' Kake-')}": "0.0",
        f"1993/1993 Tape 1/{name(5)}": "5.0",
    }


def test_nothing_is_deleted(tmp_path):
    run(tmp_path, [clip(0, "1993"), clip(5, "1993")])
    (tmp_path / "1993" / "mine.mp4").write_text("mine")
    assert run(tmp_path, [clip(5, "1994")]) == []
    assert tree(tmp_path) == {
        f"{NOT_USED}/{name(0)}": "0.0",
        f"1994/{name(5)}": "5.0",
        "1993/mine.mp4": "mine",
    }
    assert run(tmp_path, [clip(0, "1993"), clip(5, "1994")]) == []


def test_stays_inside_the_folder(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    run(root, [clip(0, "..", "../../x", title="a/../../b")])
    assert list(tmp_path.iterdir()) == [root]
    assert len(tree(root)) == 1


def test_a_file_in_the_way_is_reported(tmp_path):
    run(tmp_path, [clip(0, "1993")])
    (tmp_path / "1994").write_text("mine")
    folders = Folders(tmp_path, lambda file, out: None)
    folders.start([clip(0, "1994")])
    while folders.progress.running:
        time.sleep(0.01)
    assert folders.progress.failed == 1


def test_a_clip_that_fails_is_tried_again_next_time(tmp_path):
    def broken(file, out):
        out.write_text("half")
        raise OSError

    folders = Folders(tmp_path, broken)
    folders.start([clip(0, "1993")])
    while folders.progress.running:
        time.sleep(0.01)
    assert folders.progress.failed == 1
    assert tree(tmp_path) == {}
    assert run(tmp_path, [clip(0, "1993")]) == [0]
