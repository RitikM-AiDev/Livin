from PIL import Image
image = Image.open("current_screen.png")
width, height = image.size
print("Width:", width)
print("Height:", height)