"""Experimental ORT boundary accounting; no production runtime changes."""
from __future__ import annotations

import hashlib
from pathlib import Path
import time


ORT_SOURCE_SHA256 = "81646088212abab325ec003a2f04b0a6820f4ba0ec936194de69b6b13648627a"


class ORTAttemptAudit:
    def __init__(self, ort, collection, *, maximum_sessions=3, maximum_forwards=256,
                 context=None, observe_result=None):
        self.ort, self.collection = ort, collection
        self.maximum_sessions, self.maximum_forwards = maximum_sessions, maximum_forwards
        self.context = context or (lambda: {})
        self.observe_result = observe_result or (lambda row, feeds, result: None)
        self.outer_attempts, self.native_attempts, self.initializations, self.forwards = [], [], [], []
        self.original_outer = ort.InferenceSession
        self.original_native = collection.C.InferenceSession
        self.installed = False

    def install(self):
        if self.installed:
            raise RuntimeError("duplicate-audit-install")
        if self.ort.__version__ != "1.27.0":
            raise RuntimeError("unqualified-ort-version")
        if hashlib.sha256(Path(self.collection.__file__).read_bytes()).hexdigest() != ORT_SOURCE_SHA256:
            raise RuntimeError("unqualified-ort-source")
        self.ort.InferenceSession = self.outer_factory
        self.collection.C.InferenceSession = self.native_factory
        self.installed = True

    def restore(self):
        if self.installed:
            self.ort.InferenceSession = self.original_outer
            self.collection.C.InferenceSession = self.original_native
            self.installed = False

    @staticmethod
    def option_snapshot(options):
        names = ["intra_op_num_threads", "inter_op_num_threads", "execution_mode",
                 "graph_optimization_level", "enable_mem_pattern", "enable_cpu_mem_arena",
                 "enable_profiling", "enable_mem_reuse", "log_severity_level",
                 "log_verbosity_level", "optimized_model_filepath", "use_deterministic_compute"]
        result = {}
        for name in names:
            value = getattr(options, name)
            result[name] = value if type(value) in (int, float, bool, str) else str(value)
        result["session.intra_op.allow_spinning"] = options.get_session_config_entry("session.intra_op.allow_spinning")
        result["session.inter_op.allow_spinning"] = options.get_session_config_entry("session.inter_op.allow_spinning")
        return result

    def outer_factory(self, path, sess_options=None, providers=None, provider_options=None, **kwargs):
        if len(self.outer_attempts) >= self.maximum_sessions:
            raise RuntimeError("outer-session-attempt-budget")
        if kwargs or provider_options is not None or providers != ["CPUExecutionProvider"]:
            raise RuntimeError("unexpected-session-arguments")
        options = sess_options
        if options is None or options.intra_op_num_threads != 2 or options.inter_op_num_threads != 1:
            raise RuntimeError("unexpected-thread-options")
        if (options.execution_mode != self.ort.ExecutionMode.ORT_SEQUENTIAL
                or options.graph_optimization_level != self.ort.GraphOptimizationLevel.ORT_ENABLE_ALL
                or not options.enable_mem_pattern or not options.enable_cpu_mem_arena):
            raise RuntimeError("unexpected-session-options")
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        options.add_session_config_entry("session.inter_op.allow_spinning", "0")
        row = {"model": Path(path).name, "completed": False,
               "options": self.option_snapshot(options), "enable_fallback_before_construction": False,
               "read_config_from_model": False, "providers": providers}
        self.outer_attempts.append(row)
        value = self.original_outer(path, sess_options=options, providers=providers,
                                    enable_fallback=False, read_config_from_model=False)
        if value._enable_fallback is not False or value.get_providers() != ["CPUExecutionProvider"]:
            raise RuntimeError("unexpected-fallback-or-provider")
        row["completed"] = True
        return value

    def native_factory(self, options, source, is_path, read_config):
        if len(self.native_attempts) >= self.maximum_sessions:
            raise RuntimeError("native-session-attempt-budget")
        if not is_path or read_config:
            raise RuntimeError("unexpected-native-source")
        row = {"model": Path(source).name, "completed": False}
        self.native_attempts.append(row)
        native = self.original_native(options, source, is_path, read_config)
        row["completed"] = True
        return _ObservedNative(native, self, row["model"])


class _ObservedNative:
    def __init__(self, inner, audit, model):
        self.inner, self.audit, self.model = inner, audit, model

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def initialize_session(self, providers, provider_options, disabled_optimizers):
        if len(self.audit.initializations) >= self.audit.maximum_sessions:
            raise RuntimeError("native-initialization-budget")
        row = {"model": self.model, "completed": False}
        self.audit.initializations.append(row)
        value = self.inner.initialize_session(providers, provider_options, disabled_optimizers)
        row["completed"] = True
        return value

    def run(self, output_names, feeds, run_options):
        if len(self.audit.forwards) >= self.audit.maximum_forwards:
            raise RuntimeError("native-forward-budget")
        row = {"model": self.model, **self.audit.context(), "completed": False}
        self.audit.forwards.append(row)
        began, cpu = time.perf_counter(), time.process_time()
        try:
            result = self.inner.run(output_names, feeds, run_options)
            row["completed"] = True
        finally:
            row.update(wall_ms=(time.perf_counter() - began) * 1000,
                       cpu_ms=(time.process_time() - cpu) * 1000)
        self.audit.observe_result(row, feeds, result)
        return result
