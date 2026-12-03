"""Immutable image service envelopes; no payloads, URLs or model policy."""
from dataclasses import dataclass
import math
import time

ARRIVAL_KEY = "pureline_service_arrival"
DISPATCH_KEY = "pureline_dispatch_deadline"
FINISH_KEY = "pureline_service_deadline"
BODY_COMPLETE_KEY = "pureline_body_completed_at"
MAXIMUM_SERVICE_SECONDS = 120.0
DISPATCH_SECONDS = 100.0


def finite_number(value):
    return type(value) in (int, float) and math.isfinite(value)


@dataclass(frozen=True)
class ServiceBudget:
    arrived: float
    dispatch_by: float
    finish_by: float

    def __post_init__(self):
        if (not all(finite_number(value) for value in (self.arrived, self.dispatch_by, self.finish_by))
                or not 0 <= self.arrived <= self.dispatch_by <= self.finish_by
                or self.finish_by > self.arrived + MAXIMUM_SERVICE_SECONDS):
            raise ValueError("invalid-image-service-budget")

    def acquisition_deadline(self, admitted_at, maximum_seconds):
        if not finite_number(admitted_at) or not finite_number(maximum_seconds) or not 0 < maximum_seconds <= 18:
            raise ValueError("invalid-image-acquisition-budget")
        return min(admitted_at + maximum_seconds, self.dispatch_by, self.finish_by)

    def store(self, metadata):
        existing = {key: metadata[key] for key in (ARRIVAL_KEY, DISPATCH_KEY, FINISH_KEY) if key in metadata}
        values = {ARRIVAL_KEY: self.arrived, DISPATCH_KEY: self.dispatch_by, FINISH_KEY: self.finish_by}
        if existing and existing != values:
            raise ValueError("image-service-budget-cannot-reset")
        metadata.update(values)

    @classmethod
    def load(cls, metadata):
        if not any(key in metadata for key in (ARRIVAL_KEY, DISPATCH_KEY, FINISH_KEY)):
            return None
        if not all(key in metadata for key in (ARRIVAL_KEY, DISPATCH_KEY, FINISH_KEY)):
            raise ValueError("incomplete-image-service-budget")
        return cls(metadata[ARRIVAL_KEY], metadata[DISPATCH_KEY], metadata[FINISH_KEY])


@dataclass(frozen=True)
class ServicePolicy:
    dispatch_seconds: float = DISPATCH_SECONDS
    finish_seconds: float = MAXIMUM_SERVICE_SECONDS

    def __post_init__(self):
        if (not finite_number(self.dispatch_seconds) or not finite_number(self.finish_seconds)
                or not 0 < self.dispatch_seconds <= self.finish_seconds <= MAXIMUM_SERVICE_SECONDS):
            raise ValueError("invalid-image-service-policy")

    @classmethod
    def reviewed(cls, proxy):
        # These explicit effective defaults replace the former 54-second
        # combined wait policy. Other production values require requalification.
        result = cls(proxy.get("image_dispatch_timeout_seconds", DISPATCH_SECONDS),
                     proxy.get("image_service_timeout_seconds", MAXIMUM_SERVICE_SECONDS))
        if result != cls():
            raise ValueError("unreviewed-image-service-policy")
        return result

    def start(self, now=None):
        now = time.monotonic() if now is None else now
        return ServiceBudget(now, now + self.dispatch_seconds, now + self.finish_seconds)
