"""Move finished downloads out of the download dir into the media library."""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

# Transmission is verifying or about to verify local data; moving now would race it.
CHECKING_STATUSES = {1, 2}
# Transmission error codes 1 and 2 are tracker warnings and errors, which say nothing
# about the downloaded data. Only a local error (3) makes the files unsafe to move.
LOCAL_ERROR = 3
# Torrent label set when the user removes a finished download that is not filed yet.
# It lives in Transmission so the web UI (which may run in a pod) and the host job share it.
REMOVE_AFTER_FILING = "magneto-remove-after-filing"


class LibraryClient(Protocol):
    def list_torrents(self) -> list[dict[str, Any]]: ...

    def set_location(self, torrent_id: int, location: str, *, move: bool) -> None: ...

    def remove(self, torrent_id: int, *, delete_local_data: bool) -> None: ...


@dataclass(frozen=True)
class FilingResult:
    moved: tuple[str, ...] = ()
    skipped: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()


def _same_dir(left: str, right: str) -> bool:
    return os.path.normpath(left) == os.path.normpath(right)


def awaits_filing(torrent: dict[str, Any], download_dir: str) -> bool:
    """A complete download, free of local errors, still sitting in the download dir."""
    if not _same_dir(str(torrent.get("downloadDir") or ""), download_dir):
        return False
    if float(torrent.get("percentDone") or 0.0) < 1 or int(torrent.get("leftUntilDone") or 0):
        return False
    return int(torrent.get("error") or 0) != LOCAL_ERROR


def is_ready_to_file(torrent: dict[str, Any], download_dir: str) -> bool:
    """A download awaiting filing that Transmission is not busy verifying."""
    if not awaits_filing(torrent, download_dir):
        return False
    return int(torrent.get("status") or 0) not in CHECKING_STATUSES


def removal_pending(torrent: dict[str, Any]) -> bool:
    return REMOVE_AFTER_FILING in (torrent.get("labels") or [])


def is_done_seeding(torrent: dict[str, Any]) -> bool:
    """Stopped, complete, and with no seeding left to do.

    A torrent paused by hand that is still allowed to seed does not count.
    """
    if int(torrent.get("status") or 0) != 0 or float(torrent.get("percentDone") or 0.0) < 1:
        return False
    if int(torrent.get("leftUntilDone") or 0) or int(torrent.get("error") or 0) == LOCAL_ERROR:
        return False
    no_seed = int(torrent.get("seedRatioMode") or 0) == 1 and not torrent.get("seedRatioLimit")
    return bool(torrent.get("isFinished")) or no_seed


def file_completed(
    client: LibraryClient,
    *,
    download_dir: str,
    library_dir: str,
    dry_run: bool = False,
    drop_finished: bool = False,
    exists: Callable[[str], bool] = os.path.lexists,
) -> FilingResult:
    """Ask Transmission to move finished torrents into the library dir.

    Transmission moves the data itself (copying across filesystems) and keeps
    tracking the torrent at its new location, so seeding still works. A torrent
    whose name already exists in the library is left alone rather than merged
    into or over the existing entry.

    On the first run that finds it in the library, a torrent is dropped from
    Transmission (files kept) if the user already asked to remove it or, with
    ``drop_finished``, if it is done seeding.
    """
    moved: list[str] = []
    skipped: list[str] = []
    removed: list[str] = []
    for torrent in client.list_torrents():
        name = str(torrent.get("name") or "")
        if (
            (removal_pending(torrent) or (drop_finished and is_done_seeding(torrent)))
            and _same_dir(str(torrent.get("downloadDir") or ""), library_dir)
            and name
            and exists(os.path.join(library_dir, name))
        ):
            if not dry_run:
                client.remove(int(torrent["id"]), delete_local_data=False)
            removed.append(name)
            continue
        if not is_ready_to_file(torrent, download_dir):
            continue
        if not name or exists(os.path.join(library_dir, name)):
            skipped.append(name)
            continue
        if not dry_run:
            client.set_location(int(torrent["id"]), library_dir, move=True)
        moved.append(name)
    return FilingResult(moved=tuple(moved), skipped=tuple(skipped), removed=tuple(removed))
