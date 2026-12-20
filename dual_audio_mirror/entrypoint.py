from __future__ import annotations

import sys


def main() -> None:
    """Run the GUI, or run the console-free device probe in a frozen app."""

    if "--probe-devices" in sys.argv:
        from .probe import main as probe_main

        index = sys.argv.index("--probe-devices")
        raise SystemExit(probe_main(sys.argv[index + 1 :]))

    from .gui import main as gui_main

    gui_main()
