"""Separate process for model initialization and sequential, flushed transcription."""
import csv
import os
from pathlib import Path

from ffmpeg_manager import ensure_ffmpeg
from formatter import SentenceFormatter, format_timestamp_range
from transcriber import WhisperTranscriber, describe_error


def transcribe_worker(event_queue, audio_paths, model_name, language,
                      device="auto", cpu_precision="float32", engine="faster-whisper"):
    from runtime_config import block_network_for_validation
    block_network_for_validation()
    transcriber = None
    errors = 0
    try:
        event_queue.put(("ffmpeg_checking",))
        ffmpeg_path, downloaded = ensure_ffmpeg(
            on_download_start=lambda: event_queue.put(("ffmpeg_download_started",))
        )
        event_queue.put(("ffmpeg_ready", str(ffmpeg_path), downloaded, model_name))
        if engine == "openai-whisper":
            from openai_backend import OpenAIWhisperTranscriber
            backend = OpenAIWhisperTranscriber
        elif engine == "faster-whisper":
            backend = WhisperTranscriber
        else:
            raise ValueError("Unknown engine: " + engine)
        transcriber = backend(
            device=device, cpu_precision=cpu_precision,
            on_status=lambda text: event_queue.put(("backend_status", text)),
            on_device=lambda info: event_queue.put(("device_ready", info)),
        )
        transcriber.load_model(model_name)
        event_queue.put(("model_loaded", model_name))
        for file_index, audio_path in enumerate(audio_paths, start=1):
            try:
                _transcribe_one_file(event_queue, transcriber, audio_path,
                                     file_index, len(audio_paths), language)
            except Exception as exc:
                errors += 1
                event_queue.put(("file_error", file_index, len(audio_paths),
                                 audio_path, describe_error(exc)))
        event_queue.put(("all_finished", errors))
    except Exception as exc:
        event_queue.put(("fatal_error", describe_error(exc)))
    finally:
        if transcriber is not None:
            transcriber.close()


def output_path_for(audio_path):
    """Keep the original .txt convention; preserve earlier results on reruns."""
    original = Path(os.path.splitext(audio_path)[0] + ".txt")
    if not original.exists():
        return original
    number = 1
    while True:
        candidate = original.with_name(f"{original.stem}_{number}{original.suffix}")
        if not candidate.exists():
            return candidate
        number += 1


def _transcribe_one_file(event_queue, transcriber, audio_path,
                         file_index, total_files, language):
    event_queue.put(("backend_status", f"音声を読み込んでいます: {Path(audio_path).name}"))
    audio, total_seconds = transcriber.load_audio(audio_path)
    output_path = output_path_for(audio_path)
    formatter = SentenceFormatter(max_chars=100)
    # Exclusive create prevents another process from overwriting an earlier transcript.
    with output_path.open("x", encoding="utf-8", newline="") as output_file:
        event_queue.put(("file_started", file_index, total_files, audio_path,
                         str(output_path), total_seconds))
        writer = csv.writer(output_file, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)

        def save_sentence(sentence):
            timestamp = format_timestamp_range(sentence)
            writer.writerow([timestamp, sentence.text])
            output_file.flush()
            event_queue.put(("text_saved", file_index, total_files, audio_path,
                             str(output_path), f"{timestamp}, {sentence.text}"))

        def on_segments(segments):
            for segment in segments:
                for sentence in formatter.push_segment(segment):
                    save_sentence(sentence)

        def on_progress(processed, total):
            event_queue.put(("file_progress", file_index, total_files,
                             audio_path, processed, total or total_seconds))

        transcriber.transcribe_audio(
            audio, language=language, on_segments=on_segments, on_progress=on_progress,
            on_language=lambda code, confidence: event_queue.put((
                "backend_status", f"認識言語: {code}" +
                (f"（確信度 {confidence:.1%}）" if confidence is not None else "")
            )),
        )
        for sentence in formatter.flush():
            save_sentence(sentence)
    event_queue.put(("file_finished", file_index, total_files, audio_path,
                     str(output_path), total_seconds))
