"""One GPU computation at a time; decoding, resizing and blurring stay parallel.

ONNX Runtime's CUDA provider crashed with "illegal memory access" when four images
ran at once, and every later image in that container then failed. The lock removes
the cause; `broken` lets the container restart itself if the driver ever fails.
"""
import threading

TURN = threading.Lock()
broken = threading.Event()


class TurnSession:
    def __init__(self, session):
        self.session = session

    def __getattr__(self, name):
        return getattr(self.session, name)

    def run(self, *args, **kwargs):
        try:
            with TURN:
                return self.session.run(*args, **kwargs)
        except Exception as error:
            if "CUDA" in str(error):
                broken.set()
            raise


def install(pipeline):
    for owner in (pipeline.nudenet.detector, pipeline.person_detector.primary.detector, pipeline.mobileclip):
        owner.session = TurnSession(owner.session)
