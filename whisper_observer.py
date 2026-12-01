"""Read-only progress adapter for openai-whisper==20250625 transcribe().

The upstream API does not stream segments. Observe only its transcribe frame;
keep the official audio windows, decoding defaults and context unchanged.
"""
import sys


class WhisperTranscribeObserver:
    def __init__(self, on_segments=None, on_progress=None):
        self.on_segments = on_segments
        self.on_progress = on_progress
        self.count = 0
        self.processed = -1.0
        self.total = None

    def run(self, call):
        previous = sys.gettrace()
        sys.settrace(self._trace)
        try:
            result = call()
            # Also flush final results if upstream emitted no intermediate callback.
            self._segments(result["segments"])
            if self.on_progress and self.total is not None:
                self.on_progress(self.total, self.total)
            return result
        finally:
            sys.settrace(previous)

    def _trace(self, frame, event, arg):
        if (event == "call" and frame.f_globals.get("__name__") == "whisper.transcribe"
                and frame.f_code.co_name == "transcribe"):
            return self._local_trace
        return None

    def _local_trace(self, frame, event, arg):
        if event in {"line", "return"}:
            values = frame.f_locals
            segments = values.get("all_segments")
            if isinstance(segments, list):
                self._segments(segments)
            seek, frames = values.get("seek"), values.get("content_frames")
            if isinstance(seek, (int, float)) and isinstance(frames, (int, float)) and frames > 0:
                self.total = float(values.get("content_duration", frames * 0.01))
                done = min(float(seek) * 0.01, max(0.0, self.total - 0.001))
                if self.on_progress and done > self.processed + 0.01:
                    self.on_progress(done, self.total)
                    self.processed = done
        return self._local_trace

    def _segments(self, segments):
        if len(segments) <= self.count:
            return
        values = [{"start": float(s["start"]), "end": float(s["end"]), "text": str(s["text"])}
                  for s in segments[self.count:]]
        self.count = len(segments)
        if self.on_segments and values:
            self.on_segments(values)
