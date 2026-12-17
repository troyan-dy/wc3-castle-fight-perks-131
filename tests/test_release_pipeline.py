"""Behavior tests for SemVer, changelog bumping, packaging, and idempotent deployment."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from project_config import (  # noqa: E402
    BASE_MAP_FILENAME,
    file_sha256,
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
    publish_github,
    update_download_links,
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
        self.assertEqual(v.title(ver), "Castle Fight: Perks 1.31 RU v1.0.0")
        self.assertTrue(is_prunable_map_name("CastleFight_Perks_131_v1.0.0.w3x"))
        self.assertFalse(is_prunable_map_name(BASE_MAP_FILENAME))
        self.assertFalse(is_prunable_map_name("OtherMap.w3x"))


class TestChangelogAndBump(unittest.TestCase):
    def test_bump_updates_current_map_links_and_keeps_english_download(self) -> None:
        import shutil

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs").mkdir()
            for name in ("README.md", "docs/PLAY.md", "docs/PERKS.md"):
                shutil.copyfile(ROOT / name, root / name)
            old = SemVer.parse((ROOT / "VERSION").read_text())
            new = old.bump("patch")
            update_download_links(root, old, new)
            for name in ("README.md", "docs/PLAY.md"):
                text = (root / name).read_text(encoding="utf-8")
                self.assertIn(f"/releases/download/{new.tag}/{VARIANTS['main'].filename(new)}", text)
                self.assertNotIn(VARIANTS["main"].filename(old), text)
            self.assertIn("v1.1.7.w3x", (root / "README.md").read_text(encoding="utf-8"))
            self.assertIn(f"Perks Edition · {new} ·", (root / "docs/PERKS.md").read_text(encoding="utf-8"))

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
            with self.assertRaisesRegex(ValueError, "verification enabled"):
                publish_github(paths=p)

    def test_local_package_installs_verified_map_and_keeps_replays(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = self._make_fake_repo(root, "1.6.2")
            maps = root / "Maps" / "Download"
            maps.mkdir(parents=True)
            older = maps / VARIANTS["main"].filename("1.6.1")
            older.write_bytes(b"replay")
            target = VARIANTS["main"].filename("1.6.2")
            (root / ".cfperks.local.json").write_text(json.dumps({
                "wc3_maps_dir": str(maps), "deploy_on_package": True,
            }), encoding="utf-8")
            p = load_paths(root, base_map=p.base_map)
            with (patch("release.build_map", return_value=(p.build_dir / target, {})),
                  patch("release.verify_all") as verify):
                for flag in ("skip_build", "skip_verify", "allow_unverified_base"):
                    package_release(paths=p, **{flag: True})
                    self.assertFalse((maps / target).exists())
                verify.side_effect = ValueError("invalid map")
                with self.assertRaisesRegex(ValueError, "invalid map"):
                    package_release(paths=p)
                self.assertFalse((maps / target).exists())
                verify.side_effect = None
                folder = package_release(paths=p)
            self.assertEqual((maps / target).read_bytes(), (folder / target).read_bytes())
            self.assertEqual(older.read_bytes(), b"replay")

    def test_fresh_checkout_does_not_install_on_package(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = self._make_fake_repo(Path(tmp))
            target = VARIANTS["main"].filename("1.0.0")
            with (patch("release.build_map", return_value=(p.build_dir / target, {})),
                  patch("release.verify_all")):
                package_release(paths=p)
            self.assertFalse((p.wc3_maps_dir / target).exists())

    def test_publish_checks_artifacts_and_pushed_tag_before_upload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = self._make_fake_repo(Path(tmp))
            sha = "a" * 40
            git = {"branch": "main", "commit": sha, "dirty": False}
            target = VARIANTS["main"].filename("1.0.0")
            with (patch("release.git_info", return_value=git),
                  patch("release.build_map", return_value=(p.build_dir / target, {})),
                  patch("release.verify_all"),
                  patch("release.BASE_MAP_SHA256", file_sha256(p.base_map)),
                  patch("release._run_git") as run_git,
                  patch("release.subprocess.run") as upload):
                folder = package_release(paths=p)
                origin = Mock(stdout="git@github.com:example/maps.git\n")
                tag = Mock(returncode=0, stdout=sha + "\n")
                remote = Mock(returncode=0, stdout=f"{sha}\trefs/tags/v1.0.0^{{}}\n")
                run_git.side_effect = [origin, origin, tag, Mock(stdout="", returncode=0), origin, tag, remote]
                cmd = publish_github(paths=p)
                self.assertEqual(cmd[:4], ["gh", "release", "create", "v1.0.0"])
                self.assertIn("example/maps", cmd)
                self.assertIn("--verify-tag", cmd)
                self.assertEqual([Path(arg).name for arg in cmd[4:7]], [target, "release-manifest.json", "SHA256SUMS.txt"])
                with self.assertRaisesRegex(RuntimeError, "pushed tag"):
                    publish_github(paths=p, execute=True)
                upload.assert_not_called()
                publish_github(paths=p, execute=True)
                upload.assert_called_once_with(cmd, cwd=p.root, check=True)
                (folder / target).write_bytes(b"tampered")
                with self.assertRaises(ValueError):
                    publish_github(paths=p, execute=True)
                upload.assert_called_once()


if __name__ == "__main__":
    unittest.main()
