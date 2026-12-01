# faster-whisper移行の検証記録

OpenAI Whisperの選択機能を追加した後の確認結果は [ENGINE_SELECTION.md](ENGINE_SELECTION.md) に記載しています。以下は初回移行時点の記録です。

確認日：2026年12月1日。対象：Windows x64、feature/faster-whisper-cpu-cuda。

## 環境と設定

- Windows 11（ビルド26300）、Intel Core Ultra 9 285、24論理コア、RAM約128GB。
- NVIDIA GeForce RTX 5090、VRAM約32GB、ドライバー621.24。
- Python 3.14.0 x64、faster-whisper 1.2.1、CTranslate2 4.9.1、PyInstaller 6.22.2。
- CPU用とCUDA用の別venvでビルド。CPUの実行スレッド数は23。
- モデルはmodel_store.pyの固定リビジョン。保存重みはFP16、実行はCPU FP32／INT8またはCUDA FP16。
- VAD・バッチ・単語タイムスタンプは無効。beam_size=1、best_of=5、temperature=[0,.2,.4,.6,.8,1]、前文脈参照あり。

素材はwhisper.cpp v1.8.3の公開JFK音声（11秒）です。fetch_smoke_audio.pyでSHA-256を確認しました。mediumの性能試験には、このPCMを10回連結した110秒の人工的な反復音声を使いました。自然な講義音声や日本語の品質を代表するものではありません。

音声・結果の外部API送信は行っていません。オフラインEXE試験ではWorkerのソケット接続を禁止しています。

## 実施結果

| 項目 | 結果 |
| --- | --- |
| 回帰テスト | 58件合格。デバイス選択・GPU初期化失敗・モデル失敗・メモリ不足・公開segment処理・保存・停止・ライセンス・ZIP検査を含む |
| CPU版EXE | tiny／base／smallのFP32・INT8、計6条件で実音声推論・保存・Worker終了 |
| GPU版EXE | smallでCPU指定／CUDA指定／自動設定を実行。CUDAと自動ではRTX 5090・FP16を確認 |
| オフライン | 上記9条件すべて、接続を禁止して成功。モデル・トークナイザー・FFmpegは取得済み |
| GPU DLL不足 | CUDA追加wheelなしのソース用venvで自動設定を実行。cuBLAS不足を通知してCPUへ1回切り替え、完走 |
| 既存入力 | WAVと音声付きMP4を実際のTk Controller経由で順次処理し、2件保存。GUIは非表示でイベント処理 |
| 停止 | 実WorkerをCPU／CUDAそれぞれの初期化中・推論中に終了。保存済みテキストを保持、Worker消滅。GUIの停止・再実行も回帰テスト |
| 配布物 | CPU／CUDAのEXE・DLL構成、厳格ライセンス収集、ZIP全メンバー、SHA-256、2GiB未満を検査 |
| GPU処理中の失敗 | 回帰テストで保存保持と自動再試行なしを確認。実機のVRAMを意図的に枯渇させる試験は実施していない |

テストの集計と数値は [validation-results.json](validation-results.json) に記録しています。実装時のローカルアーカイブ名のdev識別子は分岐元コミットを示す検証用ラベルであり、公開版のタグではありません。Actionsでは対象コミットのSHA／タグから配布名を作ります。

## 性能の参考測定

モデル取得は除外し、同じPC・同じ音声・同じ認識設定でウォームアップ1回後、3回の中央値を取りました。表の「推論」は特徴抽出と言語判定を含むtranscribe_audioの実行時間です。モデル初期化、音声抽出、推論を別に記録しています。

| モデル／素材 | 実行 | 初期化 秒 | 推論中央値 秒 | RAMピーク GiB | VRAMピーク GiB |
| --- | --- | ---: | ---: | ---: | ---: |
| small／11秒 | cpu float32 | 1.014 | 1.813 | 1.95 | — |
| small／11秒 | cpu int8_float32 | 0.873 | 1.935 | 0.55 | — |
| small／11秒 | cuda float16 | 13.674 | 0.112 | 0.73 | 3.81 |
| medium／110秒 | cpu float32 | 2.733 | 138.635 | 5.79 | — |
| medium／110秒 | cuda float16 | 14.845 | 12.750 | 1.57 | 5.81 |

RAMは測定プロセスのRSSピークです。GPUのVRAMはNVMLによるデバイス全体の使用量なので、画面表示や他アプリも含みます。モデル単体のVRAM使用量とは扱いません。生の反復測定値・初期化時間・音声抽出時間・VRAM基準値もJSONに残しています。

「計測全体」は初期化＋音声抽出＋ウォームアップ＋3回の推論で、1ファイルのGUI処理時間とは異なります。ファイル読み込み・逐次保存・spawn／終了を含む時間は、EXE試験のelapsed_secondsを参照してください。初期化コストがあるため、短いファイルでGPUの全体時間がCPUより短いとは限りません。

