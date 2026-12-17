"""Unified versioning, verification, packaging, and deployment CLI for Castle Fight: Perks 1.31."""
from __future__ import annotations

import argparse
from contextlib import nullcontext
from datetime import date, datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_map import build_map, write_build_manifest
from project_config import (
    BASE_MAP_FILENAME,
    BASE_MAP_SHA256,
    VARIANTS,
    ProjectPaths,
    SemVer,
    atomic_copy_file,
    atomic_write_text,
    file_sha256,
    git_info,
    is_prunable_map_name,
    load_paths,
    read_version,
    write_version,
)
from verify_map import verify_all


def _resolve_version(version_arg: str | None, paths: ProjectPaths) -> SemVer:
    return SemVer.parse(version_arg) if version_arg else read_version(paths.version_file)


def extract_changelog_section(changelog_text: str, version: SemVer | str) -> str:
    ver_str = str(SemVer.parse(str(version)))
    lines = changelog_text.replace("\r\n", "\n").splitlines()
    hdr_pat = re.compile(rf"^##\s+\[{re.escape(ver_str)}\](?:\s+-\s+.+)?\s*$")
    start_idx: int | None = None
    for idx, line in enumerate(lines):
        if hdr_pat.match(line):
            start_idx = idx
            break
    if start_idx is None:
        raise ValueError(f"Missing CHANGELOG section for [{ver_str}]")

    end_idx = len(lines)
    for idx in range(start_idx + 1, len(lines)):
        if lines[idx].startswith("## "):
            end_idx = idx
            break
    return "\n".join(lines[start_idx:end_idx]).strip() + "\n"


def update_download_links(root: Path, old: SemVer, new: SemVer) -> None:
    variant = VARIANTS["main"]
    previous = f"/releases/download/{old.tag}/{variant.filename(old)}"
    current = f"/releases/download/{new.tag}/{variant.filename(new)}"
    for name in ("README.md", "docs/PLAY.md", "docs/PERKS.md"):
        path = root / name
        text = path.read_text(encoding="utf-8")
        updated = text.replace(previous, current)
        updated = updated.replace(f"Скачать {old.tag} на русском", f"Скачать {new.tag} на русском")
        updated = updated.replace(f"Скачай карту {old.tag} на русском", f"Скачай карту {new.tag} на русском")
        updated = updated.replace(f"Perks Edition · {old} ·", f"Perks Edition · {new} ·")
        if updated != text:
            atomic_write_text(path, updated)


def bump_version_and_changelog(
    part_or_version: str,
    *,
    version_file: Path,
    changelog_file: Path,
    release_date: str | None = None,
    allow_empty: bool = False,
    dry_run: bool = False,
) -> tuple[SemVer, SemVer]:
    current = read_version(version_file)
    target = current.bump(part_or_version) if part_or_version in ("patch", "minor", "major") else SemVer.parse(part_or_version)
    if target <= current:
        raise ValueError(f"Target version {target} must be greater than current {current}")

    rdate = release_date or date.today().isoformat()
    orig_changelog = changelog_file.read_text(encoding="utf-8")
    text = orig_changelog.replace("\r\n", "\n")
    if re.search(rf"^##\s+\[{re.escape(str(target))}\](?:\s|$)", text, flags=re.M):
        raise ValueError(f"CHANGELOG already contains section for [{target}]")
    lines = text.splitlines()

    unrel_idx: int | None = None
    for i, line in enumerate(lines):
        if re.match(r"^##\s+\[Unreleased\]\s*$", line):
            unrel_idx = i
            break
    if unrel_idx is None:
        raise ValueError(f"Missing '## [Unreleased]' section in {changelog_file}")

    next_hdr = len(lines)
    for i in range(unrel_idx + 1, len(lines)):
        if lines[i].startswith("## "):
            next_hdr = i
            break

    body_text = "\n".join(lines[unrel_idx + 1 : next_hdr]).strip()
    if not body_text:
        if not allow_empty:
            raise ValueError("CHANGELOG [Unreleased] section is empty; add notes or pass --allow-empty")
        body_text = "### Changed\n- Maintenance release."

    new_lines = (
        lines[: unrel_idx + 1]
        + ["", f"## [{target}] - {rdate}", ""]
        + body_text.splitlines()
        + [""]
        + lines[next_hdr:]
    )
    updated_changelog = "\n".join(new_lines).rstrip() + "\n"
    if not dry_run:
        atomic_write_text(changelog_file, updated_changelog)
        try:
            write_version(target, version_file)
        except Exception:
            atomic_write_text(changelog_file, orig_changelog)
            raise
    return current, target


