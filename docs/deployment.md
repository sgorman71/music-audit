# Deploy Music Audit on the NAS

Run a single application instance on Linux AMD64. Keep the database on the NAS's local filesystem. The service reads audio, writes its own review history and never needs privileged mode or a Docker socket.

**First installation?** Follow the [illustrated README and Portainer walkthrough](../README.md#install-with-portainer). This reference covers repeat deployments and recovery. Substitute your own existing, non-overlapping directories for the sample paths. Set the bind address explicitly for LAN access.

[Stack settings](#portainer-stack) · [Pilot and daily scans](#pilot-and-ongoing-operation) · [Troubleshooting](#troubleshooting) · [Upgrade](#upgrade-an-existing-installation) · [Mac analysis](#measure-an-existing-library-on-a-mac) · [Backups](#backup-restore-and-rollback) · [Builds](#build-and-release)

## Prepare storage and access

1. Verify that `/srv/music` exists on the Docker host. Grant a dedicated non-root NAS account read and directory traversal permissions. Keep the bind mount read-only. The application sees this tree as `/music`.
2. Create `/srv/music-audit` and grant that account read/write access. Restrict other users. This folder maps to `/data` and contains `audit.sqlite`, its journal files, the lookup cache and potentially a dashboard password. A missing directory should prevent startup. Never use the library as the data folder.
3. Set `PUID` and `PGID` to that account's numeric IDs. The defaults are both 1000. Confirm NAS ACLs as well as traditional ownership. The image runs with dropped capabilities, a read-only root and temporary working storage in RAM capped at 4 GiB. Size this limit above the combined size of concurrent input files because the spectral analyzer can stage local copies.
4. Before deploying a limited pilot, create a UTF-8 file at `/srv/music-audit/pilot.txt` with one exact relative album directory per line. For example, `Artist/Artist - Album - 2025 - Title`. Use ordinary directories without symlinks or leading slashes. A missing pilot file selects the **entire library**. Keep it in place until the pilot has passed.

## Portainer stack

Open **Stacks** on the Portainer server that hosts the music, select **Add stack**, name it `music-audit`, and paste [compose.yaml](../compose.yaml) into the web editor. Configure stack variables as needed.

| Variable | Default | Purpose |
| --- | --- | --- |
| IMAGE_TAG | 0.3.1 | Select the tested release |
| MUSIC_HOST_PATH | Required | Existing read-only host directory |
| DATA_HOST_PATH | Required | Private local state |
| PUID / PGID | 1000 / 1000 | NAS identity for the service |
| BIND_IP / WEB_PORT | 127.0.0.1 / 18765 | Host endpoint, container listens on 8080 |
| TZ | Etc/UTC | Set the NAS time zone using an IANA name for local scheduling |
| SCAN_TIME | 03:00 | Daily 24-hour time in the configured zone |
| WORKERS | 2 | Track concurrency, 1–8 |
| ML_ENABLED | true | CPU inference in the ML image |
| ACCURATERIP_ENABLED | true | Allow external disc lookups |
| TIDARR_URL | empty | Optional browser-reachable Tidarr URL without credentials |
| AUTH_ENABLED | true | Set to false only on a trusted network to disable login for both the dashboard and API |
| AUDIT_PASSWORD | empty | Prefer the generated password in the private data folder |

Deploy, then inspect the container's health and mounts. Confirm `/music` is read-only and `/data` is writable. Open `http://YOUR-NAS-IP:18765/health` and look for `{"ok": true}`. Open the same address without `/health` for the dashboard. With authentication enabled, sign in as `audit`. When no password override is configured, retrieve `dashboard-password` privately from the state directory as the service account. If you need to store the login, use 1Password. Environment overrides are visible to Docker administrators.

Only if everyone who can reach the service is trusted, set `AUTH_ENABLED=false` on this stack and redeploy. Everyone with network access to the service can then view findings, change decisions and control scans. The music mount remains read-only. The existing password file is preserved. To restore login, set `AUTH_ENABLED=true` and redeploy. Verify an unauthenticated request to `/api/albums` returns 200 when disabled and 401 when enabled.

Basic authentication over HTTP can expose credentials. Restrict the port to a trusted LAN with the NAS firewall and use an HTTPS reverse proxy for protected transport. Do not expose either the dashboard or Portainer directly to the Internet. AccurateRip queries send disc lookup identifiers externally. Audio is processed locally. Tidarr searches send the selected artist and album to the configured instance.

## Pilot and ongoing operation

1. Start with one complete album in `pilot.txt`. The service requests **Scan changes** on startup when this file exists. Without it, choose **Scan changes** yourself or wait for the scheduler. A pilot limits scan scope. It does not hide existing results.
2. Open **Albums → All**. Check the artist, format, track count and one expanded track. Save a note and confirm it survives a restart. Test playback while scanning before increasing concurrency.
3. When the queue finishes, rename `pilot.txt` to `pilot.txt.disabled` and choose **Scan changes**. The first library inventory reuses successful pilot scans. If you are [migrating an old report](#optional-import-from-the-previous-audit), import it before starting the library inventory.
4. Use the following controls for ongoing maintenance. Closing the browser leaves the worker running.

| Control | What gets checked |
| --- | --- |
| **Scan changes** or daily inventory | New, changed, returning or previously failed folders. Missing active albums enter the retry process when the library passes safety checks. |
| **Rescan** | One album, even if its size and timestamps match the previous scan. Use it for replacements that preserve metadata. |
| **Full scan** | Every audio folder in scope. This is manual. Use it to recheck unchanged files when needed. |
| **Cancel scan** | Clears queued work and pending retries. Allow the current analysis to finish before maintenance. |

One folder with supported audio makes one album entry. Nested disc folders appear separately. The worker recognizes FLAC, MP3, M4A, Opus, Ogg, WAV, AAC, AIFF (`.aiff`), ALAC, APE and WV extensions. Metadata and decoding support vary. Hidden files, symlinked tracks and directories beginning with a dot, `@` or `#` are excluded from normal discovery.

The scheduler uses `TZ` and `SCAN_TIME`. Dashboard trends use UTC. Saved views, rules and reviews are shared. The recent activity marker belongs to each browser. Eligible AccurateRip lookups can reuse matching audio checksums and durations for seven days. Lookup errors are retried and are not cached.

## Waiting for files

You can request a rescan immediately after a replacement. The worker defers recently modified tracks, empty album folders and files that change during analysis. It checks again after 60 seconds, comparing names, sizes and timestamps. A changed fingerprint starts another wait, even if the transfer preserved the original timestamps.

The queue persists across restarts. The header counts deferred albums, including new folders without prior results. Hover over the waiting badge on an existing album to see the next scheduled check in your browser’s local time. A busy worker may start later. Cancel scan clears pending retries.

After ten retries with no audio, the worker checks the library again. It archives the album as **Removed** even if artwork remains. Reviews, notes and earlier results stay in SQLite. Archived albums are excluded from current statistics and findings. Returning audio in the same folder triggers a rescan even with identical timestamps. Successful scans restore the album.

Run a changed-files scan to reconcile earlier removals, including old scan failures. An empty mount, pilot mode, unreadable inventory or more than 10% of active folders missing together blocks automatic reconciliation. Small collections allow one missing album if another known album remains accessible.

If audio keeps changing through ten retries the worker reports a scan error. Finish the transfer and choose **Rescan**. Check permissions and storage if the problem persists. Other analyzer errors still appear immediately.

## Troubleshooting

| Symptom | Check first |
| --- | --- |
| The page does not open | Confirm the host IP and published port, then the container health and Portainer logs. A healthy web server can still have a stalled scan. |
| The container restarts | Check both bind paths exist. Verify numeric IDs, directory traversal, NAS permissions and free space on the private state volume. |
| The queue is empty | Switch to **All**, clear filters and check `pilot.txt`. Look for a scan request or click **Scan changes**. |
| An album looks stale | Check that the folder and filenames match. Use **Rescan** if a replacement preserved size and timestamps. |
| Many folders disappeared at once | Verify the NAS mount and permissions before retrying. Do not rebuild the database to clear a mount error. |
| An album has no LUFS value | Look for integrity or analysis failures. Older records may need a rescan or [measurement import](#measure-an-existing-library-on-a-mac). |
| Playback stutters or a scan runs out of memory | Reduce `WORKERS`, check temporary storage, then consider disabling ML. Spectral suspicions without model confirmation stay Inconclusive. |

## Upgrade an existing installation

1. Let the queue drain. [Back up the complete state directory](#backup-restore-and-rollback) and record the current image tag, digest, mount paths and settings.
2. Obtain the [matching image](#build-and-release). In the stack editor change `IMAGE_TAG` or the pinned image line. Keep both mounts and the existing service identity. Redeploy one instance.
3. Verify the health endpoint, authentication, a saved review and a known album. Run **Scan changes** to reconcile earlier missing folders. Check the **Removed** count after retries complete.

**Upgrading from 0.3.0 to 0.3.1** adds the removal archive to the existing database. Take your own backup before the upgrade. The earlier automatic migration backup does not run for this change.

**Upgrading from before 0.3.0** adds loudness and vinyl measurements to future scans. For an existing older database, the migration creates and checks `/data/audit-pre-0.3.0.sqlite` before upgrading. Allow space for a second database. An automatic full scan is unnecessary. To fill earlier measurements use the Mac workflow below or a manual full scan.

## Optional import from the previous audit

Use the importer from the current checkout. The inventory options are included in version 0.1.4 and later. Build the image from this checkout or run the scripts with Python 3.12. Keep the source audit private and outside Git. It must contain `full-library/track-results.csv`, `full-library/music-audit.sqlite`, `deep-review/track-comparison.csv` and `music-review-tracker.csv`.

1. Let the queue drain or cancel it. Wait for any active job to finish, stop the service and back up its complete state directory. Make a separate working copy for the import. Use a consistent SQLite backup, never an open database file copied over SMB.
2. Generate the inventory on the Docker host with the same music mount as the scanner. Save it outside the repository. Run the remaining commands on private local storage. The example assumes that `/private-state` and `/legacy` are available at those paths.

```sh
python scripts/import.py --export-inventory /music > /private-state/inventory.json
python scripts/import.py /legacy --inventory /private-state/inventory.json
python scripts/import.py /legacy --inventory /private-state/inventory.json --apply /private-state/working/audit.sqlite
```

3. Check the dry-run counts before applying. The importer matches complete album folders by Unicode-normalized filenames, byte sizes and modification times at the older SMB inventory's 100 ns precision. It stores the full native timestamps for subsequent scans. These checks cannot detect an edit that preserves both size and timestamp. Run **Full scan** manually when you need that verification. Omitting `--inventory` imports historical data for rechecking on the next inventory.
4. Existing album rows always win. For an ambiguous edition, pass `--review-map /private-state/editions.json` to both import commands. The JSON maps each tracker artist to an object of release names and exact historical folders, for example `{"Artist":{"Title":"Artist/Title (EP)"}}`. Only assign a decision after verifying the edition. Changed or new albums need review reconciliation after scanning. Legacy padded-depth estimates remain inconclusive until checked against the actual samples.
5. Verify the working copy with SQLite integrity checks, folder counts and sample review histories. Restore the verified state with the service stopped, retaining the original backup for rollback. Start one service and select **Scan changes**. Check the queued count against the missing or changed folders. A full scan would deliberately recheck every file.

## Measure an existing library on a Mac

Use the same release on the scanner and NAS. Run one scanner at a time. The Mac needs Python 3.12, FFmpeg on PATH with the ebur128 and astats filters, and the NumPy and SciPy versions pinned in the [requirements](../requirements.txt). The level scan needs no model or AccurateRip access. The music mount only needs read access.

1. In the repository root, activate the scan environment. Choose a local private folder for the checkpoint. Adjust the two mounted paths below for your Mac.

```sh
mkdir -p inbox
caffeinate -i python scripts/scan-levels.py /Volumes/Example/Music inbox/levels.sqlite inbox/levels.jsonl --workers 8
shasum -a 256 inbox/levels.jsonl
```

2. If the scan stops, repeat the same command. Unchanged completed albums reuse the local checkpoint. The finished JSON Lines export contains measurements and relative file metadata, with no audio. Check any SKIP messages. The command exits nonzero for skipped albums. Never transfer the partial export or open the live SQLite database from the Mac.
3. Copy the completed `inbox/levels.jsonl` to the NAS state folder as `levels.jsonl`. Keep an older export separately if needed. Choose **Scan changes** on the NAS if the library has changed since its last inventory. Wait for the queue to drain. In Portainer open the running Music Audit container’s console, choose **/bin/sh** and use the container's regular service identity. Replace CHECKSUM below with the 64-character value printed on your Mac. Preview first.

```sh
python scripts/import-levels.py /data/levels.jsonl --sha256 CHECKSUM
python scripts/import-levels.py /data/levels.jsonl --sha256 CHECKSUM --apply
```

4. The importer compares complete folder membership, normalized names, sizes and timestamps at SMB precision, then checks the native NAS fingerprint against the database. Missing, ambiguous, stale or failed records cannot receive another album’s measurements. Inspect skipped folders and rescan changed albums normally. If a transfer or a review changes an affected album, rerun the preview.
5. Apply takes a separate SQLite backup named `audit-before-levels-*.sqlite`, repeats the trial on a working copy and commits a single checked transaction. Allow room for the backup, trial and journal files. The scanner's timestamps and review notes are retained. New actionable findings can reopen an album and preserve the earlier decision in history. Identical imports are idempotent. Confirm coverage in Overview and retain the backup privately.

## Backup, restore and rollback

Stop the stack before copying state. Snapshot the entire private data directory, including any SQLite WAL and SHM files. Encrypt and restrict backups because they may contain credentials and library history. Record the running image tag and digest. Avoid copying a live SQLite file by itself.

For an upgrade, back up first, set the new tag and redeploy using the same mounts. Verify health, authentication, historical reviews and one rescan. For rollback, stop the service, preserve the failed state separately and restore the complete pre-upgrade snapshot into a clean directory with the original access permissions. Pin the previous image and start one instance. Recheck the pilot file and schedule before enabling library scans. Rehearse restores with a separate state directory, a valid pilot file listing one test album and a different host port.

## Managed builds

The [delivery workflow](../.github/workflows/delivery.yml) builds the Linux AMD64 CPU model image for each commit entering main. Pull requests retain the separate core validation checks. The image build verifies model loading and dependency compatibility. Delivery also runs the Python and dashboard tests, validates Compose and probes a non-root container with a read-only empty library and isolated state. Including the model leaves the worker's ML setting unchanged.

A successful build publishes `ghcr.io/sgorman71/music-audit-app:sha-<full-commit>`. Only a successful first-parent revision can advance the managed deployment digest. Older jobs cannot overwrite newer promotions. A separate job validates the private Compose file before committing its digest and source marker. Verify the installed image and health after Portainer pulls the change. Other installations remain on their selected version until updated. The weekly image review skips deletion when the running digest cannot be independently verified.

## Build and release

Use a version tag available in the registry or build locally. For a test build or a fresh seven-day archive, choose **Build Music Audit → Run workflow** on main and select the version and ML option. Manual builds never push an image to GHCR.

For a versioned release, first approve the exact commit, image variant and unused registry tag. A new Git tag in the form `vMAJOR.MINOR.PATCH` publishes the CPU model image. Append `-core` to the Git tag to publish the smaller image separately. Do not reuse a version already in GHCR. Only the initial run for a newly created tag on a commit reachable from main can publish. Replaced or deleted tags and reruns cannot publish. Versioned releases do not update the deployment manifest.

The workflow validates the stack and UI, builds the image, runs Python tests, then verifies a non-root read-only container with a synthetic empty mount. The job produces two delivery options.

- The standard build `ghcr.io/sgorman71/music-audit-app:0.3.1` includes the CPU model. For a smaller build, use tag `0.3.1-core` with `ML_ENABLED=false`.
- The seven-day GitHub Actions artifact `music-audit-<version>-amd64` contains a compressed Docker image and checksum. Extract the artifact ZIP and run `shasum -a 256 -c music-audit.tar.gz.sha256` in that folder. If registry access is unavailable, import the verified archive through Portainer's **Images → Import** on your server. If necessary decompress first with `gzip -dk music-audit.tar.gz` and import the tar file. Keep the same image tag and disable forced pulls.

Private runs build and test only. Only the public upstream repository can upload archives and publish images. For a published package, verify an anonymous pull before deploying. For local builds, create the sample folders with the permissions above or substitute your own paths. The default endpoint is `http://127.0.0.1:18765`.

To build the standard image locally from the matching checkout on an AMD64 Docker host with BuildKit and Docker Compose v2, run the following from the repository root.

```sh
docker build --target runtime-ml -t ghcr.io/sgorman71/music-audit-app:0.3.1 .
export MUSIC_HOST_PATH=/srv/music DATA_HOST_PATH=/srv/music-audit
docker compose config --quiet
docker compose up -d
```

For the core variant use `--target runtime`, append `-core` to the image tag, set `IMAGE_TAG` to that same version including the suffix, and set `ML_ENABLED=false`. The image pins its base digest and direct system packages. If Debian retires a pin, review new versions and rerun tests before updating. Python wheels for the base and the CPU model use separate environments so ordinary analysis stays lightweight.

[Back to Music Audit](../README.md) · [Interpret the findings](findings.md)