smallのINT8／FP32には速度・メモリの差がありますが、この素材だけで日本語の認識品質やノートPCでの速度を判定しません。mediumでも人工的な反復音声の参考測定であり、講義での性能保証ではありません。

## 要件v0.3の受け入れ状態

| ID | 状態と範囲 |
| --- | --- |
| A01 CPU-onlyノートPC | **実機未検証**。デスクトップではCPU版のtiny／base／small・両精度が完走。16GBノート・電源／熱条件は別途確認が必要 |
| A02 GPU版のCPU動作 | ローカルのCPU指定とCUDA DLL不足時の切り替えを確認。NVIDIA GPUのないWindows runnerではActionsの両版CPU／自動試験で確認する |
| A03 NVIDIA GPU | RTX 5090の実推論、実デバイス名・FP16のdevice_ready情報とログを確認 |
| A04 設定と再初期化 | CPU固定、明示CUDAのエラー、GPU版自動、INT8非対応時の案内、精度／モデル変更後の読み替えを検証 |
| A05 異常系 | DLL不足の実試験＋OOM／モデル／取得失敗などの回帰テスト。GPU以外のモデル失敗ではCPU再試行しない |
| A06 既存機能 | 音声／動画、順次実行、言語情報、時刻・整形・CSV互換保存・flushを検証。日本語の認識品質は未判定 |
| A07 停止と再実行 | CPU／CUDAの初期化中・推論中の停止、保存保持、プロセス終了、GUIでの再実行を検証 |
| A08 オフライン | 取得済みの実モデルを使い、ソケット接続を禁止して両EXEで完走 |
| A09 配布 | ローカルで両版ZIP・ライセンス・SHA-256・サイズを検証。Actionsの結果は各コミットのチェックを参照 |
| A10 品質と標準設定 | **未判定**。本人指定の講義・研究の日本語音声と旧Whisperとの比較が未実施。標準はFP32を維持 |
| A11 性能 | 同じデスクトップでCPU／GPUの参考測定を記録。ノートPC・旧版との比較と実際の日本語講義での性能受け入れは未完了 |

旧版と同等の日本語品質、16GBノートでの完走、すべてのGPUへの対応を、今回の検証結果から保証していません。

## ローカルで確認する順序

まずREADMEの新しい仮想環境で起動し、次を確認してください。

1. 初期値が自動／small／FP32であること。GPU PCでは実行値がCUDA／FP16になること。
2. 同じ音声でCPU FP32・CPU INT8を実行し、設定値と実行値がログに残ること。
3. MP4などの動画と音声を複数選び、各ファイルの.txtに保存されること。再実行で元の.txtを上書きしないこと。
4. モデル初期化中と長い音声の推論中に停止し、保存済みの文が残り、再実行できること。
5. 必要モデルの取得後にネットワークを切っても動作し、未取得モデルでは準備を案内すること。
6. GPU／NPUのない16GB程度のノートでtiny／base／smallを両精度で試すこと。

性能を測る場合は、対象モデルとFFmpegをあらかじめオンラインで取得してください。次のpythonは対象venvで実行します。

```powershell
python scripts/benchmark.py --audio "確認用音声.wav" --report fp32.json --model small --device cpu --condition "PC型番・RAM・電源・室温・音声条件"
python scripts/benchmark.py --audio "確認用音声.wav" --report int8.json --model small --device cpu --cpu-precision int8 --compare fp32.json --condition "同じ条件"
python scripts/benchmark.py --audio "確認用音声.wav" --report cuda.json --model small --device cuda --compare fp32.json --condition "同じPC・GPU・電源・音声"
```

benchmark.pyはオフライン実行で、事前準備が足りない場合はダウンロードせずエラーにします。RAMを採取し、GPUでは取得できればデバイス全体のVRAMも記録します。精度差分は保存しますが、自動で「品質合格」にはしません。

実Workerの停止試験には長めの音声を指定できます。

```powershell
python scripts/validate_stop.py --audio "長い音声.wav" --report stop-init.json --model small --device cuda --phase initialization
python scripts/validate_stop.py --audio "長い音声.wav" --report stop-infer.json --model small --device cuda --phase inference
```

## 日本語品質の判定方針

INT8を標準へ変更する前に、短い日本語・数分以上の講義／研究説明／質問対応・無音を含む素材を本人が指定し、素材と確認箇所を固定します。今回、指定されていない個人の音声を探索・利用していません。

同じ世代のモデル・言語設定・認識条件で、現行Whisper CPU、新FP32、新INT8を比較します。重要語・固有名詞・数字、重要な発言の欠落、繰り返し、無音中の誤認識、タイムスタンプを先に確認項目へ記録します。必要に応じて正解文と文字誤り率も併用しますが、重要語の誤りを平均値だけで見落とさないようにします。

INT8で用途上問題となる誤りが増えていないことを確認してから判定を記録します。許容する差が未決定、品質未確認、不合格の間はFP32を標準のままにします。FP32が必ず正しいという保証や、INT8との完全な文字列一致を合格条件にするものではありません。
