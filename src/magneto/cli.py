"""Command line entry points for magneto."""

from __future__ import annotations

import argparse
import ipaddress
import os
import sys
from pathlib import Path

from magneto.cleanup import download_tracker_files, library_tracker_files
from magneto.config import AppConfig, ConfigurationError
from magneto.filters import apply_pending
from magneto.library import file_completed
from magneto.notifications import NotificationError, build_monitor
from magneto.recovery import reannounce_stalled
from magneto.service import ServiceRestartError, restart_transmission_service
from magneto.transmission import TransmissionClient, TransmissionError
from magneto.web import create_app


def _truthy(value: str | None) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _is_loopback_host(host: str) -> bool:
    candidate = host.strip()
    if not candidate:
        return False
    if candidate.startswith("[") and candidate.endswith("]"):
        candidate = candidate[1:-1]
    if candidate.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(candidate).is_loopback
    except ValueError:
        return False


def _validate_bind(host: str) -> None:
    if _is_loopback_host(host):
        return
    if _truthy(os.environ.get("MAGNETO_ALLOW_REMOTE")):
        return
    raise SystemExit(
        "Refusing to bind magneto to a non-loopback host without MAGNETO_ALLOW_REMOTE=1."
    )


def _default_env_file() -> Path:
    return Path(__file__).resolve().parents[2] / "config" / "magneto.env.local"


def _load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        os.environ.setdefault(key, value)


def _load_default_env() -> None:
    env_path = Path(os.environ.get("MAGNETO_ENV_FILE") or _default_env_file()).expanduser()
    _load_env_file(env_path)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="magneto")
    subparsers = parser.add_subparsers(dest="command")

    web = subparsers.add_parser("web", help="run the private web UI")
    web.add_argument("--host", default=os.environ.get("MAGNETO_HOST", "127.0.0.1"))
    web.add_argument("--port", type=int, default=int(os.environ.get("MAGNETO_PORT", "5400")))
    web.add_argument("--debug", action="store_true")

    notify = subparsers.add_parser("notify", help="send torrent completion/error notifications")
    notify.add_argument(
        "--dry-run", action="store_true", help="print notifications without sending"
    )
    notify.add_argument(
        "--prime",
        action="store_true",
        help="mark current torrent states without sending notifications",
    )

    clean = subparsers.add_parser("clean", help="list, or delete, tracker files already on disk")
    clean.add_argument("--apply", action="store_true", help="delete the files (default: list them)")

    return parser


def _transmission_client(app_config: AppConfig) -> TransmissionClient:
    return TransmissionClient(
        app_config.transmission_url,
        username=app_config.username,
        password=app_config.password,
        timeout=app_config.request_timeout,
    )


def _recover_stalled(app_config: AppConfig, *, dry_run: bool) -> None:
    """Recover torrents stuck after VPN failures; never block notifications."""
    client = _transmission_client(app_config)
    try:
        result = reannounce_stalled(
            client,
            vpn_interface=app_config.vpn_interface,
            dry_run=dry_run,
            state_file=(
                Path(app_config.recovery_state_file).expanduser()
                if app_config.recovery_state_file
                else None
            ),
            restart_service=restart_transmission_service,
            client_factory=lambda: _transmission_client(app_config),
            restart_cooldown=app_config.recovery_restart_cooldown_seconds,
        )
    except (OSError, ServiceRestartError, TransmissionError, TimeoutError) as exc:
        print(f"stalled torrent recovery failed: {exc}", file=sys.stderr)
        return
    if not result.vpn_up:
        print(f"stalled torrent recovery skipped: {app_config.vpn_interface} is down")
    elif result.reannounced:
        if result.would_restart:
            verb = "would restart Transmission and reannounce"
        elif result.restarted:
            verb = "restarted Transmission and reannounced"
        else:
            verb = "would reannounce" if dry_run else "reannounced"
        print(f"{verb} {len(result.reannounced)} stalled: {', '.join(result.reannounced)}")


