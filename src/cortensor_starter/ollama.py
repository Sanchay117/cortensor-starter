"""Tiny Ollama client: which models are pulled, and can they call tools."""

from __future__ import annotations

import os

import httpx

# Families that call tools reliably enough for the example agent, best first.
PREFERRED_FAMILIES = ("gemma4", "qwen3", "qwen2.5", "llama3.1", "llama3.2", "mistral")


def base_url() -> str:
    raw = os.environ.get("OLLAMA_HOST", "").strip() or "http://127.0.0.1:11434"
    if "://" not in raw:
        raw = f"http://{raw}"
    return raw.rstrip("/")


def list_models(client: httpx.Client) -> list[str]:
    """Return pulled model tags, for example ['llama3.1:8b']. Raises httpx errors."""
    response = client.get(f"{base_url()}/api/tags")
    response.raise_for_status()
    return sorted(str(item.get("name", "")) for item in response.json().get("models", []) if item.get("name"))


def capabilities(client: httpx.Client, model: str) -> list[str]:
    """Return the model's declared capabilities, for example ['completion', 'tools']."""
    response = client.post(f"{base_url()}/api/show", json={"model": model})
    response.raise_for_status()
    return [str(item) for item in response.json().get("capabilities", []) or []]


def family(tag: str) -> str:
    return tag.split(":", 1)[0].lower()


def pick_model(tags: list[str]) -> str | None:
    """Pick the best pulled model for tool calling, or None when nothing fits."""
    for wanted in PREFERRED_FAMILIES:
        matches = [tag for tag in tags if family(tag) == wanted]
        if matches:
            return sorted(matches)[0]
    return None
