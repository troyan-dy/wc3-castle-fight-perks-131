"""Behavior tests for SemVer, changelog bumping, packaging, and idempotent deployment."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from project_config import (  # noqa: E402
    BASE_MAP_FILENAME,
    VARIANTS,
    SemVer,
    is_prunable_map_name,
    load_paths,
    write_version,
)
from release import (  # noqa: E402
    bump_version_and_changelog,
    deploy_maps,
    extract_changelog_section,
    package_release,
    verify_checksums_file,
)


class TestSemVerAndVariants(unittest.TestCase):
    def test_parse_bump_and_ordering(self) -> None:
        v = SemVer.parse("v1.2.3")
        self.assertEqual(str(v), "1.2.3")
        self.assertEqual(v.tag, "v1.2.3")
        self.assertEqual(str(v.bump("patch")), "1.2.4")
        self.assertEqual(str(v.bump("minor")), "1.3.0")
        self.assertEqual(str(v.bump("major")), "2.0.0")
        self.assertLess(SemVer.parse("1.0.0-rc.1"), SemVer.parse("1.0.0"))
        self.assertLess(SemVer.parse("1.2.9"), SemVer.parse("1.10.0"))

    def test_invalid_semver_rejected(self) -> None:
        for bad in ("", "1.2", "01.0.0", "1.2.3.4", "latest"):
            with self.assertRaises(ValueError):
                SemVer.parse(bad)

    def test_variant_filename_and_pruning_filter(self) -> None:
        ver = SemVer.parse("1.0.0")
        v = VARIANTS["main"]
        self.assertEqual(v.filename(ver), "CastleFight_Perks_131_v1.0.0.w3x")
        self.assertEqual(v.title(ver), "Castle Fight: Perks 1.31 v1.0.0")
        self.assertTrue(is_prunable_map_name("CastleFight_Perks_131_v1.0.0.w3x"))
        self.assertFalse(is_prunable_map_name(BASE_MAP_FILENAME))
        self.assertFalse(is_prunable_map_name("OtherMap.w3x"))


class TestChangelogAndBump(unittest.TestCase):
    def test_bump_promotes_unreleased(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vf = root / "VERSION"
            cf = root / "CHANGELOG.md"
            write_version("1.0.0", vf)
            cf.write_text(
                "# Changelog\n\n## [Unreleased]\n\n### Added\n- 1.31.1 DDS support.\n\n## [1.0.0] - 2026-12-10\n\n- Initial.\n",
                encoding="utf-8",
            )
            old_v, new_v = bump_version_and_changelog(
                "minor",
                version_file=vf,
                changelog_file=cf,
                release_date="2026-12-11",
            )
            self.assertEqual((str(old_v), str(new_v)), ("1.0.0", "1.1.0"))
            self.assertEqual(vf.read_text(encoding="utf-8").strip(), "1.1.0")
            section = extract_changelog_section(cf.read_text(encoding="utf-8"), "1.1.0")
            self.assertIn("## [1.1.0] - 2026-12-11", section)
            self.assertIn("- 1.31.1 DDS support.", section)

            with self.assertRaises(ValueError):
                bump_version_and_changelog("patch", version_file=vf, changelog_file=cf)


class TestDeployAndPackage(unittest.TestCase):
    def _make_fake_repo(self, root: Path, ver: str = "1.0.0"):
        (root / "VERSION").write_text(f"{ver}\n", encoding="utf-8")
        (root / "CHANGELOG.md").write_text(
            f"# Changelog\n\n## [Unreleased]\n\n## [{ver}] - 2026-12-10\n\n### Added\n- Initial 1.31.1 port.\n",
            encoding="utf-8",
        )
        bdir = root / "build"
        bdir.mkdir(parents=True, exist_ok=True)
        (bdir / VARIANTS["main"].filename(ver)).write_bytes(f"fake-w3x-{ver}".encode("utf-8"))
        base_map = root / "wc3" / BASE_MAP_FILENAME
        base_map.parent.mkdir(parents=True, exist_ok=True)
        base_map.write_bytes(b"original-base-map")
        return load_paths(root=root, base_map=base_map, wc3_maps_dir=base_map.parent)

    def test_deploy_idempotent_and_prune(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = self._make_fake_repo(root, "1.0.0")
            old_release = p.wc3_maps_dir / "CastleFight_Perks_131_v0.9.0.w3x"
            old_release.write_bytes(b"old-release")
            unrelated = p.wc3_maps_dir / "Unrelated.w3x"
            unrelated.write_bytes(b"keep-me")

            dry = deploy_maps(verify_before=False, prune_old=True, dry_run=True, paths=p)
            self.assertEqual(dry["actions"][0]["status"], "would-deploy")
            self.assertEqual(len(dry["pruned"]), 1)

            rep1 = deploy_maps(verify_before=False, prune_old=True, paths=p)
            self.assertEqual(rep1["actions"][0]["status"], "deployed")
            self.assertFalse(old_release.exists())
            self.assertTrue((p.wc3_maps_dir / "_archive" / old_release.name).is_file())
            self.assertTrue(unrelated.is_file())
            self.assertTrue(p.base_map.is_file())

            rep2 = deploy_maps(verify_before=False, prune_old=True, paths=p)
            self.assertEqual(rep2["actions"][0]["status"], "up-to-date")

    def test_package_creates_checksums_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = self._make_fake_repo(root, "1.0.0")
            rdir = package_release(skip_build=True, skip_verify=True, paths=p)
            self.assertTrue((rdir / "RELEASE_NOTES.md").is_file())
            self.assertTrue((rdir / "SHA256SUMS.txt").is_file())
            verified = verify_checksums_file(rdir / "SHA256SUMS.txt")
            self.assertEqual(len(verified), 1)
            manifest = json.loads((rdir / "release-manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["version"], "1.0.0")


if __name__ == "__main__":
    unittest.main()
