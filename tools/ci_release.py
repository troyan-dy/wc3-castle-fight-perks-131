"""Publish a verified main build only when the push advances VERSION."""
from __future__ import annotations

import json
import subprocess
import sys

from project_config import SemVer, git_info, load_paths, read_version
from release import create_git_tag, publish_github


def publish_push(before: str) -> None:
    paths = load_paths()
    previous = SemVer.parse(subprocess.check_output(
        ["git", "show", f"{before}:VERSION"], cwd=paths.root, text=True,
    ))
    version = read_version(paths.version_file)
    if version == previous:
        print(f"VERSION unchanged ({version}). Build only.")
        return
    if version < previous:
        raise ValueError(f"VERSION decreased from {previous} to {version}")

    publish_github(paths=paths, execute=False)
    folder = paths.dist_dir / version.tag
    manifest = json.loads((folder / "release-manifest.json").read_text("utf-8"))
    head = git_info(paths.root)
    if not head["commit"] or head["dirty"] is not False or manifest["git"] != head:
        raise ValueError("Expected a verified package from the clean release commit")

    status = create_git_tag(paths=paths)
    tag = version.tag
    subprocess.run(["git", "push", "origin", f"refs/tags/{tag}"], cwd=paths.root, check=True)
    if status == "already-tagged":
        result = subprocess.run(
            ["gh", "release", "view", tag, "--json", "isDraft,assets"],
            cwd=paths.root, text=True, capture_output=True,
        )
        if result.returncode == 0:
            existing = json.loads(result.stdout)
            if existing["isDraft"]:
                raise RuntimeError(f"Inspect the unfinished draft for {tag} before retrying")
            assets = {asset["name"]: asset["digest"] for asset in existing["assets"]}
            card = manifest["artifacts"]["main"]
            if (assets.get(card["filename"]) != "sha256:" + card["sha256"]
                    or not {"release-manifest.json", "SHA256SUMS.txt"} <= assets.keys()):
                raise RuntimeError(f"Existing release {tag} has different or incomplete assets")
            print(f"{tag} is already published and matches this map.")
            return
    publish_github(paths=paths, execute=True)


if __name__ == "__main__":
    publish_push(sys.argv[1])
