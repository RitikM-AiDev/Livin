from enum import Enum
class Decision(str, Enum):
    ALLOW = "allow"
    APPROVAL = "approval"
    BLOCK = "block"
ALLOWED_ACTIONS = {
    "get_screen_size",
    "get_screenshot",
    "move_cursor",
    "click",
    "left_click",
    "right_click",
    "drag",
    "type_text",
    "paste_text",
    "press_key",
    "press_keys",
    "long_press_key",
    "copy_to_clipboard",
    "serper_search"
}
APPROVAL_ACTIONS = {
    "send_email",
    "publish_post",
    "delete_file",
    "upload_file"
}
BLOCKED_ACTIONS = {
    "make_payment",
    "enter_password"
}
def validate_action(function_name, params, dimensions):
    if function_name in BLOCKED_ACTIONS:
        return Decision.BLOCK, "Restricted action"
    if function_name in APPROVAL_ACTIONS:
        return Decision.APPROVAL, "Human approval required"
    if function_name not in ALLOWED_ACTIONS:
        return Decision.BLOCK, "Unknown action"
    if not isinstance(params, dict):
        return Decision.BLOCK, "Invalid parameters"
    width = dimensions["screen_width"]
    height = dimensions["screen_height"]
    if function_name in ("click", "left_click", "right_click", "move_cursor"):
        x = params.get("x")
        y = params.get("y")
        if type(x) is not int or type(y) is not int:
            return Decision.BLOCK, "Invalid coordinates"
        if not (0 <= x < width and 0 <= y < height):
            return Decision.BLOCK, "Coordinates outside screen"
    if function_name in ("type_text", "paste_text", "copy_to_clipboard"):
        text = params.get("text")
        if not isinstance(text, str):
            return Decision.BLOCK, "Invalid text"
        if len(text) > 20000:
            return Decision.BLOCK, "Text exceeds limit"
    return Decision.ALLOW, "Action passed basic validation"