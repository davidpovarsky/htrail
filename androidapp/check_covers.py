"""Is the picture on this screenshot covered? A cover has colours only, a shown picture has its own edges. Usage: SCREENSHOT PICTURE"""
import sys

import numpy as np
from PIL import Image

screen = np.asarray(Image.open(sys.argv[1]).convert("L"), dtype=float)
picture = Image.open(sys.argv[2]).convert("L")
# The sample app shows the picture in the full width, at the top.
height = round(screen.shape[1] * picture.height / picture.width)
picture = np.asarray(picture.resize((screen.shape[1], height)), dtype=float)


def edges(a):
    a = a[height // 5:height * 4 // 5, screen.shape[1] // 4:screen.shape[1] * 3 // 4]
    return (np.abs(np.diff(a, axis=0))[:, :-1] + np.abs(np.diff(a, axis=1))[:-1]).mean()


part = max(edges(screen[top:]) for top in (0, 60, 120, 180)) / edges(picture)
print("covered" if part < .35 else "shown" if part > .65 else f"unclear {part:.2f}")
