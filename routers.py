import base64
import os
from dotenv import load_dotenv
from google import genai
from google.genai import types
from huggingface_hub import InferenceClient
from openai import OpenAI

load_dotenv(override=True)

PROVIDERS = {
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
        "default_model": "gemini-3.8-flash",
    },
    "hf": {
        "type": "hf",
        "env_keys": ("HF_TOKEN", "hugging_face", "HUGGINGFACE_API_KEY"),
        "base_url": None,
        "default_model": "Qwen/Qwen3-VL-8B-Instruct",
    },
    "openrouter": {
        "type": "openai",
        "env_keys": ("OPENROUTER_API_KEY", "openrouter_api_key"),
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "qwen/qwen2.5-vl-72b-instruct",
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
    """Look up the API key for a provider from environment variables."""
    key = normalize_provider(provider)
    env_keys = PROVIDERS[key]["env_keys"]
    for env_key in env_keys:
        value = os.getenv(env_key)
        if value:
            return value
    raise ValueError(f"API key not found for '{key}'. Expected one of: {', '.join(env_keys)}")


def get_client(provider: str):
    """Create a client instance for the requested provider."""
    key = normalize_provider(provider)
    cfg = PROVIDERS[key]
    api_key = get_api_key(key)
    provider_type = cfg["type"]
    if provider_type == "gemini":
        return genai.Client(api_key=api_key)
    if provider_type == "groq":
        from groq import Groq
        return Groq(api_key=api_key)
    if provider_type == "hf":
        return InferenceClient(token=api_key)
    kwargs = {"api_key": api_key}
    if cfg["base_url"]:
        kwargs["base_url"] = cfg["base_url"]
    return OpenAI(**kwargs)


def _strip_code_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    return text


def chat_completion(
    provider: str,
    prompt: str,
    model: str | None = None,
    image_bytes: bytes | None = None,
    mime_type: str = "image/png",
    temperature: float = 0.1,
    max_tokens: int = 4096,
    json_mode: bool = False,
    system_prompt: str | None = None,
) -> str:
    """Send a text or vision prompt to the specified provider and return the response text."""
    key = normalize_provider(provider)
    cfg = PROVIDERS[key]
    target_model = model or cfg["default_model"]
    client = get_client(key)

    if cfg["type"] == "gemini":
        contents = [prompt]
        if image_bytes is not None:
            contents.append(types.Part.from_bytes(data=image_bytes, mime_type=mime_type))
        config_kwargs = {
            "temperature": temperature,
            "max_output_tokens": max_tokens,
        }
        if system_prompt:
            config_kwargs["system_instruction"] = system_prompt
        if json_mode:
            config_kwargs["response_mime_type"] = "application/json"
        response = client.models.generate_content(
            model=target_model,
            contents=contents,
            config=types.GenerateContentConfig(**config_kwargs),
        )
        raw = response.text or ""
        return _strip_code_fences(raw) if json_mode else raw.strip()

    content = [{"type": "text", "text": prompt}]
    if image_bytes is not None:
        encoded = base64.b64encode(image_bytes).decode("utf-8")
        content.append({
            "type": "image_url",
            "image_url": {"url": f"data:{mime_type};base64,{encoded}"},
        })

    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": content})

    request_kwargs = {
        "model": target_model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if cfg["type"] == "hf":
        response = client.chat_completion(**request_kwargs)
    else:
        if json_mode and key in ("openai", "groq"):
            request_kwargs["response_format"] = {"type": "json_object"}
        response = client.chat.completions.create(**request_kwargs)

    raw = response.choices[0].message.content or ""
    return _strip_code_fences(raw) if json_mode else raw.strip()
