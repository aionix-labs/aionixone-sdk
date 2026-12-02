#!/usr/bin/env python3
"""Build sdist and wheel artifacts from SDK sources without a private checkout."""
from __future__ import annotations

import argparse
from email.parser import BytesParser
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib
import tarfile
import zipfile


def verify_artifacts(directory: Path, project: dict, output: Path) -> None:
    name = project['name'].replace('-', '_')
    stem = f"{name}-{project['version']}"
    texts = {name: (directory.parents[1] / name).read_bytes() for name in ("LICENSE", "NOTICE")}
    with tarfile.open(output / f"{stem}.tar.gz") as archive:
        sdist = {entry.name: archive.extractfile(entry).read() for entry in archive.getmembers() if entry.isfile()}
    wheels = list(output.glob(f"{stem}-*.whl"))
    if len(wheels) != 1:
        raise ValueError(f"expected one SDK wheel: {stem}")
    with zipfile.ZipFile(wheels[0]) as archive:
        wheel = {name: archive.read(name) for name in archive.namelist()}
    info = f"{stem}.dist-info"
    for files, metadata, prefix in [(sdist, f"{stem}/PKG-INFO", stem), (wheel, f"{info}/METADATA", f"{info}/licenses")]:
        headers = BytesParser().parsebytes(files[metadata], headersonly=True)
        if (headers['Name'] != project['name'] or headers['Version'] != project['version']
                or headers['License-Expression'] != project['license']
                or headers.get_all('Requires-Dist')
                or sorted(headers['Requires-Python'].split(',')) != sorted(project['requires-python'].split(','))
                or set(headers.get_all('License-File', [])) != set(texts)
                or any(value.startswith('Private ::') for value in headers.get_all('Classifier', []))):
            raise ValueError(f"published SDK metadata differs: {metadata}")
        for name, expected in texts.items():
            if not expected or files.get(f"{prefix}/{name}") != expected:
                raise ValueError(f"published SDK {name} differs: {project['name']}")

    sources = {path.relative_to(directory / "src").as_posix(): path.read_bytes()
               for path in (directory / "src").rglob("*")
               if path.is_file() and (path.suffix in {".py", ".pyi"} or path.name == "py.typed")}
    for path, expected in sources.items():
        if wheel.get(path) != expected or sdist.get(f"{stem}/src/{path}") != expected:
            raise ValueError(f"Python SDK file differs in distribution: {path}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--python", default="python3.14")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1] / "python/client"
    output = args.output.resolve()
    if output == root or root in output.parents:
        parser.error("output must be outside the SDK packages")
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        parser.error("output must be empty")
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    if project["name"] != "aionixone-client" or project["dependencies"]:
        raise ValueError("expected a self-contained aionixone-client distribution")
    with tempfile.TemporaryDirectory(prefix="aionix-sdk-build-") as temporary:
        copy = Path(temporary) / "client"
        shutil.copytree(root, copy, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.egg-info", "build", "dist"))
        artifacts = Path(temporary) / "dist"
        subprocess.run(["uv", "build", "--python", args.python, "--out-dir", str(artifacts), str(copy)], check=True)
        verify_artifacts(root, project, artifacts)
        for path in (next(artifacts.glob("*.whl")), next(artifacts.glob("*.tar.gz"))):
            shutil.copyfile(path, output / path.name)
    print(f"Built {project['name']} wheel and sdist ({project['version']})")


if __name__ == "__main__":
    main()
