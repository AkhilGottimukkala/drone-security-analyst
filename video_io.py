"""Read ANY video (or a folder of image frames) and yield (t_seconds, PIL image) samples, grouped into windows."""
import os
import numpy as np
from PIL import Image

IMG_EXT = (".jpg", ".jpeg", ".png", ".bmp")

def sample_frames(path, every_s=2.0, folder_fps=10.0):
    """Yield (t_seconds, PIL.Image) every `every_s` seconds. `path` = video file or folder of frames (e.g. a VisDrone sequence)."""
    if os.path.isdir(path):
        files = sorted(f for f in os.listdir(path) if f.lower().endswith(IMG_EXT))
        step = max(1, int(round(every_s * folder_fps)))
        for i in range(0, len(files), step):
            yield i / folder_fps, Image.open(os.path.join(path, files[i])).convert("RGB")
        return
    import cv2
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        raise FileNotFoundError(f"cannot open video: {path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    step = max(1, int(round(every_s * fps)))
    i = 0
    while True:
        ok, bgr = cap.read()
        if not ok:
            break
        if i % step == 0:
            yield i / fps, Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        i += 1
    cap.release()

def iter_windows(frames, size=6):
    """Group the sampled frames into consecutive windows of `size` frames."""
    buf = []
    for item in frames:
        buf.append(item)
        if len(buf) == size:
            yield buf
            buf = []
    if len(buf) >= 2:
        yield buf

def motion_score(images):
    """Cheap, model-free change detector: mean absolute pixel difference between consecutive frames (0-255)."""
    small = [np.asarray(im.convert("L").resize((64, 64)), dtype=np.float32) for im in images]
    if len(small) < 2:
        return 0.0
    return float(np.mean([np.abs(a - b).mean() for a, b in zip(small, small[1:])]))
