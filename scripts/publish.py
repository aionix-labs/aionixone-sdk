#!/usr/bin/env python3
"""Stage the packages of this tag's Release that npm and PyPI do not have yet.

The Release carries the accepted batch: every npm tarball, the wheel, the sdist
and their manifest.json. Before anything is staged, the batch must belong to
this tag: the manifest names the tag's version and the digest of the tag's
SOURCE.json, and every file has the digest the manifest records. Each package
file is then compared with its registry. A file the registry has with the same
bytes is skipped, a missing one is staged, and different bytes stop everything.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
from pathlib import Path
import shutil
import tarfile
import urllib.error
import urllib.parse
import urllib.request


def fetch(url: str) -> dict | None:
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise


def verify(batch: Path, source: Path, tag: str) -> dict[str, Path]:
    manifest = json.loads((batch / "manifest.json").read_bytes())
    if f"v{manifest['version']}" != tag:
        raise ValueError(f"the attached batch is version {manifest['version']}, not {tag}")
    if hashlib.sha256(source.read_bytes()).hexdigest() != manifest["sourceInventorySha256"]:
        raise ValueError(f"the attached batch was built from other source than {tag}")
    if len({Path(name).name for name in manifest["files"]}) != len(manifest["files"]):
        raise ValueError("two files of the batch share a name, which a Release cannot carry")
    files = {}
    for name, digest in manifest["files"].items():
        path = batch / Path(name).name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"{name} is missing from the Release or differs from the manifest")
        files[name] = path
    return files


def npm_state(path: Path, registry: str) -> tuple[str, str | None]:
    """The package's name and, when npm does not have this version yet, the
    dist-tag to publish it under: a preview is `latest` until the package has
    a final version, and `beta` from then on."""
    with tarfile.open(path) as archive:
        package = json.load(archive.extractfile("package/package.json"))
    integrity = "sha512-" + base64.b64encode(hashlib.sha512(path.read_bytes()).digest()).decode()
    published = (fetch(f"{registry}/{urllib.parse.quote(package['name'], safe='@')}") or {}).get("versions", {})
    release = published.get(package["version"])
    if release is None:
        has_final = any("-" not in version for version in published)
        return package["name"], "beta" if "-" in package["version"] and has_final else "latest"
    if release["dist"]["integrity"] != integrity:
        raise ValueError(f"npm has {package['name']}@{package['version']} with other contents")
    return package["name"], None


def pypi_state(path: Path, index: str) -> bool:
    stem = path.name.removesuffix(".tar.gz") if path.name.endswith(".tar.gz") else path.name
    project, version = stem.split("-")[:2]
    published = fetch(f"{index}/pypi/{project}/{version}/json")
    for file in (published or {}).get("urls", []):
        if file["filename"] == path.name:
            if file["digests"]["sha256"] != hashlib.sha256(path.read_bytes()).hexdigest():
                raise ValueError(f"PyPI has {path.name} with other contents")
            return True
    return False


def stage(batch: Path, source: Path, tag: str, pending: Path, npm: str, pypi: str) -> None:
    files = verify(batch, source, tag)
    (pending / "npm").mkdir(parents=True)
    (pending / "python").mkdir()
    order = []
    for name, path in sorted(files.items()):
        if name.startswith("typescript/"):
            package, dist_tag = npm_state(path, npm)
            if dist_tag is not None:
                shutil.copyfile(path, pending / "npm" / path.name)
                # The aggregate client goes last, once every package it depends on is there.
                order.append((package == "@aionixone/client", path.name, dist_tag))
        elif name.startswith("python/") and not pypi_state(path, pypi):
            shutil.copyfile(path, pending / "python" / path.name)
    (pending / "npm-order.txt").write_text("".join(f"{name} {dist_tag}\n" for _, name, dist_tag in sorted(order)))
    staged = [path.name for path in sorted(pending.rglob("*")) if path.is_file() and path.suffix != ".txt"]
    print(f"{tag}: {len(staged)} files to publish" + "".join(f"\n  {name}" for name in staged))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", type=Path, required=True, help="the downloaded Release assets")
    parser.add_argument("--source", type=Path, required=True, help="SOURCE.json at the tag")
    parser.add_argument("--tag", required=True)
    parser.add_argument("--pending", type=Path, required=True, help="a new directory for the files to publish")
    parser.add_argument("--npm-registry", default="https://registry.npmjs.org")
    parser.add_argument("--pypi", default="https://pypi.org")
    args = parser.parse_args()
    stage(args.batch, args.source, args.tag, args.pending, args.npm_registry.rstrip("/"), args.pypi.rstrip("/"))
