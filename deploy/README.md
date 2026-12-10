# Deploy the PixMeld private pilot

Supported target: one Linux x86-64 Docker host with the Compose plugin 2.23.1 or later. This kit contains two standalone Compose files with the tested PixMeld image digest already filled in. Pick one install. Keep its file and volume names for upgrades.

The current verified files are [local Compose](pilot/compose.yaml), [shared HTTPS Compose](pilot/compose.https.yaml), and [the image reference](pilot/image.txt). Download the chosen file into an empty directory using its original filename. The [full pilot kit](https://github.com/tar1na/pixmeld/actions/runs/48589438668/artifacts/16425343891) also contains the build record, inventory, SBOM, provenance and checksums. The OCI attestations stay attached to the registry digest.

Ask the package owner for read access to ghcr.io/tar1na/pixmeld and access to the matching private source. Log in using your GitHub username and a personal access token (classic) with read:packages. Use the token at the password prompt.

```sh
docker login ghcr.io -u YOUR_GITHUB_USER
```

## Local pilot

Get **compose.yaml** from the pilot artifact. In its directory:

```sh
docker compose pull
docker compose up -d --wait
curl -fsS http://127.0.0.1:8000/ready
curl --fail-with-body -sS -F 'file=@photo.jpg' \
  http://127.0.0.1:8000/v1/images/thumbnail -o thumbnail.png
```

Use a photo on the host. This layout binds only to loopback. A source checkout, Python installation and compiler are unnecessary.

## Shared HTTPS server

Get **compose.https.yaml** instead. Point a DNS hostname at the host; allow inbound TCP 80/443 and outbound HTTPS for certificate issuance and renewal. Keep the system clock synchronized. On the host, create the secret in a private directory. The read bit on the file allows the non-root container user (UID 10001) to read the Compose bind-mounted secret. The host directory limits access to its owner.

```sh
install -d -m 700 secrets
(umask 077; openssl rand -hex 32 > secrets/api_keys)
chmod 444 secrets/api_keys
printf 'PIXMELD_DOMAIN=%s\n' images.example.org > .env
export COMPOSE_FILE=compose.https.yaml
docker compose pull
docker compose run --rm --no-deps pixmeld pixmeld preflight --require-auth
docker compose up -d --wait
```

Replace images.example.org with your hostname. Configure clients with the secret over a private channel. For a curl smoke test, read the header from standard input so the key stays out of the command arguments:

```sh
{ printf 'Authorization: Bearer '; head -n 1 secrets/api_keys; } | \
  curl --fail-with-body -sS -H @- -F 'file=@photo.jpg' \
    https://images.example.org/v1/images/thumbnail -o thumbnail.png
```

Plain HTTP redirects to HTTPS. Only Caddy publishes ports; the backend shares a private Compose network with the proxy. The health and source endpoints are public; processing, results and metrics require a key. Configure one high-entropy key per caller, one per line. Recreate the application service after rotating the mounted secret. Keys identify job owners, so retrieve outstanding results before retiring their key. Keep secrets outside source control. Preserve the caddy-data volume for TLS certificates.

## Models and upgrades

Ordinary transforms need no models. For an installation that requires AI, provision the chosen models on the persistent data volume before startup:

```sh
docker compose run --rm --no-deps pixmeld pixmeld model fetch fast
docker compose run --rm --no-deps pixmeld pixmeld preflight --require-auth --require-model fast
```

For the HTTPS layout, add `PIXMELD_REQUIRED_MODELS=fast` (or `fast,quality` after provisioning both) to .env and recreate the service. Missing or invalid required weights fail startup with a repair command. In the local layout omit --require-auth when checking storage and model availability.

Before upgrading, stop the application and back up the entire PixMeld data volume. Keep the previous pinned Compose file, keys and backup. Start the new pinned file and verify readiness, a stored result and a new render. To roll back, restore the backup onto a separate volume and use the prior file. Keep the candidate volume for any jobs created after the backup.

## Verify the build

The kit's image.txt is the immutable registry reference. dependency-inventory.json lists the actual Python distributions. sbom.json and provenance.json are extracted from BuildKit attestations bundled with that image's OCI index. Verify kit files with `sha256sum -c SHA256SUMS`. For independent inspection after registry login:

```sh
docker buildx imagetools inspect "$(cat image.txt)" --format '{{json .Provenance}}'
docker buildx imagetools inspect "$(cat image.txt)" --format '{{json .SBOM}}'
```

An authorized publisher can later assign a release tag by copying this index with all its manifests and verifying that the new tag resolves to the same digest. Keep Linux arm64 outside the supported platform list until it passes the same tests.
