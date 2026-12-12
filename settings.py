"""Local configuration shared by the CLI and optional launcher."""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

BASE = Path(__file__).resolve().parent


def read_json(path):
    with Path(path).open(encoding="utf-8-sig") as file:
        return json.load(file)


def load_config():
    path = BASE / "config.json"
    if not path.exists():
        raise ValueError("Copy config.example.json to config.json and set your model names.")
    config = read_json(path)
    for key in ("lm_url", "comfy_url"):
        config[key] = config[key].rstrip("/")
        url = urlsplit(config[key])
        if url.scheme != "http" or url.hostname not in ("localhost", "127.0.0.1", "::1") or url.path or url.username or url.password or url.query or url.fragment:
            raise ValueError(f"{key} must be a local HTTP base URL without a path.")
    if not config.get("lm_model") or not config.get("checkpoint"):
        raise ValueError("Set lm_model and checkpoint in config.json.")
    return config


def lm_headers():
    token = os.environ.get("LM_API_TOKEN")
    return {"Authorization": f"Bearer {token}"} if token else {}


def load_registry():
    path = BASE / "lora_registry.json"
    return read_json(path if path.exists() else BASE / "lora_registry.example.json")


def check_response(response):
    if not response.ok:
        raise RuntimeError(f"HTTP {response.status_code}: {response.text[:1500]}")
    return response
