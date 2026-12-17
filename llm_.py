import json
from extract_ui import extract_ui
from routers import chat_completion

PROVIDER = "gemini"  # options: "openai", "groq", "gemini", "hf", "openrouter"
MODEL = None       # set a model string or leave None to use the provider's default

ENHANCE_SYSTEM_PROMPT = """You are a Windows UI automation data enhancer.
You receive a raw list of UI elements extracted from the active window (each with name, control_type, automation_id, coordinates, and center).
Your job is to enhance, clean up, and organize these elements into structured, human-readable categories such as:
1. Window controls
2. Main menu
3. Title bar actions
4. Activity bar
5. Explorer panel
6. Editor panel
7. Bottom panel
8. Status bar
(or other logical sections matching the active application).

Rules:
1. Preserve the exact center (x, y) coordinates from the input—never invent or alter coordinates.
2. Give each element a clear, concise name and a helpful purpose description.
3. Include panel boundaries (X/Y ranges) and any important findings (such as inaccessible editor text) when present in the extracted data.
4. Return valid JSON only with the structure:
{
    "categories": [
        {
            "section": "<category name>",
            "panel_boundaries": "<optional X/Y range or null>",
            "elements": [
                {
                    "element": "<clear name>",
                    "center": [<x>, <y>],
                    "purpose": "<clear purpose>"
                }
            ],
            "notes": ["<optional note>"]
        }
    ]
}
"""


def automation(
    provider: str = PROVIDER,
    model: str | None = MODEL,
    output_path: str = "elements.json",
):
    """Extract UI elements from extract_ui.py, enhance them via routers, and store in elements.json."""
    extracted_ui_elements: list[dict] = list(extract_ui())

    prompt = (
        f"Total extracted UI elements: {len(extracted_ui_elements)}\n"
        "Enhance and organize the following extracted UI elements into structured categories:\n"
        f"{json.dumps(extracted_ui_elements, ensure_ascii=False)}"
    )

    raw_enhanced = chat_completion(
        provider=provider,
        prompt=prompt,
        model=model,
        temperature=0.1,
        max_tokens=4096,
        json_mode=True,
        system_prompt=ENHANCE_SYSTEM_PROMPT,
    )
    enhanced_tools = json.loads(raw_enhanced)

    with open(output_path, "w", encoding="utf-8") as file:
        json.dump(enhanced_tools, file, indent=4, ensure_ascii=False)

    print(f"Enhanced {len(extracted_ui_elements)} elements and saved to {output_path}")
    return enhanced_tools


if __name__ == "__main__":
    automation()
