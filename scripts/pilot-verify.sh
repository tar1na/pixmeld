#!/usr/bin/env bash
# Executed on a fresh Linux runner after pulling the published registry digest.
set -euo pipefail
kit=$1
cd "$kit"
work=$(mktemp -d)
export PIXMELD_DOMAIN=localhost PIXMELD_KEYS_PATH="$work/keys"
base=(docker compose -p pixmeld-local-qa -f compose.yaml)
shared=(docker compose -p pixmeld-https-qa -f compose.https.yaml)
cleanup() {
  "${base[@]}" down -v || true
  "${shared[@]}" down -v || true
}
trap cleanup EXIT
"${base[@]}" up -d --wait --no-build
# Use a generated public-domain 1x1 PNG, with no external fixture dependencies.
echo 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC' | base64 -d > "$work/input.png"
curl --fail-with-body -sS -F "file=@$work/input.png" http://127.0.0.1:8000/v1/images/thumbnail -o "$work/thumb"
file "$work/thumb" | grep 'PNG image data'
"${base[@]}" down -v
(umask 077; openssl rand -hex 32 > "$work/keys")
chmod 444 "$work/keys"
"${shared[@]}" run --rm --no-deps pixmeld pixmeld preflight --require-auth
if "${shared[@]}" run --rm --no-deps pixmeld pixmeld preflight --require-auth --require-model fast; then
  echo 'Missing required model was accepted' >&2; exit 1
fi
"${shared[@]}" up -d --wait --no-build
# localhost exercises the same Caddy configuration with its own local CA.
for attempt in {1..30}; do
  if "${shared[@]}" cp proxy:/data/caddy/pki/authorities/local/root.crt "$work/root.crt" >/dev/null 2>&1 &&
     curl --cacert "$work/root.crt" -fsS https://localhost/ready >/dev/null; then break; fi
  sleep 1
done
# External client uses the host's published ports. It is not on the Compose network.
network="pixmeld-external-$RANDOM"
docker network create "$network" >/dev/null
trap 'docker network rm "$network" >/dev/null; cleanup' EXIT
image=$(cat image.txt)
docker run --rm --network "$network" --add-host host.docker.internal:host-gateway \
  --user 0:0 -v "$work:/qa:ro" --entrypoint python -i "$image" - <<'PY'
import http.client,socket,ssl,pathlib,json
root=pathlib.Path("/qa")
host="host.docker.internal"
ctx=ssl.create_default_context(cafile=str(root/"root.crt"))
def request(key=None):
    con=http.client.HTTPSConnection("localhost",context=ctx,timeout=10)
    con.sock=ctx.wrap_socket(socket.create_connection((host,443),10),server_hostname="localhost")
    boundary="pixmeld"
    part=b'--pixmeld\r\nContent-Disposition: form-data; name="file"; filename="a.png"\r\nContent-Type: image/png\r\n\r\n'+(root/"input.png").read_bytes()+b'\r\n--pixmeld--\r\n'
    headers={"Content-Type":"multipart/form-data; boundary="+boundary}
    if key: headers["Authorization"]="Bearer "+key
    con.request("POST","/v1/images/thumbnail",part,headers)
    res=con.getresponse()
    status,content=res.status,res.read()
    con.close()
    return status,content
assert request()[0]==401
status,data=request((root/"keys").read_text().strip())
assert status==200 and data.startswith(b"\x89PNG")
try:
    socket.create_connection((host,8000),1).close()
except OSError: pass
else: raise RuntimeError("Backend reachable on host port 8000")
print("External TLS, authenticated image, anonymous 401 and backend isolation passed")
PY
test "$(docker inspect --format '{{len .HostConfig.PortBindings}}' "$("${shared[@]}" ps -q pixmeld)")" = 0
