import base64
import os
import json
import threading
from pathlib import Path
import requests
from dotenv import load_dotenv
from google import genai

from google.genai import types
from huggingface_hub import InferenceClient
from setup_store import get_stored_api_key
load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=True)
REQUEST_TIMEOUT = 30.0
PROVIDERS = {
    "ollama": {
        "type": "ollama",
        "base_url": "http://localhost:11434/v1",
        "default_model": "qwen3:1.7b"
    },
    "openai": {
        "type": "openai",
        "env_keys": ("OPENAI_API_KEY", "openai_api_key"),
        "base_url": None,
        "default_model": "gpt-4o-mini"
    },
    "groq": {
        "type": "groq",
        "env_keys": ("GROQ_API_KEY", "groq_api_key"),
        "base_url": None,
        "default_model": "qwen/qwen3.8-27b"
    },
    "grok": {
        "type": "openai",
        "env_keys": ("XAI_API_KEY", "GROK_API_KEY", "grok_api_key"),
        "base_url": "https://api.x.ai/v1",
        "default_model": "grok-2-vision-1212"
    },
    "gemini": {
        "type": "gemini",
        "env_keys": ("GEMINI_API_KEY", "gemini_api_key", "GOOGLE_API_KEY"),
        "base_url": None,
        "default_model": "gemini-3.5-flash-lite"
    },
    "claude": {
        "type": "openai",
        "env_keys": ("ANTHROPIC_API_KEY", "CLAUDE_API_KEY", "claude_api_key"),
        "base_url": "https://api.anthropic.com/v1",
        "default_model": "claude-sonnet-4-20250514"
    },
    "hf": {
        "type": "hf",
        "env_keys": ("HF_TOKEN", "hugging_face", "HUGGINGFACE_API_KEY"),
        "base_url": None,
        "default_model": "nvidia/nemotron-3-ultra:free"
    },
    "openrouter": {
        "type": "openai",
        "env_keys": ("OPENROUTER_API_KEY", "openrouter_api_key"),
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "nvidia/nemotron-3-ultra:free"
    }
}
PROVIDER_ALIASES = {
    "huggingface": "hf",
    "hugging_face": "hf"
}
def normalize_provider(provider: str) -> str:
    key = provider.strip().lower()
    key = PROVIDER_ALIASES.get(key, key)
    if key not in PROVIDERS:
        valid = ", ".join(PROVIDERS)
        raise ValueError(f"Unsupported provider '{provider}'. Choose from: {valid}")
    return key
def get_api_key(provider: str) -> str:
    key = normalize_provider(provider)
    if key == "ollama":
        return "ollama"
    load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=True)
    env_keys = PROVIDERS[key]["env_keys"]
    for env_key in env_keys:
        value = os.getenv(env_key)
        if value and value.strip():
            return value.strip()
    stored = get_stored_api_key(key)
    if stored:
        return stored
    raise ValueError(f"API key not found for '{key}' in .env ({', '.join(env_keys)}) or .livin_data/config.json")
def get_client(provider: str):
    key = normalize_provider(provider)
    cfg = PROVIDERS[key]
    api_key = get_api_key(key)
    provider_type = cfg["type"]
    if provider_type == "gemini":
        return genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                api_version="v1beta",
                timeout=int(REQUEST_TIMEOUT * 1000)
            )
        )
    if provider_type == "groq":
        from groq import Groq
        return Groq(
            api_key=api_key,
            timeout=REQUEST_TIMEOUT,
            max_retries=0
        )
    if provider_type == "hf":
        return InferenceClient(
            token=api_key,
            timeout=REQUEST_TIMEOUT
        )
    if provider_type == "ollama":
        return None
    from openai import OpenAI
    kwargs = {
        "api_key": api_key,
        "timeout": REQUEST_TIMEOUT,
        "max_retries": 0
    }
    if cfg["base_url"]:
        kwargs["base_url"] = cfg["base_url"]
    return OpenAI(**kwargs)
def _strip_code_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    return text
def _extract_json_object(text: str) -> str:
    cleaned = _strip_code_fences(text)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        return cleaned[start:end + 1]
    return cleaned
def _validate_response(raw: str, json_mode: bool) -> str:
    raw = _strip_code_fences(raw)
    if not raw:
        raise ValueError("LLM returned an empty response")
    if json_mode:
        raw = _extract_json_object(raw)
        try:
            json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON response: {raw[:300]}") from exc
    return raw
