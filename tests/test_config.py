import tempfile
import unittest
from pathlib import Path

from tech_radar.config import load_app_config


class ConfigTests(unittest.TestCase):
    def test_load_app_config_reads_yaml_sections(self) -> None:
        yaml_text = """
runtime:
  db: data/custom.db
  output_dir: reports
  daily:
    lookback_hours: 48
    top_n: 5
    timeout: 30
  weekly:
    lookback_days: 14
    top_n: 9
    timeout: 45
    refresh: true
llm:
  enabled: true
  provider: minimax
  model: gpt-5
  weight: 0.5
sources:
  - id: sample
    name: Sample Source
    kind: feed
    url: https://example.com/feed.xml
    tier: primary
    category: ai
"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "config.yaml"
            path.write_text(yaml_text, encoding="utf-8")

            config = load_app_config(path)

        self.assertEqual(config.runtime.db, "data/custom.db")
        self.assertEqual(config.runtime.daily.lookback_hours, 48)
        self.assertEqual(config.runtime.weekly.lookback_days, 14)
        self.assertTrue(config.llm.enabled)
        self.assertEqual(config.llm.provider, "minimax")
        self.assertEqual(config.llm.protocol, "anthropic_messages")
        self.assertEqual(config.llm.base_url, "https://api.minimaxi.com/anthropic")
        self.assertEqual(config.llm.api_key_env, "MINIMAX_API_KEY")
        self.assertEqual(config.llm.weight, 0.5)
        self.assertEqual(len(config.sources), 1)
        self.assertEqual(config.sources[0].id, "sample")

    def test_load_app_config_allows_protocol_override(self) -> None:
        yaml_text = """
llm:
  enabled: true
  provider: custom-gateway
  protocol: openai_responses
  model: some-model
  api_key_env: CUSTOM_API_KEY
"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "config.yaml"
            path.write_text(yaml_text, encoding="utf-8")

            config = load_app_config(path)

        self.assertEqual(config.llm.provider, "custom-gateway")
        self.assertEqual(config.llm.protocol, "openai_responses")
        self.assertEqual(config.llm.base_url, "https://api.openai.com")
        self.assertEqual(config.llm.api_key_env, "CUSTOM_API_KEY")


if __name__ == "__main__":
    unittest.main()
