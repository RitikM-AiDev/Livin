import base64
import os
from dotenv import load_dotenv
from google import genai
from google.genai import types
from huggingface_hub import InferenceClient
from openai import OpenAI
from setup_store import get_stored_api_key

load_dotenv(override=True)

PROVIDERS = {
    "ollama": {
        "type": "ollama",
        "base_url": "http://localhost:11434/v1",
        "default_model": "qwen3.5:4b",
    },
    "openai": {
        "type": "openai",
        "env_keys": ("OPENAI_API_KEY", "openai_api_key"),
        "base_url": None,
        "default_model": "gpt-4o-mini",
    },
    "groq": {
        "type": "groq",
        "env_keys": ("GROQ_API_KEY", "groq_api_key"),
        "base_url": None,
        "default_model": "qwen/qwen3.8-27b",
    },
    "gemini": {
        "type": "gemini",
        "env_keys": ("GEMINI_API_KEY", "gemini_api_key", "GOOGLE_API_KEY"),
        "base_url": None,
        "default_model": "gemini-3.1-flash-lite"
    },
    "hf": {
        "type": "hf",
        "env_keys": ("HF_TOKEN", "hugging_face", "HUGGINGFACE_API_KEY"),
        "base_url": None,
        "default_model": "nvidia/nemotron-3-ultra:free",
    },
    "openrouter": {
        "type": "openai",
        "env_keys": ("OPENROUTER_API_KEY", "openrouter_api_key"),
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "nvidia/nemotron-3-ultra:free",
    },
}


PROVIDER_ALIASES = {
    "huggingface": "hf",
    "hugging_face": "hf",
}


def normalize_provider(provider: str) -> str:
    """Resolve aliases and validate a provider name."""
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
    stored = get_stored_api_key(key)
    if stored:
        return stored
    env_keys = PROVIDERS[key]["env_keys"]
    for env_key in env_keys:
        value = os.getenv(env_key)
        if value:
            return value
    raise ValueError(f"API key not found for '{key}' in .livin_data/config.json or environment ({', '.join(env_keys)})")
def get_client(provider: str):
    key = normalize_provider(provider)
    cfg = PROVIDERS[key]
    api_key = get_api_key(key)
    provider_type = cfg["type"]
    if provider_type == "gemini":
        return genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=60000))
    if provider_type == "groq":
        from groq import Groq
        return Groq(api_key=api_key, timeout=60.0)
    if provider_type == "hf":
        return InferenceClient(token=api_key, timeout=60.0)
    kwargs = {"api_key": api_key, "timeout": 60.0}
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
    if start != -1 and end != -1 and end > start:
        return cleaned[start:end + 1]
    return cleaned



def chat_completion(provider, prompt, model=None, image_bytes=None, mime_type="image/png", temperature=0.1, max_tokens=4096, json_mode=False, system_prompt=None):
    key = normalize_provider(provider)
    cfg = PROVIDERS[key]
    client = get_client(key)
    model = model or cfg["default_model"]
    if json_mode:
        prompt += "\nReturn ONLY valid JSON. No markdown or explanations."
    if cfg["type"] == "gemini":
        contents = [prompt]
        if image_bytes:
            contents.append(types.Part.from_bytes(data=image_bytes, mime_type=mime_type))
        config = {"temperature": temperature, "max_output_tokens": max_tokens}
        if system_prompt:
            config["system_instruction"] = system_prompt
        if json_mode:
            config["response_mime_type"] = "application/json"
        response = client.models.generate_content(model=model, contents=contents, config=types.GenerateContentConfig(**config))
        raw = response.text or ""
    else:
        content = [{"type": "text", "text": prompt}]
        if image_bytes:
            encoded = base64.b64encode(image_bytes).decode("utf-8")
            content.append({"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{encoded}"}})
        messages = ([{"role": "system", "content": system_prompt}] if system_prompt else []) + [{"role": "user", "content": content}]
        kwargs = {"model": model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
        if key == "ollama":
            kwargs["extra_body"] = {"think": False}
        if json_mode and key in ("openai", "groq", "ollama"):
            kwargs["response_format"] = {"type": "json_object"}
        response = client.chat_completion(**kwargs) if cfg["type"] == "hf" else client.chat.completions.create(**kwargs)
        msg = response.choices[0].message
        raw = msg.content or getattr(msg, "reasoning", None) or getattr(msg, "reasoning_content", None) or ""
        if not raw.strip() and key == "ollama":
            kwargs.pop("response_format", None)
            kwargs["temperature"] = max(0.3, temperature)
            response = client.chat.completions.create(**kwargs)
            msg = response.choices[0].message
            raw = msg.content or getattr(msg, "reasoning", None) or getattr(msg, "reasoning_content", None) or ""
    raw = _strip_code_fences(raw)
    if json_mode and "{" in raw and "}" in raw:
        raw = raw[raw.find("{"):raw.rfind("}") + 1]
    if not raw:
        raise ValueError(f"{model} returned an empty response")
    return raw
