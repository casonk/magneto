"""Skip tracker files, and optionally extras, in video torrents.

The choice made when a torrent is added is stored as a Transmission label, because a
magnet link has no file list until its metadata arrives. The web page and the host's
``notify`` job both apply pending labels, and both see the same labels.
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Any, Protocol

KEEP_ALL = "all"
SKIP_TRACKER = "tracker"
SKIP_EXTRAS = "extras"
FILE_FILTERS = (KEEP_ALL, SKIP_TRACKER, SKIP_EXTRAS)

# The label recording each choice until the file list arrives and it can be applied.
PENDING_LABELS = {SKIP_TRACKER: "magneto-skip-tracker", SKIP_EXTRAS: "magneto-skip-extras"}
FILES_SKIPPED = "magneto-files-skipped"

VIDEO_SUFFIXES = frozenset(
    {".avi", ".m2ts", ".m4v", ".mkv", ".mov", ".mp4", ".mpeg", ".mpg", ".ts", ".webm", ".wmv"}
)
SUBTITLE_SUFFIXES = frozenset({".ass", ".idx", ".srt", ".ssa", ".sub", ".sup", ".vtt"})
# Adverts, links and release notes added by uploaders and trackers.
TRACKER_SUFFIXES = frozenset(
    {
        ".bat", ".cmd", ".com", ".exe", ".htm", ".html", ".lnk", ".md5", ".msi", ".nfo",
        ".scr", ".sfv", ".txt", ".url", ".webloc", ".website",
    }
)  # fmt: skip
# Posters and screenshots are release filler, except where they belong to the extras.
IMAGE_SUFFIXES = frozenset({".bmp", ".gif", ".jpeg", ".jpg", ".png", ".webp"})
RELEASE_FOLDERS = frozenset({"proof", "sample", "samples", "screens", "screenshots"})
EXTRAS_FOLDERS = frozenset(
    {
        "behind the scenes",
        "bonus",
        "deleted scenes",
        "extras",
        "featurettes",
        "interviews",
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


def unwanted_files(files: list[dict[str, Any]], file_filter: str) -> list[int]:
    """Indices of the files to skip; empty when filtering would not be safe.

    ``SKIP_TRACKER`` drops uploader filler and samples and keeps everything else.
    ``SKIP_EXTRAS`` keeps only video and subtitles outside the extras folders. Only
    torrents holding video are filtered: in a book, music or software torrent the
    "extra" looking files may be the point.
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
        # The first part is the torrent's own folder, whose name is the title.
        folders = {part.lower() for part in path.parts[1:-1]}
        is_video = suffix in VIDEO_SUFFIXES
        if suffix in TRACKER_SUFFIXES or folders & RELEASE_FOLDERS:
            continue
        if suffix in IMAGE_SUFFIXES and not folders & EXTRAS_FOLDERS:
            continue
        if is_video and SAMPLE_NAME.search(path.stem) and size < largest * SAMPLE_MAX_FRACTION:
            continue
        if file_filter == SKIP_EXTRAS:
            if not is_video and suffix not in SUBTITLE_SUFFIXES:
                continue
            if folders & EXTRAS_FOLDERS:
                continue
            if len(files) > 1 and EXTRAS_NAME.search(path.stem):
                continue
        keep.add(index)
        keeps_video = keeps_video or is_video
    if not keeps_video:
        return []
    return [index for index in range(len(files)) if index not in keep]


def apply_pending(client: FilterClient, torrents: list[dict[str, Any]]) -> list[str]:
    """Filter every labelled torrent whose file list has arrived; return changed names."""
    applied: list[str] = []
    for torrent in torrents:
        labels = list(torrent.get("labels") or [])
        files = torrent.get("files") or []
        file_filter = next((key for key, label in PENDING_LABELS.items() if label in labels), None)
        if file_filter is None or not files:
            continue
        unwanted = unwanted_files(files, file_filter)
        labels.remove(PENDING_LABELS[file_filter])
        if unwanted:
            client.set_files_wanted(int(torrent["id"]), unwanted, wanted=False)
            labels.append(FILES_SKIPPED)
        client.set_labels(int(torrent["id"]), labels)
        applied.append(str(torrent.get("name") or ""))
    return applied