class _DeployLock:
    def __init__(self, lock_path: Path) -> None:
        self.lock_path = lock_path
        self.acquired = False

    def __enter__(self) -> _DeployLock:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(str(self.lock_path), os.O_CREAT | os.O_EXCL | os.O_RDWR)
        except FileExistsError as exc:
            raise RuntimeError(f"Concurrent deploy blocked by existing lockfile: {self.lock_path}") from exc
        try:
            os.write(fd, f"{os.getpid()}\n".encode("ascii"))
        finally:
            os.close(fd)
        self.acquired = True
        return self

    def __exit__(self, *_args: object) -> None:
        if self.acquired:
            self.lock_path.unlink(missing_ok=True)


def _find_prunable_files(target_dir: Path, keep_names: set[str], base_map_resolved: Path) -> list[Path]:
    if not target_dir.is_dir():
        return []
    keep_norm = {os.path.normcase(n) for n in keep_names}
    base_norm = os.path.normcase(BASE_MAP_FILENAME)
    candidates: dict[Path, Path] = {}
    for p in sorted(target_dir.iterdir()):
        if not p.is_file() or not is_prunable_map_name(p.name):
            continue
        name_norm = os.path.normcase(p.name)
        if name_norm in keep_norm or name_norm == base_norm or p.resolve() == base_map_resolved:
            continue
        candidates[p.resolve()] = p
    return list(candidates.values())


def _unique_archive_dest(archive_dir: Path, old_path: Path, old_sha: str) -> tuple[Path, bool]:
    candidate = archive_dir / old_path.name
    if not candidate.exists():
        return candidate, True
    if file_sha256(candidate) == old_sha:
        return candidate, False
    short = old_sha[:8]
    n = 1
    while True:
        suffix = f"_{short}" if n == 1 else f"_{short}_{n}"
        alt = archive_dir / f"{old_path.stem}{suffix}{old_path.suffix}"
        if not alt.exists():
            return alt, True
        if file_sha256(alt) == old_sha:
            return alt, False
        n += 1


def deploy_maps(
    *,
    version: SemVer | str | None = None,
    build_dir: Path | None = None,
    target_dir: Path | None = None,
    prune_old: bool = False,
    delete_old: bool = False,
    verify_before: bool = True,
    expected_sha256: str | None = None,
    dry_run: bool = False,
    base_map: Path | None = None,
    paths: ProjectPaths | None = None,
) -> dict:
    if delete_old and not prune_old:
        raise ValueError("--delete-old requires --prune-old")
    p = paths or load_paths(base_map=base_map)
    ver = _resolve_version(version, p)
    bdir = Path(build_dir) if build_dir else p.build_dir
    dest_dir = Path(target_dir) if target_dir else p.wc3_maps_dir
    orig_map = Path(base_map) if base_map else p.base_map
    base_resolved = orig_map.resolve()

    if verify_before and not dry_run:
        verify_all(version=ver, build_dir=bdir, base_map=orig_map, paths=p)

    lock_ctx = nullcontext() if dry_run else _DeployLock(dest_dir / ".cfperks-deploy.lock")
    with lock_ctx:
        v = VARIANTS["main"]
        src = bdir / v.filename(ver)
        if not src.is_file():
            raise FileNotFoundError(f"Missing built artifact v{ver}: {src}")
        dest = dest_dir / v.filename(ver)
        if os.path.normcase(dest.name) == os.path.normcase(BASE_MAP_FILENAME) or dest.resolve() == base_resolved:
            raise ValueError(f"Refusing to overwrite protected base map: {dest}")
        src_sha = file_sha256(src)
        if expected_sha256 is not None and src_sha != expected_sha256:
            raise ValueError(f"Local build differs from the verified package: {src}")
        if dest.is_file() and file_sha256(dest) == src_sha:
            status = "up-to-date"
        elif dry_run:
            status = "would-deploy"
        else:
            atomic_copy_file(src, dest)
            if file_sha256(dest) != src_sha:
                raise RuntimeError(f"Post-copy SHA-256 mismatch at {dest}")
            status = "deployed"
        actions = [{"variant": "main", "src": str(src), "dest": str(dest), "sha256": src_sha, "status": status}]

        pruned: list[dict[str, str]] = []
        if prune_old:
            archive_dir = dest_dir / "_archive"
            for old_path in _find_prunable_files(dest_dir, {dest.name}, base_resolved):
                if delete_old:
                    if dry_run:
                        pruned.append({"path": str(old_path), "action": "would-delete"})
                    else:
                        old_path.unlink()
                        pruned.append({"path": str(old_path), "action": "deleted"})
                else:
                    if dry_run:
                        pruned.append({"path": str(old_path), "dest": str(archive_dir / old_path.name), "action": "would-archive"})
                    else:
                        archive_dir.mkdir(parents=True, exist_ok=True)
                        old_sha = file_sha256(old_path)
                        archived_to, should_move = _unique_archive_dest(archive_dir, old_path, old_sha)
                        if should_move:
                            shutil.move(str(old_path), str(archived_to))
                        else:
                            old_path.unlink()
                        pruned.append({"path": str(old_path), "dest": str(archived_to), "action": "archived"})

        report = {
            "version": str(ver),
            "dry_run": dry_run,
            "target_dir": str(dest_dir),
            "deployed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "actions": actions,
            "pruned": pruned,
        }
        if not dry_run:
            atomic_write_text(bdir / "deploy-state.json", json.dumps(report, indent=2) + "\n")
        return report


