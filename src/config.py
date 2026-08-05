"""Central, immutable configuration for the K4 submission."""

COHORT = "K4"
POLICY_VERSION = "EC_POLICY_V2"

MODEL_CONFIG = {
    "provider": "ollama",
    "name": "qwen2.5:7b",
    "family": "Qwen2.5-7B-Instruct",
    "parameter_size": "7B",
    "temperature": 0,
}

OLLAMA_BASE_URL = "http://127.0.0.1:11434"
OLLAMA_TIMEOUT_SECONDS = 60
