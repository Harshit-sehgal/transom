"""Recognize a small set of missing Windows dependency symptoms in app logs."""
import re


_TAIL_LIMIT = 64 << 10
_MISSING_DLL = re.compile(
    rb'^(?:[0-9a-f.:]+:)?err:module:import_dll +library +([a-z0-9_.-]+\.dll) +'
    rb'(?:\(which is needed by [^\r\n]*\) +)?not found\b',
    re.MULTILINE,
)
_VC_DLL = re.compile(rb'(?:vcruntime|msvc[pr]|concrt|vcomp)[0-9]{2,3}(?:_[a-z0-9_]+)?\.dll')
_DIRECTX_DLL = re.compile(
    rb'(?:dxgi|d3d(?:9|10|10_1|11|12|12core)|d3dx(?:9|10|11)_[0-9]{2}|'
    rb'd3dcompiler_[0-9]{2}|(?:xinput|x3daudio|xaudio)[0-9]_[0-9])\.dll'
)
_DOTNET_ERRORS = (
    b'you must install .net to run this application',
    b'you must install or update .net to run this application',
    b'it was not possible to find any compatible framework version',
    b'.net location: not found',
    b'library hostfxr.dll could not be found',
    b'library hostpolicy.dll required to execute the application was not found',
    b'wine mono is not installed',
)
_WEBVIEW_ERRORS = (
    b'microsoft.web.webview2.core.webview2runtimenotfoundexception',
    b'webview2 runtime not found',
    b'webview2 runtime was not found',
    b'webview2 runtime is not installed',
    b"couldn't find a compatible webview2 runtime installation",
)


def hints(tail: bytes) -> list[str]:
    """Return fixed advice without including log text or guessing versions."""
    tail = tail[-_TAIL_LIMIT:].lower()
    missing = set(_MISSING_DLL.findall(tail))
    results = []
    if missing.intersection({b'coreclr.dll', b'hostfxr.dll', b'hostpolicy.dll', b'mscoree.dll'}) or any(
            error in tail for error in _DOTNET_ERRORS):
        results.append('A .NET component may be missing. Check the app publisher’s required .NET version and '
                       'architecture, and use its installer with prerequisites.')
    if missing.intersection({b'webview2loader.dll', b'embeddedbrowserwebview.dll'}) or any(
            error in tail for error in _WEBVIEW_ERRORS):
        results.append('A WebView2 component may be missing. Check the app publisher’s Microsoft Edge WebView2 '
                       'Runtime requirements and use its installer with prerequisites.')
    if any(_VC_DLL.fullmatch(dll) for dll in missing):
        results.append('A Visual C++ runtime library could not load. Check which Microsoft Visual C++ '
                       'Redistributable the app requires, including its x86 or x64 architecture.')
    if any(_DIRECTX_DLL.fullmatch(dll) for dll in missing):
        results.append('A DirectX library could not load. Check the app publisher’s DirectX prerequisites and '
                       'run transom doctor --hardware to review graphics support.')
    return results
