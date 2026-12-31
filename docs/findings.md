# Interpreting the queue

Start in **Albums → Open** with **Worst first**. Expand an album and then a track. **Full analysis evidence** shows the underlying results. **Scan and review history** shows earlier summaries and decisions. Keep the original until you have checked its replacement.

| What you hear or see | Where to start |
| --- | --- |
| A skip, click or sudden stop | [File and CD checks](#file-and-cd-checks) |
| A high-resolution download that sounds like the CD | [Source and resolution](#source-and-resolution) |
| An entire album plays quietly | [Loudness and transfer evidence](#loudness-and-transfer-evidence) |
| An album keeps coming back to Open | [Decisions and rescans](#decisions-and-rescans) |
| Too many minor warnings | [Adjusting the rules](#adjusting-the-rules) |

## File and CD checks

| Finding | What it means | What to do |
| --- | --- | --- |
| **Integrity failure** | A track failed decoding or verification. A FLAC checksum mismatch can reveal damaged samples. | Retry once storage is stable. If the same track fails again, compare a backup or rip that track again. |
| **Partial AccurateRip** | Other tracks on the disc matched reference rips. This one did not. | Check pressing, track boundaries and drive offset. Listen to the flagged track and compare an independent rip of the same disc. |
| **Diagnostic** | A warning needs context. Examples include missing checksum information, clipping, unusual silence, DC offset and ambiguous track numbering. | Read the track message. A missing checksum limits verification. Audible clipping may already be in the master. |
| **Inconclusive** | A whole disc may differ, a spectral test may lack confirmation, or an estimated bit depth may lack sample evidence. | Check for an alternate pressing or mix. Look for corroborating evidence before replacing anything. |
| **Scan error** | A tool, file access or analysis step failed. You may be seeing the previous successful result. | Check the error, permissions and container logs. Retry once the cause is fixed. A scanner failure alone says little about the audio. |

**Why can a FLAC pass and still have a bad rip?** The checksum can tell you that the samples survived storage. If the drive made a mistake before encoding, those exact samples can still pass. AccurateRip offers an independent comparison.

Music Audit groups tracks by disc number within each folder. An eligible disc has readable stereo 16-bit, 44.1 kHz FLACs numbered from 1 without gaps or duplicates, at most 99 tracks, and consistent declared totals when present. Media tags must be blank or identify CD media. Check **Full analysis evidence** for the reason a disc was skipped. A disc absent from the database cannot establish a bad rip. Matching the disc does not guarantee the original mastering was flawless.

## Source and resolution

| Finding | Evidence | Before buying another edition |
| --- | --- | --- |
| **Suspected lossy source** | A second spectral pass agrees with the first and the CPU model meets its confidence and consistency thresholds. | Inspect several tracks and compare a trusted release. A bandwidth-limited recording can resemble a transcode. |
| **Padded depth** | The lowest eight bits are zero throughout a 24-bit FLAC. At most 16 bits carry sample detail. | Check whether the release was sourced from a 16-bit master. Padding wastes space but does not itself damage the samples. |
| **Suspected upsampling** | The measured spectrum suggests a lower source rate than the file advertises. | Compare the cutoff across songs. Microphones, tape, filtering and mastering can all limit bandwidth. |

The FLAC analysis starts with 30 seconds and revisits suspicious tracks with a 120-second window. The default model gate requires at least three windows, confidence of at least 90% and a spread **below** 25 percentage points. With ML disabled or the model abstaining, a spectral suspicion alone stays **Inconclusive**.

## Loudness and transfer evidence

Choose **Albums → All → Quietest first** to include clean and previously reviewed albums. On **Overview**, select a bar in **Album loudness** to narrow the list. A range excludes unmeasured albums. Compare both the artist and library medians before drawing conclusions.

Imagine two albums at −20 LUFS. One peaks at −1 dBTP, leaving 19 dB between average loudness and peak. The other peaks at −9 dBTP, leaving 11 dB. The first has strong transients. The second is a better candidate for a level comparison with a trusted copy. Neither number alone identifies who set the level.

### Reading the meters

- **LUFS** measures perceived loudness. More negative values are quieter. The scanner pools 400 ms blocks at 100 ms intervals and gates out very quiet passages. Long songs contribute more blocks than short intros.
- **True peak** estimates the highest reconstructed level in dBTP. **Sample peak** measures stored samples in dBFS. **Most headroom** puts the lowest true peaks first.
- **Peak to loudness** (PLR) subtracts integrated loudness from true peak. **Loudness range** (LRA) describes how much short-term loudness varies across the recording.
- **Left − right** compares channel levels in dB. Positive means louder on the left.

Album measurements require every track to pass integrity checks or receive only a warning, and every level measurement to finish. A missing measurement is unknown. An older scan may predate this feature.

### Default album rules

Tracks need at least 60 seconds and a measured loudness to vote. Short tracks still contribute to album loudness. By default, at least three tracks and at least 60% of eligible tracks must agree for a quiet or imbalance finding. All four quiet labels also require album loudness and the qualifying tracks to fall below −19 LUFS.

| Finding | What triggered it | Suggested decision |
| --- | --- | --- |
| **Verified quiet CD** | Every track matched AccurateRip. This takes precedence over the other quiet labels. | Re-ripping the same disc is unlikely to change its level. Keep it or audition a different mastering. |
| **Suspected attenuation** | Median eligible track true peak below −6 dBTP and album PLR below 15 dB. | Compare the same edition from a trusted source. A deliberately quiet master can also meet both tests. |
| **Quiet but dynamic** | Median true peak at least −6 dBTP and PLR at least 15 dB. | Listen for natural transients. Peaks near full scale leave little room for a simple gain increase. |
| **Unusually quiet** | The album meets the quiet rule without fitting the three cases above. | Compare a second copy and the artist median. A level difference between editions can be intentional. |
| **Channel imbalance** | The same side is louder by at least 4 dB across enough tracks. | Compare on headphones and check another release. Intentional stereo placement can favor one side. |

### Vinyl clues

The scanner looks for repeating patterns between 2 and 15 Hz in the difference between stereo channels. It checks harmonics near 33⅓ or 45 RPM and resonance around 7–12 Hz. Bass rhythms and mechanical noise can mimic the pattern. Filtering can hide it.

**The score measures evidence strength.** A score of 90 does not mean a 90% probability. Three or more tracks representing at least 60% of eligible tracks with a common rotation pattern earn the median of their scores. A smaller cluster of at least two tracks and 30% earns 50. Otherwise the album scores zero. Those scoring rules are fixed. Settings control which scores become findings.

- **Possible vinyl transfer** requires an album score of at least 50 by default and supporting track evidence at a matching speed. Check release notes and listen for surface noise.
- **Probable vinyl transfer** requires at least 80 and enough supporting tracks under the default three-track and 60% rule. A fully verified CD is capped at Possible. Compare a documented digital source before changing editions. Some official releases use vinyl transfers.

## Decisions and rescans

| Status | Use it when |
| --- | --- |
| **Open** | You still need to investigate a finding. |
| **Hold** | You have a plan and are waiting for a disc or replacement. |
| **TBD** | You need more information, such as the exact pressing. |
| **Accepted** | The finding remains and you are comfortable keeping this edition. |
| **Resolved** | The concern has been addressed or the scan is clean. |

On a successful rescan, Music Audit compares the findings on each flagged file path. Matching findings keep your review. A changed category or a flag moving to another path invokes the current rules. Notes persist. The history records earlier summaries. A temporary scan failure can present an album as Open while retaining the previous review.

**Waiting for files** describes a queued check. **Removed** counts archives outside the active collection. Neither is a review choice. See [removal and restoration](deployment.md#waiting-for-files).

## Adjusting the rules

**Worst first** ranks integrity, partial CD mismatches, suspected lossy sources, padding and upsampling in that order. The next tier groups attenuation, unusually quiet albums, probable vinyl, imbalance and diagnostics. Remaining findings share the final tier. Ties favor a larger affected share, then more affected tracks, then artist, album and folder. Raising the minimum count or percentage moves albums below either minimum down the list. Integrity failures and scan errors retain their priority.

**Automatic acceptance** requires every finding to be enabled. Defaults include Diagnostic, Inconclusive, Possible vinyl transfer, Quiet but dynamic and Verified quiet CD. Clean results default to Resolved. Other findings open the album. Integrity failures and scan errors cannot be auto-accepted.

1. Choose **Save settings** for future analyses and decisions. Ranking changes use existing results immediately. New ML thresholds require a fresh analysis.
2. To revisit existing measurements and decisions, choose **Preview changes**. Manual decisions are protected by default. Check **Include earlier reviews and manual decisions** only if you want to reconsider them. Archived albums and pending scan failures are excluded.
3. Inspect the counts before confirming. Applying saves the settings and updates eligible results from stored evidence. It cannot fill missing measurements. If the library or rules change during review, preview again.

[Back to Music Audit](../README.md) · [Deployment and recovery](deployment.md)
