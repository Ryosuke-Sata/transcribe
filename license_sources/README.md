# 補完する第三者ライセンス

一部の採用wheelではライセンス原文が欠けているため、公式の固定バージョン／コミットから取得した原文を保管します。ライセンス文を編集しません。

manifest.jsonに対象パッケージの版、原文の取得URL、保存ファイルのSHA-256を記録しています。collect_licenses.pyは版とハッシュを確認してからコピーします。依存を更新した場合は、対応する原文と組み込みライブラリの版も確認してください。

CTranslate2 4.9.1については、同版のgit submoduleが指すcpu_features、CUTLASS、cxxopts、ruy、spdlog、CCCL、Windowsビルドが採用するoneDNN 3.1.1とIntel oneAPI 2025.3系のOpenMP／MKLのライセンスも保管しています。ビルド条件は次の公式ソースで確認しました。

- https://github.com/OpenNMT/CTranslate2/blob/v4.9.1/.gitmodules
- https://github.com/OpenNMT/CTranslate2/blob/v4.9.1/python/tools/prepare_build_environment_windows.sh

Intelの原文はmanifestに記したWindows wheel内から取り出しています。WhisperモデルのMIT原文もfaster-whisperの補足文書として収集します。モデル重みは配布ZIPには入れません。

NVIDIA cuBLAS／cuDNNは配布ZIPに同梱しません。利用者がGPUを有効にしたとき、NVIDIAの固定版Windows wheelをPyPIからSHA-256検証のうえ取得します。PyAVとそのFFmpeg DLLも配布EXEから除外しています。

VADは無効ですが、faster-whisperのデータとしてSilero VAD v6モデルが含まれるため、SileroのMIT原文も収集しています。
