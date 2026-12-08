"""Gerçek ve demo ortam ayarlarının ayrılığını sınar."""

import os
from pathlib import Path
import re
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from backend.config import load_config
from storage import get_store

ROOT = Path(__file__).resolve().parents[1]


class TestRealEnvironment(unittest.TestCase):
    def test_example_configs_keep_required_values_at_root(self):
        for filename, required in (
            ("config.example.toml", {"database_path", "verification_mode", "campus_ssids", "hash_salt", "api_key", "campus_ip_ranges", "dev_mode", "zones", "simulator_api_key"}),
            ("config.real.example.toml", {"database_path", "verification_mode", "campus_ssids", "hash_salt", "api_key", "campus_ip_ranges", "dev_mode", "zones"}),
        ):
            with self.subTest(filename=filename):
                text = (ROOT / filename).read_text(encoding="utf-8")
                table_match = re.search(r"(?m)^\s*\[[^\]]+\]", text)
                root_text = text if table_match is None else text[:table_match.start()]
                config = tomllib.loads(text)
                self.assertTrue(required.issubset(config))
                self.assertTrue(all(f"{key} =" in root_text for key in required))
                self.assertNotIn("zones", config.get("storage", {}))
                self.assertNotIn("zones", config.get("analytics", {}))
                if filename == "config.real.example.toml":
                    self.assertNotIn("simulator_api_key", config)
                    self.assertEqual(config["campus_ssids"], [])

    def test_environment_config_selects_separate_database_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = [root / "demo.db", root / "real.db"]
            configs = []
            for index, path in enumerate(paths):
                config_path = root / f"config-{index}.toml"
                config_path.write_text(
                    f'database_path = "{path.as_posix()}"\napi_key = "test-{index}"\n',
                    encoding="utf-8",
                )
                configs.append(config_path)

            load_config.cache_clear()
            with patch.dict(os.environ, {"NETNABIZ_CONFIG": str(configs[0])}):
                demo_config = load_config()
                demo_store = get_store(demo_config)
                demo_store.init_schema()
            load_config.cache_clear()
            with patch.dict(os.environ, {"NETNABIZ_CONFIG": str(configs[1])}):
                real_config = load_config()
                real_store = get_store(real_config)
                real_store.init_schema()
            load_config.cache_clear()

            self.assertNotEqual(demo_store.db_path, real_store.db_path)
            self.assertTrue(paths[0].exists())
            self.assertTrue(paths[1].exists())


if __name__ == "__main__":
    unittest.main()
