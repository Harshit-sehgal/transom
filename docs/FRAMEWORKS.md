# Testing Windows UI frameworks

Run the desktop framework probes against a trusted, unpacked Transom runtime.

    python3 -IB tests/framework.py /path/to/runtime --output /tmp/framework.json

Run one combination to reproduce a specific issue.

    python3 -IB tests/framework.py /path/to/runtime --framework winforms --display wayland
    python3 -IB tests/framework.py /path/to/runtime --framework wpf --display x11 --wpf-rendering software

The probe requires the Transom sandbox dependencies, Xvfb, xwininfo, xdotool,
Pillow with XCB support and the x86_64 MinGW C compiler. Wayland tests run
Weston with its X11 backend and kiosk shell on that private Xvfb server. The
shipped Wine Mono runtime supplies the C# compiler and .NET Framework reference
assemblies. No system Mono or .NET SDK is required.

## Evidence collected

The lab builds three x86_64 GUI programs from the source beside the test.
Win32 uses the system EDIT control. WinForms and WPF use their respective
TextBox controls. All three run in a test prefix without network access.
No user application or document is opened.

Each program and backend must pass the following stages. WPF also has a
keyboard focus check between the first paint and the edit. The text box
reports focus through the window title and clears that signal on focus loss.

1. Compile the application.
2. Observe its window. Native Wayland requires the application ID, title and
   a buffer attachment on the compositor socket, with no matching X11 window.
3. Find the initial green paint across more than a tenth of the private screen.
4. Send `transom42` using XTEST to the private desktop. The program paints
   red only after the text field contains the exact input.
5. Close with Escape and check that the process reports a clean exit.

Each JSON result identifies the framework, backend and completed stages.
A blocked or failed combination returns a nonzero command status. The candidate
workflow checks all six combinations against the extracted package and retains
the JSON report. A pass covers these interactive controls and painting on the
tested runtime. It cannot establish support for every .NET application, modern
.NET Desktop Runtime, embedded browser, commercial app or physical GPU.

## Troubleshooting WPF

A WPF window can exist while its surface stays black. In particular, software
graphics on a separate X11 IPC namespace can fail to attach shared memory.
Use the per-app software rendering setting if this happens.

    transom desktop set editor wpf-rendering software

Close the app first. This setting changes the WPF acceleration preference for
the entire Windows environment. It retains sandbox isolation and can increase
CPU load. Return to normal runtime behavior with the following command.

    transom desktop set editor wpf-rendering system

The default test uses the launcher's software setting for X11 and switches
back to the system setting for Wayland. The report records the requested WPF
setting alongside the observed results. To evaluate both with the system
setting, add `--wpf-rendering system`. Tests never change a user prefix.
