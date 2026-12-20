"""Skipping tracker files and extras in video torrents."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

from magneto.config import AppConfig
from magneto.filters import (
    FILES_SKIPPED,
    PENDING_LABELS,
    SKIP_EXTRAS,
    SKIP_TRACKER,
    apply_pending,
    unwanted_files,
)
from magneto.transmission import TransmissionClient, normalize_torrent
from magneto.web import create_app

GB = 1024**3


def files(*entries):
    return [{"name": name, "length": size} for name, size in entries]


MOVIE = files(
    ("Film/Film.2020.mkv", 8 * GB),
    ("Film/Subs/English.srt", 1000),
    ("Film/Sample/film.mkv", GB // 10),
    ("Film/film-sample.mkv", GB // 10),
    ("Film/Featurettes/Making Of.mkv", GB),
    ("Film/Film-trailer.mp4", GB // 10),
    ("Film/RARBG.txt", 30),
    ("Film/Visit tracker.url", 90),
    ("Film/poster.jpg", 5000),
)


def test_movie_keeps_only_the_feature_and_subtitles():
    assert unwanted_files(MOVIE, SKIP_EXTRAS) == [2, 3, 4, 5, 6, 7, 8]


def test_skipping_tracker_files_keeps_the_extras():
    movie = MOVIE + files(("Film/Extras/art.jpg", 5000), ("Film/booklet.pdf", 5000))
    # Samples, notes, links and the loose poster go; featurettes, trailer and art stay.
    assert unwanted_files(movie, SKIP_TRACKER) == [2, 3, 6, 7, 8]


def test_season_pack_keeps_every_episode_and_special():
    pack = files(
        ("Show/Season 01/S01E01.mkv", GB),
        ("Show/Season 01/S01E02.mkv", GB),
        ("Show/Specials/S00E01.mkv", GB),
        ("Show/Extras/Bloopers.mkv", GB),
    )
    assert unwanted_files(pack, SKIP_EXTRAS) == [3]


def test_titles_that_look_like_extras_are_kept():
    for name in ("Extras/Extras.S01E01.mkv", "Trailer Park Boys/Trailer.mkv"):
        assert unwanted_files(files((name, GB), ("x/a.nfo", 1)), SKIP_EXTRAS) == [1], name
    assert unwanted_files(files(("The.Sample.2019.mkv", GB)), SKIP_EXTRAS) == []


def test_nothing_is_skipped_without_video_to_keep():
    assert unwanted_files(files(("Book/book.epub", 10), ("Book/readme.txt", 1)), SKIP_EXTRAS) == []
    assert unwanted_files(files(("Pack/Sample/a.mkv", 10), ("Pack/a.nfo", 1)), SKIP_EXTRAS) == []


@dataclass
class Fake:
    torrents: list = field(default_factory=list)
    wanted_calls: list = field(default_factory=list)
    resumed: list = field(default_factory=list)

    def list_torrents(self):
        return [normalize_torrent(dict(torrent)) for torrent in self.torrents]

    def add_magnet(self, magnet, download_dir):
        self.torrents.append({"id": 7, "name": "Film", "labels": [], "files": [], "wanted": []})
        return {"torrent-added": {"id": 7}}

    add_torrent_file = add_magnet

    def set_labels(self, torrent_id, labels):
        self.torrents[0]["labels"] = labels

    def set_files_wanted(self, torrent_id, indices, *, wanted):
        self.wanted_calls.append((indices, wanted))
        for index in indices:
            self.torrents[0]["wanted"][index] = int(wanted)

    def set_seed_ratio(self, torrent_id, **_):
        pass

    def set_download_limit(self, torrent_id, **_):
        pass

    def set_upload_limit(self, torrent_id, **_):
        pass

    def resume(self, torrent_id):
        self.resumed.append(torrent_id)

    def metadata_arrives(self):
        self.torrents[0].update(files=MOVIE, wanted=[1] * len(MOVIE))


def test_pending_label_waits_for_metadata_then_applies_once():
    fake = Fake()
    fake.add_magnet("", "")
    fake.set_labels(7, ["keep-me", PENDING_LABELS[SKIP_EXTRAS]])
    assert apply_pending(fake, fake.list_torrents()) == []
    fake.metadata_arrives()
    assert apply_pending(fake, fake.list_torrents()) == ["Film"]
    assert apply_pending(fake, fake.list_torrents()) == []
    assert fake.torrents[0]["labels"] == ["keep-me", FILES_SKIPPED]
    assert len(fake.wanted_calls) == 1


def test_web_add_filter_and_download_all(tmp_path):
    fake = Fake()
    config = AppConfig.from_env()
    app = create_app(config, client=fake)
    client = app.test_client()
    page = client.get("/").get_data(as_text=True)
    assert '<option value="extras" selected>' in page
    token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)

    client.post(
        "/torrents",
        data={"csrf_token": token, "magnet": "magnet:?xt=urn:btih:abc", "file_filter": "extras"},
    )
    assert fake.torrents[0]["labels"] == [PENDING_LABELS[SKIP_EXTRAS]]
    fake.metadata_arrives()
    listing = client.get("/torrents/fragment").get_data(as_text=True)
    assert "7 file(s) skipped" in listing

    client.post("/torrents/7/all-files", data={"csrf_token": token})
    assert fake.torrents[0]["wanted"] == [1] * len(MOVIE)
    assert fake.torrents[0]["labels"] == []
    assert fake.resumed == [7]


def test_no_choice_leaves_the_torrent_alone():
    fake = Fake()
    client = create_app(AppConfig.from_env(), client=fake).test_client()
    page = client.get("/").get_data(as_text=True)
    token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
    upload = (io.BytesIO(b"d4:infode"), "a.torrent")
    client.post("/torrents", data={"csrf_token": token, "torrent_file": upload})
    assert fake.torrents[0]["labels"] == []


def test_an_empty_selection_is_never_sent():
    class Recording(TransmissionClient):
        def call(self, method, arguments=None):
            raise AssertionError("an empty list means every file to Transmission")

    Recording("http://unused").set_files_wanted(1, [], wanted=False)


def test_web_add_can_keep_the_extras():
    fake = Fake()
    client = create_app(AppConfig.from_env(), client=fake).test_client()
    page = client.get("/").get_data(as_text=True)
    token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
    client.post(
        "/torrents",
        data={"csrf_token": token, "magnet": "magnet:?xt=urn:btih:abc", "file_filter": "tracker"},
    )
    assert fake.torrents[0]["labels"] == [PENDING_LABELS[SKIP_TRACKER]]
    fake.metadata_arrives()
    assert "5 file(s) skipped" in client.get("/torrents/fragment").get_data(as_text=True)
