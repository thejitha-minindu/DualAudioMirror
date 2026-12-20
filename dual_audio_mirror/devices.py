from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .backend import BackendSession, native_api_lock
from .models import DeviceCatalog, OutputDevice, RouteConfig, SourceDevice


_VIRTUAL_MARKERS = ("cable", "vb-audio", "voicemeeter")


def _is_virtual_name(name: str) -> bool:
    lowered = name.casefold()
    return any(marker in lowered for marker in _VIRTUAL_MARKERS)


def _integer(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _text(value: Any, fallback: str = "") -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if value is None:
        return fallback
    return str(value)


def _sample_rate(value: Any, default: int = 48000) -> int:
    try:
        rate = int(round(float(value)))
    except (TypeError, ValueError, OverflowError):
        return default
    return rate if rate > 0 else default


def _raw_devices(session: BackendSession) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Enumerate only WASAPI devices using PyAudioWPatch's public API."""

    pa = session.pa
    module = session.module
    wasapi = pa.get_host_api_info_by_type(module.paWASAPI)
    # This generator is present in PyAudioWPatch 0.2.12.9.  Do not substitute
    # sounddevice's unsupported input-loopback keyword; it is not the API used
    # by this project.
    devices = []
    for device in pa.get_device_info_generator_by_host_api(
        host_api_type=module.paWASAPI
    ):
        item = dict(device)
        item["name"] = _text(item.get("name"))
        devices.append(item)
    return wasapi, devices


def _enumerate_catalog_unlocked(session: BackendSession) -> DeviceCatalog:
    """Return render outputs and their matching WASAPI loopback inputs.

    PyAudioWPatch exposes a render endpoint and a separate synthetic input
    whose name contains ``[Loopback]``.  Its own
    get_wasapi_loopback_analogue_by_dict() helper is used for the mapping so
    device names remain driver-specific rather than being hard-coded here.
    """

    wasapi, raw = _raw_devices(session)
    renders = [
        device
        for device in raw
        if not device.get("isLoopbackDevice", False)
        and _integer(device.get("maxOutputChannels")) > 0
    ]
    loopbacks = [
        device
        for device in raw
        if device.get("isLoopbackDevice", False)
        and _integer(device.get("maxInputChannels")) > 0
    ]

    # Keep the library's name-based analogue lookup, but do not let duplicate
    # friendly names silently select an arbitrary endpoint.  A loopback with
    # more than one possible render endpoint is marked unmatched.
    renders_by_loopback: Dict[int, List[Dict[str, Any]]] = {}
    ambiguous_render_indexes = set()
    for render in renders:
        try:
            analogue = session.pa.get_wasapi_loopback_analogue_by_dict(render)
        except (LookupError, ValueError, KeyError, OSError, IOError):
            continue
        if not analogue or not analogue.get("isLoopbackDevice", False):
            continue
        render_index = _integer(render.get("index"), -1)
        loopback_index = _integer(analogue.get("index"), -1)
        if render_index < 0 or loopback_index < 0:
            continue
        renders_by_loopback.setdefault(loopback_index, []).append(render)
    for candidates in renders_by_loopback.values():
        if len(candidates) > 1:
            ambiguous_render_indexes.update(
                _integer(render.get("index"), -1) for render in candidates
            )

    render_by_loopback: Dict[int, Dict[str, Any]] = {}
    claimed_render_indexes = set()
    for loopback_index, candidates in renders_by_loopback.items():
        if len(candidates) != 1:
            continue
        render = candidates[0]
        render_index = _integer(render.get("index"), -1)
        if render_index < 0 or render_index in claimed_render_indexes:
            continue
        render_by_loopback[loopback_index] = render
        claimed_render_indexes.add(render_index)

    # Fallback for a driver whose analogue helper could not match a name.  It
    # is accepted only when exactly one unclaimed render and one loopback can
    # be paired; otherwise the source remains visible but unavailable.
    fallback_by_loopback: Dict[int, List[Dict[str, Any]]] = {}
    for loopback in loopbacks:
        loopback_index = _integer(loopback.get("index"), -1)
        if loopback_index < 0 or loopback_index in renders_by_loopback:
            continue
        loopback_name = _text(loopback.get("name"))
        fallback_by_loopback[loopback_index] = [
            render
            for render in renders
            if _integer(render.get("index"), -1) not in claimed_render_indexes
            and _integer(render.get("index"), -1) not in ambiguous_render_indexes
            and _text(render.get("name"))
            and _text(render.get("name")) in loopback_name
        ]
    fallback_counts: Dict[int, int] = {}
    for candidates in fallback_by_loopback.values():
        if len(candidates) == 1:
            render_index = _integer(candidates[0].get("index"), -1)
            fallback_counts[render_index] = fallback_counts.get(render_index, 0) + 1
    for loopback_index, candidates in fallback_by_loopback.items():
        if len(candidates) != 1:
            continue
        render = candidates[0]
        render_index = _integer(render.get("index"), -1)
        if fallback_counts.get(render_index) == 1:
            render_by_loopback[loopback_index] = render

    default_index = _integer(wasapi.get("defaultOutputDevice"), -1)
    outputs: List[OutputDevice] = []
    for render in renders:
        index = _integer(render.get("index"), -1)
        if index < 0:
            continue
        name = _text(render.get("name"), f"WASAPI output {index}")
        outputs.append(
            OutputDevice(
                index=index,
                name=name,
                channels=_integer(render.get("maxOutputChannels"), 2),
                sample_rate=_sample_rate(render.get("defaultSampleRate")),
                is_default=index == default_index,
                is_virtual=_is_virtual_name(name),
            )
        )

    sources: List[SourceDevice] = []
    for loopback in loopbacks:
        loopback_index = _integer(loopback.get("index"), -1)
        if loopback_index < 0:
            continue
        render = render_by_loopback.get(loopback_index)
        # An unmatched source remains visible for diagnostics, but its empty
        # render identity makes route validation reject it.
        render_index = _integer(render.get("index"), -1) if render else None
        if render_index is not None and render_index < 0:
            render_index = None
        name = _text(loopback.get("name"), f"Loopback {loopback_index}")
        render_name = _text(render.get("name")) if render else ""
        sources.append(
            SourceDevice(
                loopback_index=loopback_index,
                render_index=render_index,
                name=name,
                render_name=render_name,
                channels=_integer(loopback.get("maxInputChannels"), 2),
                sample_rate=_sample_rate(loopback.get("defaultSampleRate")),
                is_default=bool(render and _integer(render.get("index"), -1) == default_index),
                is_virtual=_is_virtual_name(name) or _is_virtual_name(render_name),
            )
        )

    outputs.sort(key=lambda item: (not item.is_default, item.is_virtual, item.name.casefold()))
    sources.sort(
        key=lambda item: (
            not (item.is_virtual and "cable input" in item.name.casefold()),
            not item.is_default,
            item.name.casefold(),
        )
    )
    return DeviceCatalog(
        sources=tuple(sources),
        outputs=tuple(outputs),
        wasapi_index=_integer(wasapi.get("index"), None),
    )


def enumerate_catalog(session: BackendSession) -> DeviceCatalog:
    """Enumerate under the process-wide PortAudio native-call lock.

    A second PyAudio instance does not necessarily rescan a device list while
    another instance is active.  The GUI therefore uses a fresh probe process
    for scans when audio is running; this lock makes in-process native calls
    safe.  Native WASAPI hot-plug refresh behavior still requires Windows testing.
    """

    with native_api_lock:
        return _enumerate_catalog_unlocked(session)


def default_source(catalog: DeviceCatalog) -> Optional[SourceDevice]:
    usable = [source for source in catalog.sources if source.render_index is not None]
    if not usable:
        return None
    for source in usable:
        if source.is_virtual and "cable input" in source.name.casefold():
            return source
    for source in usable:
        if source.is_default:
            return source
    return usable[0]


def default_outputs(
    catalog: DeviceCatalog, source: Optional[SourceDevice]
) -> Tuple[Optional[OutputDevice], Optional[OutputDevice]]:
    if not catalog.outputs:
        return None, None
    candidates = [
        output
        for output in catalog.outputs
        if source is None
        or source.render_index is None
        or output.index != source.render_index
    ]
    # Prefer physical outputs for the default route, but never silently select
    # the same endpoint twice.
    candidates.sort(key=lambda item: (item.is_virtual, not item.is_default, item.name.casefold()))
    first = candidates[0] if candidates else None
    second = next((item for item in candidates[1:] if first is None or item.index != first.index), None)
    return first, second


def source_by_key(catalog: DeviceCatalog, key: str) -> Optional[SourceDevice]:
    exact = [source for source in catalog.sources if source.key == key]
    if exact:
        return exact[0] if len(exact) == 1 else None
    # Accept the old name-only form only when it is unambiguous.  This keeps
    # saved/hand-written route configurations safe without hiding duplicates.
    matches = [source for source in catalog.sources if key == f"loopback:{source.name}"]
    return matches[0] if len(matches) == 1 else None


def output_by_key(catalog: DeviceCatalog, key: str) -> Optional[OutputDevice]:
    exact = [output for output in catalog.outputs if output.key == key]
    if exact:
        return exact[0] if len(exact) == 1 else None
    matches = [output for output in catalog.outputs if key == f"render:{output.name}"]
    return matches[0] if len(matches) == 1 else None


def make_route(
    catalog: DeviceCatalog,
    source_key: str,
    output_keys: Sequence[str],
) -> RouteConfig:
    source = source_by_key(catalog, source_key)
    outputs = tuple(output_by_key(catalog, key) for key in output_keys)
    if source is None or len(outputs) != 2 or any(output is None for output in outputs):
        raise ValueError("The selected device is no longer present. Refresh and choose again.")
    # The type checker cannot infer the non-None values after the check above;
    # this explicit construction keeps runtime validation in RouteConfig.
    return RouteConfig(source=source, outputs=(outputs[0], outputs[1]))  # type: ignore[arg-type]


def route_signature(config: RouteConfig) -> Tuple[Any, ...]:
    """Stable-enough signature for detecting a hot-plug format/index change."""

    return (
        config.source.key,
        config.source.loopback_index,
        config.source.render_index,
        config.source.channels,
        config.source.sample_rate,
        tuple(
            (output.key, output.index, output.channels, output.sample_rate)
            for output in config.outputs
        ),
    )
