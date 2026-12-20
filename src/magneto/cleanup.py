"""Delete tracker files left on disk by earlier downloads.

Only two places are searched. In the library, the ``.release`` folders where the media
organizer sets release clutter aside: elsewhere an ``.nfo`` or poster may be a media
server's own. In the download dir, video downloads that Transmission no longer lists.
"""

from __future__ import annotations

import os
from collections.abc import Collection, Iterator
from pathlib import Path

from magneto.filters import EXTRAS_FOLDERS, IMAGE_SUFFIXES, TRACKER_SUFFIXES, VIDEO_SUFFIXES

RELEASE_DIR = ".release"


def _files(root: Path) -> Iterator[Path]:
    """Regular files under ``root``; links are neither followed nor returned."""
    for folder, _, names in os.walk(root):
        for name in names:
            path = Path(folder, name)
            if not path.is_symlink():
                yield path


def _is_tracker_file(relative: Path) -> bool:
    suffix = relative.suffix.lower()
    if suffix in TRACKER_SUFFIXES:
        return True
    folders = {part.lower() for part in relative.parts[:-1]}
    return suffix in IMAGE_SUFFIXES and not folders & EXTRAS_FOLDERS


def library_tracker_files(library_dir: Path) -> list[Path]:
    found = []
    for path in _files(library_dir):
        relative = path.relative_to(library_dir)
        if RELEASE_DIR in relative.parts[:-1] and _is_tracker_file(relative):
            found.append(path)
    return sorted(found)


def download_tracker_files(download_dir: Path, listed: Collection[str]) -> list[Path]:
    """Tracker files in video downloads that no torrent in ``listed`` still owns."""
    found: list[Path] = []
    if not download_dir.is_dir():
        return found
    for entry in download_dir.iterdir():
        if entry.name in listed or entry.is_symlink() or not entry.is_dir():
            continue
        files = list(_files(entry))
        if any(path.suffix.lower() in VIDEO_SUFFIXES for path in files):
            found += [p for p in files if _is_tracker_file(p.relative_to(download_dir))]
    return sorted(found)