def verify_checksums_file(sums_path: Path) -> list[tuple[str, str]]:
    if not sums_path.is_file():
        raise FileNotFoundError(f"Missing checksums file: {sums_path}")
    verified: list[tuple[str, str]] = []
    base_dir = sums_path.parent
    for raw_line in sums_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        m = re.match(r"^([0-9a-fA-F]{64})\s+\*?(.+)$", line)
        if not m:
            raise ValueError(f"Malformed checksum line in {sums_path}: {line!r}")
        expected_sha = m.group(1).lower()
        filename = m.group(2).strip()
        fpath = base_dir / filename
        if not fpath.is_file():
            raise FileNotFoundError(f"Checksum target missing: {fpath}")
        actual_sha = file_sha256(fpath)
        if actual_sha != expected_sha:
            raise ValueError(f"Checksum mismatch for {filename}: expected {expected_sha}, got {actual_sha}")
        verified.append((filename, actual_sha))
    if not verified:
        raise ValueError(f"No checksum entries found in {sums_path}")
    return verified


def package_release(
    *,
    version: SemVer | str | None = None,
    skip_build: bool = False,
    skip_verify: bool = False,
    paths: ProjectPaths | None = None,
    allow_unverified_base: bool = False,
) -> Path:
    p = paths or load_paths()
    ver = _resolve_version(version, p)
    v = VARIANTS["main"]

    if not skip_build:
        src, meta = build_map(
            "main",
            version=ver,
            out_dir=p.build_dir,
            base_map=p.base_map,
            verify_base_hash=not allow_unverified_base,
            paths=p,
        )
        write_build_manifest(p.build_dir, ver, {"main": meta}, p.base_map, p.root)
    else:
        src = p.build_dir / v.filename(ver)
        if not src.is_file():
            raise FileNotFoundError(f"Missing built artifact v{ver}: {src}")

    if not skip_verify:
        verify_all(
            version=ver,
            build_dir=p.build_dir,
            base_map=p.base_map,
            verify_base_hash=not allow_unverified_base,
            paths=p,
        )

    notes = extract_changelog_section(p.changelog_file.read_text(encoding="utf-8"), ver)
    release_dir = p.dist_dir / ver.tag
    p.dist_dir.mkdir(parents=True, exist_ok=True)
    staging_dir = Path(tempfile.mkdtemp(prefix=f".staging-{ver.tag}-", dir=str(p.dist_dir)))
    backup_dir: Path | None = None

    try:
        dst = staging_dir / src.name
        shutil.copy2(src, dst)
        sha = file_sha256(dst)
        checksum_lines = [f"{sha}  {dst.name}"]
        artifacts_meta = {
            "main": {
                "filename": dst.name,
                "size": dst.stat().st_size,
                "sha256": sha,
                "title": v.title(ver),
            }
        }
        atomic_write_text(staging_dir / "RELEASE_NOTES.md", notes)
        atomic_write_text(staging_dir / "SHA256SUMS.txt", "\n".join(checksum_lines) + "\n")
        manifest = {
            "version": str(ver),
            "tag": ver.tag,
            "built_and_verified": not (skip_build or skip_verify or allow_unverified_base),
            "packaged_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "git": git_info(p.root),
            "base_map": {
                "filename": BASE_MAP_FILENAME,
                "sha256": file_sha256(p.base_map) if p.base_map.is_file() else BASE_MAP_SHA256,
            },
            "artifacts": artifacts_meta,
        }
        atomic_write_text(staging_dir / "release-manifest.json", json.dumps(manifest, indent=2) + "\n")
        verify_checksums_file(staging_dir / "SHA256SUMS.txt")

        if release_dir.exists():
            backup_dir = Path(tempfile.mkdtemp(prefix=f".backup-{ver.tag}-", dir=str(p.dist_dir)))
            backup_dir.rmdir()
            os.replace(release_dir, backup_dir)
        os.replace(staging_dir, release_dir)
        if backup_dir is not None and backup_dir.exists():
            shutil.rmtree(backup_dir, ignore_errors=True)
    except Exception:
        if backup_dir is not None and backup_dir.exists() and not release_dir.exists():
            os.replace(backup_dir, release_dir)
        if staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)
        raise

    if p.deploy_on_package and manifest["built_and_verified"]:
        report = deploy_maps(version=str(ver), verify_before=False, expected_sha256=sha, paths=p)
        action = report["actions"][0]
        print(f"[DEPLOY] {action['status']}: {action['dest']} (sha256={sha[:12]}...)")
    return release_dir


