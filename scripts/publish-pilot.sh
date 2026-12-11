#!/usr/bin/env bash
# Called by the manual private-main pilot workflow, or by a v* tag release, after
# release checks pass. Set RELEASE_VERSION for a release; leave it unset for a pilot.
set -euo pipefail
archive=$1
kit=$2
mkdir -p "$kit"
repo=${GITHUB_REPOSITORY,,}
image=ghcr.io/$repo
tag=$image:sha-$GITHUB_SHA
release=${RELEASE_VERSION:-}
if [ -z "$release" ]; then
  test "$(gh api "repos/$repo" --jq .visibility)" = private
fi
# New GHCR packages are private by default. Refuse an existing non-private target.
check_visibility() {
  local required=$1
  local code
  code=$(curl -sS -o "$RUNNER_TEMP/package.json" -w '%{http_code}' \
    -H "Authorization: Bearer $GH_TOKEN" \
    "https://api.github.com/users/${repo%/*}/packages/container/${repo#*/}")
  case "$code" in
    200) jq -e '.visibility=="private"' "$RUNNER_TEMP/package.json" >/dev/null;;
    404) test "$required" = optional;;
    *) echo "Unexpected package visibility response: $code" >&2; return 1;;
  esac
}
[ -n "$release" ] || check_visibility optional
printf '%s' "$GH_TOKEN" | docker login ghcr.io -u "$GITHUB_ACTOR" --password-stdin
digest="sha256:$(skopeo inspect --raw "oci-archive:$archive" | sha256sum | cut -d' ' -f1)"
test "$digest" = "$TESTED_DIGEST"
skopeo copy --authfile "$HOME/.docker/config.json" --all --preserve-digests "oci-archive:$archive" "docker://$tag"
if [ -n "$release" ]; then
  # Same index, second tag: digests and attestations are preserved byte for byte.
  skopeo copy --authfile "$HOME/.docker/config.json" --all --preserve-digests "docker://$tag" "docker://$image:$release"
  test "sha256:$(skopeo inspect --authfile "$HOME/.docker/config.json" --raw "docker://$image:$release" | sha256sum | cut -d' ' -f1)" = "$digest"
else
  for attempt in {1..10}; do
    if check_visibility required; then break; fi
    sleep 2
  done
  check_visibility required
fi
actual="sha256:$(skopeo inspect --authfile "$HOME/.docker/config.json" --raw "docker://$tag" | sha256sum | cut -d' ' -f1)"
test "$digest" = "$actual"
ref="$image@$digest"
docker pull --platform linux/amd64 "$ref"
docker image inspect "$ref" --format '{{json .RepoDigests}}' | jq -e --arg ref "$ref" 'index($ref)!=null' >/dev/null
printf '%s\n' "$ref" > "$kit/image.txt"
for spec in 'local:compose.yaml' 'https:compose.https.yaml'; do
  sed "s|@PIXMELD_IMAGE@|$ref|g" "deploy/compose.${spec%:*}.yaml.in" > "$kit/${spec#*:}"
done
cp deploy/README.md "$kit/"
docker run --rm --entrypoint cat "$ref" /opt/pixmeld/dependency-inventory.json > "$kit/dependency-inventory.json"
docker buildx imagetools inspect "$ref" --format '{{json .SBOM}}' > "$kit/sbom.json"
docker buildx imagetools inspect "$ref" --format '{{json .Provenance}}' > "$kit/provenance.json"
jq -e '[..|objects|select(has("spdxVersion") or has("bomFormat"))]|length>0' "$kit/sbom.json" >/dev/null
jq -e '[..|objects|select(has("buildType"))]|length>0' "$kit/provenance.json" >/dev/null
jq -n --arg ref "$ref" --arg commit "$GITHUB_SHA" --arg tested "$TESTED_DIGEST" \
  --arg run "$GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID" \
  '{image:$ref,commit:$commit,tested_index_digest:$tested,platform:"linux/amd64",workflow:$run}' >"$kit/build.json"
(cd "$kit" && sha256sum compose*.yaml image.txt README.md *.json > SHA256SUMS)
