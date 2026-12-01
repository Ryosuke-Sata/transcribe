# 補完する第三者ライセンス

一部の採用wheelではライセンス原文が欠けているため、公式の固定バージョン／コミットから取得した原文を保管します。ライセンス文を編集しません。

manifest.jsonに対象パッケージの版、原文の取得URL、保存ファイルのSHA-256を記録しています。collect_licenses.pyは版とハッシュを確認してからコピーします。依存を更新した場合は、対応する原文と組み込みライブラリの版も確認してください。

CTranslate2 4.9.1については、同版のgit submoduleが指すcpu_features、CUTLASS、cxxopts、ruy、spdlog、CCCL、Windowsビルドが採用するoneDNN 3.1.1とIntel oneAPI 2025.3系のOpenMP／MKLのライセンスも保管しています。ビルド条件は次の公式ソースで確認しました。

- https://github.com/OpenNMT/CTranslate2/blob/v4.9.1/.gitmodules
- https://github.com/OpenNMT/CTranslate2/blob/v4.9.1/python/tools/prepare_build_environment_windows.sh

Intelの原文はmanifestに記したWindows wheel内から取り出しています。WhisperモデルのMIT原文もfaster-whisperの補足文書として収集します。モデル重みは配布ZIPには入れません。

NVIDIA cuBLAS／cuDNNは、GPU用ビルド環境にインストールした固定版wheelのライセンスを収集します。PyAVとそのFFmpeg DLLは配布EXEでは除外しているため、この補完一覧に含めません。将来同梱する際はその構成について原文と再配布条件を確認してください。

VADは無効ですが、faster-whisperのデータとしてSilero VAD v6モデルが含まれるため、SileroのMIT原文も収集しています。
# PyTorch CUDAランタイムの追加文書

`torch/` のHTMLは、PyTorch 2.11.0+cu128が同梱するCUDA 12.8・cuDNN 9.19のNVIDIA原文ライセンス文書です。取得URLとファイルのSHA-256をmanifest.jsonに記録しています。CUDA配布物にだけ追加し、PyTorch wheel自身のLICENSE／NOTICEも別途収集します。CPU配布物にはCUDA用文書を追加しません。
