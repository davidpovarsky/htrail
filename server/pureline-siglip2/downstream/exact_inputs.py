"""Reuse work inside one call to the pinned ImageSafetyPipeline.analyze."""
from contextlib import nullcontext
from contextvars import ContextVar
from types import FunctionType

import numpy as np
from PIL import Image

from local_image_filter.image.crops import crop_person
from local_image_filter.image.decode import decode_image

# The same pipeline serves concurrent requests, including different animation frames.
_frame = ContextVar("pureline_frame", default=None)


def analyze_with_image(pipeline, content, mime_type, url, *, batch=False):
    original = pipeline.analyze.__func__
    decoded = None

    def decode(*args, **kwargs):
        nonlocal decoded
        decoded = decode_image(*args, **kwargs)
        return decoded

    with (pipeline.mobileclip.collect_crops() if batch else nullcontext(crop_person)) as make_crop:
        def crop(image, *args):
            result = make_crop(image, *args)
            # Only the exact full rectangle shares the original read-only RGB pixels.
            if result.pixel_rect == (0, 0, image.width, image.height):
                result.image = image
            return result

        # Supply dependencies to this invocation only. Never patch the shared source module.
        scope = dict(original.__globals__, decode_image=decode, crop_person=crop)
        analyze = FunctionType(original.__code__, scope, original.__name__, original.__defaults__, original.__closure__)
        token = _frame.set({})
        try:
            outcome = analyze(pipeline, content, mime_type, url)
            return outcome, decoded
        finally:
            _frame.reset(token)


def _yolox_tensor(image, size):
    rgb = image if image.mode == "RGB" else image.convert("RGB")
    scale = min(size / rgb.width, size / rgb.height)
    target = (max(1, int(rgb.width * scale)), max(1, int(rgb.height * scale)))
    resized = rgb.resize(target, Image.Resampling.BILINEAR)
    # Write directly to planar BGR float32, without an intermediate padded byte canvas.
    tensor = np.full((1, 3, size, size), 114, dtype=np.float32)
    tensor[0, :, :resized.height, :resized.width] = np.asarray(resized).transpose(2, 0, 1)[::-1]
    return tensor, scale


def _nudenet_tensor(image, size):
    rgb = image if image.mode == "RGB" else image.convert("RGB")
    side = max(rgb.size)
    square = rgb
    if rgb.width != rgb.height:
        square = Image.new("RGB", (side, side))
        square.paste(rgb)
    resized = square.resize((size, size), Image.Resampling.BILINEAR)
    tensor = np.ascontiguousarray(np.asarray(resized).transpose(2, 0, 1), dtype=np.float32)
    tensor /= 255.0
    return tensor[None], side


def install(pipeline):
    person = pipeline.person_detector.primary.detector
    nude = pipeline.nudenet.detector
    person._tensor = lambda image: _yolox_tensor(image, person.input_size)
    nude._tensor = lambda image: _nudenet_tensor(image, nude.input_size)
    detect = nude.detect

    def detect_once(image):
        frame = _frame.get()
        if frame is None:
            return detect(image)
        if image is frame.get("image"):
            return frame["boxes"]
        boxes = detect(image)
        # Only successful immutable detector boxes can be shared. The pinned adapter
        # still constructs crop IDs, confidences and coordinate evidence for every call.
        if not frame:
            frame.update(image=image, boxes=boxes)
        return boxes

    nude.detect = detect_once
