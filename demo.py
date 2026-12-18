import pyautogui
def get_mouse_position():
    return pyautogui.position()
import time
time.sleep(4)
print(get_mouse_position())

