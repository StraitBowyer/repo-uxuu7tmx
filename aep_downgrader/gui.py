"""Tkinter GUI for the AEP / FFX downgrader.

Drag-and-drop is provided by ``tkinterdnd2`` when available; otherwise the app
falls back to the "Add files..." button so it always works.
"""

from __future__ import annotations

import queue
import threading
from pathlib import Path
from tkinter import (
    BOTH,
    END,
    LEFT,
    W,
    X,
    BooleanVar,
    StringVar,
    Tk,
    filedialog,
    messagebox,
    ttk,
)
from tkinter.scrolledtext import ScrolledText

from .core import DowngradeError, downgrade_file, read_info
from .versions import AE_VERSIONS, MIN_TARGET_YEAR

try:  # optional drag-and-drop support
    from tkinterdnd2 import DND_FILES, TkinterDnD  # type: ignore

    _DND_AVAILABLE = True
except Exception:  # pragma: no cover - depends on environment
    _DND_AVAILABLE = False

SUPPORTED_EXT = (".aep", ".ffx")
TARGET_YEARS = [v.year for v in AE_VERSIONS if v.year >= MIN_TARGET_YEAR]


class DowngraderApp:
    def __init__(self, root: Tk) -> None:
        self.root = root
        self.root.title("AEP / FFX Downgrader")
        self.root.geometry("720x560")
        self.root.minsize(620, 500)

        self.files: list[Path] = []
        self.target_year = StringVar(value=str(MIN_TARGET_YEAR))
        self.output_mode = StringVar(value="same")  # "same" or "custom"
        self.output_dir = StringVar(value="")
        self.overwrite = BooleanVar(value=False)
        self._queue: "queue.Queue[tuple[str, str]]" = queue.Queue()

        self._build_ui()
        self.root.after(100, self._drain_queue)

    # ---- UI construction -------------------------------------------------
    def _build_ui(self) -> None:
        pad = {"padx": 10, "pady": 6}

        header = ttk.Label(
            self.root,
            text="Понижение версии проектов After Effects (.aep) и пресетов (.ffx)",
            font=("Segoe UI", 11, "bold"),
        )
        header.pack(anchor=W, **pad)

        # Drop zone / file list
        drop_frame = ttk.LabelFrame(self.root, text="Файлы")
        drop_frame.pack(fill=BOTH, expand=True, **pad)

        hint = (
            "Перетащите сюда .aep / .ffx файлы"
            if _DND_AVAILABLE
            else "Нажмите «Добавить файлы» — перетаскивание недоступно в этой сборке"
        )
        self.drop_label = ttk.Label(drop_frame, text=hint, foreground="#555")
        self.drop_label.pack(anchor=W, padx=8, pady=(8, 4))

        self.file_list = ScrolledText(drop_frame, height=8, wrap="none")
        self.file_list.configure(state="disabled")
        self.file_list.pack(fill=BOTH, expand=True, padx=8, pady=(0, 8))

        if _DND_AVAILABLE:
            self.file_list.drop_target_register(DND_FILES)  # type: ignore[attr-defined]
            self.file_list.dnd_bind("<<Drop>>", self._on_drop)  # type: ignore[attr-defined]

        btn_row = ttk.Frame(drop_frame)
        btn_row.pack(fill=X, padx=8, pady=(0, 8))
        ttk.Button(btn_row, text="Добавить файлы...", command=self._browse_files).pack(side=LEFT)
        ttk.Button(btn_row, text="Добавить папку...", command=self._browse_folder).pack(side=LEFT, padx=6)
        ttk.Button(btn_row, text="Очистить", command=self._clear_files).pack(side=LEFT)

        # Options
        opts = ttk.LabelFrame(self.root, text="Параметры")
        opts.pack(fill=X, **pad)

        row1 = ttk.Frame(opts)
        row1.pack(fill=X, padx=8, pady=6)
        ttk.Label(row1, text="Целевая версия:").pack(side=LEFT)
        self.version_combo = ttk.Combobox(
            row1,
            textvariable=self.target_year,
            values=[str(y) for y in TARGET_YEARS],
            state="readonly",
            width=8,
        )
        self.version_combo.pack(side=LEFT, padx=6)
        ttk.Checkbutton(row1, text="Перезаписывать существующие", variable=self.overwrite).pack(side=LEFT, padx=12)

        row2 = ttk.Frame(opts)
        row2.pack(fill=X, padx=8, pady=6)
        ttk.Radiobutton(row2, text="Рядом с исходником", variable=self.output_mode, value="same", command=self._toggle_output).pack(side=LEFT)
        ttk.Radiobutton(row2, text="В папку:", variable=self.output_mode, value="custom", command=self._toggle_output).pack(side=LEFT, padx=(12, 4))
        self.output_entry = ttk.Entry(row2, textvariable=self.output_dir, width=40, state="disabled")
        self.output_entry.pack(side=LEFT, padx=4)
        self.output_btn = ttk.Button(row2, text="...", width=3, command=self._browse_output, state="disabled")
        self.output_btn.pack(side=LEFT)

        # Action + progress
        action = ttk.Frame(self.root)
        action.pack(fill=X, **pad)
        self.run_btn = ttk.Button(action, text="Понизить версию", command=self._run)
        self.run_btn.pack(side=LEFT)
        self.progress = ttk.Progressbar(action, mode="determinate")
        self.progress.pack(side=LEFT, fill=X, expand=True, padx=10)

        # Log
        log_frame = ttk.LabelFrame(self.root, text="Журнал")
        log_frame.pack(fill=BOTH, expand=True, **pad)
        self.log = ScrolledText(log_frame, height=8, state="disabled", wrap="word")
        self.log.pack(fill=BOTH, expand=True, padx=8, pady=8)

    # ---- helpers ---------------------------------------------------------
    def _toggle_output(self) -> None:
        custom = self.output_mode.get() == "custom"
        state = "normal" if custom else "disabled"
        self.output_entry.configure(state=state)
        self.output_btn.configure(state=state)

    def _log(self, message: str) -> None:
        self.log.configure(state="normal")
        self.log.insert(END, message + "\n")
        self.log.see(END)
        self.log.configure(state="disabled")

    def _refresh_file_list(self) -> None:
        self.file_list.configure(state="normal")
        self.file_list.delete("1.0", END)
        for f in self.files:
            self.file_list.insert(END, str(f) + "\n")
        self.file_list.configure(state="disabled")

    def _add_paths(self, paths: list[Path]) -> None:
        added = 0
        for p in paths:
            if p.is_dir():
                for ext in SUPPORTED_EXT:
                    for found in p.rglob(f"*{ext}"):
                        if found not in self.files:
                            self.files.append(found)
                            added += 1
            elif p.suffix.lower() in SUPPORTED_EXT and p not in self.files:
                self.files.append(p)
                added += 1
        if added:
            self._refresh_file_list()
            self._log(f"Добавлено файлов: {added} (всего {len(self.files)}).")
        else:
            self._log("Не найдено подходящих .aep / .ffx файлов.")

    # ---- events ----------------------------------------------------------
    def _on_drop(self, event) -> None:  # pragma: no cover - GUI event
        paths = [Path(p) for p in self.root.tk.splitlist(event.data)]
        self._add_paths(paths)

    def _browse_files(self) -> None:
        selected = filedialog.askopenfilenames(
            title="Выберите .aep / .ffx файлы",
            filetypes=[("After Effects", "*.aep *.ffx"), ("Все файлы", "*.*")],
        )
        if selected:
            self._add_paths([Path(p) for p in selected])

    def _browse_folder(self) -> None:
        folder = filedialog.askdirectory(title="Выберите папку с файлами")
        if folder:
            self._add_paths([Path(folder)])

    def _browse_output(self) -> None:
        folder = filedialog.askdirectory(title="Папка для результата")
        if folder:
            self.output_dir.set(folder)

    def _clear_files(self) -> None:
        self.files.clear()
        self._refresh_file_list()
        self._log("Список файлов очищен.")

    # ---- run -------------------------------------------------------------
    def _run(self) -> None:
        if not self.files:
            messagebox.showwarning("Нет файлов", "Сначала добавьте .aep / .ffx файлы.")
            return
        if self.output_mode.get() == "custom" and not self.output_dir.get():
            messagebox.showwarning("Нет папки", "Укажите папку для результата.")
            return

        year = int(self.target_year.get())
        from .versions import version_for_year

        target = version_for_year(year)
        out_dir = self.output_dir.get() if self.output_mode.get() == "custom" else None

        self.run_btn.configure(state="disabled")
        self.progress.configure(maximum=len(self.files), value=0)
        self._log("")
        self._log(f"=== Старт: понижение до After Effects {year} ===")

        worker = threading.Thread(
            target=self._worker,
            args=(list(self.files), target, out_dir, self.overwrite.get()),
            daemon=True,
        )
        worker.start()

    def _worker(self, files, target, out_dir, overwrite) -> None:
        ok = fail = skipped = 0
        seen_warnings: set[str] = set()
        for path in files:
            try:
                info = read_info(path)
                result = downgrade_file(
                    path, target, output_dir=out_dir, overwrite=overwrite
                )
                if result.changed:
                    self._queue.put((
                        "log",
                        f"OK  {path.name}: {info.display_version} -> AE {target.year}  →  {result.output_path.name}",
                    ))
                    ok += 1
                else:
                    self._queue.put((
                        "log",
                        f"—   {path.name}: уже {info.display_version} (<= {target.year}), скопирован без изменений",
                    ))
                    skipped += 1
                    # still writes an output copy for consistency
                for w in result.warnings:
                    if w not in seen_warnings:
                        seen_warnings.add(w)
            except DowngradeError as e:
                self._queue.put(("log", f"FAIL {path.name}: {e}"))
                fail += 1
            except Exception as e:  # pragma: no cover
                self._queue.put(("log", f"FAIL {path.name}: неожиданная ошибка: {e}"))
                fail += 1
            self._queue.put(("tick", ""))

        for w in seen_warnings:
            self._queue.put(("log", f"⚠ {w}"))
        self._queue.put((
            "done",
            f"Готово. Успешно: {ok}, без изменений: {skipped}, ошибок: {fail}.",
        ))

    def _drain_queue(self) -> None:
        try:
            while True:
                kind, payload = self._queue.get_nowait()
                if kind == "log":
                    self._log(payload)
                elif kind == "tick":
                    self.progress.step(1)
                elif kind == "done":
                    self._log(payload)
                    self.run_btn.configure(state="normal")
        except queue.Empty:
            pass
        self.root.after(100, self._drain_queue)


def main() -> None:
    root = TkinterDnD.Tk() if _DND_AVAILABLE else Tk()
    try:
        ttk.Style().theme_use("clam")
    except Exception:
        pass
    DowngraderApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