def _apply_file_filters(app_config: AppConfig) -> None:
    """Filter torrents still waiting on metadata when no page is open to do it."""
    client = _transmission_client(app_config)
    try:
        applied = apply_pending(client, client.list_torrents())
    except TransmissionError as exc:
        print(f"skipping files failed: {exc}", file=sys.stderr)
        return
    if applied:
        print(f"checked {len(applied)} for files to skip: {', '.join(applied)}")


def _clean(app_config: AppConfig, *, apply: bool) -> int:
    try:
        listed = {
            str(torrent.get("name") or "")
            for torrent in _transmission_client(app_config).list_torrents()
        }
    except TransmissionError as exc:
        # Without the list a download still in progress cannot be told apart.
        print(f"nothing cleaned: {exc}", file=sys.stderr)
        return 1
    found = download_tracker_files(Path(app_config.download_dir), listed)
    if app_config.library_dir:
        found += library_tracker_files(Path(app_config.library_dir))
    failed = 0
    for path in found:
        if apply:
            try:
                path.unlink()
            except OSError as exc:
                failed += 1
                print(f"could not delete {path}: {exc}", file=sys.stderr)
                continue
        print(path)
    if apply:
        print(f"deleted {len(found) - failed} tracker file(s)")
    else:
        print(f"{len(found)} tracker file(s) found; run with --apply to delete them")
    return 1 if failed else 0


def _file_completed(
    app_config: AppConfig, library_dir: str, *, dry_run: bool, drop_finished: bool
) -> None:
    """Move finished downloads into the library; never fail the notify run."""
    try:
        result = file_completed(
            _transmission_client(app_config),
            download_dir=app_config.download_dir,
            library_dir=library_dir,
            dry_run=dry_run,
            drop_finished=drop_finished,
        )
    except TransmissionError as exc:
        print(f"library filing failed: {exc}", file=sys.stderr)
        return
    if result.moved:
        verb = "would move" if dry_run else "moved"
        print(f"{verb} {len(result.moved)} to {library_dir}: {', '.join(result.moved)}")
    if result.removed:
        verb = "would remove" if dry_run else "removed"
        print(f"{verb} {len(result.removed)} filed torrent(s): {', '.join(result.removed)}")
    if result.skipped:
        print(f"already in {library_dir}, left in place: {', '.join(result.skipped)}")


def main(argv: list[str] | None = None) -> int:
    _load_default_env()
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command in {None, "web"}:
        host = getattr(args, "host", os.environ.get("MAGNETO_HOST", "127.0.0.1"))
        port = getattr(args, "port", int(os.environ.get("MAGNETO_PORT", "5400")))
        _validate_bind(host)
        try:
            app_config = AppConfig.from_env()
        except ConfigurationError as exc:
            raise SystemExit(str(exc)) from exc
        app = create_app(app_config)
        app.run(host=host, port=port, debug=getattr(args, "debug", False))
        return 0

    if args.command == "notify":
        try:
            app_config = AppConfig.from_env()
        except ConfigurationError as exc:
            raise SystemExit(str(exc)) from exc
        if not getattr(args, "dry_run", False):
            _apply_file_filters(app_config)
        if app_config.reannounce_stalled:
            _recover_stalled(app_config, dry_run=getattr(args, "dry_run", False))
        notified = False
        try:
            result = build_monitor(app_config).run_once(
                dry_run=getattr(args, "dry_run", False),
                prime=getattr(args, "prime", False),
            )
        except (ConfigurationError, NotificationError) as exc:
            raise SystemExit(str(exc)) from exc
        else:
            notified = True
            if result.disabled:
                print("notifications disabled")
            else:
                print(f"notifications sent={result.sent} skipped={result.skipped}")
        finally:
            # File after notifying so completion messages go out before the move,
            # and even when sending them failed.
            if app_config.library_dir:
                _file_completed(
                    app_config,
                    app_config.library_dir,
                    dry_run=getattr(args, "dry_run", False),
                    # Keep finished torrents listed until their messages have gone out.
                    drop_finished=notified and app_config.library_drop_finished,
                )
        return 0

    if args.command == "clean":
        try:
            app_config = AppConfig.from_env()
        except ConfigurationError as exc:
            raise SystemExit(str(exc)) from exc
        return _clean(app_config, apply=args.apply)

    parser.error(f"unknown command: {args.command}")
    return 2
