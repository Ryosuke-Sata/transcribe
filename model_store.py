"""Pinned CTranslate2 model snapshots, reusable without contacting the Hub."""
import time
import os
from pathlib import Path

from runtime_config import data_directory

MODELS = {
    "tiny": ("Systran/faster-whisper-tiny", "d90ca5fe260221311c53c58e660288d3deb8d356"),
    "base": ("Systran/faster-whisper-base", "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66"),
    "small": ("Systran/faster-whisper-small", "536b0662742c02347bc0e980a01041f333bce120"),
    "medium": ("Systran/faster-whisper-medium", "08e178d48790749d25932bbc082711ddcfdfbc4f"),
    "large-v3": ("Systran/faster-whisper-large-v3", "edaa852ec7e145841d8ffdb056a99866b5f0a478"),
    "large": ("Systran/faster-whisper-large-v3", "edaa852ec7e145841d8ffdb056a99866b5f0a478"),
}
REQUIRED_FILES = ("model.bin", "config.json", "tokenizer.json")


def snapshot_complete(snapshot):
    files = [snapshot / name for name in REQUIRED_FILES]
    vocabulary = [snapshot / "vocabulary.txt", snapshot / "vocabulary.json"]
    return (all(p.is_file() and p.stat().st_size > 0 for p in files)
            and any(p.is_file() and p.stat().st_size > 0 for p in vocabulary))


def prepare_model(name, notify=lambda text: None):
    if name not in MODELS:
        raise ValueError(f"Unknown model: {name}")
    repo, revision = MODELS[name]
    cache = data_directory() / "models"
    snapshot = cache / ("models--" + repo.replace("/", "--")) / "snapshots" / revision
    if snapshot_complete(snapshot):
        notify(f"保存済みモデルをローカルから読み込みます: {snapshot}")
        return snapshot

    if any(os.environ.get(key, "").lower() in {"1", "true", "yes"} for key in
           ("HF_HUB_OFFLINE", "TRANSCRIBE_OFFLINE")):
        raise RuntimeError(
            f"オフライン用モデルが不足しています: {name}\n{snapshot}\n"
            "一度オンラインでモデル一式を取得してください。"
        )

    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    os.environ["HF_HUB_DISABLE_XET"] = "1"
    from huggingface_hub import snapshot_download
    from tqdm.auto import tqdm

    class FileProgress(tqdm):
        def __init__(self, *args, **kwargs):
            kwargs["disable"] = True
            super().__init__(*args, **kwargs)
            self.last_notice = 0

        def update(self, n=1):
            super().update(n)
            now = time.monotonic()
            if now - self.last_notice >= 0.5:
                self.last_notice = now
                notify(f"モデル取得中: {name}（ファイル取得を処理中）")

    notify(f"初回モデル取得: {repo}@{revision}\n保存先: {snapshot}")
    try:
        downloaded = Path(snapshot_download(
            repo_id=repo, revision=revision, cache_dir=cache,
            allow_patterns=["model.bin", "*.json", "vocabulary.*", "README.md"],
            tqdm_class=FileProgress,
        ))
    except Exception as exc:
        raise RuntimeError(
            f"モデルの取得に失敗しました: {name}\n"
            f"通信・保存先の空き容量を確認してください。\n{exc}"
        ) from exc
    if downloaded.resolve() != snapshot.resolve() or not snapshot_complete(snapshot):
        raise RuntimeError(f"モデル一式が揃っていません: {snapshot}")
    return snapshot
