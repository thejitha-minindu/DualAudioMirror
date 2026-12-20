# Third-party notices

Dual Audio Mirror is source code in this archive. It does not include the VB-CABLE driver or any driver installer.

## PyAudioWPatch

- Project: PyAudioWPatch 0.2.12.9
- Upstream: https://github.com/s0d3s/PyAudioWPatch
- Package: https://pypi.org/project/PyAudioWPatch/0.2.12.9/
- License identified by the upstream package: Apache License 2.0
- The pinned Windows wheel contains a native `_portaudiowpatch` extension and PortAudio code. Retain the upstream license and copyright notices when redistributing the frozen application.

## PortAudio

- Project: PortAudio, as incorporated by PyAudioWPatch
- Upstream: https://www.portaudio.com/ and https://github.com/PortAudio/portaudio
- The upstream source headers identify a MIT-style PortAudio license and request that modifications be shared with the original developers where applicable.
- The application uses the prebuilt PyAudioWPatch wheel; it does not compile or modify PortAudio in this project.

## PyInstaller and build tools

- PyInstaller: https://pyinstaller.org/ — GPL-2.0 with the upstream PyInstaller exception; used as a build tool.
- pefile: https://github.com/erocarreira/pefile — MIT license; used for static bundle checks.
- Python, Tkinter, Tcl, and Tk are supplied by the selected CPython installation and collected by PyInstaller. Their upstream licenses and copyright notices apply to the corresponding bundled files.

## VB-CABLE / VB-Audio

- VB-CABLE is a separate third-party virtual-audio driver: https://vb-audio.com/Cable/
- It is not redistributed in this source archive or in the application bundle.
- Download and install it only from the official vendor, and verify its publisher and Authenticode signature in Windows. The driver's own license and terms apply.

The presence of a name or URL in this notice does not assert that a third-party signature or license review has been completed for this specific downloaded package.
