"""Install the Claude Code CLI into the image from its npm package, checked against the SHA-512 in the lock file.

Run by the Dockerfile when CLAUDE_CODE=1, with the path of deploy/claude-code/package-lock.json. Dependabot moves the
version and the hashes there. The program is fetched here, so the image needs no npm.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import sys
import tarfile
import urllib.request
from pathlib import Path

ARCHITECTURES = {"amd64": "x64", "arm64": "arm64"}  # Docker's name for each, and npm's
TARGET = Path("/usr/local/bin/claude")


def pinned(lock: Path, package: str) -> tuple[str, str]:
    """The version of a package in the lock file, and its hash as npm writes it: `sha512-` and base64."""
    entry = json.loads(lock.read_text(encoding="utf-8"))["packages"].get(f"node_modules/@anthropic-ai/{package}")
    if not entry or not str(entry.get("integrity")).startswith("sha512-"):
        raise SystemExit(f"{lock.name} has no SHA-512 for {package}: not installed. Make the lock file again with npm.")
    return entry["version"], entry["integrity"]


def program(data: bytes, package: str, version: str, integrity: str) -> bytes:
    """The `claude` program in a package, once the package matches its hash."""
    if f"sha512-{base64.b64encode(hashlib.sha512(data).digest()).decode()}" != integrity:
        raise SystemExit(f"{package} {version} does not match the SHA-512 in the lock file: not installed")
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        binary = tar.extractfile(tar.getmember("package/claude"))
        if binary is None:
            raise SystemExit(f"{package} {version} has no claude program: not installed")
        return binary.read()


def main() -> None:
    package = f"claude-code-linux-{ARCHITECTURES[os.environ.get('TARGETARCH') or 'amd64']}"
    version, integrity = pinned(Path(sys.argv[1]), package)
    # Never the lock file's own `resolved`, so that it cannot name another site
    url = f"https://registry.npmjs.org/@anthropic-ai/{package}/-/{package}-{version}.tgz"
    with urllib.request.urlopen(url, timeout=300) as answer:
        TARGET.write_bytes(program(answer.read(), package, version, integrity))
    TARGET.chmod(0o755)


if __name__ == "__main__":
    main()
