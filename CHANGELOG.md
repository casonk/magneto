# Changelog

## Unreleased

- Fix every torrent failing with `IPv4 connection failed` on a K3s/Cilium host: Cilium rewrites part of the VPN
  firewall mark, so the VPN guard rejected Transmission's tunneled packets. Reinstall the guard to apply.
- Web pages are wider on desktop: the portfolio content width is now 90rem (was 70rem).
- Web pages use the portfolio's one content width (70rem), so pages line up with each other on desktop.

### Changed
- CI: jobs are skipped when a change cannot affect them (rules in `ci.yml`).
- Add `magneto clean`, which lists tracker files left in the library's `.release/` folders and in unlisted video downloads; `--apply` deletes them.
- Add a **Files to download** choice for video torrents: everything, skip tracker files (keeping extras), or skip tracker files and extras (the default). Filtered torrents list what was skipped and offer **Download all files**.
- Fix the torrent list no longer auto-refreshing while any torrent had seeding disabled: its seed-ratio dropdown was mistaken for a half-made edit. It now reads “Not seeding”.
- Torrent controls now submit in place and replace only the canonical torrent-list fragment returned by the mutation.
  Pause, resume, rate, seed, restart, reannounce, remove, and cancel no longer redirect and reload the whole page when
  JavaScript is available; ordinary form redirects remain as the no-JavaScript fallback.

- Fix **Do not seed** being ignored for new downloads: it was sent with `torrent-add`, which takes no seeding
  options, and is now set on the torrent right after it is added. Torrents added earlier keep their old setting.

- Drop filed torrents that are done seeding from Transmission (files kept), so they get cataloged without a manual
  **Remove**. Set `MAGNETO_LIBRARY_DROP_FINISHED=0` to keep them listed.

- Fix finished downloads never reaching the library when removed before the filing job's next run: **Remove** now
  marks such a torrent, and the job moves it to the library before dropping it. Tracker errors no longer block
  filing, and a failed notification no longer skips it. K3s deployments need a redeploy to pass the
  `MAGNETO_LIBRARY_FILING` flag to the web pod.
- Scan every minute instead of every five (Clockwork timer), so finished downloads are filed sooner. Stall
  recovery waits four minutes after a reannounce before acting again, so it does not escalate any faster.

- Persist defaults saved from the K3s web UI in a dedicated volume claim so pod restarts and deployments no longer
  reset them to the environment baseline.

- Make destructive torrent actions explicit: **Cancel and delete files** now needs a confirmation
  checkbox (the server refuses without it) and **Remove (keep files)** is labelled as such.
  Removing a finished torrent warns that its files stay in the download folder until filed.

- Escalate VPN-outage recovery from one tracker reannounce to a guarded
  Transmission restart when the tunnel was recreated or the same torrents
  remain stalled. Recovery waits for fresh RPC health, reannounces through a
  new client, and persists incident/cooldown state to prevent restart loops.
- Match the portfolio type scale: take the font, size and monospace stack from the shared theme tokens (`--font`, `--font-size`, `--mono`) so the top bar's font choice applies here, and keep the page heading at the home page's scale.
- Refuse every request whose `Host` header is not a loopback name, this site's registered hostname (from the portfolio site store), or the host of `MAGNETO_PUBLIC_ORIGIN` / `MAGNETO_ALLOWED_ORIGINS`, before the origin and CSRF checks. A DNS-rebinding page sent its own hostname as both `Host` and `Origin`, passed the same-origin check, and could fetch the CSRF token to add, remove or control torrents. The shared check lives in the vendored portfolio site seam (re-vendored here). **Upgrade note:** a deployment reached under a name that is neither registered nor listed in `MAGNETO_ALLOWED_ORIGINS` will get 403.

- Re-vendor the portfolio theme fallback: the top bar's theme menu offers This site / Everywhere and "Follow the global theme".
- Answer `/_portfolio/*` itself from a vendored portfolio site seam (`magneto/portfolio/`), so the theme and top bar work with no Caddy in front: the owner-only site store first, then a pinned fallback copy. Add `/.portfolio` (ignored) and `config/portfolio-site.example.toml`. See traction-control `docs/portfolio-sites.md`.

- Follow the portfolio system themes: the page takes its colours from the shared tokens (`/_portfolio/theme.css`), so the theme chosen in the top bar restyles it. The built-in dark-mode media query is gone; the theme replaces it.

- Load the portfolio top bar (`<script src="/_portfolio/chrome.js" defer></script>`, served by the shared Caddy) on the torrent page, so the global navigation and theme rotator appear here too.
- Stop the torrent list's four-second refresh from discarding a half-made choice: it is
  held while a rate or seed-ratio control is focused or changed, with a note that
  updates are paused.
- Add a **Defaults for new torrents** panel (download and upload rate, target seed
  ratio, do-not-seed). Saved values override the `MAGNETO_DEFAULT_*` environment
  settings and persist in `MAGNETO_SETTINGS_FILE` (default
  `~/.local/state/magneto/settings.json`; set it empty to hide the panel).

- Add a per-torrent target seed ratio control, and configurable defaults for new
  torrents (`MAGNETO_DEFAULT_DOWNLOAD_LIMIT_KBPS`, `MAGNETO_DEFAULT_UPLOAD_LIMIT_KBPS`,
  `MAGNETO_DEFAULT_SEED_RATIO`) applied after the add; `MAGNETO_NO_SEED_BY_DEFAULT`
  still wins over the upload cap and ratio.
- Add per-torrent download-rate presets and links from completion/error
  notifications to the torrent card.
- Initial `magneto` scaffold for private iPhone-friendly torrent control via Transmission RPC.
