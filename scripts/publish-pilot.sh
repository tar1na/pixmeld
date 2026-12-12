#!/usr/bin/env bash
# Called by a v* tag release after release checks pass. The archive is the
# multi-platform index the image job merged from the per-platform builds that
# were tested; dependency-inventory-*.json next to it come from those tests.
set -euo pipefail
archive=$1
kit=$2
mkdir -p "$kit"
repo=${GITHUB_REPOSITORY,,}
image=ghcr.io/$repo
tag=$image:sha-$GITHUB_SHA
release=$RELEASE_VERSION
printf '%s' "$GH_TOKEN" | docker login ghcr.io -u "$GITHUB_ACTOR" --password-stdin
digest="sha256:$(skopeo inspect --raw "oci-archive:$archive" | sha256sum | cut -d' ' -f1)"
test "$digest" = "$TESTED_DIGEST"
skopeo copy --authfile "$HOME/.docker/config.json" --all --preserve-digests "oci-archive:$archive" "docker://$tag"
# Same index, second tag: digests and attestations are preserved byte for byte.
skopeo copy --authfile "$HOME/.docker/config.json" --all --preserve-digests "docker://$tag" "docker://$image:$release"
test "sha256:$(skopeo inspect --authfile "$HOME/.docker/config.json" --raw "docker://$image:$release" | sha256sum | cut -d' ' -f1)" = "$digest"
actual="sha256:$(skopeo inspect --authfile "$HOME/.docker/config.json" --raw "docker://$tag" | sha256sum | cut -d' ' -f1)"
test "$digest" = "$actual"
ref="$image@$digest"
docker pull "$ref"
docker image inspect "$ref" --format '{{json .RepoDigests}}' | jq -e --arg ref "$ref" 'index($ref)!=null' >/dev/null
printf '%s\n' "$ref" > "$kit/image.txt"
for spec in 'local:compose.yaml' 'https:compose.https.yaml'; do
  sed "s|@PIXMELD_IMAGE@|$ref|g" "deploy/compose.${spec%:*}.yaml.in" > "$kit/${spec#*:}"
done
cp deploy/README.md "$kit/"
platforms=(linux/amd64 linux/arm64)
for platform in "${platforms[@]}"; do
  cp "$(dirname "$archive")/dependency-inventory-${platform//\//-}.json" "$kit/"
done
docker buildx imagetools inspect "$ref" --format '{{json .SBOM}}' > "$kit/sbom.json"
docker buildx imagetools inspect "$ref" --format '{{json .Provenance}}' > "$kit/provenance.json"
for platform in "${platforms[@]}"; do
  jq -e --arg p "$platform" '.[$p] | [..|objects|select(has("spdxVersion") or has("bomFormat"))]|length>0' "$kit/sbom.json" >/dev/null
  jq -e --arg p "$platform" '.[$p] | [..|objects|select(has("buildType"))]|length>0' "$kit/provenance.json" >/dev/null
done
jq -n --arg ref "$ref" --arg commit "$GITHUB_SHA" --arg tested "$TESTED_DIGEST" \
  --arg run "$GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID" \
  '{image:$ref,commit:$commit,tested_index_digest:$tested,platforms:["linux/amd64","linux/arm64"],workflow:$run}' >"$kit/build.json"
(cd "$kit" && sha256sum compose*.yaml image.txt README.md *.json > SHA256SUMS)
