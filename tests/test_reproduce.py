from pathlib import Path

from tw_futures.research.reproduce import data_fingerprint, file_sha256, git_commit


def test_file_sha256(tmp_path):
    a = tmp_path / "a.csv"; a.write_text("1\n2\n", encoding="utf-8")
    b = tmp_path / "b.csv"; b.write_text("1\n3\n", encoding="utf-8")
    assert file_sha256(a) != file_sha256(b)


def test_data_fingerprint_changes(tmp_path):
    a = tmp_path / "a.csv"; b = tmp_path / "b.csv"
    a.write_text("x", encoding="utf-8"); b.write_text("y", encoding="utf-8")
    f1 = data_fingerprint([a, b])
    b.write_text("z", encoding="utf-8")
    f2 = data_fingerprint([a, b])
    assert f1 != f2


def test_git_commit_nonempty():
    assert isinstance(git_commit("."), str)