def _call_with_timeout(fn, timeout: float = REQUEST_TIMEOUT):
    box = {"result": None, "error": None}
    def target():
        try:
            box["result"] = fn()
        except Exception as exc:
            box["error"] = exc
    t = threading.Thread(target=target, daemon=True)
    t.start()
    t.join(timeout=timeout)
    if t.is_alive():
        raise TimeoutError(f"LLM request timed out after {timeout:.0f}s")
    if box["error"] is not None:
        raise box["error"]
    return box["result"]
def _ollama_chat_http(base_url: str, payload: dict, timeout: float) -> str:
    url = f"{base_url.rstrip('/')}/chat/completions"
    resp = requests.post(url, json=payload, timeout=timeout)
    if not resp.ok:
        raise RuntimeError(f"Ollama HTTP {resp.status_code}: {resp.text[:500]}")
    data = resp.json()
    msg = (data.get("choices") or [{}])[0].get("message") or {}
    raw_out = msg.get("content") or ""
    if not raw_out.strip() and "response_format" in payload:
        retry_payload = {
            k: v for k, v in payload.items()
            if k != "response_format"
        }
        retry_payload["temperature"] = max(
            0.3, float(payload.get("temperature", 0.1))
        )
        resp = requests.post(url, json=retry_payload, timeout=timeout)
        if not resp.ok:
            raise RuntimeError(f"Ollama HTTP {resp.status_code}: {resp.text[:500]}")
        data = resp.json()
        msg = (data.get("choices") or [{}])[0].get("message") or {}
        raw_out = msg.get("content") or ""
    return raw_out
def chat_completion(
    provider,
    prompt,
    model=None,
    image_bytes=None,
    mime_type="image/png",
    temperature=0.1,
    max_tokens=4096,
    json_mode=False,
    system_prompt=None,
    timeout: float = REQUEST_TIMEOUT,
    max_retries: int = 3
):
    key = normalize_provider(provider)
    cfg = PROVIDERS[key]
    client = get_client(key)
    model = model or cfg["default_model"]
    if json_mode:
        prompt += "\nReturn ONLY valid JSON. No markdown or explanations."
    def _invoke():
        if cfg["type"] == "gemini":
            contents = [prompt]
            if image_bytes:
                contents.append(
                    types.Part.from_bytes(
                        data=image_bytes,
                        mime_type=mime_type
                    )
                )
            config = {
                "temperature": temperature,
                "max_output_tokens": max_tokens
            }
            if system_prompt:
                config["system_instruction"] = system_prompt
            if json_mode:
                config["response_mime_type"] = "application/json"
            response = client.models.generate_content(
                model=model,
                contents=contents,
                config=types.GenerateContentConfig(**config)
            )
            return response.text or ""
        content = [{"type": "text", "text": prompt}]
        if image_bytes:
            encoded = base64.b64encode(image_bytes).decode("utf-8")
            content.append({
                "type": "image_url",
                "image_url": {
                    "url": f"data:{mime_type};base64,{encoded}"
                }
            })
        messages = (
            [{"role": "system", "content": system_prompt}]
            if system_prompt else []
        ) + [{"role": "user", "content": content}]
        if key == "ollama":
            payload = {
                "model": model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "think": False
            }
            if json_mode:
                payload["response_format"] = {"type": "json_object"}
            return _ollama_chat_http(
                cfg["base_url"],
                payload,
                timeout=timeout
            )
        kwargs = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens
        }
        if json_mode and key in ("openai", "groq"):
            kwargs["response_format"] = {"type": "json_object"}
        if cfg["type"] == "hf":
            response = client.chat_completion(**kwargs)
        else:
            response = client.chat.completions.create(**kwargs)
        msg = response.choices[0].message
        return msg.content or ""
    last_exc = None
    attempts = max(1, max_retries)
    for attempt in range(1, attempts + 1):
        try:
            raw = _call_with_timeout(_invoke, timeout=timeout)
            return _validate_response(raw, json_mode)
        except Exception as exc:
            last_exc = exc
            print(f"[Router] {key}/{model} error (attempt {attempt}/{attempts}): {exc}")
    raise last_exc