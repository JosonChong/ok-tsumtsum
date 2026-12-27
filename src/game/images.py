"""The script's image functions (images are handed to the script as integer handles)."""
import base64
import os
import threading

import cv2
import numpy as np


class ImageStore:
    def __init__(self):
        self._images = {}
        self._next = 1
        self._lock = threading.Lock()

    def add(self, image) -> int:
        with self._lock:
            handle = self._next
            self._next += 1
            self._images[handle] = image
        return handle

    def get(self, handle):
        try:
            return self._images[int(handle)]
        except KeyError:
            raise ValueError(f'unknown or released image {handle}') from None

    def release(self, handle):
        self._images.pop(int(handle), None)

    def clear(self):
        self._images.clear()

    def __len__(self):
        return len(self._images)

    def clone(self, handle):
        return self.add(self.get(handle).copy())

    def size(self, handle):
        height, width = self.get(handle).shape[:2]
        return width, height

    def color(self, handle, x, y) -> int:
        """Pixel packed as 0xRRGGBB. Positions outside the image use the nearest edge pixel."""
        image = self.get(handle)
        height, width = image.shape[:2]
        x = min(max(int(x), 0), width - 1)
        y = min(max(int(y), 0), height - 1)
        pixel = image[y, x]
        if image.ndim == 2:
            b = g = r = int(pixel)
        else:
            b, g, r = int(pixel[0]), int(pixel[1]), int(pixel[2])
        return r << 16 | g << 8 | b

    def gray(self, handle):
        return self.add(cv2.cvtColor(self.get(handle), cv2.COLOR_BGR2GRAY))

    def smooth(self, handle, kind, size):
        """cvSmooth, in place. 0 blur without scaling, 1 blur, 2 gaussian, 3 median, 4 bilateral."""
        image, kind, size = self.get(handle), int(kind), int(size)
        if kind in (0, 1):
            out = cv2.boxFilter(image, -1, (size, size), normalize=kind == 1, borderType=cv2.BORDER_REPLICATE)
        elif kind == 2:
            out = cv2.GaussianBlur(image, (size | 1, size | 1), 0, borderType=cv2.BORDER_REPLICATE)
        elif kind == 3:
            out = cv2.medianBlur(image, size | 1)
        elif kind == 4:
            out = cv2.bilateralFilter(image, size, 0, 0)
        else:
            raise ValueError(f'unknown smooth type {kind}')
        self._images[int(handle)] = out

    def convert_color(self, handle, code):
        self._images[int(handle)] = cv2.cvtColor(self.get(handle), int(code))

    def out_range(self, handle, min_b, min_g, min_r, _min_a, max_b, max_g, max_r, _max_a):
        """A copy with every pixel inside the colour range blacked out."""
        image = self.get(handle).copy()
        image[cv2.inRange(image, (min_b, min_g, min_r), (max_b, max_g, max_r)) > 0] = 0
        return self.add(image)

    def hough_circles(self, handle, method, dp, min_dist, p1, p2, min_r, max_r):
        found = cv2.HoughCircles(self.get(handle), int(method), dp, min_dist, param1=p1, param2=p2,
                                 minRadius=int(min_r), maxRadius=int(max_r))
        if found is None:
            return []
        return [{'x': int(round(float(x))), 'y': int(round(float(y))), 'r': int(round(float(r)))}
                for x, y, r in np.asarray(found).reshape(-1, 3)]

    def crop(self, handle, x, y, width, height):
        image = self.get(handle)
        full_h, full_w = image.shape[:2]
        x, y = max(int(x), 0), max(int(y), 0)
        right, bottom = min(x + int(width), full_w), min(y + int(height), full_h)
        if right <= x or bottom <= y:
            raise ValueError(f'crop {x},{y} {width}x{height} is outside the {full_w}x{full_h} image')
        return self.add(image[y:bottom, x:right].copy())

    def identity_score(self, first, second) -> float:
        """1.0 for identical images, lower the more they differ."""
        a, b = self.get(first), self.get(second)
        if a.shape != b.shape:
            return 0.0
        # The original doesn't document its formula. 1 - RMS difference behaves like the documented
        # examples (unrelated screens ~0.6, same picture > 0.98).
        diff = a.astype(np.float32) - b.astype(np.float32)
        return float(1 - np.sqrt(np.mean(diff * diff)) / 255)

    def draw_circle(self, handle, x, y, radius, r, g, b):
        cv2.circle(self.get(handle), (int(x), int(y)), int(radius), (int(b), int(g), int(r)), -1)

    def save(self, handle, path):
        # imencode + write: cv2.imwrite can't handle non-ASCII Windows paths.
        ok, data = cv2.imencode(os.path.splitext(path)[1] or '.png', self.get(handle))
        if not ok:
            raise ValueError(f'could not encode {path}')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as file:
            file.write(data.tobytes())

    def open(self, path) -> int:
        """0 when the file is missing or isn't an image, as in the original."""
        try:
            image = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
        except (OSError, cv2.error):
            return 0
        return 0 if image is None else self.add(image)

    def to_base64(self, handle) -> str:
        ok, data = cv2.imencode('.png', self.get(handle))
        return base64.b64encode(data.tobytes()).decode() if ok else ''


def crop_resize(frame, x, y, width, height, out_width, out_height):
    """getScreenshotModify: crop (clamped to the frame) and resize."""
    full_h, full_w = frame.shape[:2]
    x, y = max(int(x), 0), max(int(y), 0)
    right = min(x + int(width), full_w)
    bottom = min(y + int(height), full_h)
    if right <= x or bottom <= y:
        raise ValueError(f'screenshot area {x},{y} {width}x{height} is outside the {full_w}x{full_h} screen')
    part = frame[y:bottom, x:right]
    out = max(int(out_width), 1), max(int(out_height), 1)
    if (part.shape[1], part.shape[0]) == out:
        return part.copy()
    return cv2.resize(part, out, interpolation=cv2.INTER_LINEAR)
