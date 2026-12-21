"""TkinterによるGUI画面。"""

import tkinter as tk
from runtime_config import DEFAULT_CPU_PRECISION
from user_settings import load_settings, save_settings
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
        "large-v3",
    ]

    LANGUAGES = {
        "自動判定": None,
        "英語": "en",
        "日本語": "ja",
        "韓国語": "ko",
    }

    DEVICES = {"CPU": "cpu", "自動（GPU優先）": "auto"}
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

        saved = load_settings()
        self._gpu_available = False
        self._gpu_ready = False
        self._gpu_preparing = False
        self._gpu_preferred = saved["gpu_enabled"]
        self.model_var = (
            tk.StringVar(
                value=saved["model"]
            )
        )

        self.language_var = (
            tk.StringVar(
                value="自動判定"
            )
        )

        self.device_var = tk.StringVar(value="CPU")
        self.cpu_precision_var = tk.StringVar(value=next(
            name for name, value in self.CPU_PRECISIONS.items() if value == DEFAULT_CPU_PRECISION
        ))
        self.device_info_var = tk.StringVar(
            value="処理デバイス: 実行前"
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
        self.model_combo.bind("<<ComboboxSelected>>", lambda event: save_settings(model=self.get_model()))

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

        self.device_label = ttk.Label(settings_frame, text="処理デバイス:")
        self.device_label.grid(row=1, column=0, sticky="w", pady=(12, 0))
        self.device_combo = ttk.Combobox(
            settings_frame, textvariable=self.device_var, values=list(self.DEVICES), state="readonly", width=20
        )
        self.device_combo.grid(row=1, column=1, padx=(10, 25), pady=(12, 0))
        self.device_combo.bind("<<ComboboxSelected>>", lambda event: self._update_device_controls())
        self.precision_label = ttk.Label(settings_frame, text="CPU計算精度:")
        self.precision_label.grid(row=1, column=2, sticky="w", pady=(12, 0))
        self.cpu_precision_combo = ttk.Combobox(
            settings_frame, textvariable=self.cpu_precision_var,
            values=list(self.CPU_PRECISIONS), state="readonly", width=30
        )
        self.cpu_precision_combo.grid(row=1, column=3, padx=(10, 0), pady=(12, 0))
        self.gpu_button = ttk.Button(settings_frame, text="GPUを使う（初回設定）")
        self.gpu_button.grid(row=2, column=0, columnspan=2, sticky="w", pady=(12, 0))
        ttk.Label(settings_frame, textvariable=self.device_info_var, wraplength=790).grid(
            row=3, column=0, columnspan=4, sticky="w", pady=(10, 0)
        )
        self.set_gpu_state(available=False, ready=False)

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
        if not self._gpu_ready:
            return "cpu"
        return self.DEVICES[self.device_var.get()]

    def get_cpu_precision(self):
        return self.CPU_PRECISIONS[self.cpu_precision_var.get()]

    def reset_device_info(self):
        self.device_info_var.set("処理デバイス: 確認中")

    def set_device_info(self, info):
        self.device_info_var.set(
            f"モデル: {info['model']} / 処理デバイス: {info['device_name']} / 計算精度: {info['compute_type']}"
        )

    def _update_device_controls(self):
        self.device_combo.configure(state="disabled" if self._running else "readonly")
        self.gpu_button.configure(
            state="disabled" if self._running or self._gpu_preparing else "normal"
        )
        self.cpu_precision_combo.configure(
            state="disabled" if self._running else "readonly"
        )

    def set_gpu_enable_command(self, command):
        self.gpu_button.configure(command=command)

    def set_gpu_state(self, available, ready, prefer_auto=False):
        """Show optional controls only when the driver and runtime warrant them."""
        self._gpu_available = bool(available)
        self._gpu_ready = bool(available and ready)
        if self._gpu_ready:
            if (prefer_auto or self._gpu_preferred) and not self._running:
                self.device_var.set("自動（GPU優先）")
        else:
            self.device_var.set("CPU")

        if self._gpu_ready:
            self.device_label.grid()
            self.device_combo.grid()
            self.precision_label.grid_configure(row=1, column=2)
            self.cpu_precision_combo.grid_configure(row=1, column=3)
        else:
            self.device_label.grid_remove()
            self.device_combo.grid_remove()
            self.precision_label.grid_configure(row=1, column=0)
            self.cpu_precision_combo.grid_configure(row=1, column=1)

        if self._gpu_available and not self._gpu_ready:
            self.gpu_button.grid()
        else:
            self.gpu_button.grid_remove()
        self._update_device_controls()

    def set_gpu_preparing(self, preparing):
        self._gpu_preparing = preparing
        self._update_device_controls()

    def can_prepare_gpu(self):
        return self._gpu_available and not self._gpu_ready

    def confirm_gpu_download(self):
        return messagebox.askyesno(
            "GPUの初回設定",
            "GPUを使うため、追加のライブラリを取得します。\n"
            "初回のダウンロード量は最大約1.3 GBです。続けますか？",
            parent=self.root,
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
