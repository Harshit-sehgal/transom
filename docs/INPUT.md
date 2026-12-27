# Testing Windows keyboard input

Run the input probe against a trusted, unpacked Transom runtime.

    python3 -IB tests/input_probe.py /path/to/runtime --output /tmp/input.json

Use `--display x11` or `--display wayland` and `--layout us` or `--layout de`
to reproduce a single combination. The default runs both layouts on both
backends. The probe requires the Transom sandbox dependencies, Xvfb, xwininfo,
xdotool, setxkbmap, the US and German XKB layouts, libX11, libXtst and the
x86-64 MinGW C compiler. Wayland also requires Weston's X11 backend and
desktop shell, plus Pillow with XCB support.

Each combination starts the generated Windows program in a disposable prefix
with networking disabled. Both windows stay open while the test moves focus
from the first to the second and back. The X11 run clicks each target by title. The native Wayland run finds exposed client areas
by their distinct background colors, clicks the first two targets and uses
Weston's Alt+Tab shortcut to return to the first. It verifies compositor
focus at each transfer. Typing after Alt+Tab catches a silent failure where
the application enters its system menu because the compositor consumed Tab.

XTEST sends the same physical keycodes in both layouts. The first Win32 EDIT
control must receive `y[` under the US layout and `zü` under the German layout.
With Shift held, the second must receive `Y` or `Z`. When focus returns to the
first window, it must append `a`. The probe reads the foreground HWND, the
focused child HWND and the exact text in both Unicode EDIT controls at each
stage. Escape must close the program cleanly.

The JSON report includes the runtime build, each backend and layout, the
stages reached and the observed Windows focus and text. A failed or blocked
combination returns a nonzero exit status. A pass covers these controls and
keyboard layouts on the tested backends. Switching layouts during a session,
dead keys, Compose, IMEs, other compositors and physical keyboards
are outside this probe's coverage.
