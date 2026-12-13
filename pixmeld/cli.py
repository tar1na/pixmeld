import argparse
import hashlib
import os
import tempfile
import urllib.request

from . import config as cfg


def fetch_model(profile="fast"):
    for path, url, digest, size in cfg.model_files(profile):
        _download(url, path, digest, size)


def _download(url, path, digest, size):
    path.parent.mkdir(parents=True, exist_ok=True)
    f = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    name = f.name
    try:
        with f:
            sha = hashlib.sha256()
            with urllib.request.urlopen(url, timeout=60) as response:
                while chunk := response.read(1024**2):
                    if f.tell() + len(chunk) > size:
                        raise RuntimeError("model exceeds pinned size")
                    sha.update(chunk)
                    f.write(chunk)
            if f.tell() != size or sha.hexdigest() != digest:
                raise RuntimeError("model digest mismatch")
        # Closed first: Windows cannot rename or delete a file that is still open.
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
    models = commands.add_parser("model")
    models.add_argument("action", choices=["fetch"])
    models.add_argument(
        "profile",
        nargs="?",
        choices=cfg.MODELS,
        help=", ".join(cfg.MODELS) + " (default: fast and portrait)",
    )
    check_cmd = commands.add_parser(
        "preflight", help="verify storage, credentials and required model files"
    )
    check_cmd.add_argument("--require-auth", action="store_true")
    check_cmd.add_argument(
        "--require-model", action="append", choices=cfg.MODELS, default=[]
    )
    agent = commands.add_parser(
        "mcp", help="serve PixMeld tools to AI agents over MCP on stdio"
    )
    agent.add_argument(
        "--url", help="PixMeld server URL (default: PIXMELD_URL or localhost:8000)"
    )
    agent.add_argument(
        "--local",
        action="store_true",
        help="process images in this process, without a server; models are kept in "
        "~/.pixmeld/models (or PIXMELD_DATA) and downloaded on first use",
    )
    args = parser.parse_args()
    if args.command == "mcp":
        try:
            from .mcp_server import main as serve_mcp
        except ImportError as exc:
            parser.exit(
                1,
                f'pixmeld mcp needs the mcp extra: pip install "pixmeld[mcp]" ({exc})\n',
            )
        if args.local and args.url:
            parser.exit(2, "pixmeld mcp: use --local or --url, not both\n")
        serve_mcp(args.url, local=args.local)
        return
    if args.command == "preflight":
        from .preflight import DeploymentError, check

        try:
            keys = check(
                require_auth=args.require_auth, required_models=args.require_model
            )
        except DeploymentError as exc:
            parser.exit(1, f"Preflight failed: {exc}\n")
        print(
            f"Preflight passed: data volume writable, authentication {'enabled' if keys else 'disabled'}, required model checks passed."
        )
        return
    if args.command == "model":
        for profile in [args.profile] if args.profile else cfg.DEFAULT_MODELS:
            fetch_model(profile)
    else:
        import uvicorn

        uvicorn.run("pixmeld.api:app", host=args.host, port=args.port, access_log=False)
