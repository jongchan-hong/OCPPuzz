"""Offline checks for the sample output, data and collector settings."""

import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from dataset.scripts.descriptive_rule_result import DescriptiveRuleResult
from dataset.scripts.message_direction_result import MessageDirectionResult
from dataset.scripts.scenario_result import ScenarioResult
from ocppuzz.storage.s3 import get_s3_config
from util.collector_config import required_setting


ROOT = Path(__file__).resolve().parents[1]


class RepositoryTests(unittest.TestCase):
    def test_readme_output_with_standard_library_only(self):
        output = subprocess.check_output(
            [sys.executable, "-S", "-m", "dataset.summary"], cwd=ROOT, text=True
        )
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"```text\n{output}```", readme)

    def test_bundled_data_loads(self):
        directions = MessageDirectionResult()
        heartbeat = directions.find_by_message_name("HeartbeatRequest")
        self.assertEqual(heartbeat.callee, ["CSMS"])
        rules = DescriptiveRuleResult()
        self.assertTrue(rules.get_rule_list("PrimitiveDatatypes", "integer"))
        self.assertTrue(ScenarioResult().load())

    def test_s3_settings_hide_secrets(self):
        settings = {
            "AWS_ACCESS_KEY_ID": "example-access-key",
            "AWS_SECRET_ACCESS_KEY": "example-secret-key",
            "AWS_REGION": "us-east-2",
            "S3_BUCKET": "example-bucket",
        }
        with patch.dict(os.environ, settings, clear=True):
            config = get_s3_config()
        self.assertEqual(config.bucket_name, settings["S3_BUCKET"])
        self.assertEqual(config.region, settings["AWS_REGION"])
        self.assertNotIn(settings["AWS_ACCESS_KEY_ID"], repr(config))
        self.assertNotIn(settings["AWS_SECRET_ACCESS_KEY"], repr(config))

    def test_missing_secret_prompts_and_rejects_blank_input(self):
        with patch.dict(os.environ, clear=True), patch(
            "util.collector_config.getpass", return_value=" "
        ) as prompt:
            with self.assertRaisesRegex(SystemExit, "OPENAI_API_KEY"):
                required_setting("OPENAI_API_KEY", secret=True)
            prompt.assert_called_once()
