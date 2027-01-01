# Music Audit

**Find the records worth ripping again.**

<p align="center">
  <a href="https://github.com/sgorman71/music-audit/actions/workflows/delivery.yml"><img alt="Validation and publishing status" src="https://img.shields.io/github/actions/workflow/status/sgorman71/music-audit/delivery.yml?branch=main&amp;label=validate%20and%20publish"></a>
  <a href="https://github.com/sgorman71/music-audit/actions/workflows/build.yml"><img alt="release build status" src="https://img.shields.io/github/actions/workflow/status/sgorman71/music-audit/build.yml?label=release%20build"></a>
  <a href="https://github.com/sgorman71/music-audit/pkgs/container/music-audit-app"><img alt="image GHCR" src="https://img.shields.io/badge/image-GHCR-007ec6"></a>
  <a href="LICENSE"><img alt="license MIT" src="https://img.shields.io/badge/license-MIT-5555aa"></a>
</p>

You hear a click on track two. A favorite album sounds unusually quiet. A 24-bit download looks suspiciously like the CD you already own. Which ones deserve another listen?

Music Audit runs on your NAS and gives you a short list to work through. Start with the strongest evidence, open an album to see exactly which tracks raised a flag, then record what you heard. When you replace a rip, scan it again and check what changed.

[Install with Portainer](#install-with-portainer) · [Interpret a finding](docs/findings.md) · [Explore the architecture](#architecture) · [Operate and back up the service](docs/deployment.md)

![Overview of nine fictional albums with six awaiting review, a weekly trend and a selectable loudness histogram](docs/images/overview.png)

*The screenshots show the current dashboard with a fictional collection. Music Audit reads your audio without changing files, writing ReplayGain tags or adjusting playback.*

## One click, nine tracks

Choose **Review open albums** on Overview. **Worst first** puts an unreadable file ahead of a questionable mastering choice. **Affected** tells you how much of the album to investigate.

![Open queue ranked by evidence, from one damaged track to a probable vinyl transfer](docs/images/queue.png)

Take **After the Rain** by The Paper Suns. The queue says **Partial AccurateRip · 1 / 9**. Open the album, then expand track two.

![Track two passes file integrity but differs from other CD rips. The review note marks the click at 2:14 for listening.](docs/images/detail.png)

The FLAC passes its integrity check. The audio inside it still differs from other people's rips of the CD. Both things can be true. A perfectly healthy FLAC can preserve a mistake your drive made years ago.

Eight other tracks match, so start with the odd one out. Listen at 2:14, check the pressing and compare the original CD. If the same click is on the master, choose **Accepted** and write down what you heard. If a fresh rip fixes it, put the replacement in your library and click **Rescan**. A clean scan marks it **Resolved**. The album leaves the open queue either way. The reason stays in its history.

### Replace, keep or retire a record

- **Keeping this edition?** Save a note with the pressing, source or timestamp that settled the question. **Accepted** means you can live with the finding. **Resolved** means the issue is addressed or the scan is clean.
- **Replacing audio?** Click **Rescan**. During a transfer, **Waiting for files** keeps the old results visible. A successful rescan keeps your decision if the same findings appear on the same track paths. Changed findings trigger the current review rules. Notes stay with the album.
- **Deleted an album?** Use **Scan changes** or wait for the daily check. After ten retries and a library safety check, an empty or missing album moves out of the active collection. **Removed** in the header counts these archives. Audio returning to the same folder triggers a new scan. [How removal and recovery work](docs/deployment.md#waiting-for-files)

### Pick a project for tonight

| If you have… | Try this |
| --- | --- |
| Five minutes | Filter **Findings** to **Integrity failure**. Start with the tracks that might skip or stop playing. |
| A stack of CDs | Find **Partial AccurateRip** albums. Export the filtered list as CSV and pull just those discs off the shelf. |
| A shelf full of hi-res downloads | Filter to **Padded depth** and **Suspected upsampling**, with **Match any** selected. Check the mastering notes before buying another edition. |
| A replacement in mind | **Tidarr** opens an artist and album search in your own instance. You choose the edition. Music Audit never starts a download. |

Hover, tap or focus a badge for an explanation. Use **Hold** while a disc is in the mail and **TBD** when you're still sorting out which release you own. **All** shows active albums, including reviewed ones. Clear other filters to see the entire active collection.

Browse 30 albums per page. Use **First**, **Prev**, **Next** or **Last**, or type a page number and press **Enter**.

## Your next visit

Start on **Overview**. The cards show how many artists, albums and tracks you own and how many albums need review. Pick a finding or a format to see the records behind the count. A record can have several findings, so the bars can add up to more than the album total.

**Since your last visit** highlights new scans, improvements, changes and errors among the latest 250 events. The marker belongs to this browser. All activity stays in Music Audit. The trend shows up to 90 daily observations in UTC. It tracks the size of your open queue, which also changes when you make review decisions.

| To do this | Start here |
| --- | --- |
| Review an entire pressing series | In **Albums**, filter the list and use **Select page** or **Select all matches**. Choose **Review selected**, check the count and apply a decision. An optional note is appended to each album. Paging keeps your selection. Changing filters or sorting clears it. |
| Catch up on one band | Choose **Artists** or click an artist in **Albums**. See their releases, follow a Tidarr link, review them together or rescan that artist, including unchanged albums. |
| Keep a shortlist | In **Albums**, click **Save view** after choosing filters and sort order. **Saved views** lets you reopen, rename, delete or set one as the shared start page. Overview remains available in the navigation. |
| Adjust what gets attention | In **Settings**, change how much evidence the detector needs, how albums rank or which findings you automatically accept. Preview changes to earlier reviews before applying them. |

By default, Music Audit accepts any combination of **Diagnostic**, **Inconclusive**, **Possible vinyl transfer**, **Quiet but dynamic** and **Verified quiet CD** when there are no other findings. Views, rules and reviews are shared by everyone using this library. [Read how the rules work](docs/findings.md).

### Why is this album so quiet?

Choose **All → Quietest first** in Albums or select a loudness range on Overview. Open a record to compare the tracks against one another and see where the album sits in your collection. Sorting shows relative differences even if nothing trips a warning. The default quiet flag requires the album and at least three tracks representing 60% or more of eligible tracks to fall below −19 LUFS. Tracks under a minute do not vote.

A low average with peaks near full scale often points to a dynamic recording. If the whole album is quiet and the peaks barely get off the ground, compare a trusted second copy. A full AccurateRip match is particularly useful here. Re-ripping the same disc is unlikely to change the level.

Music Audit also looks for the repeating low-frequency patterns that can survive a vinyl transfer. Treat the score as a reason to check a release, never as proof of its origin. Audio is measured without applying gain or writing tags. [Read the detection guide](docs/findings.md) or [measure an existing library on a faster computer](docs/deployment.md#measure-an-existing-library-on-a-mac).

## Install with Portainer

This walkthrough assumes you already have **Portainer** connected to a Linux NAS or home server with an Intel or AMD 64-bit processor. You'll need access to this repository and its container image. Tidarr is optional. You can follow the steps below without opening a terminal.

### 1. Pick two folders and a test album

Open your NAS file manager. Find your music library and create a separate private folder for Music Audit. Use paths as the **NAS** sees them. A Mac's `/Volumes` path or a Windows drive letter won't work here.

| Folder | Example on Linux | Access needed |
| --- | --- | --- |
| Your existing music | `/srv/music` | Read only |
| New folder for reports, history and login | `/srv/music-audit` | Read and write |

Keep the second folder on a local NAS disk, outside your music library. Both folders must already exist.

For a quick first run, create a plain text file named **`pilot.txt`** in the second folder. If the album lives at `/srv/music/The Paper Suns/After the Rain`, put this one line in the file.

```text
The Paper Suns/After the Rain
```

Use one of your own album folders, matching its spelling exactly. You can add more folders on separate lines. Without this file the scanner can visit the entire collection.

### 2. Get the application onto the NAS

For the automated Linux AMD64 build and SHA tags, see [managed builds](docs/deployment.md#managed-builds). The versioned installation steps below remain available.

For a published release, pull `ghcr.io/sgorman71/music-audit-app` with the matching version tag and skip to step 3. For a local build, see [Build and release](docs/deployment.md#build-and-release). To import a workflow archive instead, follow these steps.

1. Open [Build Music Audit](https://github.com/sgorman71/music-audit/actions/workflows/build.yml) on GitHub. Choose a successful run for your version and download its `music-audit-<version>-amd64` artifact at the bottom of the page. Archives expire after seven days. If yours has expired, ask the repository owner for a fresh build.
2. Extract the ZIP, then open `music-audit.tar.gz` with an archive utility to get `music-audit.tar`. Stop at the TAR file. The [deployment reference](docs/deployment.md#build-and-release) explains how to verify the included checksum.
3. In Portainer, select the server that holds your music. Go to **Images → Import → Select file**, choose the TAR and click **Upload**. Check the imported tag. Use that version in the next step.

### 3. Create the stack

A stack is Portainer's saved recipe for running the app. Open [compose.yaml](compose.yaml) and copy the whole file. In Portainer go to **Stacks → Add stack**, enter `music-audit`, choose **Web editor** and paste it in.

Scroll to **Environment variables** and click **Add an environment variable** for each setting you need to change. Set both host paths to existing, separate directories. Replace the example IP with your host address for LAN access. The default only accepts local connections.

| Name | What to enter |
| --- | --- |
| `BIND_IP` | Your NAS's local address, for example `192.0.2.10`. Leave off `http://` and the port. |
| `MUSIC_HOST_PATH` and `DATA_HOST_PATH` | The music and report folders from step 1, each in its own variable. |
| `PUID` and `PGID` | The numeric user and group IDs of a NAS account with the two permissions above. If another media app already has those permissions, check its environment settings for these values. Otherwise ask your NAS administrator. |
| `IMAGE_TAG` | The image version, for example `0.3.1`. Match the tag in **Images**. |
| `ML_ENABLED` | Leave the default on for the standard image. For a tag ending in `-core`, set this to `false`. The smaller image omits the CPU model. |
| `TZ` | Your time zone, for example `Etc/UTC`. This determines when overnight scans run. |
| `TIDARR_URL` | Your Tidarr web address if you use it. Leave empty to hide search links. Omit credentials. |

Leave **WORKERS** at two for the first run. Click **Deploy the stack**. If you imported the image from a file, leave forced image pulls off. Under **Containers**, wait for Music Audit to show **healthy**.

### 4. Open the dashboard

Enter `http://YOUR-NAS-IP:18765` in a browser on your home network. For the example above, that's `http://192.0.2.10:18765`.

Login is enabled by default. The username is **audit**. Open the file named `dashboard-password` in the report folder with a text editor and copy its single line into the password box.

For a trusted private network you can set `AUTH_ENABLED` to `false` and redeploy. Anyone who can reach the page can then read findings, change reviews and control scans. Keep the port off the public internet. Use HTTPS on shared networks.

### 5. Graduate from one record to the whole library

With `pilot.txt` present, startup checks those albums automatically. Without a pilot, click **Scan changes** to start immediately. Open **Albums → All** if the **Open** queue is empty. A clean album can be easy to miss.

Once the count and track details look right, rename `pilot.txt` to `pilot.txt.disabled` in the report folder. Click **Scan changes**. The first pass can take hours. You can close the browser and play music while the NAS works.

Already have an earlier audit? [Import its results first](docs/deployment.md#optional-import-from-the-previous-audit) to save hours of repeat analysis.

**Page won't open?** Check the NAS address, the published port and the container's health. **No albums?** Check the folder spelling, the pilot file and the account's read permissions. **Container keeps restarting?** Check that the report folder is writable. The [deployment reference](docs/deployment.md) covers settings, updates, backups and rollback.

## Architecture

An album has two identities here. Its **folder path** ties your notes to a place in the collection. Its **file inventory** tells the scanner when to listen again. Replace nine songs in place and the next scan can compare them to the old results. Rename the folder and the scanner sees a new album. Each folder containing audio is a separate entry, including separate disc folders.

### What happens when you click Rescan?

The browser sends an album ID. The NAS moves that folder ahead of routine work in a persistent SQLite queue. You can shut the laptop, take the dog out and come back to the same scan.

```mermaid
flowchart TB
    UI(["Dashboard · vanilla JS"]) <--> API["Python HTTP API"]
    UI -. "Artist + album search" .-> T["Tidarr"]
    API --> Q[("SQLite · job queue")]
    Clock["Daily inventory"] --> F{"New, changed, returning or failed?"}
    F -->|Yes| Q
    F -->|Absent| Retry["Retry and check mount"]
    Retry -->|Still absent and safe| Archive["Archive, retain history"]
    Archive --> DB
    Q --> W["Album worker"]
    Disk[("/music · read only")] --> W
    W --> D["01 · Decode and verify"]
    D --> S["02 · Spectrum and bit depth"]
    S -->|"Suspicious FLAC"| M["120 s pass + optional CNN"]
    S --> R["03 · Disc layout and matching"]
    M --> R
    R -. "Eligible CD lookup" .-> AR["AccurateRip"]
    R --> L["04 · Loudness and vinyl evidence"]
    L --> G{"Same files as at start?"}
    G -->|"Yes"| DB[("/data · SQLite snapshots, reviews, rules and saved views")]
    G -->|"No"| Keep["Keep previous result"]
    Mac["Optional Mac measurements"] --> Check["Verify inventory and preview on backup"]
    Check -->|Apply| DB
    DB --> API
    classDef lime fill:#caf880,color:#101315,stroke:#a1d05a
    classDef dark fill:#1a2429,color:#e8f3ee,stroke:#67838a
    classDef gold fill:#493822,color:#ffe1a5,stroke:#c49959
    class UI,W,DB lime
    class API,Q,Clock,Disk,D,S,R,AR,T,L dark
    class M,G,Keep,F,Retry,Check gold
```

### Four questions about the same audio

**01 · Can we read every sample?** The worker runs `flac -wst` on FLACs and asks FFmpeg to decode other supported formats. A stored FLAC audio checksum helps detect changes to the decoded samples. An absent checksum gets a warning. Even a matching checksum can't tell you whether the original rip was accurate.

**02 · Does the signal live up to the label?** FLAC Detective starts with a 30-second analysis. On suspicious tracks it takes a second look with a 120-second window. An optional neural network running on the CPU checks for patterns associated with lossy encoding. For a strong lossy flag, the repeat test must agree and the model needs at least three windows, a calibrated score of at least 0.90 and a spread below 0.25. An abstention stays inconclusive.

There's a satisfyingly literal test for padded audio, too. For a 24-bit FLAC the worker checks the bottom eight bits across the samples. If they're always zero, the file is carrying at most 16 bits of detail. A frequency cutoff is a softer clue. The mastering engineer may have put it there.

**03 · Did someone else rip the same samples?** ARver compares eligible CD layouts against AccurateRip. One odd track surrounded by matches is a useful lead. A whole disc that disagrees could be another pressing. Eligible lookups send disc identifiers. Audio analysis runs locally.

**04 · Does the level make sense?** FFmpeg measures peaks and loudness before resampling a separate stereo output to 200 Hz. A spectral analysis of the difference between channels looks for harmonics of a spinning record. The worker pools loudness blocks across tracks so that a 15-second intro and an eight-minute song contribute according to the audio they contain. The database keeps the resulting numbers, so you can preview revised review thresholds without decoding the files again.

### The fast path is doing nothing

At 3 AM by default, the scheduler compares each folder's sorted filenames, byte sizes and modification times with the saved snapshot. Unchanged albums skip decoding. A manual **Rescan** bypasses that shortcut for one album. **Full scan** checks everything, including files whose timestamps were preserved. Only a manual request starts a full scan.

One worker owns the album queue. A bounded pool checks tracks within each album. The worker fingerprints the folder again before publishing, so replacing a file mid-scan leaves the previous result in place. The queue, album snapshots and review history share one SQLite database under `/data`. The browser polls for progress. There is no separate database server or message broker to manage.

### Which changes need another listen?

| What changed | What the service does |
| --- | --- |
| A filename, size or modification time | **Scan changes** queues the whole album. Unchanged successful albums stay out of the queue. |
| Audio replaced with identical filenames, sizes and timestamps | Choose **Rescan**. The inventory cannot spot that replacement. |
| Loudness, channel balance or vinyl thresholds | **Preview changes** uses stored measurements. Confirm to apply eligible changes without decoding audio again. |
| Lossy detection thresholds | Save settings and rescan the albums you want to retest. |
| Many older albums lack loudness data | [Measure them on a Mac](docs/deployment.md#measure-an-existing-library-on-a-mac) and import matching results on the NAS, or run a manual full scan. |

## For contributors

Use Python 3.12 and Node 22 or later. The [Dockerfile](Dockerfile) defines the native tools and separate CPU model environment. See [build and release](docs/deployment.md#build-and-release) for image builds.

```sh
python -m compileall -q app tests scripts
python -m unittest discover -s tests
for file in app/static/*.js; do node --check "$file" || exit 1; done
node --test tests/*.test.js
```

Run `python -m unittest discover -s tests -p test_release.py` in a checkout with Bash and Git to verify release inputs and the publication guard. These tests use a disposable local repository and skip in the runtime image, which excludes the workflow.

For a local trial, point `MUSIC_ROOT` at a read-only sample library and `DATA_ROOT` at a private writable directory outside it. Run `python -m app.server` in the analysis environment. It listens on all interfaces on port 8080. Use an isolated development host and keep authentication enabled. Keep real exports, audio, credentials and application state outside the checkout.

## License

[MIT](LICENSE). See [Security](SECURITY.md) for reporting and deployment guidance.