def _run_git(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace")


def create_git_tag(version: SemVer | str | None = None, *, paths: ProjectPaths | None = None, dry_run: bool = False) -> str:
    p = paths or load_paths()
    ver = _resolve_version(version, p)
    tag = ver.tag
    status = _run_git(["status", "--porcelain"], p.root)
    if status.returncode != 0:
        raise RuntimeError(f"git status failed: {status.stderr.strip()}")
    if status.stdout.strip():
        raise RuntimeError("Working tree is dirty; commit or stash changes before tagging")
    notes = extract_changelog_section(p.changelog_file.read_text(encoding="utf-8"), ver)
    head_sha = _run_git(["rev-parse", "HEAD"], p.root)
    if head_sha.returncode != 0:
        raise RuntimeError(f"Cannot resolve HEAD: {head_sha.stderr.strip()}")
    head_commit = head_sha.stdout.strip()
    existing = _run_git(["rev-list", "-n", "1", f"refs/tags/{tag}"], p.root)
    if existing.returncode == 0 and existing.stdout.strip():
        if existing.stdout.strip() == head_commit:
            return "already-tagged"
        raise RuntimeError(f"Tag {tag} already exists elsewhere")
    if dry_run:
        return "would-tag"
    res = subprocess.run(
        ["git", "tag", "-a", tag, "-F", "-"],
        input=notes,
        cwd=str(p.root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if res.returncode != 0:
        raise RuntimeError(f"git tag failed: {res.stderr.strip()}")
    return "tagged"


def publish_github(
    version: str | None = None, *, draft: bool = False, execute: bool = False,
    paths: ProjectPaths | None = None,
) -> list[str]:
    p = paths or load_paths()
    ver = _resolve_version(version, p)
    folder = p.dist_dir / ver.tag
    archive = folder / VARIANTS["main"].filename(ver)
    sums = folder / "SHA256SUMS.txt"
    notes = folder / "RELEASE_NOTES.md"
    manifest_path = folder / "release-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    artifact = manifest["artifacts"]["main"]
    if (manifest["version"] != str(ver) or manifest["tag"] != ver.tag
            or manifest["base_map"]["sha256"] != BASE_MAP_SHA256
            or manifest.get("built_and_verified") is not True):
        raise ValueError(f"Run package for {ver.tag} with the original base map and verification enabled")
    if (artifact["filename"] != archive.name or artifact["size"] != archive.stat().st_size
            or verify_checksums_file(sums) != [(archive.name, artifact["sha256"])]):
        raise ValueError("Release files do not match the manifest")
    expected_notes = extract_changelog_section(p.changelog_file.read_text(encoding="utf-8"), ver)
    if notes.read_text(encoding="utf-8") != expected_notes:
        raise ValueError("Release notes do not match CHANGELOG.md")

    origin = _run_git(["remote", "get-url", "origin"], p.root).stdout.strip()
    match = re.fullmatch(r"(?:https://github\.com/|git@github\.com:)([\w.-]+/[\w.-]+)", origin)
    if not match:
        raise RuntimeError("Configure origin with a GitHub HTTPS or SSH URL")
    cmd = [
        "gh", "release", "create", ver.tag, str(archive), str(manifest_path), str(sums),
        "--repo", match[1].removesuffix(".git"), "--verify-tag",
        "--title", VARIANTS["main"].title(ver), "--notes-file", str(notes),
    ]
    if draft:
        cmd.append("--draft")
    if ver.prerelease:
        cmd.append("--prerelease")
    if execute:
        head = git_info(p.root)
        if not head["commit"] or head["dirty"] is not False or manifest["git"] != head:
            raise RuntimeError("Package from a clean checkout of the release commit before publishing")
        ref = f"refs/tags/{ver.tag}"
        local = _run_git(["rev-list", "-n", "1", ref], p.root)
        remote = _run_git(["ls-remote", "--tags", "origin", ref, ref + "^{}"], p.root)
        refs = {name: sha for sha, name in (line.split() for line in remote.stdout.splitlines())}
        if (local.returncode or remote.returncode or local.stdout.strip() != head["commit"]
                or refs.get(ref + "^{}", refs.get(ref)) != head["commit"]):
            raise RuntimeError(f"Local and pushed tag {ver.tag} must both point at HEAD")
        subprocess.run(cmd, cwd=p.root, check=True)
    return cmd


def print_status(paths: ProjectPaths | None = None) -> None:
    p = paths or load_paths()
    ver = read_version(p.version_file)
    gi = git_info(p.root)
    base_ok = p.base_map.is_file() and file_sha256(p.base_map) == BASE_MAP_SHA256
    v = VARIANTS["main"]
    built = p.build_dir / v.filename(ver)
    deployed = p.wc3_maps_dir / v.filename(ver)
    print(f"Castle Fight: Perks 1.31 v{ver} (tag {ver.tag})")
    print(f"  Git      : branch={gi['branch']} commit={gi['commit']} dirty={gi['dirty']}")
    print(f"  Base map : {p.base_map} ({'OK' if base_ok else 'MISSING/MISMATCH'})")
    print(f"  WC3 1.31 : {p.wc3_exe} ({'OK' if p.wc3_exe.is_file() else 'MISSING'})")
    print(f"  Built    : {built.name} ({file_sha256(built)[:12] + '...' if built.is_file() else 'missing'})")
    print(f"  Deployed : {deployed} ({file_sha256(deployed)[:12] + '...' if deployed.is_file() else 'not deployed'})")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Release pipeline for Castle Fight: Perks 1.31")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="Show version, git, build, and deploy state")

    p_build = sub.add_parser("build", help="Build .w3x artifact")
    p_build.add_argument("--version", default=None)
    p_build.add_argument("--out-dir", type=Path, default=None)
    p_build.add_argument("--base-map", type=Path, default=None)
    p_build.add_argument("--allow-unverified-base", action="store_true")

    p_verify = sub.add_parser("verify", help="Verify built .w3x artifact")
    p_verify.add_argument("--version", default=None)
    p_verify.add_argument("--build-dir", type=Path, default=None)
    p_verify.add_argument("--base-map", type=Path, default=None)
    p_verify.add_argument("--allow-unverified-base", action="store_true")

    p_deploy = sub.add_parser("deploy", help="Deploy verified map to WC3 Maps\\Download")
    p_deploy.add_argument("--version", default=None)
    p_deploy.add_argument("--build-dir", type=Path, default=None)
    p_deploy.add_argument("--target-dir", type=Path, default=None)
    p_deploy.add_argument("--prune-old", action="store_true")
    p_deploy.add_argument("--delete-old", action="store_true")
    p_deploy.add_argument("--no-verify", action="store_true")
    p_deploy.add_argument("--dry-run", action="store_true")

    p_pkg = sub.add_parser("package", help="Create dist/vX.Y.Z release bundle")
    p_pkg.add_argument("--version", default=None)
    p_pkg.add_argument("--skip-build", action="store_true")
    p_pkg.add_argument("--skip-verify", action="store_true")
    p_pkg.add_argument("--allow-unverified-base", action="store_true")

    p_bump = sub.add_parser("bump", help="Bump VERSION and promote CHANGELOG [Unreleased]")
    p_bump.add_argument("target", help="patch, minor, major, or X.Y.Z")
    p_bump.add_argument("--date", default=None)
    p_bump.add_argument("--allow-empty", action="store_true")
    p_bump.add_argument("--dry-run", action="store_true")

    p_tag = sub.add_parser("tag", help="Create annotated git tag vX.Y.Z")
    p_tag.add_argument("--version", default=None)
    p_tag.add_argument("--dry-run", action="store_true")

    p_publish = sub.add_parser("publish-github", help="Check the package and preview a GitHub release")
    p_publish.add_argument("--version")
    p_publish.add_argument("--draft", action="store_true")
    p_publish.add_argument("--execute", action="store_true", help="Publish after checking the pushed tag")

    args = ap.parse_args(argv)
    p = load_paths()

    if args.cmd == "status":
        print_status(p)
        return 0
    if args.cmd == "build":
        ver = _resolve_version(args.version, p)
        out_dir = args.out_dir or p.build_dir
        out_map, meta = build_map(
            "main",
            version=ver,
            out_dir=out_dir,
            base_map=args.base_map,
            verify_base_hash=not args.allow_unverified_base,
            paths=p,
        )
        write_build_manifest(out_dir, ver, {"main": meta}, args.base_map or p.base_map, p.root)
        print(f"[BUILD] {out_map} ({meta['size']:,} B, sha256={meta['sha256'][:12]}..., mdx_downgraded={meta['mdx_downgraded']})")
        return 0
    if args.cmd == "verify":
        verify_all(
            version=args.version,
            build_dir=args.build_dir,
            base_map=args.base_map,
            verify_base_hash=not args.allow_unverified_base,
            paths=p,
        )
        return 0
    if args.cmd == "deploy":
        report = deploy_maps(
            version=args.version,
            build_dir=args.build_dir,
            target_dir=args.target_dir,
            prune_old=args.prune_old,
            delete_old=args.delete_old,
            verify_before=not args.no_verify,
            dry_run=args.dry_run,
            paths=p,
        )
        for act in report["actions"]:
            print(f"[DEPLOY] {act['status']}: {act['dest']} (sha256={act['sha256'][:12]}...)")
        for pr in report["pruned"]:
            print(f"[PRUNE] {pr['action']}: {pr['path']}")
        return 0
    if args.cmd == "package":
        rdir = package_release(
            version=args.version,
            skip_build=args.skip_build,
            skip_verify=args.skip_verify,
            allow_unverified_base=args.allow_unverified_base,
            paths=p,
        )
        print(f"[PACKAGE] {rdir}")
        return 0
    if args.cmd == "bump":
        old, new = bump_version_and_changelog(
            args.target,
            version_file=p.version_file,
            changelog_file=p.changelog_file,
            release_date=args.date,
            allow_empty=args.allow_empty,
            dry_run=args.dry_run,
        )
        if not args.dry_run:
            update_download_links(p.root, old, new)
        print(f"[BUMP] {old} -> {new}{' (dry-run)' if args.dry_run else ''}")
        return 0
    if args.cmd == "tag":
        status = create_git_tag(version=args.version, paths=p, dry_run=args.dry_run)
        print(f"[TAG] {status}")
        return 0
    if args.cmd == "publish-github":
        cmd = publish_github(args.version, draft=args.draft, execute=args.execute, paths=p)
        if not args.execute:
            print("[PREVIEW]", subprocess.list2cmdline(cmd))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
