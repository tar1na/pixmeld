import argparse
import hashlib
import os
import tempfile
import urllib.request

from . import config as cfg

MODEL_URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2netp.onnx"
MODEL_SHA256 = "309c8469258dda742793dce0ebea8e6dd393174f89934733ecc8b14c76f4ddd8"


def fetch_model():
    path = cfg.model_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        name = f.name
        try:
            with urllib.request.urlopen(MODEL_URL, timeout=60) as response:
                data = response.read(6 * 1024**2)
            if hashlib.sha256(data).hexdigest() != MODEL_SHA256:
                raise RuntimeError("model digest mismatch")
            f.write(data)
            f.flush()
            os.replace(name, path)
        finally:
            if os.path.exists(name):
                os.unlink(name)
    print(path)


def main():
    parser = argparse.ArgumentParser(prog="pixmeld")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", default=8000, type=int)
    commands.add_parser("model").add_argument("action", choices=["fetch"])
    args = parser.parse_args()
    if args.command == "model":
        fetch_model()
    else:
        import uvicorn

        uvicorn.run("pixmeld.api:app", host=args.host, port=args.port, access_log=False)
