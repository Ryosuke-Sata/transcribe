# Transcribe

Windows x64向けのローカル文字起こしツールです。音声・動画ファイルから音声を取り出し、時刻付きテキストを保存します。推論エンジンはfaster-whisperです。

## 配布版の使い方

GitHub Releasesの `Transcribe-vX.Y.Z-win-x64.zip` を展開し、`Transcribe.exe` を起動してください。CPUのみのPCでもそのまま使用できます。最初にモデルとFFmpegを取得します。モデルは `tiny`、`base`、`small`、`medium`、`large-v3` から選べます。選択したモデルは次回起動時にも保持します。標準は `small`、CPUはFP32です。

NVIDIA GPUが見つかったPCだけ、初回準備前に「GPUを使う（初回設定）」を表示します。追加ダウンロード量を確認して同意した場合に限り、互換性を確認したCUDA 12のcuBLAS／cuDNNをPyPIのNVIDIA配布ファイルから取得し、SHA-256を照合してユーザー領域に保存します。準備後はボタンが消え、CPU／自動（GPU優先）を選べます。GPU側はFP16です。GPUがないPCにはGPU関連の操作を表示せず、追加ファイルも取得しません。GPUの初期化に失敗した場合は、理由を示して保存開始前にCPUで再試行します。GPU処理中の障害は出力済みの文章を残し、勝手に処理をやり直しません。

初回準備後のモデル・FFmpeg・GPUライブラリは `%LOCALAPPDATA%\Transcribe` 以下に保存します。準備後はネット接続なしで使えます。GPU追加取得は圧縮状態でも合計約1.26 GBです。ZIP自体にモデル、FFmpeg、GPUライブラリは入りません。空き容量と通信量を確認してください。

## ソースから実行する

PowerShell（Windows x64、Python 3.14）で実行します。既存の仮想環境がある場合は作り直してください。

```powershell
git switch feature/faster-whisper-cpu-cuda
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -r requirements-build.txt
python -m pip check
python -m unittest discover -s tests -v
python transcribe.py
```

CUDAを使うときも同じ環境でGUIの「GPUを使う（初回設定）」を押します。CLIでGPUを検証する場合は、先にGUIで準備を完了してください。出力ファイルは入力と同じ場所に作成されます。停止時点で確定している内容は保存されます。

## ビルドと公開

通常のpush／PRではWindowsで自動テストのみ実行します。タグのpush、またはGitHub Actionsの手動実行時に単一ZIPを作成し、タグのpush時だけReleaseを作成します。配布サイズはビルドのログに実測値が出ます。

```powershell
python -m PyInstaller --clean --noconfirm transcribe.spec
python collect_licenses.py --strict
python scripts/package_release.py --version dev-abcdef0
```

GPUの有効化はWindowsのNVIDIA実機で確認してください。GPU取得量は画面のログに記録されます。品質確認では同じ原音・モデル・言語で数字、否定、専門用語、反復を照合します。

MITライセンス。第三者のライセンスは配布ZIP内の `third_party_licenses` と `THIRD_PARTY_NOTICES.txt` を参照してください。GPUライブラリはアプリに同梱しません。取得元はNVIDIAのPyPI配布です。
