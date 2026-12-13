# Deploy PixMeld without a checkout

Supported target: one Linux Docker host, x86-64 (amd64) or arm64, with the Compose plugin 2.23.1 or later. The image is one multi-platform index, so Docker pulls the variant for the host. Each [release](https://github.com/tar1na/pixmeld/releases/latest) includes two standalone Compose files with the tested PixMeld image digest already filled in. Pick one install. Keep its file and volume names for upgrades.

Download the chosen file from the release assets into an empty directory using its original filename. The release also attaches image.txt and pixmeld-deployment-kit-VERSION.tar.gz, which contains both Compose files, the build record, a dependency inventory for each platform, SBOM, provenance and checksums. The OCI attestations stay attached to the registry digest. The image is public, so no registry login is needed. The files for the 0.2.0rc4 pilot remain in [pilot/](pilot/) for upgrade and rollback reference.

## Local install

Get **compose.yaml** from the release. In its directory:

```sh
docker compose pull
docker compose up -d --wait
curl -fsS http://127.0.0.1:8000/ready
curl --fail-with-body -sS -F 'file=@photo.jpg' \
  http://127.0.0.1:8000/v1/images/thumbnail -o thumbnail.png
```

Use a photo on the host. This layout binds only to loopback. A source checkout, Python installation and compiler are unnecessary.

## Shared HTTPS server

Get **compose.https.yaml** instead. It runs PixMeld behind Caddy, which obtains a certificate for your hostname, and PixMeld only processes requests that carry an API key. The steps below use Ubuntu; on another Linux distribution, install Docker Engine and the Compose plugin from [Docker's instructions](https://docs.docker.com/engine/install/) and continue from step 2.

You need:

- A server running Ubuntu 22.04, 24.04 or 26.04 on x86-64 or arm64: `dpkg --print-architecture` must print `amd64` or `arm64`.
- A DNS name, such as images.example.org, pointing at the server, with inbound TCP ports 80 and 443 open in your provider's firewall, outbound HTTPS for certificate issuance and renewal, and a synchronized system clock.
- At least 4 GB of memory. The PixMeld container may use up to 3 GiB.

**1. Install Docker.** The Compose files need the Compose plugin 2.23.1 or later, so install Docker Engine from [Docker's apt repository](https://docs.docker.com/engine/install/ubuntu/):

```sh
sudo apt update
sudo apt install ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
sudo tee /etc/apt/sources.list.d/docker.sources <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF
sudo apt update
sudo apt install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo docker compose version
```

On Ubuntu, Docker starts at boot by default.

**2. Download the Compose file and create a key.** Work in a directory of your own on the server:

```sh
mkdir ~/pixmeld && cd ~/pixmeld
curl -fsSLO https://github.com/tar1na/pixmeld/releases/latest/download/compose.https.yaml
install -d -m 700 secrets
(umask 077; openssl rand -hex 32 > secrets/api_keys)
chmod 444 secrets/api_keys
printf 'PIXMELD_DOMAIN=%s\n' images.example.org > .env
```

Replace images.example.org with your hostname. `secrets/api_keys` holds one key per line. The container runs as its own user, which needs the read bit on the file, and the private directory keeps other users on the server away from it.

**3. Start the service.**

```sh
sudo docker compose -f compose.https.yaml pull
sudo docker compose -f compose.https.yaml run --rm --no-deps pixmeld pixmeld preflight --require-auth
sudo docker compose -f compose.https.yaml up -d --wait
```

Preflight stops here if there is no key or the data volume is not writable. Both containers restart after a crash or a reboot (`restart: unless-stopped`), so PixMeld runs as a service without a systemd unit of its own. Only Caddy publishes ports (80 and 443). Docker opens published ports itself, bypassing ufw rules, and the PixMeld container publishes none.

**4. Check that the key is required.** With a photo on the server:

```sh
curl -fsS https://images.example.org/ready
curl -sS -o /dev/null -w '%{http_code}\n' -F file=@photo.jpg \
  https://images.example.org/v1/images/thumbnail
{ printf 'Authorization: Bearer '; head -n 1 secrets/api_keys; } | \
  curl --fail-with-body -sS -H @- -F file=@photo.jpg \
    https://images.example.org/v1/images/thumbnail -o thumbnail.png
```

The readiness check answers without a key. The upload without a key prints 401. The last request reads the key from standard input, which keeps it out of the command line, and writes a thumbnail. Give each client its key over a private channel. Clients send it in an `Authorization: Bearer` header.

Plain HTTP redirects to HTTPS. Only Caddy publishes ports; the backend shares a private Compose network with the proxy. /health, /ready, /source, /docs, /openapi.json and /v1/recipe-schema are public, and /ready reports which model files are installed. Processing, results and metrics require a key. Configure one high-entropy key per caller, one per line. Recreate the application service after rotating the mounted secret. Keys identify job owners, so retrieve outstanding results before retiring their key. Keep secrets outside source control. To keep the key file elsewhere, set `PIXMELD_KEYS_PATH` in .env. Preserve the caddy-data volume for TLS certificates.

Both files limit the PixMeld container to 3 GiB of memory. The measured peak with the quality model was 1.7 GiB. Set `PIXMELD_MEMORY_LIMIT` (for example `4g`) in .env before adding workers or raising the image limits.

## Models and upgrades

Ordinary transforms need no models. For an installation that requires AI, provision the chosen models on the persistent data volume before startup:

```sh
docker compose run --rm --no-deps pixmeld pixmeld model fetch fast
docker compose run --rm --no-deps pixmeld pixmeld preflight --require-auth --require-model fast
```

For the HTTPS layout, run these commands as in the steps above, with `sudo` and `-f compose.https.yaml`. Also add `PIXMELD_REQUIRED_MODELS=fast` (or `fast,quality` after provisioning both) to .env and recreate the service. From the next release, `portrait.v1` defaults to the portrait model; provision it with `pixmeld model fetch portrait` and add it to the required models if you serve portraits. Missing or invalid required weights fail startup with a repair command. In the local layout omit --require-auth when checking storage and model availability.

Before upgrading, stop the application and back up the entire PixMeld data volume. Keep the previous pinned Compose file, keys and backup. Start the new pinned file and verify readiness, a stored result and a new render. To roll back, restore the backup onto a separate volume and use the prior file. Keep the candidate volume for any jobs created after the backup.

## Verify the build

The kit's image.txt is the immutable registry reference. dependency-inventory-linux-amd64.json and dependency-inventory-linux-arm64.json list the actual Python distributions in each platform's image. sbom.json and provenance.json are extracted from BuildKit attestations bundled with that image's OCI index. Verify kit files with `sha256sum -c SHA256SUMS`. For independent inspection:

```sh
docker buildx imagetools inspect "$(cat image.txt)" --format '{{json .Provenance}}'
docker buildx imagetools inspect "$(cat image.txt)" --format '{{json .SBOM}}'
```

The release tag (for example ghcr.io/tar1na/pixmeld:0.2.3) points to the same index as image.txt. From 0.2.3 that index holds a linux/amd64 and a linux/arm64 image; 0.2.2 and earlier are amd64 only. Each platform's image is built and tested on its own architecture, and the published index is checked to contain exactly those tested images.
