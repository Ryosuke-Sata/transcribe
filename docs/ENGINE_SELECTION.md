# OpenAI Whisper選択機能の確認

確認日：2026年12月2日。対象ブランチ：`feature/faster-whisper-cpu-cuda`。

GUIの「推論エンジン」でfaster-whisper／OpenAI Whisperを切り替えられます。初期値はfaster-whisperです。モデル・言語・デバイス・音声／動画選択・保存形式・停止操作は共通です。

| エンジン | CPU | CUDA |
| --- | --- | --- |
| faster-whisper 1.2.1／CTranslate2 4.9.1 | FP32／INT8 | FP16 |
| OpenAI Whisper 20250625／PyTorch 2.11.0 | FP32 | FP16 |

CPU版PyTorchは2.11.0+cpu、GPU版は2.11.0+cu128です。NumPyは2.4.6、setuptoolsは81.0.0へ調整し、両環境で`pip check`が成功しました。エンジンは別Workerで初期化し、両方のネイティブ推論ランタイムを同じWorkerに読み込みません。

## ソースで試す

既存の確認用ブランチと仮想環境を使用する例です。

```powershell
git switch feature/faster-whisper-cpu-cuda
git pull --ff-only
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
# NVIDIA GPUを使う環境：
python -m pip install -r requirements-cuda.txt
python -m pip install -r requirements-torch-cuda.txt
python -m pip check
python transcribe.py
```

CPUのみの場合はGPU用の2行の代わりに`python -m pip install -r requirements-torch-cpu.txt`を実行します。GUIでOpenAI Whisperを選び、デバイス・モデル・言語を指定して、以前比較した音声を処理してください。ログのエンジン名、デバイス名、実際の数値精度を確認します。

同じ音声を再実行しても既存の結果は上書きせず、`_1.txt`などを追加します。音声・モデル・言語をそろえて両エンジンの結果を聞き比べてください。OpenAI Whisperは従来Python APIのデコード既定値を維持するため、faster-whisperと全条件が同一という比較ではありません。

両エンジンは別形式のモデルを使います。OpenAIの旧キャッシュに正常な`.pt`があればSHA-256を検証して再利用します。なければ専用キャッシュへ取得します。largeは両方ともlarge-v3です。取得済みなら外部APIへ音声を送らずオフラインで動作します。

## 実施した確認

実機はWindows 11、Intel Core Ultra 9 285、RAM約128GB、RTX 5090、ドライバー621.24です。通常の自動テストに加え、公開JFK音声11秒を使いました。日本語の認識品質を測定するテストではありません。

| 確認 | 結果 |
| --- | --- |
| 回帰テスト | 76件合格。選択・CPU／CUDA判定・初期化時のCPU再試行・モデルハッシュ・途中通知・保存・停止・ZIP分割を含む |
| ソース実行 | OpenAI tinyのCPU／CUDA、large-v3のCUDA、faster-whisper tinyのCUDAが成功 |
| GUI経由 | OpenAI tiny／CPUでWAVとMP4を順次処理し、保存・完了・設定復帰を確認 |
| CPU版EXE | 自動デバイスでfaster-whisper FP32／INT8、OpenAI FP32／INT8指定時のFP32実行、計4条件が成功 |
| GPU版EXE | 両エンジンでCPU／CUDA／自動、計6条件が成功。自動はRTX 5090のCUDAを使用 |
| オフラインEXE | 上記10条件でWorkerのソケット接続を禁止し、実推論・保存・正常終了を確認 |
| OpenAIの途中停止 | CPU／CUDAとも確定テキストの保存後に実Workerを終了し、保存済み内容の保持を確認。CUDAのモデル初期化中も停止可能 |
| 配布物 | CPU／CUDAの実DLL構成検査、厳格ライセンス収集、ZIPのCRC・全ファイル配置・SHA-256・各ファイル2GiB未満を確認 |

OpenAI Whisperは公開の逐次segment APIがないため、版を固定した読み取りアダプターで確定区間を通知します。元の推論ウィンドウやデコード処理は変更しません。依存の更新時はアダプターと実推論を再検証する必要があります。

GPU用PyTorchを同梱したため配布サイズが増えます。CUDA版は基本ZIPと複数のruntime ZIPを同じフォルダへ展開します。必要なZIPは同梱の`EXTRACT.txt`に列挙し、各ZIPにSHA-256を付けます。CPU版は通常1個のZIPです。

ノートPC実機、日本語講義の正解原稿に基づく認識誤り率、両エンジンのlargeモデルでの長時間比較は未確認です。エンジンを切り替えれば認識品質が必ず改善するという判断はしていません。利用する音声で数字・否定表現・専門用語・繰り返しを重点的に確認してください。

検証条件の集計は[engine-selection-results.json](engine-selection-results.json)を参照してください。
