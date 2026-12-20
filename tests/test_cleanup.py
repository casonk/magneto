"""Deleting tracker files already on disk."""

from __future__ import annotations

from magneto import cli
from magneto.cleanup import download_tracker_files, library_tracker_files


def make(root, *names):
    for name in names:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")


def names(root, paths):
    return [path.relative_to(root).as_posix() for path in paths]


def test_library_cleanup_stays_inside_release_folders(tmp_path):
    make(
        tmp_path,
        "movies/A/A.mkv",
        "movies/A/A.nfo",
        "movies/A/poster.jpg",
        "movies/A/.release/ad.txt",
        "movies/A/.release/site.jpg",
        "movies/A/.release/A.srt",
        "movies/A/.release/sample.mkv",
        "movies/A/.release/Extras/art.jpg",
    )
    (tmp_path / "movies/A/.release/link.txt").symlink_to(tmp_path / "movies/A/A.nfo")
    assert names(tmp_path, library_tracker_files(tmp_path)) == [
        "movies/A/.release/ad.txt",
        "movies/A/.release/site.jpg",
    ]


def test_download_cleanup_skips_listed_and_non_video_downloads(tmp_path):
    make(tmp_path, "Done/f.mkv", "Done/ad.txt", "Busy/f.mkv", "Busy/ad.txt", "Book/notes.txt")
    assert names(tmp_path, download_tracker_files(tmp_path, {"Busy"})) == ["Done/ad.txt"]


def test_clean_only_deletes_with_apply(tmp_path, monkeypatch, capsys):
    make(tmp_path / "library", "A/.release/ad.txt")
    ad = tmp_path / "library/A/.release/ad.txt"
    monkeypatch.setenv("MAGNETO_ENV_FILE", str(tmp_path / "none"))
    monkeypatch.setenv("MAGNETO_DOWNLOAD_DIR", str(tmp_path / "downloads"))
    monkeypatch.setenv("MAGNETO_LIBRARY_DIR", str(tmp_path / "library"))
    monkeypatch.setattr(cli.TransmissionClient, "list_torrents", lambda self: [])

    assert cli.main(["clean"]) == 0
    assert ad.exists()
    assert cli.main(["clean", "--apply"]) == 0
    assert not ad.exists()
    assert "deleted 1 tracker file(s)" in capsys.readouterr().out
