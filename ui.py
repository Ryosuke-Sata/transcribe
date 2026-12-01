"""TkinterによるGUI画面。"""

import tkinter as tk
from runtime_config import build_variant, DEFAULT_CPU_PRECISION
from tkinter import (
    filedialog,
    messagebox,
    ttk,
)


class TranscribeView:
    """文字起こしアプリのGUI。"""

    MODELS = [
        "tiny",
        "base",
        "small",
        "medium",
        "large",
    ]

    LANGUAGES = {
        "自動判定": None,
        "英語": "en",
        "日本語": "ja",
        "韓国語": "ko",
    }

    DEVICES = {"自動": "auto", "CPU": "cpu", "NVIDIA GPU (CUDA)": "cuda"}
    ENGINES = {"faster-whisper": "faster-whisper", "OpenAI Whisper": "openai-whisper"}
    CPU_PRECISIONS = {"FP32（数値精度を重視）": "float32", "INT8（速度・メモリ効率を重視）": "int8"}

    AUDIO_PATTERNS = "*.m4a *.mp3 *.wav *.flac *.aac *.ogg *.wma"
    VIDEO_PATTERNS = "*.mp4 *.m4v *.mov *.mkv *.avi *.webm *.wmv *.flv *.mpg *.mpeg *.ts *.mts *.m2ts *.3gp"

    MEDIA_FILETYPES = [
        (
            "音声・動画ファイル",
            f"{AUDIO_PATTERNS} {VIDEO_PATTERNS}",
        ),
        (
            "音声ファイル",
            AUDIO_PATTERNS,
        ),
        (
            "動画ファイル",
            VIDEO_PATTERNS,
        ),
        (
            "すべてのファイル",
            "*.*",
        ),
    ]

    def __init__(
        self,
        root,
    ):
        self.root = root

        self.audio_paths = []
        self._running = False

        # =====================================
        # Tkinter変数
        # =====================================

        self.model_var = (
            tk.StringVar(
                value="small"
            )
        )

        self.language_var = (
            tk.StringVar(
                value="自動判定"
            )
        )

        self.device_var = tk.StringVar(value="自動")
        self.engine_var = tk.StringVar(value="faster-whisper")
        self.cpu_precision_var = tk.StringVar(value=next(
            name for name, value in self.CPU_PRECISIONS.items() if value == DEFAULT_CPU_PRECISION
        ))
        self.device_info_var = tk.StringVar(
            value=f"配布構成: {build_variant().upper()} / CPU標準: FP32（品質比較は未実施）"
        )

        self.status_var = (
            tk.StringVar(
                value=(
                    "音声・動画ファイルを"
                    "選択してください。"
                )
            )
        )

        self.progress_var = (
            tk.DoubleVar(
                value=0
            )
        )

        self.progress_percent_var = (
            tk.StringVar(
                value="全体進捗: 0%"
            )
        )

        self.time_progress_var = (
            tk.StringVar(
                value=(
                    "処理位置: "
                    "--:-- / --:--"
                )
            )
        )

        self.latest_text_var = (
            tk.StringVar(
                value=(
                    "まだ文字起こし結果は"
                    "ありません。"
                )
            )
        )

        # =====================================
        # Window
        # =====================================

        self.root.title(
            "Voice Transcription Tool"
        )

        self.root.geometry(
            f"880x{max(600, min(800, self.root.winfo_screenheight() - 100))}"
        )

        self.root.minsize(
            650,
            600,
        )

        self._build_ui()

    def _build_ui(self):
        """GUIを構築する。"""

        main_frame = ttk.Frame(
            self.root,
            padding=20,
        )

        main_frame.pack(
            fill="both",
            expand=True,
        )

        # =====================================
        # Title
        # =====================================

        title_label = ttk.Label(
            main_frame,
            text=(
                "Voice Transcription Tool"
            ),
            font=(
                "",
                18,
                "bold",
            ),
        )

        title_label.pack(
            anchor="w",
            pady=(
                0,
                18,
            ),
        )

        # =====================================
        # Settings
        # =====================================

        settings_frame = ttk.Frame(
            main_frame
        )

        settings_frame.pack(
            fill="x",
            pady=(
                0,
                14,
            ),
        )

        ttk.Label(
            settings_frame,
            text="Whisperモデル:",
        ).grid(
            row=0,
            column=0,
            sticky="w",
        )

        self.model_combo = (
            ttk.Combobox(
                settings_frame,
                textvariable=(
                    self.model_var
                ),
                values=self.MODELS,
                state="readonly",
                width=15,
            )
        )

        self.model_combo.grid(
            row=0,
            column=1,
            padx=(
                10,
                25,
            ),
        )

        ttk.Label(
            settings_frame,
            text="言語:",
        ).grid(
            row=0,
            column=2,
            sticky="w",
        )

        self.language_combo = (
            ttk.Combobox(
                settings_frame,
                textvariable=(
                    self.language_var
                ),
                values=list(
                    self.LANGUAGES.keys()
                ),
                state="readonly",
                width=15,
            )
        )

        self.language_combo.grid(
            row=0,
            column=3,
            padx=(
                10,
                0,
            ),
        )

        ttk.Label(settings_frame, text="処理デバイス:").grid(row=1, column=0, sticky="w", pady=(12, 0))
        values = list(self.DEVICES) if build_variant() == "cuda" else ["自動", "CPU"]
        self.device_combo = ttk.Combobox(
            settings_frame, textvariable=self.device_var, values=values, state="readonly", width=20
        )
        self.device_combo.grid(row=1, column=1, padx=(10, 25), pady=(12, 0))
        self.device_combo.bind("<<ComboboxSelected>>", lambda event: self._update_device_controls())
        ttk.Label(settings_frame, text="CPU計算精度:").grid(row=1, column=2, sticky="w", pady=(12, 0))
        self.cpu_precision_combo = ttk.Combobox(
            settings_frame, textvariable=self.cpu_precision_var,
            values=list(self.CPU_PRECISIONS), state="readonly", width=30
        )
        self.cpu_precision_combo.grid(row=1, column=3, padx=(10, 0), pady=(12, 0))
        ttk.Label(settings_frame, text="推論エンジン:").grid(row=2, column=0, sticky="w", pady=(12, 0))
        self.engine_combo = ttk.Combobox(
            settings_frame, textvariable=self.engine_var, values=list(self.ENGINES),
            state="readonly", width=20,
        )
        self.engine_combo.grid(row=2, column=1, padx=(10, 25), pady=(12, 0))
        self.engine_combo.bind("<<ComboboxSelected>>", lambda event: self._update_device_controls())
        ttk.Label(settings_frame, text="OpenAI: CPU=FP32 / CUDA=FP16").grid(
            row=2, column=2, columnspan=2, sticky="w", pady=(12, 0)
        )
        ttk.Label(settings_frame, textvariable=self.device_info_var, wraplength=790).grid(
            row=3, column=0, columnspan=4, sticky="w", pady=(10, 0)
        )

        # =====================================
        # File selection
        # =====================================

        file_button_frame = (
            ttk.Frame(
                main_frame
            )
        )

        file_button_frame.pack(
            fill="x",
            pady=(
                0,
                8,
            ),
        )

        self.select_button = (
            ttk.Button(
                file_button_frame,
                text=(
                    "音声・動画ファイルを選択"
                ),
                command=(
                    self
                    ._select_audio_files
                ),
            )
        )

        self.select_button.pack(
            side="left"
        )

        self.clear_button = (
            ttk.Button(
                file_button_frame,
                text="選択をクリア",
                command=(
                    self
                    ._clear_audio_files
                ),
            )
        )

        self.clear_button.pack(
            side="left",
            padx=(
                8,
                0,
            ),
        )

        ttk.Label(
            main_frame,
            text=(
                "選択されたファイル:"
            ),
        ).pack(
            anchor="w"
        )

        list_frame = ttk.Frame(
            main_frame
        )

        list_frame.pack(
            fill="both",
            expand=True,
            pady=(
                6,
                14,
            ),
        )

        self.file_listbox = (
            tk.Listbox(
                list_frame,
                height=7,
            )
        )

        self.file_listbox.pack(
            side="left",
            fill="both",
            expand=True,
        )

        file_scrollbar = (
            ttk.Scrollbar(
                list_frame,
                orient="vertical",
                command=(
                    self
                    .file_listbox
                    .yview
                ),
            )
        )

        file_scrollbar.pack(
            side="right",
            fill="y",
        )

        self.file_listbox.configure(
            yscrollcommand=(
                file_scrollbar.set
            )
        )

        # =====================================
        # Start / Stop
        # =====================================

        action_frame = ttk.Frame(
            main_frame
        )

        action_frame.pack(
            fill="x",
            pady=(
                0,
                14,
            ),
        )

        self.start_button = (
            ttk.Button(
                action_frame,
                text=(
                    "文字起こし開始"
                ),
                state="disabled",
            )
        )

        self.start_button.pack(
            side="left",
            fill="x",
            expand=True,
            ipady=5,
        )

        self.stop_button = (
            ttk.Button(
                action_frame,
                text="停止",
                state="disabled",
            )
        )

        self.stop_button.pack(
            side="left",
            padx=(
                8,
                0,
            ),
            ipady=5,
        )

        # =====================================
        # Progress
        # =====================================

        progress_header = (
            ttk.Frame(
                main_frame
            )
        )

        progress_header.pack(
            fill="x",
            pady=(
                0,
                5,
            ),
        )

        ttk.Label(
            progress_header,
            textvariable=(
                self
                .progress_percent_var
            ),
        ).pack(
            side="left"
        )

        ttk.Label(
            progress_header,
            textvariable=(
                self.time_progress_var
            ),
        ).pack(
            side="right"
        )

        self.progress_bar = (
            ttk.Progressbar(
                main_frame,
                variable=(
                    self.progress_var
                ),
                maximum=100,
                mode="determinate",
            )
        )

        self.progress_bar.pack(
            fill="x",
            pady=(
                0,
                8,
            ),
        )

        ttk.Label(
            main_frame,
            textvariable=(
                self.status_var
            ),
            wraplength=730,
        ).pack(
            anchor="w",
            pady=(
                0,
                12,
            ),
        )

        # =====================================
        # Latest transcription
        # =====================================

        ttk.Label(
            main_frame,
            text=(
                "最新の文字起こし:"
            ),
        ).pack(
            anchor="w"
        )

        latest_label = ttk.Label(
            main_frame,
            textvariable=(
                self.latest_text_var
            ),
            wraplength=730,
        )

        latest_label.pack(
            anchor="w",
            fill="x",
            pady=(
                5,
                14,
            ),
        )

        # =====================================
        # Log
        # =====================================

        ttk.Label(
            main_frame,
            text="ログ:",
        ).pack(
            anchor="w"
        )

        log_frame = ttk.Frame(
            main_frame
        )

        log_frame.pack(
            fill="both",
            expand=True,
            pady=(
                6,
                0,
            ),
        )

        self.log_text = tk.Text(
            log_frame,
            height=8,
            wrap="word",
            state="disabled",
        )

        self.log_text.pack(
            side="left",
            fill="both",
            expand=True,
        )

        log_scrollbar = (
            ttk.Scrollbar(
                log_frame,
                orient="vertical",
                command=(
                    self.log_text.yview
                ),
            )
        )

        log_scrollbar.pack(
            side="right",
            fill="y",
        )

        self.log_text.configure(
            yscrollcommand=(
                log_scrollbar.set
            )
        )

    # =========================================
    # File
    # =========================================

    def _select_audio_files(self):
        paths = (
            filedialog
            .askopenfilenames(
                title=(
                    "文字起こしする"
                    "音声・動画ファイルを"
                    "選択してください"
                ),
                filetypes=(
                    self.MEDIA_FILETYPES
                ),
            )
        )

        if not paths:
            return

        added_count = 0

        for path in paths:
            if (
                path
                not in self.audio_paths
            ):
                self.audio_paths.append(
                    path
                )

                self.file_listbox.insert(
                    tk.END,
                    path,
                )

                added_count += 1

        self.status_var.set(
            f"{len(self.audio_paths)} "
            "個のファイルを"
            "選択しています。"
        )

        if added_count:
            self.append_log(
                f"{added_count} "
                "個のファイルを"
                "追加しました。"
            )

        self._update_start_button()

    def _clear_audio_files(self):
        if self._running:
            return

        self.clear_audio_files()

        self.reset_progress_display()

        self.status_var.set(
            "音声・動画ファイルを"
            "選択してください。"
        )

        self.append_log(
            "ファイル選択を"
            "クリアしました。"
        )

    def clear_audio_files(self):
        self.audio_paths.clear()

        self.file_listbox.delete(
            0,
            tk.END,
        )

        self._update_start_button()

    # =========================================
    # Getter
    # =========================================

    def get_audio_paths(self):
        return list(
            self.audio_paths
        )

    def get_device(self):
        return self.DEVICES[self.device_var.get()]

    def get_cpu_precision(self):
        if self.get_engine() == "openai-whisper":
            return "float32"
        return self.CPU_PRECISIONS[self.cpu_precision_var.get()]

    def get_engine(self):
        return self.ENGINES[self.engine_var.get()]

    def reset_device_info(self):
        self.device_info_var.set(
            f"{self.engine_var.get()} / 処理デバイス: 確認中（選択: {self.device_var.get()} / CPU設定: {self.get_cpu_precision()}）"
        )

    def set_device_info(self, info):
        self.device_info_var.set(
            f"構成: {info['variant'].upper()} / 処理デバイス: {info['device_name']} / 計算精度: {info['compute_type']} / "
            f"{info['engine']} {info['engine_version']} / モデル: {info['model']}"
        )

    def _update_device_controls(self):
        self.engine_combo.configure(state="disabled" if self._running else "readonly")
        self.device_combo.configure(state="disabled" if self._running else "readonly")
        self.cpu_precision_combo.configure(
            state="disabled" if self._running or self.get_device() == "cuda" or self.get_engine() == "openai-whisper" else "readonly"
        )

    def get_model(self):
        return (
            self.model_var.get()
        )

    def get_language(self):
        return self.LANGUAGES[
            self.language_var.get()
        ]

    # =========================================
    # Commands
    # =========================================

    def set_start_command(
        self,
        command,
    ):
        self.start_button.configure(
            command=command
        )

    def set_stop_command(
        self,
        command,
    ):
        self.stop_button.configure(
            command=command
        )

    def set_close_command(
        self,
        command,
    ):
        self.root.protocol(
            "WM_DELETE_WINDOW",
            command,
        )

    # =========================================
    # Display
    # =========================================

    def set_status(
        self,
        message,
    ):
        self.status_var.set(
            message
        )

    def set_progress(
        self,
        value,
    ):
        value = max(
            0,
            min(
                100,
                value,
            ),
        )

        self.progress_var.set(
            value
        )

        self.progress_percent_var.set(
            f"全体進捗: "
            f"{value:.0f}%"
        )

    def set_time_progress(
        self,
        current_seconds,
        total_seconds,
    ):
        self.time_progress_var.set(
            "処理位置: "
            f"{self._format_duration(current_seconds)}"
            " / "
            f"{self._format_duration(total_seconds)}"
        )

    def set_latest_text(
        self,
        text,
    ):
        self.latest_text_var.set(
            text
        )

    def reset_progress_display(self):
        self.progress_var.set(
            0
        )

        self.progress_percent_var.set(
            "全体進捗: 0%"
        )

        self.time_progress_var.set(
            "処理位置: "
            "--:-- / --:--"
        )

        self.latest_text_var.set(
            "まだ文字起こし結果は"
            "ありません。"
        )

    # =========================================
    # Progress bar
    # =========================================

    def start_indeterminate_progress(
        self,
    ):
        self.progress_bar.configure(
            mode="indeterminate"
        )

        self.progress_bar.start(
            10
        )

    def stop_indeterminate_progress(
        self,
    ):
        self.progress_bar.stop()

        self.progress_bar.configure(
            mode="determinate"
        )

    # =========================================
    # Log
    # =========================================

    def append_log(
        self,
        message,
    ):
        self.log_text.configure(
            state="normal"
        )

        self.log_text.insert(
            tk.END,
            message + "\n",
        )

        self.log_text.see(
            tk.END
        )

        self.log_text.configure(
            state="disabled"
        )

    # =========================================
    # State
    # =========================================

    def set_running(
        self,
        running,
    ):
        self._running = running
        self._update_device_controls()

        if running:
            self.select_button.configure(
                state="disabled"
            )

            self.clear_button.configure(
                state="disabled"
            )

            self.start_button.configure(
                state="disabled"
            )

            self.stop_button.configure(
                state="normal"
            )

            self.model_combo.configure(
                state="disabled"
            )

            self.language_combo.configure(
                state="disabled"
            )

        else:
            self.select_button.configure(
                state="normal"
            )

            self.clear_button.configure(
                state="normal"
            )

            self.stop_button.configure(
                state="disabled"
            )

            self.model_combo.configure(
                state="readonly"
            )

            self.language_combo.configure(
                state="readonly"
            )

            self._update_start_button()

    def set_stopping(self):
        self.stop_button.configure(
            state="disabled"
        )

    def _update_start_button(self):
        if self._running:
            self.start_button.configure(
                state="disabled"
            )

            return

        if self.audio_paths:
            state = "normal"
        else:
            state = "disabled"

        self.start_button.configure(
            state=state
        )

    # =========================================
    # Dialog
    # =========================================

    def show_info(
        self,
        title,
        message,
    ):
        messagebox.showinfo(
            title,
            message,
        )

    def show_warning(
        self,
        title,
        message,
    ):
        messagebox.showwarning(
            title,
            message,
        )

    def show_error(
        self,
        title,
        message,
    ):
        messagebox.showerror(
            title,
            message,
        )

    # =========================================
    # Tkinter
    # =========================================

    def schedule(
        self,
        milliseconds,
        callback,
    ):
        self.root.after(
            milliseconds,
            callback,
        )

    def close(self):
        self.root.destroy()

    @staticmethod
    def _format_duration(
        seconds,
    ):
        seconds = max(
            0,
            int(seconds),
        )

        hours, remainder = divmod(
            seconds,
            3600,
        )

        minutes, seconds = divmod(
            remainder,
            60,
        )

        if hours:
            return (
                f"{hours:02d}:"
                f"{minutes:02d}:"
                f"{seconds:02d}"
            )

        return (
            f"{minutes:02d}:"
            f"{seconds:02d}"
        )
