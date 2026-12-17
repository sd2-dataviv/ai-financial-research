"""Build the WorkflowHub upload zip for this app.

    python scripts/make_workflowhub_zip.py            # -> dist/ai-financial-research-workflowhub.zip

Layout of the zip (what WorkflowHub reads):
    node.yaml               <- deploy/workflowhub/node.yaml   (application manifest, no `path`)
    docker-compose.yml      <- deploy/workflowhub/docker-compose.yml (platform version)
    .env                    <- deploy/workflowhub/.env (the LLM API key; ignored by git)
    backend/  frontend/  samples/  README.md

Left out: node_modules, .next, build caches, __pycache__, every other .env file, data/, .venv, .git, e2e.
Checks the platform's rules before writing: limits (10,000 files, 500 MB unzipped), manifest at the
root, every `build:` folder has a Dockerfile, container-only ports, no folder mounts.
"""
from __future__ import annotations

import os
import re
import sys
import zipfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEPLOY = ROOT / "deploy" / "workflowhub"
OUT = ROOT / "dist" / "ai-financial-research-workflowhub.zip"

INCLUDE_DIRS = ["backend", "frontend", "samples"]
INCLUDE_FILES = ["README.md"]
SKIP_DIRS = {"node_modules", ".next", "out", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
             ".venv", "venv", ".git", "dist", "build", "coverage", ".turbo"}
SKIP_SUFFIXES = {".pyc", ".pyo", ".tsbuildinfo", ".log"}
SKIP_NAMES = {".env", ".DS_Store", "Thumbs.db", "next-env.d.ts"}
MAX_FILES, MAX_BYTES = 10_000, 500 * 1024 * 1024


ENV = DEPLOY / ".env"


def read_env() -> dict[str, str]:
    lines = (x.strip() for x in ENV.read_text(encoding="utf-8-sig").splitlines())
    return {k.strip(): v.strip() for k, _, v in (x.partition("=") for x in lines if x and not x.startswith("#"))}


def collect() -> list[tuple[Path, str]]:
    if not ENV.exists():
        ENV.write_bytes((DEPLOY / ".env.example").read_bytes())
    files: list[tuple[Path, str]] = [(DEPLOY / "node.yaml", "node.yaml"), (DEPLOY / "docker-compose.yml", "docker-compose.yml"),
                                     (ENV, ".env")]
    files += [(ROOT / f, f) for f in INCLUDE_FILES if (ROOT / f).exists()]
    for d in INCLUDE_DIRS:
        for dirpath, dirnames, filenames in os.walk(ROOT / d):
            dirnames[:] = sorted(x for x in dirnames if x not in SKIP_DIRS)
            for name in sorted(filenames):
                p = Path(dirpath) / name
                if name in SKIP_NAMES or name.startswith(".env.") and name != ".env.example" or p.suffix in SKIP_SUFFIXES:
                    continue
                files.append((p, p.relative_to(ROOT).as_posix()))
    return files


