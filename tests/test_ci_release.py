import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ci_release
from project_config import load_paths


class PublishPushTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        paths = load_paths(root)
        paths.version_file.write_text("1.3.1\n")
        folder = paths.dist_dir / "v1.3.1"
        folder.mkdir(parents=True)
        head = {"commit": "a" * 40, "dirty": False, "branch": "main"}
        (folder / "release-manifest.json").write_text(json.dumps({
            "git": head, "artifacts": {"main": {"filename": "map.w3x", "sha256": "abc"}},
        }))
        self.enterContext(patch.object(ci_release, "load_paths", return_value=paths))
        self.head = self.enterContext(patch.object(ci_release, "git_info", return_value=head))
        self.commands = self.enterContext(patch.object(ci_release, "subprocess"))
        self.commands.check_output.return_value = "1.3.0\n"
        self.tag = self.enterContext(patch.object(ci_release, "create_git_tag", return_value="tagged"))
        self.publish = self.enterContext(patch.object(ci_release, "publish_github"))

    def test_same_version_does_not_push_or_publish(self):
        self.commands.check_output.return_value = "1.3.1\n"
        ci_release.publish_push("abc")
        self.tag.assert_not_called()
        self.commands.run.assert_not_called()
        self.publish.assert_not_called()

    def test_downgrade_and_dirty_build_stop_before_tag(self):
        self.commands.check_output.return_value = "1.3.2"
        with self.assertRaises(ValueError):
            ci_release.publish_push("abc")
        self.commands.check_output.return_value = "1.3.0"
        self.head.return_value = {"dirty": True, "commit": "b" * 40}
        with self.assertRaises(ValueError):
            ci_release.publish_push("abc")
        self.tag.assert_not_called()
        self.commands.run.assert_not_called()

    def test_bump_pushes_only_the_verified_tag(self):
        ci_release.publish_push("abc")
        self.assertEqual(self.commands.run.call_args.args[0], ["git", "push", "origin", "refs/tags/v1.3.1"])
        self.assertEqual([call.kwargs["execute"] for call in self.publish.call_args_list], [False, True])

    def test_replay_preserves_published_assets_and_rejects_mismatches(self):
        self.tag.return_value = "already-tagged"
        result = self.commands.run.return_value
        result.returncode = 0
        release = {"isDraft": False, "assets": [
            {"name": name, "digest": "sha256:abc"}
            for name in ("map.w3x", "release-manifest.json", "SHA256SUMS.txt")
        ]}
        result.stdout = json.dumps(release)
        ci_release.publish_push("abc")
        release["assets"][0]["digest"] = "sha256:different"
        result.stdout = json.dumps(release)
        with self.assertRaises(RuntimeError):
            ci_release.publish_push("abc")
        self.assertFalse(any(call.kwargs["execute"] for call in self.publish.call_args_list))
