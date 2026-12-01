# Transcribe

Windows x64向けのローカル文字起こしアプリです。**faster-whisper＋CTranslate2** と **OpenAI Whisper＋PyTorch** を画面で選択でき、どちらもCPU・NVIDIA GPUに対応します。音声・動画からタイムスタンプ付きテキストを逐次保存します。音声と結果を外部の文字起こしAPIへ送信しません。

このブランチはfaster-whisper移行の確認用です。検証結果と未確認項目は [docs/VALIDATION.md](docs/VALIDATION.md) を参照してください。

## 配布版と動作環境

| 配布版 | 対象 | 実行方法 |
| --- | --- | --- |
| CPU版：`Transcribe-vX.Y.Z-win-x64-cpu.zip` | GPU・NPUのないPC、ノートPC | CPUのみ。CUDA DLLは含めません |
| GPU対応版：`Transcribe-vX.Y.Z-win-x64-cuda.zip` | 対応NVIDIA GPU搭載PC | CUDA＋FP16。CPU実行も可能 |

Windows x64とSSE4.1以上に対応するCPUを対象にします。Windows ARM・macOS、Intel／AMD GPU、NPUでの推論は対象外です。内蔵GPUやNPUの有無はCPU実行の条件にしません。[CTranslate2のハードウェア条件](https://opennmt.net/CTranslate2/hardware_support.html)も参照してください。

メモリ16GB程度のPCを初期の想定基準にしていますが、16GBノートPC実機での確認は未実施です。大きいモデルや長時間の音声ではRAM／VRAMと空きディスクが必要です。medium／largeでメモリ不足になる場合はsmall／base／tinyを選んでください。

GPU版にはCTranslate2用のCUDA 12.8系cuBLAS／cuDNN 9.10.2と、PyTorch 2.11.0+cu128のGPUランタイムを同梱します。エンジンは別Workerで実行します。CUDA Toolkitの手動インストールは不要ですが、GPUとCUDA 12.8に対応するNVIDIAドライバーが必要です。RTX 5090・ドライバー621.24で確認しています。Windows用のPython・VCランタイムDLL・Tcl/TkはPyInstallerが収集します。古いWindows・CPUでは未検証です。

ZIPを新しいフォルダへ展開し、`Transcribe.exe` を実行してください。`_internal`を含めた全ファイルが必要です。CPU版とGPU版を同じフォルダへ上書き混在させないでください。配布版を使う際にPythonや推論エンジンを別途導入する必要はありません。

GPU対応PyTorchは大きいため、`*-cuda-runtime-1.zip` などがある場合は、同じ版・構成の**基本ZIPとすべてのruntime ZIPを同じ空フォルダへ展開**してください。対応する `*-EXTRACT.txt` に必要なZIPを列挙します。各ZIPは通常のZIPです。CPU版は通常1個です。

## 設定と操作

初期設定は **エンジン「faster-whisper」・デバイス「自動」・モデル「small」・CPU精度「FP32」** です。

| エンジン | CPU | NVIDIA GPU |
| --- | --- | --- |
| faster-whisper | FP32／INT8を選択 | FP16 |
| OpenAI Whisper | FP32固定 | FP16 |

OpenAI Whisper選択中はCPU精度欄を無効にします。faster-whisperのINT8設定は切り替え後も保持します。開始後はエンジンも変更できません。画面とログには実際に使用したエンジン・デバイス・精度を表示します。

| デバイス | 動作 |
| --- | --- |
| 自動 | GPU版ではCUDA／FP16を確認して使用し、利用できなければCPU。CPU版ではCPU |
| CPU | GPUがあってもCPUを使用 |
| NVIDIA GPU (CUDA) | GPUを明示指定。使用できない場合は理由を表示。CPU版では選べません |

自動モードでは、モデル初期化と短いGPU推論まで確認してから出力を作成します。GPU関連の初期化失敗ならCPUで1回だけ再試行します。モデル取得・破損などのエラーを無条件にCPU切り替えで隠しません。ファイルの推論開始後にGPUエラーが発生した場合、そのファイルをCPUで自動再実行しません。

CPUでは「FP32（数値精度を重視）」と「INT8（速度・メモリ効率を重視）」を選べます。INT8の日本語品質比較が未完了なので、標準はFP32です。FP32が必ず正しく認識するという意味ではありません。INT8非対応CPUでは開始時に理由を通知してFP32を使い、画面とログに実際の精度を表示します。GPUはFP16固定です。処理中は設定を変更できず、GPU明示指定時はCPU精度を変更できません。

1. エンジン・モデル・言語・デバイス・CPU精度を選びます。
2. 「音声・動画ファイルを選択」で1件以上を選びます。
3. 「文字起こし開始」を押します。ファイルは選択順に処理します。
4. ログで実際のデバイス・精度・モデル・初期化状態を確認します。

モデルはtiny／base／small／medium／large、言語は自動判定／日本語／英語／韓国語です。`large` は **large-v3** を指します。各モデルの取得リビジョンは [model_store.py](model_store.py) に固定しています。

CPUスレッド数は `max(1, 論理コア数 - 1)`、ファイル処理は別プロセスで順次実行します。CPU負荷は電源・熱条件でも変わります。GPU使用時も音声抽出・整形・保存ではCPUを使用します。

## 入力・保存・停止

音声：m4a／mp3／wav／flac／aac／ogg／wma

動画：mp4／m4v／mov／mkv／avi／webm／wmv／flv／mpg／mpeg／ts／mts／m2ts／3gp

外部FFmpegで最初の音声トラックを16kHz・モノラルへ変換し、NumPy配列を推論エンジンへ渡します。映像や中間音声ファイルは保存しません。音声トラックのない動画などのエラーはファイル単位で記録し、次のファイルへ進みます。コーデック対応はFFmpegに依存します。

元ファイルと同じフォルダへCSV互換のUTF-8 `.txt` を保存します。既存の `lecture.txt` があれば `lecture_1.txt` などを作成し、以前の結果を上書きしません。

```text
[00:00:31.1 - 00:00:33.8],説明を始めます。
```

既存formatterの100文字単位の整形と、確定文ごとのflushを維持します。進捗は確定segmentの終了時刻から推定します。無音や言語判定中など、次の区間が確定するまで数値が動かないことがあります。状態表示を併用し、正常に処理し終えてから完了とします。

「停止」はモデル初期化中・推論中とも使用できます。保存済みの文は残りますが、未確定の文は保存を保証しません。停止時にはWorkerを終了し、再実行では新しいモデル・デバイス・精度で初期化します。

## 初回取得・モデル・オフライン

初回はインターネット接続が必要です。エンジンごとに形式の異なるモデルを取得します。faster-whisperでは従来の `.pt` を流用しません。OpenAI Whisperでは、以前の標準キャッシュ（`~/.cache/whisper`、`XDG_CACHE_HOME`指定にも対応）の `.pt` をSHA-256で確認して再利用できます。旧キャッシュは削除・上書きしません。

| 保存対象 | 標準の保存先 |
| --- | --- |
| 外部FFmpeg | `%LOCALAPPDATA%\Transcribe\ffmpeg\ffmpeg.exe` |
| CTranslate2モデル・トークナイザー | `%LOCALAPPDATA%\Transcribe\models\` |
| OpenAI Whisperモデル（新規取得） | `%LOCALAPPDATA%\Transcribe\models\openai-whisper\` |

FFmpegはFFmpeg-BuildsのWindows x64 LGPL static版を選び、同じリリースのSHA-256と照合してから保存します。システム全体のPATHは変更しません。モデルはSystranの固定リビジョンを取得し、保存先・状態・失敗理由を表示します。

基準のモデル重みは **FP16保存の非INT8モデル** です。CPU FP32ではそれを展開して演算し、CPU INT8では読み込み時に量子化します。FP32指定で元のFP32情報を復元するものではなく、事前にINT8化したモデルをFP32へ拡張する構成でもありません。保存精度・実行精度とモデルリビジョンを記録します。

必要なFFmpegとモデル一式の取得後はオフラインで実行できます。保存済みモデルはHubへの更新確認をせず読み込みます。未取得のモデルを選ぶ場合は接続が必要です。明示的に取得も禁止する場合は、起動前に設定します。

```powershell
$env:TRANSCRIBE_OFFLINE = '1'
.\Transcribe.exe
```

不足ファイルがあればオンラインで初期準備するよう案内します。モデル配布元への取得通信に音声を添付しません。検証用に `TRANSCRIBE_DATA_DIR` を指定すると、FFmpegと新モデルの保存先を変更できます。

faster-whisperはbeam_size=1、best_of=5、temperature=0.0〜1.0の段階的フォールバック、condition_on_previous_text=Trueを明示しています。VAD・バッチ推論・単語タイムスタンプは無効です。OpenAI Whisperは従来の20250625版Python APIの認識設定を維持し、task=transcribe、condition_on_previous_text=True、word_timestamps=False、CPUはfp16=False／CUDAはTrueを指定します。best_of／beam_sizeは従来どおり指定しません。両者の認識条件が完全に同一とは限らず、エンジン比較には数値精度やデコード設定の差も含まれます。文字列や時刻の完全一致、いずれかの品質優位を保証しません。

OpenAI Whisperには区間の公開ストリームAPIがないため、従来と同様にtranscribe関数の確定区間・進捗を読み取るアダプターを使用します。内部構造への依存があるため20250625版に固定し、通知と保存をテストします。faster-whisperは公開segment APIを使用します。

## ソースから確認する

Python 3.14 x64を使用します。旧Whisper／PyTorch用の仮想環境と分けてください。

```powershell
git fetch origin
git switch --track origin/feature/faster-whisper-cpu-cuda
py -3.14 -m venv .venv-faster
.\.venv-faster\Scripts\python -m pip install -r requirements.txt
.\.venv-faster\Scripts\python -m pip install -r requirements-torch-cpu.txt
.\.venv-faster\Scripts\python -m pip check
.\.venv-faster\Scripts\python transcribe.py
```

ソース実行でも両エンジンを選択できます。GPUを使う場合は、その環境に追加します。

```powershell
.\.venv-faster\Scripts\python -m pip install -r requirements-cuda.txt
.\.venv-faster\Scripts\python -m pip install -r requirements-torch-cuda.txt
.\.venv-faster\Scripts\python -m pip check
```

ソース実行時はGPU対応構成として扱い、自動／CPU／CUDAを選択できます。CPUを選べばCUDA推論を行いません。

既存の確認用ブランチを取得済みなら `git switch feature/faster-whisper-cpu-cuda` → `git pull --ff-only` 後、同じ環境に上記requirementsを再インストールしてください。NumPyとsetuptoolsはOpenAI Whisper／PyTorchとの互換性を確認した版へ調整しています。CPUだけで使う場合、GPU用requirementsは不要です。

## テスト・実モデル検証・比較

```powershell
.\.venv-faster\Scripts\Activate.ps1
python -m pip install -r requirements-build.txt
python -m unittest discover -s tests -v
python scripts/fetch_smoke_audio.py validation-output/jfk.wav
python transcribe.py --smoke-test validation-output/source.json --audio validation-output/jfk.wav --device cpu
python transcribe.py --smoke-test validation-output/openai.json --audio validation-output/jfk.wav --device cpu --engine openai-whisper
$env:TRANSCRIBE_TEST_BLOCK_NETWORK = '1'
python transcribe.py --smoke-test validation-output/offline.json --audio validation-output/jfk.wav --device cpu --offline
```

公開されている11秒の英語音声をSHA-256で固定し、実モデルの推論・保存・子プロセス終了まで確認します。`--smoke-test` はGUI／トークナイザーの初期化だけでは成功しません。`TRANSCRIBE_TEST_BLOCK_NETWORK` は検証時だけWorkerのソケット接続を禁止し、OS設定を変更しません。オンライン取得時には解除してください。

性能・品質比較、停止試験、ノートPCでの確認項目は [docs/VALIDATION.md](docs/VALIDATION.md) に記載しています。

## EXEビルドとライセンス

CPU版・GPU版は別の仮想環境でビルドします。各環境にrequirements.txtとrequirements-build.txtを入れ、CPU用はrequirements-torch-cpu.txt、GPU用はrequirements-cuda.txtとrequirements-torch-cuda.txtを追加します。CPUビルドにCUDA版PyTorchを混ぜないでください。

```powershell
$env:TRANSCRIBE_BUILD_VARIANT = 'cpu' # GPU用環境では 'cuda'
python -m PyInstaller --clean --noconfirm transcribe.spec
python collect_licenses.py --strict
python scripts/package_release.py --version dev-abcdef0 --variant $env:TRANSCRIBE_BUILD_VARIANT
```

EXEは `dist/Transcribe/Transcribe.exe` に作成します。タグ版では `--version vX.Y.Z` を使用します。ZIPにはLICENSE、README、第三者ライセンス、実依存バージョン一覧、構成マーカーを含め、SHA-256を生成します。CPU版へのCUDA DLL混入、GPU版の必須DLL不足、2GiB以上のZIPをエラーにします。

PyAVの公式wheelにはFFmpegライブラリが含まれますが、このアプリは外部FFmpegとNumPy入力を使用するため、**配布EXEから未使用のPyAVデコーダとそのDLLを除外**します。ビルド時だけfaster-whisperのaudio.pyのav importをデコーダ内へ移し、推論・特徴抽出・認識設定は変更しません。インストール済みパッケージは変更しません。入力ソースの版とSHA-256を確認し、変更内容・ハッシュ・パッチソースを配布物にも記録します。処理は [scripts/prepare_backend.py](scripts/prepare_backend.py) に限定しています。EXE内でPyAVデコーダを直接呼ぶ用途は対象外です。

PyAVを今後同梱する場合は、BSDのPyAV本体に加え、実際のFFmpeg・コーデックの再配布条件と文書を再確認する必要があります。「ffmpeg.exeがない」ことだけでFFmpegライブラリもないと判定しません。

ライセンス収集は両エンジンの実行時依存を起点とし、IntelランタイムやCTranslate2の組み込みライブラリも含めます。wheelに欠けている原文は、版・取得元・ハッシュを記録した [license_sources](license_sources/README.md) から補います。GPU版ではNVIDIAライセンスも収集します。OpenAI Whisper・PyTorch・tiktokenもEXEとライセンス一覧に含みます。

本体の [MITライセンス](LICENSE) を維持します。第三者ソフトウェアと取得モデルにはそれぞれのライセンスが適用されます。

## GitHub Actionsと公開

main／develop／feature/**へのpush、main／develop向けPR、手動実行でCPU・CUDAを独立したWindowsジョブでビルドします。両EXEでtinyモデルの実推論・保存をCPU FP32／INT8／自動設定で検証し、オフライン試験はソケット接続を禁止します。GPUの実推論はGPUのある実機で確認します。

バージョンタグをpushした場合だけ、両ジョブの成功後にCPU／CUDAの基本ZIP・必要なruntime ZIP・SHA-256を同じGitHub Releaseへ公開します。片方が失敗した場合は公開しません。公開済みのタグ・添付ファイルは上書きしません。

この変更の公開手順は、確認用ブランチをローカルで確認 → develop向けPRとマージ → main向けPRとマージ → 最新mainに新しいタグを付けてpush、です。タグ形式は `vX.Y.Z` または `vX.Y.Z-rc.N`／`-beta.N`／`-alpha.N`。タグが指すソースをビルドします。今回の作業ではPR・タグ・リリースを作成しません。
