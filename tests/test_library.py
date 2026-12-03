from __future__ import annotations

from dataclasses import dataclass, field

import pytest

from magneto.library import REMOVE_AFTER_FILING, file_completed, is_ready_to_file

DOWNLOADS = "/srv/snowbridge/share/torrents"
LIBRARY = "/srv/media/library"


def _torrent(torrent_id=1, **overrides):
    torrent = {
        "id": torrent_id,
        "name": f"torrent-{torrent_id}",
        "status": 0,
        "percentDone": 1.0,
        "leftUntilDone": 0,
        "error": 0,
        "downloadDir": DOWNLOADS,
    }
    torrent.update(overrides)
    return torrent


@dataclass
class FakeClient:
    torrents: list[dict]
    moves: list[tuple[int, str, bool]] = field(default_factory=list)

    def list_torrents(self):
        return self.torrents

    removals: list[tuple[int, bool]] = field(default_factory=list)

    def remove(self, torrent_id, *, delete_local_data):
        self.removals.append((torrent_id, delete_local_data))

    def set_location(self, torrent_id, location, *, move):
        self.moves.append((torrent_id, location, move))


def test_complete_torrent_in_download_dir_is_ready():
    assert is_ready_to_file(_torrent(), DOWNLOADS)
    assert is_ready_to_file(_torrent(status=6, downloadDir=DOWNLOADS + "/"), DOWNLOADS)


def test_incomplete_errored_checking_or_already_moved_torrent_is_not_ready():
    assert not is_ready_to_file(_torrent(percentDone=0.5, leftUntilDone=10), DOWNLOADS)
    assert not is_ready_to_file(_torrent(error=3), DOWNLOADS)
    assert not is_ready_to_file(_torrent(status=2), DOWNLOADS)
    assert not is_ready_to_file(_torrent(downloadDir=LIBRARY), DOWNLOADS)


def test_file_completed_moves_ready_torrents_into_library():
    client = FakeClient([_torrent(1), _torrent(2, percentDone=0.2, leftUntilDone=5)])

    result = file_completed(
        client, download_dir=DOWNLOADS, library_dir=LIBRARY, exists=lambda _path: False
    )

    assert client.moves == [(1, LIBRARY, True)]
    assert result.moved == ("torrent-1",)
    assert result.skipped == ()


def test_file_completed_leaves_name_collisions_in_place():
    client = FakeClient([_torrent(1), _torrent(2)])

    result = file_completed(
        client,
        download_dir=DOWNLOADS,
        library_dir=LIBRARY,
        exists=lambda path: path == f"{LIBRARY}/torrent-1",
    )

    assert client.moves == [(2, LIBRARY, True)]
    assert result.skipped == ("torrent-1",)


def test_file_completed_dry_run_reports_without_moving():
    client = FakeClient([_torrent(1)])

    result = file_completed(
        client,
        download_dir=DOWNLOADS,
        library_dir=LIBRARY,
        dry_run=True,
        exists=lambda _path: False,
    )

    assert client.moves == []
    assert result.moved == ("torrent-1",)


def test_tracker_errors_do_not_block_filing():
    assert is_ready_to_file(_torrent(error=2), DOWNLOADS)


def test_pending_removal_happens_only_once_the_torrent_is_in_the_library():
    labels = [REMOVE_AFTER_FILING]
    client = FakeClient(
        [_torrent(1, labels=labels), _torrent(2, labels=labels, downloadDir=LIBRARY)]
    )

    result = file_completed(
        client,
        download_dir=DOWNLOADS,
        library_dir=LIBRARY,
        exists=lambda path: path == f"{LIBRARY}/torrent-2",
    )

    assert client.moves == [(1, LIBRARY, True)]
    assert client.removals == [(2, False)]
    assert result.removed == ("torrent-2",)


@pytest.mark.parametrize(
    ("overrides", "dropped"),
    [
        ({"isFinished": True}, True),
        ({"seedRatioMode": 1, "seedRatioLimit": 0.0}, True),
        ({}, False),  # paused by hand, still allowed to seed
        ({"isFinished": True, "status": 6}, False),
        ({"isFinished": True, "error": 3}, False),
        ({"isFinished": True, "downloadDir": DOWNLOADS}, False),  # filed first
    ],
)
def test_drop_finished_removes_only_filed_torrents_done_seeding(overrides, dropped):
    client = FakeClient([_torrent(1, **{"downloadDir": LIBRARY, **overrides})])

    file_completed(
        client,
        download_dir=DOWNLOADS,
        library_dir=LIBRARY,
        drop_finished=True,
        exists=lambda path: overrides.get("downloadDir") != DOWNLOADS,
    )

    assert client.removals == ([(1, False)] if dropped else [])
