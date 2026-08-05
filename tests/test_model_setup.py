import json
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

import check_environment
from src.config import COHORT, MODEL_CONFIG, POLICY_VERSION
from src.llm_client import ModelNotInstalledError, OllamaUnavailableError, chat, ensure_model_available, list_models


ROOT = Path(__file__).resolve().parents[1]


class ModelSetupTests(unittest.TestCase):
    def test_required_model_configuration(self):
        self.assertEqual("K4", COHORT)
        self.assertEqual("EC_POLICY_V2", POLICY_VERSION)
        self.assertEqual({"provider": "ollama", "name": "qwen2.5:7b", "family": "Qwen2.5-7B-Instruct", "parameter_size": "7B", "temperature": 0}, MODEL_CONFIG)

    def test_metadata_is_parseable_and_matches_source(self):
        metadata = json.loads((ROOT / "logging" / "metadata.json").read_text(encoding="utf-8"))
        self.assertTrue(check_environment.metadata_matches_source(metadata))

    @patch("src.llm_client.urlopen", side_effect=URLError("connection refused"))
    def test_ollama_not_running_is_clear_error(self, _urlopen):
        with self.assertRaises(OllamaUnavailableError):
            list_models()

    @patch("src.llm_client.list_models", return_value=[])
    def test_missing_model_raises_without_pulling_or_fallback(self, _list_models):
        with self.assertRaises(ModelNotInstalledError):
            ensure_model_available()

    @patch("src.llm_client.ensure_model_available")
    @patch("src.llm_client._request_json", return_value={"message": {"role": "assistant", "content": "ok"}})
    def test_chat_uses_only_configured_model(self, request_json, _ensure):
        chat([{"role": "user", "content": "hello"}])
        payload = request_json.call_args.kwargs["payload"]
        self.assertEqual("qwen2.5:7b", payload["model"])
        self.assertEqual(0, payload["options"]["temperature"])
        self.assertNotIn("fallback_model", payload)


if __name__ == "__main__":
    unittest.main()
