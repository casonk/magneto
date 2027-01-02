# LESSONSLEARNED.md

Tracked durable lessons for `magneto`.
Unlike `CHATHISTORY.md`, this file should keep only reusable lessons that should change how future sessions work in this repo.

## How To Use

- Read this file after `AGENTS.md` and before `CHATHISTORY.md` when resuming work.
- Add lessons that generalize beyond a single session.
- Keep entries concise and action-oriented.
- Do not use this file for transient status updates or full session logs.

## Lessons

- Document the repository around its real execution, curation, or integration flow instead of only the top-level folder list.
- Keep local-only, private, reference-only, or generated boundaries explicit so published or runtime behavior is not confused with offline material or non-committable inputs.
- Keep tracked examples, fixtures, and `.example` templates scrubbed of real paths, usernames, hostnames, account identifiers, or other instance-specific values; real operator data belongs only in gitignored local config.
- If the repo exposes a dashboard or admin surface, keep loopback-safe defaults in the app itself and treat wider network exposure as an explicit trust-boundary decision rather than a documentation assumption.
- Deep links in notifications should be built from the configured public
  application origin and a stable page anchor, never from an internal RPC URL
  or an untrusted request host.
- Re-run repo-appropriate validation after changing generated artifacts, diagrams, workflows, or other CI-facing files so formatting and compatibility issues are caught before push.
- A multi-host Transmission picker must navigate to the selected host's own
  Magneto control plane before an add. Do not proxy Transmission RPC or a
  host-specific download directory across machines; derive only approved mTLS
  navigation targets from the shared service registry.
- Check authenticated Transmission RPC for availability, not only the systemd
  unit state: a running daemon can stop answering while blocked on storage I/O.
  Keep web restart permission limited to the fixed local Transmission unit and
  alert once per outage and recovery instead of restarting repeatedly.
- Treat VPN recovery as process-level network recovery, not only tracker
  recovery: a long-running daemon can retain sockets from the old tunnel.
  Escalate a failed reannounce or detected interface replacement to a guarded
  daemon restart, wait for fresh RPC health, and rate-limit persistent recovery
  attempts with a cooldown rather than suppressing them for the incident's
  entire lifetime.
- `network-online.target` is not VPN readiness. Order the Transmission egress
  guard after the host's VPN-connect unit, then keep Transmission ordered after
  the guard so startup announces cannot race tunnel establishment.
- Two adjacent buttons that differ only by whether files are deleted ("Remove" vs "Cancel") are an
  accident waiting to happen. Label the consequence, and make the server require an explicit
  confirmation for the irreversible one rather than trusting the UI.
- Store web-editable settings on durable storage in K3s. A writable `emptyDir` fixes read-only filesystem errors but
  silently resets user choices on every pod replacement or deployment.

- Anything driven by polling Transmission's torrent list loses a torrent once it is removed. A user action that
  removes one must wait for the pending work (here, library filing) instead of racing the timer.

- Transmission silently ignores `torrent-add` arguments it does not take, seeding options among them. Set them with
  `torrent-set` after adding, and check a live torrent's fields rather than trusting a fake that accepts anything.

### 2026-11-15 — Running only the web UI in K3s while Transmission stays on the host

- Transmission listens on loopback and accepts RPC only from loopback. The pod reaches it through a user socket on
  the node's pod-network address that forwards to loopback, so nothing new listens on the LAN. Re-run the hand-over if
  K3s is reinstalled and the address changes.
- The restart button runs `sudo systemctl` on the host. A pod can neither do that nor be given it, so K3s mode sets
  `MAGNETO_RESTART_ENABLED=0` instead of widening the pod's privileges.
- The app's Host-header guard refuses the pod's own address, so the readiness probe must send `Host: 127.0.0.1`.
- Carry Transmission's password into the cluster one file per value (`kubectl create secret --from-file=DIR`);
  `--from-env-file` keeps quotes literally and corrupts a password containing them.
- Other software shares the packet mark. Cilium overwrites bits `0x0f00` on locally generated packets, so match a
  foreign firewall mark under a mask. The symptom was silent: packets entered the VPN interface, no reply came, and the
  guard's reject counter rose one for one with its accept counter.
