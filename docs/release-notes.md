# PixMeld 0.2.0rc4

This private release candidate targets a single CPU host running Docker Compose. It includes the 14 named image endpoints, composable recipes, durable jobs and the optional fast and full U²-Net models introduced in the 0.2 series.

## Changes in the 0.2 release candidates

- RC4 adds secret-file authentication, shared-server preflight checks, standalone digest-pinned Compose files, and a tested HTTPS proxy.
- Reusing an idempotency key after expiry creates a fresh job, including before the cleanup loop runs. Concurrent submissions with the same key and payload converge on one job.
- An optional public HTTPS asset fetch gets one 15-second wall-clock budget for DNS, connection, redirects and body. A short-lived helper can be terminated even if the operating system resolver stalls. A request using both a source URL and a background URL fetches two assets; each has its own budget.
- Readiness retains the existing boolean model flags and adds model_files with presence, verified checksum, diagnostic and repair command for each profile. Missing or corrupt weights disable that profile; ordinary image transforms remain available. Running AI jobs check the same verified file identity before using a cached session.
- The staged wheel and revision-stamped container return the exact source archive link at /source. Operators of a fork or a private deployment can override PIXMELD_SOURCE_URL with a location accessible to their users.

## Upgrade and rollback

1. Drain callers, stop PixMeld and back up the **whole data volume**, including the SQLite database, artifacts and models. Keep the prior image and its configuration. RC4 uses the RC2 on-disk schema.
2. Start the new image against the volume. Check /ready and model_files, download a known result, retry its idempotency key, let queued jobs finish and run a portrait. Use the same API keys across the upgrade.
3. For rollback, stop the candidate and boot the RC2 image against a **separate restore of the pre-upgrade backup**. Jobs submitted after that backup are present only on the candidate volume. Retain the candidate volume for recovery.

The release check builds both images, freezes an RC2 worker to leave a real job queued, stops and snapshots the volume, starts the candidate, runs inference, and restores RC2 from the snapshot. It compares result checksums, job IDs and authentication on both paths. The artifact includes the rehearsal result for its exact commit.

## Staging and publication

Successful private CI runs stage a clean-install-tested wheel, source distribution, exact Git source archive, these notes, the rehearsal evidence and SHA256SUMS. Download the private release artifact and run `sha256sum -c SHA256SUMS` from its extracted directory. A manual private-main pilot run can copy the tested OCI index to private GHCR and stage the [deployment kit](../deploy/README.md). Routine CI stages the Python release without publishing.

At public release, confirm visibility, enable the private reporting channel described in SECURITY.md, and check its link as a reporter. Pick the tested commit, tag the chosen release version, and attach the matching staged files to the release. A final version change requires a fresh run and matching artifacts. Configure the deployed source URL to that revision, accessible to the service's users.
