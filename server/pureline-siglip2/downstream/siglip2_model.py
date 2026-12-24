"""SigLIP 2 (Google, Apache-2.0) in the place of the MobileCLIP2 classifier.

Same interface, so the pipeline, the policy engine and the relay stay unchanged. The
response field keeps its old name "mobileCLIP2" for the same reason.
"""
import numpy as np
from PIL import Image
from local_image_filter.domain.models import BoundingBox, PersonClassification, PersonDetection
from local_image_filter.inference.base import InferenceError

CLASSES = ["woman", "man", "uncertain", "notPerson"]
DIMENSION = 768


def scores_from_cosines(cosines, minimum_margin, temperature):
    """`woman` reaches 0.5 exactly where it beats man and notPerson by the margin.

    A plain softmax over the four classes lets "uncertain" take the probability of a
    clear woman, which was the main cause of misses and of wrong blocks before.
    """
    woman, man, uncertain, nobody = (float(v) for v in cosines)
    lead = temperature * (woman - max(man, nobody) - minimum_margin)
    score = 1.0 / (1.0 + float(np.exp(-np.clip(lead, -60, 60))))
    rest = np.exp(temperature * (np.array([man, uncertain, nobody]) - max(man, uncertain, nobody)))
    rest = (1.0 - score) * rest / rest.sum()
    return dict(zip(CLASSES, (score, *(float(v) for v in rest)), strict=True))


class SigLIP2Classifier:
    def __init__(self, session, config, prompt_embeddings_path):
        if config.get("adapter") != "siglip2-image":
            raise InferenceError("SigLIP 2 requires adapter='siglip2-image'")
        with np.load(prompt_embeddings_path, allow_pickle=False) as bundle:
            self.class_names = [str(v) for v in bundle["class_names"].tolist()]
            embeddings = np.asarray(bundle["embeddings"], dtype=np.float32)
        if self.class_names != CLASSES or embeddings.shape != (4, DIMENSION) or not np.isfinite(embeddings).all():
            raise InferenceError("Unexpected SigLIP 2 prompt embeddings")
        self.embeddings = embeddings / np.linalg.norm(embeddings, axis=1, keepdims=True)
        self.session = session
        self.input_size = int(config["input_size"])
        self.input_name, self.output_name = str(config["input_name"]), str(config["output_name"])
        self.temperature = float(config["temperature"])
        self.minimum_margin = float(config["minimum_margin"])

    def _tensor(self, image):
        # The whole crop is squeezed into the square, as in the model's own preprocessing.
        # Cutting out a centre square would lose heads and people at the edges.
        fitted = image.convert("RGB").resize((self.input_size,) * 2, Image.Resampling.BILINEAR)
        return (np.asarray(fitted, dtype=np.float32) / 127.5 - 1.0).transpose(2, 0, 1)[None]

    def classify(self, image, person_id, crop_id):
        output = self.session.run({self.input_name: self._tensor(image)}, [self.output_name])[0]
        embedding = np.asarray(output, dtype=np.float32).reshape(-1)
        if embedding.size != DIMENSION or not np.isfinite(embedding).all():
            raise InferenceError("SigLIP 2 produced an invalid embedding")
        norm = float(np.linalg.norm(embedding))
        scores = scores_from_cosines(self.embeddings @ (embedding / max(norm, 1e-12)),
                                     self.minimum_margin, self.temperature)
        winner = max(scores, key=scores.get)
        return PersonClassification(
            person_id=person_id, crop_id=crop_id, predicted_class=winner, confidence=scores[winner],
            scores=scores, embedding_dimension=DIMENSION, embedding_norm=norm, embedding_finite=True)


class WholeImageWhenNobodyFound:
    """Drawings and crowds often have no detected person, and then nothing was classified."""

    def __init__(self, primary):
        self.inner = primary

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def detect(self, image):
        return self.inner.detect(image) or [PersonDetection(
            person_id="whole-image-1", source="wholeImageFallback", confidence=0.0,
            bounding_box=BoundingBox(x=0.0, y=0.0, width=1.0, height=1.0))]
