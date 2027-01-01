"""In-editor probe: how many frames after a stall does the post-tick delta show it?

Run by hand inside Unreal (never by pytest):  py tests/ue_tick_order.py

It injects one stall of about ``stall_ms`` milliseconds and writes the result JSON (with
``engine_version`` and ``date``, no local path) to ``output``. ``stall_ms`` and ``threshold_ms``
are not validated. Store the JSON under ``evidence/`` afterwards; it speaks only for
that engine version and those settings.
"""

from __future__ import annotations

import datetime
import importlib
import json
import time
from typing import Any

from ue_perf_probe_toolset.tick_order import (
    DEFAULT_STALL_MS,
    DEFAULT_THRESHOLD_MS,
    TickProbe,
    build_probe_result,
    read_frame_number,
)


def run(
    output: str = "tick_order.json",
    stall_ms: float = DEFAULT_STALL_MS,
    threshold_ms: float = DEFAULT_THRESHOLD_MS,
) -> None:
    """Register the callback; the JSON is written when the probe finishes."""
    ue: Any = importlib.import_module("unreal")
    probe = TickProbe(
        lambda: read_frame_number(ue), time.sleep, stall_ms=stall_ms, threshold_ms=threshold_ms
    )

    def stall_hook(_delta_seconds: float) -> None:
        probe.on_stall_hook()

    def on_tick(delta_seconds: float) -> None:
        if probe.on_tick(delta_seconds):
            ue.unregister_slate_pre_tick_callback(pre_handle)
            ue.unregister_slate_post_tick_callback(post_handle)
            version = str(ue.SystemLibrary.get_engine_version())
            data = build_probe_result(probe, version, datetime.date.today().isoformat())
            with open(output, "w", encoding="utf-8") as stream:
                json.dump(data, stream, indent=2)

    pre_handle = ue.register_slate_pre_tick_callback(stall_hook)
    post_handle = ue.register_slate_post_tick_callback(on_tick)


if __name__ == "__main__":
    run()
