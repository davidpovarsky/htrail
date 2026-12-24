"""Hand the pinned detectors only the rows that can become a detection.

The decoders loop in Python over every candidate box (about 2,100 and 3,500 rows for
one image) and discard nearly all of them. That loop holds the interpreter lock, so
parallel images waited for each other. The same test is done here on whole arrays,
in the same precision; the decoders stay unchanged and make every final decision.
"""
import numpy as np
from local_image_filter.inference.base import InferenceError


def _rows_to_keep(confidence, threshold, name):
    if not ((confidence >= 0) & (confidence <= 1)).all():
        raise InferenceError(f"{name} produced invalid confidence")
    return confidence >= threshold


def nudenet_rows(output, classes, threshold):
    if output.ndim != 3 or output.shape[:2] != (1, 4 + classes) or not np.isfinite(output).all():
        return output  # The decoder reports these errors itself.
    confidence = output[0, 4:].max(axis=0).astype(np.float64)
    return output[:, :, _rows_to_keep(confidence, threshold, "NudeNet")]


def yolox_rows(output, classes, threshold):
    rows = output[0] if output.ndim == 3 and output.shape[0] == 1 else output
    if rows.ndim != 2 or rows.shape[1] != 5 + classes or not np.isfinite(rows).all():
        return output
    # float64 before multiplying, as the decoder does with Python floats.
    confidence = rows[:, 4].astype(np.float64) * rows[:, 5:].max(axis=1).astype(np.float64)
    return rows[_rows_to_keep(confidence, threshold, "YOLOX")]


class FilteredSession:
    def __init__(self, session, keep, decoder):
        self.session, self.keep, self.decoder = session, keep, decoder

    def __getattr__(self, name):
        return getattr(self.session, name)

    def run(self, feeds, output_names=None):
        outputs = self.session.run(feeds, output_names)
        d = self.decoder
        return [self.keep(np.asarray(outputs[0]), d.class_count, d.confidence_threshold), *outputs[1:]]


def install(pipeline):
    for decoder, keep in ((pipeline.nudenet.detector, nudenet_rows),
                          (pipeline.person_detector.primary.detector, yolox_rows)):
        decoder.session = FilteredSession(decoder.session, keep, decoder)
