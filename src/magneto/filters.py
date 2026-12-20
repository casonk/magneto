"""Skip extras and tracker files in video torrents.

The choice made when a torrent is added is stored as a Transmission label, because a
magnet link has no file list until its metadata arrives. The web page and the host's
``notify`` job both apply pending labels, and both see the same labels.
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Any, Protocol

SKIP_EXTRAS_PENDING = "magneto-skip-extras"
EXTRAS_SKIPPED = "magneto-extras-skipped"

VIDEO_SUFFIXES = frozenset(
    {".avi", ".m2ts", ".m4v", ".mkv", ".mov", ".mp4", ".mpeg", ".mpg", ".ts", ".webm", ".wmv"}
)
SUBTITLE_SUFFIXES = frozenset({".ass", ".idx", ".srt", ".ssa", ".sub", ".sup", ".vtt"})
EXTRAS_FOLDERS = frozenset(
    {
        "behind the scenes",
        "bonus",
        "deleted scenes",
        "extras",
        "featurettes",
        "interviews",
        "proof",
        "sample",
        "samples",
        "screens",
        "screenshots",
        "trailers",
    }
)
# The separator before the word is required, so a film simply called "Trailer" stays.
EXTRAS_NAME = re.compile(
    r"[-. _](trailer|featurette|behindthescenes|deleted[-. _]?scene)$", re.IGNORECASE
)
SAMPLE_NAME = re.compile(r"(^|[-. _])sample($|[-. _])", re.IGNORECASE)
# "Sample" is also a word in real titles; a release sample is a small fraction of the feature.
SAMPLE_MAX_FRACTION = 0.2


class FilterClient(Protocol):
    def set_files_wanted(self, torrent_id: int, indices: list[int], *, wanted: bool) -> None: ...

    def set_labels(self, torrent_id: int, labels: list[str]) -> None: ...


def unwanted_files(files: list[dict[str, Any]]) -> list[int]:
    """Indices of the files to skip; empty when filtering would not be safe.

    Only torrents holding video are filtered: in a book, music or software torrent
    the "extra" looking files may be the point.
    """
    paths = [PurePosixPath(str(entry.get("name") or "")) for entry in files]
    sizes = [int(entry.get("length") or 0) for entry in files]
    largest = max(
        (
            size
            for path, size in zip(paths, sizes, strict=True)
            if path.suffix.lower() in VIDEO_SUFFIXES
        ),
        default=0,
    )
    keep: set[int] = set()
    keeps_video = False
    for index, (path, size) in enumerate(zip(paths, sizes, strict=True)):
        suffix = path.suffix.lower()
        if suffix not in VIDEO_SUFFIXES | SUBTITLE_SUFFIXES:
            continue
        # The first part is the torrent's own folder, whose name is the title.
        if any(part.lower() in EXTRAS_FOLDERS for part in path.parts[1:-1]):
            continue
        if len(files) > 1 and EXTRAS_NAME.search(path.stem):
            continue
        if (
            suffix in VIDEO_SUFFIXES
            and SAMPLE_NAME.search(path.stem)
            and size < largest * SAMPLE_MAX_FRACTION
        ):
            continue
        keep.add(index)
        keeps_video = keeps_video or suffix in VIDEO_SUFFIXES
    if not keeps_video:
        return []
    return [index for index in range(len(files)) if index not in keep]


def apply_pending(client: FilterClient, torrents: list[dict[str, Any]]) -> list[str]:
    """Filter every labelled torrent whose file list has arrived; return changed names."""
    applied: list[str] = []
    for torrent in torrents:
        labels = list(torrent.get("labels") or [])
        files = torrent.get("files") or []
        if SKIP_EXTRAS_PENDING not in labels or not files:
            continue
        unwanted = unwanted_files(files)
        labels.remove(SKIP_EXTRAS_PENDING)
        if unwanted:
            client.set_files_wanted(int(torrent["id"]), unwanted, wanted=False)
            labels.append(EXTRAS_SKIPPED)
        client.set_labels(int(torrent["id"]), labels)
        applied.append(str(torrent.get("name") or ""))
    return applied