def check(files: list[tuple[Path, str]]) -> list[str]:
    problems: list[str] = []
    names = {arc for _, arc in files}
    total = sum(p.stat().st_size for p, _ in files)
    if len(files) > MAX_FILES:
        problems.append(f"{len(files)} files (limit {MAX_FILES})")
    if total > MAX_BYTES:
        problems.append(f"{total / 1e6:.0f} MB unzipped (limit 500 MB)")
    node = yaml.safe_load((DEPLOY / "node.yaml").read_text(encoding="utf-8"))
    compose = yaml.safe_load((DEPLOY / "docker-compose.yml").read_text(encoding="utf-8"))
    ep = node.get("entrypoint") or {}
    if not node.get("key") or ep.get("type") != "http" or "path" in ep:
        problems.append("node.yaml: needs key and entrypoint {type: http, port}, and no path (application)")
    problems += check_api(node.get("api"))
    published = set()
    for svc, spec in (compose.get("services") or {}).items():
        build = spec.get("build")
        ctx = build if isinstance(build, str) else (build or {}).get("context")
        if ctx:
            ctx = ctx.strip("./")
            if f"{ctx}/Dockerfile" not in names:
                problems.append(f"{svc}: no {ctx}/Dockerfile in the zip")
        for port in spec.get("ports") or []:
            if ":" in str(port):
                problems.append(f"{svc}: port {port!r} maps a host port; list the container port only")
            published.add(int(str(port).split("/")[0]))
        for vol in spec.get("volumes") or []:
            if str(vol).startswith((".", "/")):
                problems.append(f"{svc}: folder mount {vol!r} is dropped by the platform; use a named volume")
        env_files = spec.get("env_file") or []
        for ef in [env_files] if isinstance(env_files, str) else env_files:
            if ef not in names:
                problems.append(f"{svc}: env_file {ef!r} is not in the zip")
        for k, v in (spec.get("environment") or {}).items():
            if re.search(r"://(192\.168|10|172\.(1[6-9]|2\d|3[01]))\.", str(v)):
                problems.append(f"{svc}: {k} points at a private address ({v}), which another server cannot reach")
            if k in SECRET_ENV and v:
                problems.append(f"{svc}: {k} belongs in deploy/workflowhub/.env, not in the compose file")
            if k.startswith("WFH_"):
                problems.append(f"{svc}: {k} is set by WorkflowHub itself; remove it")
    if ep.get("port") not in published:
        problems.append(f"node.yaml entrypoint.port {ep.get('port')} is not published by any service")
    if any(Path(arc).name == ".env" and arc != ".env" for arc in names):
        problems.append("a .env file other than deploy/workflowhub/.env would be uploaded")
    env = read_env()
    problems += [f".env: unexpected {k}; only {sorted(SECRET_ENV)} belong there" for k in env if k not in SECRET_ENV]
    if re.search(r"[\s'\"$]", env.get("LLM_API_KEY", "")):
        problems.append(".env: LLM_API_KEY contains a space, quote or $; write only the key after the = sign")
    if "frontend/package-lock.json" not in names:
        problems.append("frontend/package-lock.json missing (npm ci needs it)")
    return problems


SECRET_ENV = {"LLM_API_KEY"}

# The shared-API schema WorkflowHub validates (strict: unknown keys are "Extra inputs are not permitted").
# Note: unlike node inputs/outputs, API params take no item_type, so lists are declared as text.
API_KEYS = {"base_path", "endpoints"}
ENDPOINT_KEYS = {"key", "method", "path", "description", "params"}
PARAM_KEYS = {"name", "type", "required"}
PARAM_TYPES = {"text", "number", "boolean", "json"}
METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE"}


def check_api(api) -> list[str]:
    if api is None:
        return []
    out = [f"api: unknown key {k!r}" for k in api if k not in API_KEYS]
    seen = set()
    for i, ep in enumerate(api.get("endpoints") or []):
        where = f"api.endpoints.{i} ({ep.get('key')})"
        out += [f"{where}: unknown key {k!r}" for k in ep if k not in ENDPOINT_KEYS]
        if not ep.get("key") or ep["key"] in seen:
            out.append(f"{where}: missing or duplicate key")
        seen.add(ep.get("key"))
        if str(ep.get("method", "")).upper() not in METHODS:
            out.append(f"{where}: method must be one of {sorted(METHODS)}")
        if not str(ep.get("path", "")).startswith("/"):
            out.append(f"{where}: path must start with /")
        for j, p in enumerate(ep.get("params") or []):
            out += [f"{where}.params.{j}: unknown key {k!r} (allowed: {sorted(PARAM_KEYS)})" for k in p if k not in PARAM_KEYS]
            if p.get("type") not in PARAM_TYPES:
                out.append(f"{where}.params.{j}: type {p.get('type')!r} not in {sorted(PARAM_TYPES)}")
    return out


def main() -> int:
    files = collect()
    problems = check(files)
    if problems:
        print("Not building the zip:\n  - " + "\n  - ".join(problems))
        return 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path, arc in files:
            z.write(path, arc)
    total = sum(p.stat().st_size for p, _ in files)
    print(f"{OUT.relative_to(ROOT)}: {len(files)} files, {total / 1e6:.1f} MB unzipped, "
          f"{OUT.stat().st_size / 1e6:.1f} MB zipped")
    if read_env().get("LLM_API_KEY"):
        print(".env: LLM_API_KEY is set. This zip now contains your key: do not share it.")
    else:
        print(".env: LLM_API_KEY is EMPTY. Fill it in deploy/workflowhub/.env and run this again, or enter the key on "
              "the app's Settings page after the upload.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
