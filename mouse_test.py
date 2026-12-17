
# # from unittest.mock import MagicProxy
# import ctypes
# # import time

# # user32 = ctypes.WinDLL("user32",use_last_error=True)

# # user32.SetCursorPos.argtypes = [ctypes.c_int,ctypes.c_int]
# # user32.SetCursorPos.restype = ctypes.c_bool

# # user32.mouse_event.argtypes = [ctypes.c_uint,ctypes.c_uint,ctypes.c_uint,ctypes.c_uint,ctypes.c_size_t]
# # user32.mouse_event.restype = None

# # user32.keybd_event.argtypes = [ctypes.c_ubyte,ctypes.c_ubyte,ctypes.c_uint,ctypes.c_size_t]
# # user32.keybd_event.restype = None

# # def click(x,y,move_delay=1,hold_delay=1):
# #     user32.SetCursorPos(x,y)
# #     time.sleep(move_delay)
# #     user32.mouse_event(0x0002,0,0,0,0)
# #     time.sleep(hold_delay)
# #     user32.mouse_event(0x0004,0,0,0,0)

# # def press(key):
# #     user32.keybd_event(key,0,0,0)
# #     user32.keybd_event(key,0,2,0)

# def type_text(message):
#     for char in message:
#         if char == " ":
#             key = 0x20
#         else:
#             key = ord(char.upper())
#         user32.keybd_event(key,0,0,0)
#         user32.keybd_event(key,0,2,0)

# # import ctypes
# # import time
# # from ctypes import wintypes

# # user32 = ctypes.WinDLL("user32",use_last_error=True)

# # class POINT(ctypes.Structure):
# #     _fields_ = [("x",wintypes.LONG),("y",wintypes.LONG)]

# # user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
# # user32.GetCursorPos.restype = wintypes.BOOL

# # def move_slow(end_x,end_y,steps=50,delay=0.01):
# #     point = POINT()
# #     if not user32.GetCursorPos(ctypes.byref(point)):
# #         raise ctypes.WinError(ctypes.get_last_error())
# #     start_x,start_y = point.x,point.y
# #     for i in range(1,steps+1):
# #         x = round(start_x+(end_x-start_x)*i/steps)
# #         y = round(start_y+(end_y-start_y)*i/steps)
# #         user32.SetCursorPos(x,y)
# #         time.sleep(delay)


# # def scroll(notches):
# #     delta = notches * 120
# #     user32.mouse_event(0x0800,0,0,delta & 0xFFFFFFFF,0)


# # # message = "what is mcp"

# # # click(900,534)
# # move_slow(900,534)
# # time.sleep(0.5)

# # # type_text(message)

# # # time.sleep(0.5)
# # # press(0x0D)

# # # print("Message sent")

# # scroll(10)
# import ctypes
# user32.mouse_event(0x0008, 0, 0, 0, 0)
# user32.mouse_event(0x0010, 0, 0, 0, 0)

import ctypes
from ctypes import wintypes
user32 = ctypes.windll.user32
class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]
point = POINT()
user32.GetCursorPos(ctypes.byref(point))
print(point.x, point.y)