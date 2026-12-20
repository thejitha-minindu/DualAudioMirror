from __future__ import annotations

import queue
import threading
import tkinter as tk
from collections import Counter
from tkinter import ttk
from typing import Dict, List, Optional, Sequence, Tuple

from .scanner import cancel_scans, scan_devices
from .devices import (
    default_outputs,
    default_source,
    make_route,
    output_by_key,
    route_signature,
    source_by_key,
)
from .engine import AudioEngine
from .models import DeviceCatalog, OutputDevice, RouteConfig, SourceDevice


class MirrorApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Dual Audio Mirror")
        self.root.geometry("840x760")
        self.root.minsize(720, 660)
        self.engine = AudioEngine()
        self.catalog = DeviceCatalog()
        self._refresh_results: queue.Queue[Tuple[Optional[DeviceCatalog], Optional[str]]] = queue.Queue()
        self._refreshing = False
        self._closing = False
        self._updating = False
        self._engine_state = "stopped"
        self._source_map: Dict[str, SourceDevice] = {}
        self._output_maps: List[Dict[str, OutputDevice]] = [{}, {}]
        self._source_labels: Dict[str, str] = {}
        self._output_labels: List[Dict[str, str]] = [{}, {}]
        self._source_keys_by_label: Dict[str, str] = {}
        self._output_keys_by_label: List[Dict[str, str]] = [{}, {}]
        self._poll_job: Optional[str] = None
        self._auto_refresh_job: Optional[str] = None

        self.source_var = tk.StringVar()
        self.output_vars = [tk.StringVar(), tk.StringVar()]
        self.volume_vars = [tk.DoubleVar(value=80.0), tk.DoubleVar(value=80.0)]
        self.volume_labels = [tk.StringVar(value="80%"), tk.StringVar(value="80%")]
        self.delay_vars = [tk.IntVar(value=0), tk.IntVar(value=0)]
        self.delay_labels = [tk.StringVar(value="0 ms"), tk.StringVar(value="0 ms")]
        self._delay_hint = "Tip: add ~150-250 ms delay to wired output to sync with Bluetooth."
        self.output_telemetry_vars = [
            tk.StringVar(value=self._delay_hint),
            tk.StringVar(value=self._delay_hint),
        ]
        self._telemetry_tick = 0
        self.mute_vars = [tk.BooleanVar(value=False), tk.BooleanVar(value=False)]
        self.status_var = tk.StringVar(value="Loading WASAPI devices...")
        self.source_detail_var = tk.StringVar()
        self.output_detail_vars = [tk.StringVar(), tk.StringVar()]

        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.refresh_devices()
        self._poll_job = self.root.after(100, self._poll_ui)
        self._auto_refresh_job = self.root.after(5000, self._auto_refresh)

    def _build_ui(self) -> None:
        style = ttk.Style()
        if "clam" in style.theme_names():
            style.theme_use("clam")
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        outer = ttk.Frame(self.root, padding=16)
        outer.grid(row=0, column=0, sticky="nsew")
        outer.columnconfigure(0, weight=1)

        ttk.Label(outer, text="Dual Audio Mirror", font=("Segoe UI", 20, "bold")).grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(
            outer,
            text="WASAPI loopback → two independently controlled outputs",
            font=("Segoe UI", 10),
        ).grid(row=1, column=0, sticky="w", pady=(2, 14))

        source_frame = ttk.LabelFrame(outer, text="1. Windows audio source", padding=12)
        source_frame.grid(row=2, column=0, sticky="ew", pady=(0, 12))
        source_frame.columnconfigure(0, weight=1)
        self.source_combo = ttk.Combobox(source_frame, textvariable=self.source_var, state="readonly")
        self.source_combo.grid(row=0, column=0, sticky="ew")
        self.source_combo.bind("<<ComboboxSelected>>", self._selection_changed)
        self.refresh_button = ttk.Button(source_frame, text="Refresh devices", command=self.refresh_devices)
        self.refresh_button.grid(row=0, column=1, padx=(10, 0))
        ttk.Label(
            source_frame, textvariable=self.source_detail_var, wraplength=730, justify="left"
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))

        outputs_frame = ttk.LabelFrame(outer, text="2. Output devices", padding=12)
        outputs_frame.grid(row=3, column=0, sticky="ew", pady=(0, 12))
        outputs_frame.columnconfigure(0, weight=1)
        outputs_frame.columnconfigure(1, weight=1)
        self.output_combos: List[ttk.Combobox] = []
        self.volume_scales: List[ttk.Scale] = []
        self.test_buttons: List[ttk.Button] = []
        for slot in range(2):
            card = ttk.Frame(outputs_frame, padding=10, relief="groove")
            card.grid(row=0, column=slot, sticky="nsew", padx=(0 if slot == 0 else 6, 6 if slot == 0 else 0))
            card.columnconfigure(0, weight=1)
            ttk.Label(card, text=f"Output {slot + 1}", font=("Segoe UI", 11, "bold")).grid(
                row=0, column=0, columnspan=3, sticky="w", pady=(0, 8)
            )
            combo = ttk.Combobox(card, textvariable=self.output_vars[slot], state="readonly")
            combo.grid(row=1, column=0, columnspan=3, sticky="ew")
            combo.bind("<<ComboboxSelected>>", self._selection_changed)
            self.output_combos.append(combo)
            ttk.Label(card, textvariable=self.output_detail_vars[slot], wraplength=340).grid(
                row=2, column=0, columnspan=3, sticky="w", pady=(6, 10)
            )
            ttk.Label(card, text="Volume").grid(row=3, column=0, sticky="w")
            scale = ttk.Scale(
                card,
                from_=0,
                to=100,
                orient="horizontal",
                variable=self.volume_vars[slot],
                command=lambda value, index=slot: self._volume_changed(index, value),
            )
            scale.grid(row=3, column=1, sticky="ew", padx=8)
            card.columnconfigure(1, weight=1)
            ttk.Label(card, textvariable=self.volume_labels[slot], width=5).grid(row=3, column=2, sticky="e")
            self.volume_scales.append(scale)

            ttk.Label(card, text="Sync delay").grid(row=4, column=0, sticky="w", pady=(8, 0))
            delay_row = ttk.Frame(card)
            delay_row.grid(row=4, column=1, sticky="ew", padx=8, pady=(8, 0))
            delay_row.columnconfigure(1, weight=1)
            ttk.Button(
                delay_row,
                text="-10",
                width=4,
                command=lambda index=slot: self._nudge_delay(index, -10),
            ).grid(row=0, column=0, padx=(0, 4))
            delay_scale = ttk.Scale(
                delay_row,
                from_=0,
                to=500,
                orient="horizontal",
                variable=self.delay_vars[slot],
                command=lambda value, index=slot: self._delay_changed(index, value),
            )
            delay_scale.grid(row=0, column=1, sticky="ew")
            ttk.Button(
                delay_row,
                text="+10",
                width=4,
                command=lambda index=slot: self._nudge_delay(index, 10),
            ).grid(row=0, column=2, padx=(4, 0))
            ttk.Label(card, textvariable=self.delay_labels[slot], width=7, anchor="e").grid(
                row=4, column=2, sticky="e", pady=(8, 0)
            )

            mute = ttk.Checkbutton(
                card,
                text="Mute",
                variable=self.mute_vars[slot],
                command=lambda index=slot: self._mute_changed(index),
            )
            mute.grid(row=5, column=0, sticky="w", pady=(10, 0))
            test = ttk.Button(card, text="Test tone", command=lambda index=slot: self._test_tone(index), state="disabled")
            test.grid(row=5, column=1, columnspan=2, sticky="e", pady=(10, 0))
            self.test_buttons.append(test)

            ttk.Label(
                card,
                textvariable=self.output_telemetry_vars[slot],
                font=("Segoe UI", 8),
                foreground="#555555",
                wraplength=360,
                justify="left",
            ).grid(row=6, column=0, columnspan=3, sticky="w", pady=(8, 0))

        controls = ttk.Frame(outer)
        controls.grid(row=4, column=0, sticky="ew", pady=(0, 10))
        controls.columnconfigure(1, weight=1)
        self.start_button = ttk.Button(controls, text="Start", command=self._start_or_stop)
        self.start_button.grid(row=0, column=0, sticky="w")
        self.restart_button = ttk.Button(controls, text="Restart audio", command=self._restart, state="disabled")
        self.restart_button.grid(row=0, column=1, sticky="w", padx=10)
        ttk.Label(controls, textvariable=self.status_var, wraplength=570, justify="left").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(10, 0)
        )

        note = (
            "Setup: prefer a virtual endpoint (VB-CABLE or Voicemeeter Input) as Windows output rather than a muted physical speaker endpoint, "
            "then choose its matching [Loopback] source above. The driver endpoint—not this app—appears in Windows Sound.\n"
            "Use the Sync delay slider (live while running) on the wired output (~150-250 ms) to align with Bluetooth. "
            "Background device scanning pauses while audio is active to prevent dropouts."
        )
        ttk.Label(outer, text=note, wraplength=780, justify="left", foreground="#444444").grid(
            row=5, column=0, sticky="w"
        )

    def _refresh_worker(self) -> None:
        try:
            # A fresh child process avoids this process's Python-side device
            # cache while active WASAPI streams remain open. Windows native
            # hot-plug refresh behavior still needs device testing.
            catalog = scan_devices()
            self._refresh_results.put((catalog, None))
        except Exception as exc:
            self._refresh_results.put((None, str(exc)))

    def refresh_devices(self) -> None:
        if self._refreshing or self._closing:
            return
        self._refreshing = True
        self.refresh_button.configure(state="disabled")
        threading.Thread(target=self._refresh_worker, name="WASAPI device refresh", daemon=True).start()

    def _auto_refresh(self) -> None:
        if self._closing:
            return
        # Skip spawning a fresh PortAudio probe subprocess while audio streams
        # are active; PortAudio health checks detect real device disconnects.
        if not self.engine.is_active():
            self.refresh_devices()
        self._auto_refresh_job = self.root.after(5000, self._auto_refresh)

    def _poll_ui(self) -> None:
        if self._closing:
            return
        while True:
            try:
                catalog, error = self._refresh_results.get_nowait()
            except queue.Empty:
                break
            self._refreshing = False
            if not self.engine.is_active():
                self.refresh_button.configure(state="normal")
            if error:
                self.status_var.set(f"Device refresh failed: {error}")
            elif catalog is not None:
                self._catalog_changed(catalog)
        for event in self.engine.poll_events():
            self._handle_engine_event(event)
        self._telemetry_tick += 1
        if self._engine_state == "running" and self._telemetry_tick >= 3:
            self._telemetry_tick = 0
            self._update_telemetry()
        self._poll_job = self.root.after(100, self._poll_ui)

    def _update_telemetry(self) -> None:
        stats = self.engine.channel_stats()
        for slot in range(min(2, len(stats))):
            item = stats[slot]
            text = (
                f"Buffer: {item['buffered_ms']} ms (target {item['target_ms']} ms)"
                f" | Drift: {item['drift_ppm']:+d} ppm"
                f" | Underruns: {item['underflow_events']}"
                f" | Drops: {item['overflow_events']}"
            )
            self.output_telemetry_vars[slot].set(text)

    @staticmethod
    def _labels_for(items: Sequence[SourceDevice] | Sequence[OutputDevice], kind: str) -> Tuple[Dict[str, str], Dict[str, str]]:
        counts = Counter(item.name for item in items)
        labels: Dict[str, str] = {}
        keys_by_label: Dict[str, str] = {}
        for item in items:
            index = item.loopback_index if kind == "source" else item.index
            label = f"{item.name}  —  {item.sample_rate} Hz / {item.channels} ch"
            if kind == "source" and item.render_index is None:  # type: ignore[union-attr]
                label += "  [unmatched; unavailable]"
            if counts[item.name] > 1:
                label += f"  [index {index}]"
            base = label
            suffix = 2
            while label in keys_by_label:
                label = f"{base}  ({suffix})"
                suffix += 1
            labels[item.key] = label
            keys_by_label[label] = item.key
        return labels, keys_by_label

    def _catalog_changed(self, catalog: DeviceCatalog) -> None:
        old_source_key = self._current_source_key()
        old_output_keys = [self._current_output_key(slot) for slot in range(2)]
        old_config = self._current_config()
        old_signature = route_signature(old_config) if old_config else None

        self.catalog = catalog
        preserve_missing = self.engine.is_active()
        missing: List[str] = []
        if old_source_key and source_by_key(catalog, old_source_key) is None:
            missing.append(old_source_key)
        for key in old_output_keys:
            if key and output_by_key(catalog, key) is None:
                missing.append(key)

        self._rebuild_device_views(preserve_missing=preserve_missing)
        new_config = self._current_config()
        if self.engine.is_active() and old_config is not None:
            if missing:
                self.engine.stop()
                self.status_var.set(
                    "A selected audio device was removed. Reconnect it or choose another device, then Start."
                )
            elif new_config is not None and route_signature(new_config) != old_signature:
                self.engine.restart(new_config)
                self.status_var.set("Audio device layout changed; restarting the streams safely...")

    def _rebuild_device_views(self, preserve_missing: bool = False) -> None:
        old_source_key = self._current_source_key()
        old_output_keys = [self._current_output_key(slot) for slot in range(2)]
        self._updating = True
        try:
            self._source_map = {source.key: source for source in self.catalog.sources}
            self._source_labels, self._source_keys_by_label = self._labels_for(
                self.catalog.sources, "source"
            )
            source_values = ["Select a loopback source"] + list(self._source_keys_by_label)
            self.source_combo.configure(values=source_values)

            default = default_source(self.catalog)
            if old_source_key in self._source_map:
                selected_source = old_source_key
            elif preserve_missing and old_source_key:
                selected_source = ""
            elif default is not None:
                selected_source = default.key
            else:
                selected_source = ""
            self.source_var.set(self._source_labels.get(selected_source, "Select a loopback source"))

            selected_source_device = self._source_map.get(selected_source)
            default_first, default_second = default_outputs(self.catalog, selected_source_device)
            defaults = [default_first, default_second]
            for slot in range(2):
                output_items = [output for output in self.catalog.outputs]
                self._output_maps[slot] = {output.key: output for output in output_items}
                labels, keys_by_label = self._labels_for(output_items, "output")
                self._output_labels[slot] = labels
                self._output_keys_by_label[slot] = keys_by_label
                values = ["Select an output"] + list(keys_by_label)
                self.output_combos[slot].configure(values=values)
                old_key = old_output_keys[slot]
                if old_key in self._output_maps[slot]:
                    selected = old_key
                elif preserve_missing and old_key:
                    selected = ""
                elif defaults[slot] is not None and defaults[slot].key in self._output_maps[slot]:
                    selected = defaults[slot].key  # type: ignore[union-attr]
                else:
                    selected = ""
                # Do not leave the same physical endpoint selected twice.
                other_key = self._current_output_key(1 - slot) if slot == 1 else ""
                if selected and selected == other_key:
                    selected = ""
                self.output_vars[slot].set(self._output_labels[slot].get(selected, "Select an output"))
        finally:
            self._updating = False
        self._update_device_details()

    def _update_device_details(self) -> None:
        source = source_by_key(self.catalog, self._current_source_key())
        if source is None:
            self.source_detail_var.set(
                "No matching WASAPI loopback source selected. Install VB-CABLE separately or choose another [Loopback] device."
            )
        else:
            endpoint = source.render_name or "unidentified Windows playback endpoint"
            self.source_detail_var.set(
                f"Windows playback endpoint: {endpoint}\n"
                f"Capture input: {source.name} ({source.sample_rate} Hz, {source.channels} channel(s))"
            )
        for slot in range(2):
            output = output_by_key(self.catalog, self._current_output_key(slot))
            if output is None:
                self.output_detail_vars[slot].set("Choose a WASAPI rendering endpoint.")
            else:
                virtual = "  •  virtual endpoint (avoid feedback)" if output.is_virtual else ""
                self.output_detail_vars[slot].set(
                    f"Native stream format: {output.sample_rate} Hz / {output.channels} channel(s){virtual}"
                )

    def _current_source_key(self) -> str:
        return self._source_keys_by_label.get(self.source_var.get(), "")

    def _current_output_key(self, slot: int) -> str:
        return self._output_keys_by_label[slot].get(self.output_vars[slot].get(), "")

    def _current_config(self) -> Optional[RouteConfig]:
        try:
            return make_route(
                self.catalog,
                self._current_source_key(),
                [self._current_output_key(0), self._current_output_key(1)],
            )
        except (ValueError, TypeError):
            return None

    def _selection_changed(self, _event: object = None) -> None:
        if not self._updating:
            self._update_device_details()

    def _start_or_stop(self) -> None:
        if self.engine.is_active():
            self.engine.stop()
            return
        config = self._current_config()
        if config is None:
            self.status_var.set(
                "Select a loopback source and two different output devices before starting."
            )
            return
        self.engine.start(config)

    def _restart(self) -> None:
        config = self._current_config()
        if config is None:
            self.status_var.set("Cannot restart: the current device selection is incomplete.")
            return
        self.engine.restart(config)

    def _volume_changed(self, slot: int, value: object) -> None:
        if self._updating:
            return
        try:
            volume = float(value)
        except (TypeError, ValueError):
            return
        self.volume_labels[slot].set(f"{int(round(volume))}%")
        self.engine.set_control(slot, volume / 100.0, self.mute_vars[slot].get())

    def _delay_changed(self, slot: int, value: object) -> None:
        if self._updating:
            return
        try:
            delay_ms = int(round(float(value)))
        except (TypeError, ValueError):
            return
        delay_ms = max(0, min(500, delay_ms))
        self.delay_labels[slot].set(f"{delay_ms} ms")
        self.engine.set_delay_ms(slot, float(delay_ms))

    def _nudge_delay(self, slot: int, delta: int) -> None:
        current = int(self.delay_vars[slot].get())
        updated = max(0, min(500, current + delta))
        self.delay_vars[slot].set(updated)
        self.delay_labels[slot].set(f"{updated} ms")
        self.engine.set_delay_ms(slot, float(updated))

    def _mute_changed(self, slot: int) -> None:
        if self._updating:
            return
        self.engine.set_control(
            slot, self.volume_vars[slot].get() / 100.0, self.mute_vars[slot].get()
        )

    def _test_tone(self, slot: int) -> None:
        self.engine.test_tone(slot)
        self.status_var.set(
            f"Test tone requested for Output {slot + 1} (2 seconds; volume and mute apply)."
        )

    def _handle_engine_event(self, event: Tuple[str, object]) -> None:
        kind, payload = event
        if kind == "error":
            self.status_var.set(f"Audio error: {payload}")
            return
        if kind != "state":
            return
        state, message = payload  # type: ignore[misc]
        self._engine_state = state
        active = state in {"starting", "running", "stopping"}
        self.start_button.configure(text="Stop" if active else "Start")
        self.restart_button.configure(state="normal" if active else "disabled")
        self.refresh_button.configure(
            state="disabled" if (active or self._refreshing) else "normal"
        )
        for combo in [self.source_combo, *self.output_combos]:
            combo.configure(state="disabled" if active else "readonly")
        for button in self.test_buttons:
            button.configure(state="normal" if state == "running" else "disabled")
        if state == "stopped":
            for slot in range(2):
                self.output_telemetry_vars[slot].set(self._delay_hint)
        if message:
            self.status_var.set(message)
        elif state == "stopped":
            self.status_var.set("Stopped. Select devices and press Start when ready.")

    def on_close(self) -> None:
        if self._closing:
            return
        self._closing = True
        cancel_scans()
        for job in (self._poll_job, self._auto_refresh_job):
            if job is not None:
                try:
                    self.root.after_cancel(job)
                except tk.TclError:
                    pass
        if not self.engine.close():
            self._closing = False
            self.status_var.set(
                "Audio cleanup is still in progress. Close the window again to retry; "
                "the app will not discard active audio workers."
            )
            self.refresh_button.configure(state="disabled")
            self._poll_job = self.root.after(100, self._poll_ui)
            self._auto_refresh_job = self.root.after(5000, self._auto_refresh)
            return
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    MirrorApp(root)
    root.mainloop()
