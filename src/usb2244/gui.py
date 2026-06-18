"""Tkinter GUI for the USB2244 EEPROM programmer."""
from __future__ import annotations

import json
import queue
import threading
import tkinter as tk
from dataclasses import asdict
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import config, formmodel, imagefile, programmer, scsi
from .config import Config
from .fields import FIELDS, GROUP_ORDER

_PROTOCOL_DOC = Path(__file__).resolve().parents[2] / "protocol" / "USB2244-eeprom-map.md"


class App:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        root.title("USB2244 EEPROM Programmer")
        self.vars: dict[str, tk.Variable] = {}
        self.error_labels: dict[str, ttk.Label] = {}
        self.field_labels: dict[str, tk.Label] = {}
        self.choice_value_to_label: dict[str, dict] = {}
        self.choice_label_to_value: dict[str, dict] = {}
        # Factory defaults, used to highlight fields the user has changed.
        self.defaults = formmodel.config_to_values(Config())
        self._normal_label_bg = None
        self._highlight_bg = "#FFF7A8"  # light yellow
        self.base_config = Config()
        self.baseline = formmodel.config_to_values(self.base_config)
        self.device_index: int | None = None
        self.auto_increment = tk.BooleanVar(value=False)
        self.status_var = tk.StringVar(value="ready")
        self.help_var = tk.StringVar(value="Select a field to see its help.")
        self._queue: queue.Queue = queue.Queue()

        self._build_menu()
        self._build_toolbar()
        self._build_device_bar()
        self._build_body()
        self._build_statusbar()

        self.set_values(self.baseline)
        self.refresh_devices()
        self.root.after(100, self._poll_queue)

    # -- construction -----------------------------------------------------
    def _build_menu(self) -> None:
        menubar = tk.Menu(self.root)
        filemenu = tk.Menu(menubar, tearoff=0)
        filemenu.add_command(label="Load Settings…", command=self.load_settings)
        filemenu.add_command(label="Save Settings…", command=self.save_settings)
        filemenu.add_command(label="Restore Defaults", command=self.restore_defaults)
        filemenu.add_separator()
        filemenu.add_command(label="Exit", command=self.root.quit)
        menubar.add_cascade(label="File", menu=filemenu)

        devmenu = tk.Menu(menubar, tearoff=0)
        devmenu.add_command(label="Refresh", command=self.refresh_devices)
        devmenu.add_command(label="Read", command=self.read_device)
        devmenu.add_command(label="Program", command=self.program_device)
        menubar.add_cascade(label="Device", menu=devmenu)

        helpmenu = tk.Menu(menubar, tearoff=0)
        helpmenu.add_command(label="Open EEPROM map", command=self._open_doc)
        helpmenu.add_command(label="About", command=self._about)
        menubar.add_cascade(label="Help", menu=helpmenu)
        self.root.config(menu=menubar)

    def _build_toolbar(self) -> None:
        bar = ttk.Frame(self.root, padding=4)
        bar.pack(side=tk.TOP, fill=tk.X)
        for text, cmd in (("Load", self.load_settings), ("Save", self.save_settings),
                          ("Defaults", self.restore_defaults)):
            ttk.Button(bar, text=text, command=cmd).pack(side=tk.LEFT, padx=2)
        ttk.Separator(bar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=6)
        for text, cmd in (("Read", self.read_device), ("Program", self.program_device)):
            ttk.Button(bar, text=text, command=cmd).pack(side=tk.LEFT, padx=2)

    def _build_device_bar(self) -> None:
        bar = ttk.Frame(self.root, padding=(4, 0))
        bar.pack(side=tk.TOP, fill=tk.X)
        ttk.Label(bar, text="Device:").pack(side=tk.LEFT)
        self.device_combo = ttk.Combobox(bar, state="readonly", width=48)
        self.device_combo.pack(side=tk.LEFT, padx=4)
        self.device_combo.bind("<<ComboboxSelected>>", self._on_device_selected)
        ttk.Button(bar, text="Refresh", command=self.refresh_devices).pack(side=tk.LEFT)

    def _build_body(self) -> None:
        body = ttk.Frame(self.root)
        body.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        # scrollable form on the left
        left = ttk.Frame(body)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        canvas = tk.Canvas(left, borderwidth=0, highlightthickness=0)
        scroll = ttk.Scrollbar(left, orient=tk.VERTICAL, command=canvas.yview)
        form = ttk.Frame(canvas)
        form.bind("<Configure>",
                  lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=form, anchor="nw")
        canvas.configure(yscrollcommand=scroll.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)

        by_group: dict[str, list] = {g: [] for g in GROUP_ORDER}
        for spec in FIELDS:
            by_group[spec.group].append(spec)
        for group in GROUP_ORDER:
            lf = ttk.LabelFrame(form, text=group, padding=6)
            lf.pack(fill=tk.X, padx=6, pady=4)
            for row, spec in enumerate(by_group[group]):
                self._build_field(lf, row, spec)
        ttk.Checkbutton(form, text="Auto-increment serial after each Program",
                        variable=self.auto_increment).pack(anchor="w", padx=10, pady=4)

        # help pane on the right
        right = ttk.LabelFrame(body, text="Help", padding=8)
        right.pack(side=tk.RIGHT, fill=tk.Y)
        ttk.Label(right, textvariable=self.help_var, wraplength=240,
                  justify=tk.LEFT).pack(fill=tk.BOTH, expand=True)

    def _build_field(self, parent, row, spec) -> None:
        # Classic tk.Label (not ttk) so its background can be toggled to flag
        # a field that differs from the factory default.
        label = tk.Label(parent, text=spec.label)
        label.grid(row=row, column=0, sticky="w", pady=1)
        if self._normal_label_bg is None:
            self._normal_label_bg = label.cget("background")
        k = spec.kind
        if k == "bit":
            var = tk.BooleanVar()
            widget = ttk.Checkbutton(parent, variable=var)
        elif k == "choice":
            var = tk.StringVar()
            labels = [lbl for lbl, _ in spec.choices]
            self.choice_label_to_value[spec.key] = {lbl: v for lbl, v in spec.choices}
            self.choice_value_to_label[spec.key] = {v: lbl for lbl, v in spec.choices}
            widget = ttk.Combobox(parent, textvariable=var, values=labels,
                                  state="readonly", width=30)
        elif k in ("mA", "number"):
            var = tk.IntVar()
            widget = ttk.Spinbox(parent, from_=0,
                                 to=(100 if k == "mA" else 255), textvariable=var,
                                 width=10)
        else:
            var = tk.StringVar()
            widget = ttk.Entry(parent, textvariable=var, width=32)
        widget.grid(row=row, column=1, sticky="w", padx=4)
        # Show help on hover (mouse-over) as well as keyboard focus, so the
        # user never has to click/toggle a control to read what it does.
        show = lambda e, s=spec: self._show_help(s)
        widget.bind("<FocusIn>", show)
        widget.bind("<Enter>", show)
        label.bind("<Enter>", show)
        err = ttk.Label(parent, foreground="red")
        err.grid(row=row, column=2, sticky="w")
        self.vars[spec.key] = var
        self.field_labels[spec.key] = label
        self.error_labels[spec.key] = err
        var.trace_add("write", lambda *_a, k=spec.key: self._refresh_highlight(k))

    def _build_statusbar(self) -> None:
        bar = ttk.Frame(self.root, relief=tk.SUNKEN, padding=3)
        bar.pack(side=tk.BOTTOM, fill=tk.X)
        ttk.Label(bar, textvariable=self.status_var).pack(side=tk.LEFT)

    # -- value plumbing ---------------------------------------------------
    def get_values(self) -> dict:
        out = {}
        for spec in FIELDS:
            var = self.vars[spec.key]
            if spec.kind == "choice":
                out[spec.key] = self.choice_label_to_value[spec.key].get(var.get())
            else:
                out[spec.key] = var.get()
        return out

    def set_values(self, values: dict) -> None:
        for spec in FIELDS:
            var = self.vars[spec.key]
            val = values[spec.key]
            if spec.kind == "choice":
                var.set(self.choice_value_to_label[spec.key].get(val, ""))
            else:
                var.set(val)

    def current_config(self) -> Config:
        return formmodel.values_to_config(self.get_values(), base=self.base_config)

    def _refresh_highlight(self, key: str) -> None:
        """Tint a field's label light yellow when it differs from the default."""
        label = self.field_labels.get(key)
        if label is None or self._normal_label_bg is None:
            return
        var = self.vars[key]
        try:
            if key in self.choice_label_to_value:
                cur = self.choice_label_to_value[key].get(var.get())
            else:
                cur = var.get()
        except Exception:
            return  # transient invalid entry (e.g. empty spinbox); leave as-is
        changed = cur != self.defaults.get(key)
        label.configure(
            background=self._highlight_bg if changed else self._normal_label_bg)

    # -- help / dialogs ---------------------------------------------------
    def _show_help(self, spec) -> None:
        self.help_var.set(
            f"{spec.label}\n\nAddress: {spec.address}    Default: {spec.default}\n\n"
            f"{spec.help}")

    def _open_doc(self) -> None:
        messagebox.showinfo("EEPROM map", f"See {_PROTOCOL_DOC}")

    def _about(self) -> None:
        messagebox.showinfo("About", "USB2244 EEPROM Programmer GUI")

    def _set_status(self, text: str) -> None:
        self.status_var.set(text)

    # -- file menu --------------------------------------------------------
    def _confirm_discard(self) -> bool:
        if formmodel.is_dirty(self.get_values(), self.baseline):
            return messagebox.askokcancel("Unsaved changes",
                                          "Discard unsaved changes?")
        return True

    def load_settings(self) -> None:
        if not self._confirm_discard():
            return
        path = filedialog.askopenfilename(filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text())
            cfg = Config(**data)
        except (OSError, ValueError, TypeError) as exc:
            messagebox.showerror("Load failed", f"Could not load settings:\n{exc}")
            self._set_status("load failed")
            return
        self.base_config = cfg
        self.set_values(formmodel.config_to_values(cfg))
        self.baseline = self.get_values()
        self._set_status(f"loaded {Path(path).name}")

    def save_settings(self) -> None:
        errors = formmodel.validate(self.get_values())
        if not self._show_errors(errors):
            return
        path = filedialog.asksaveasfilename(defaultextension=".json",
                                            filetypes=[("JSON", "*.json")])
        if not path:
            return
        cfg = self.current_config()
        Path(path).write_text(json.dumps(asdict(cfg), indent=2))
        self.baseline = self.get_values()
        self._set_status(f"saved {Path(path).name}")

    def restore_defaults(self) -> None:
        if not self._confirm_discard():
            return
        self.base_config = Config()
        self.set_values(formmodel.config_to_values(self.base_config))
        self.baseline = self.get_values()
        self._set_status("defaults restored")

    def _show_errors(self, errors: dict) -> bool:
        for spec in FIELDS:
            self.error_labels[spec.key].config(text=errors.get(spec.key, ""))
        if errors:
            self._set_status(f"{len(errors)} field error(s); fix before continuing")
            return False
        return True

    # -- device bar -------------------------------------------------------
    def refresh_devices(self) -> None:
        try:
            found = scsi.find_usb2244_drives()
        except Exception as exc:  # pragma: no cover - hardware dependent
            self._set_status(f"device scan failed: {exc}")
            found = []
        self._devices = found
        labels = [f"PhysicalDrive{i}: {c.vid:04X}:{c.pid:04X} {c.serial_number}"
                  for i, c in found]
        self.device_combo["values"] = labels
        if found:
            self.device_combo.current(0)
            self.device_index = found[0][0]
            self._set_status(f"{len(found)} board(s) found")
        else:
            self.device_index = None
            self.device_combo.set("")
            if not scsi.is_admin():
                self._set_status("0 boards found — device access needs "
                                 "Administrator (relaunch elevated)")
            else:
                self._set_status("0 boards found")

    def _on_device_selected(self, _event) -> None:
        idx = self.device_combo.current()
        if 0 <= idx < len(self._devices):
            self.device_index = self._devices[idx][0]

    # -- background worker ------------------------------------------------
    def _run_async(self, fn, on_done) -> None:
        self._set_status("working…")

        def worker():
            try:
                self._queue.put((on_done, fn(), None))
            except Exception as exc:  # noqa: BLE001
                self._queue.put((on_done, None, exc))

        threading.Thread(target=worker, daemon=True).start()

    def _poll_queue(self) -> None:
        try:
            while True:
                on_done, result, exc = self._queue.get_nowait()
                on_done(result, exc)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_queue)

    def _require_device(self) -> bool:
        if self.device_index is None:
            extra = ("" if scsi.is_admin() else
                     "\n\nNo boards were detected. Device access requires "
                     "Administrator — relaunch this program elevated.")
            messagebox.showerror("No device",
                                 "No USB2244 board selected." + extra)
            return False
        return True

    # -- device actions ---------------------------------------------------
    def read_device(self) -> None:
        if not self._require_device():
            return
        drive = self.device_index

        def task():
            with scsi.ScsiDrive(drive) as d:
                data = d.read_config()
            return data

        def done(data, exc):
            if exc is not None:
                self._device_error(exc)
                return
            cfg = config.decode(data)
            self.base_config = cfg
            self.set_values(formmodel.config_to_values(cfg))
            self.baseline = self.get_values()
            sig = "ata2 valid" if config.has_valid_signature(data) else "INVALID sig"
            self._set_status(f"read PhysicalDrive{drive} · {sig}")

        self._run_async(task, done)

    def program_device(self) -> None:
        if not self._require_device():
            return
        errors = formmodel.validate(self.get_values())
        if not self._show_errors(errors):
            return
        drive = self.device_index
        cfg = self.current_config()
        image = imagefile.build_eeprom_image(config.encode(cfg))
        if not messagebox.askokcancel(
                "Program (irreversible)",
                f"Program PhysicalDrive{drive}?\n\n"
                f"Serial: {cfg.serial_number}\nVID:PID {cfg.vid:04X}:{cfg.pid:04X}\n"
                f"Product: {cfg.product}\n\nThis is IRREVERSIBLE."):
            return

        def task():
            return programmer.program_image(drive, image)

        def done(result, exc):
            if exc is not None:
                self._device_error(exc)
                return
            if result.verified:
                self._set_status(f"VERIFIED PhysicalDrive{drive}")
                if self.auto_increment.get():
                    cfg.serial_number = config.increment_serial(cfg.serial_number)
                    self.base_config = cfg
                    self.set_values(formmodel.config_to_values(cfg))
                    self.baseline = self.get_values()
            elif result.readback is None:
                self._set_status("write sent but could not verify (re-read failed)")
            else:
                n = len(result.mismatch_offsets)
                self._set_status(f"MISMATCH at {n} byte(s) after write")

        self._run_async(task, done)

    def _device_error(self, exc: Exception) -> None:
        msg = str(exc)
        if "WinError 5" in msg or "Administrator" in msg:
            msg += "\n\nTry running as Administrator (and close USBDM)."
        messagebox.showerror("Error", msg)
        self._set_status("device error")


def main() -> int:
    root = tk.Tk()
    App(root)
    root.mainloop()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
