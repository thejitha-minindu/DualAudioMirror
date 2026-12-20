from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple


@dataclass(frozen=True)
class OutputDevice:
    """A non-loopback WASAPI rendering endpoint."""

    index: int
    name: str
    channels: int
    sample_rate: int
    is_default: bool = False
    is_virtual: bool = False

    @property
    def key(self) -> str:
        # PyAudioWPatch does not expose an endpoint ID in its public dictionary.
        # Include the current index as well as the name so two endpoints with
        # identical friendly names cannot collapse into one selection.  An
        # index change after hot-plug is treated as a changed route, never as
        # permission to open a different device silently.
        return f"render:{self.index}:{self.name}"


@dataclass(frozen=True)
class SourceDevice:
    """A WASAPI loopback input and, when available, its render endpoint."""

    loopback_index: int
    render_index: Optional[int]
    name: str
    render_name: str
    channels: int
    sample_rate: int
    is_default: bool = False
    is_virtual: bool = False

    @property
    def key(self) -> str:
        return f"loopback:{self.loopback_index}:{self.name}"


@dataclass(frozen=True)
class DeviceCatalog:
    sources: Tuple[SourceDevice, ...] = ()
    outputs: Tuple[OutputDevice, ...] = ()
    wasapi_index: Optional[int] = None


@dataclass(frozen=True)
class RouteConfig:
    source: SourceDevice
    outputs: Tuple[OutputDevice, OutputDevice]

    def validate(self) -> None:
        """Reject routes that cannot be opened safely or could feed back."""

        if self.source is None:
            raise ValueError("Select a WASAPI loopback source.")
        if self.source.loopback_index < 0 or self.source.channels < 1:
            raise ValueError("The selected loopback source has an invalid format.")
        if self.source.sample_rate < 1:
            raise ValueError("The selected loopback source has an invalid sample rate.")
        if self.source.render_index is None or self.source.render_index < 0:
            raise ValueError(
                "The selected loopback input has no identifiable matching Windows "
                "playback endpoint. Refresh or choose another source."
            )
        if len(self.outputs) != 2 or any(output is None for output in self.outputs):
            raise ValueError("Select two output devices.")

        first, second = self.outputs
        if first.index == second.index:
            raise ValueError("Choose two different output devices.")
        for output in self.outputs:
            if output.index < 0 or output.channels < 1 or output.sample_rate < 1:
                raise ValueError(f"Output '{output.name}' has an invalid format.")
            if self.source.render_index is not None and output.index == self.source.render_index:
                raise ValueError(
                    "An output cannot be the same endpoint as the capture source; "
                    "that would create an audio feedback loop."
                )
            if output.index == self.source.loopback_index:
                raise ValueError("A loopback input cannot also be used as an output.")
