"""Recognize dependency failures without relaying private or untrusted log data."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'lib'))
from dependency_hints import hints


class DependencyHints(unittest.TestCase):
    def test_common_missing_components(self):
        for log, expected in (
            (b'You must install or update .NET to run this application.\r\nFramework: Microsoft.WindowsDesktop.App', '.NET'),
            (b'0078:err:mscoree:CLRRuntimeInfo_GetRuntimeHost Wine Mono is not installed', '.NET'),
            (b'Microsoft.Web.WebView2.Core.WebView2RuntimeNotFoundException: Runtime is missing', 'WebView2'),
            (b'00fc:err:module:import_dll Library WebView2Loader.dll (which is needed by L"app.exe") not found', 'WebView2'),
            (b'100.125:00fc:0110:err:module:import_dll Library VCRUNTIME140_1.dll (which is needed by L"app.exe") not found',
             'Visual C++'),
            (b'00fc:err:module:import_dll Library MSVCP120.dll (which is needed by L"app.exe") not found', 'Visual C++'),
            (b'00fc:err:module:import_dll Library D3DCompiler_47.dll (which is needed by L"app.exe") not found', 'DirectX'),
            (b'00fc:err:module:import_dll Library dxgi.dll (which is needed by L"app.exe") not found', 'DirectX'),
        ):
            with self.subTest(log=log):
                result = hints(log)
                self.assertEqual(len(result), 1)
                self.assertIn(expected, result[0])

    def test_names_and_general_errors_are_not_missing_dependency_evidence(self):
        log = (b'Loading .NET, WebView2 and VCRUNTIME140.dll\n'
               b'00fc:err:module:import_dll Library missing.dll (which is needed by L"d3d11.dll") not found\n'
               b'00fc:err:module:import_dll Library dxgi.dll.old (which is needed by L"app.exe") not found\n'
               b'WebView2 initialization failed with 0x80070002\n'
               b'STATUS_DLL_NOT_FOUND\n')
        self.assertEqual(hints(log), [])
        self.assertEqual(hints(b''), [])

    def test_bounded_static_hints(self):
        log = (b'SECRET C:\\private\\document.txt\xff https://untrusted.invalid/\x1b]52;c;alert\x07\n'
               b'00fc:err:module:import_dll Library d3dx9_43.dll (which is needed by L"SECRET.exe") not found\n'
               b'00fc:err:module:import_dll Library msvcp140.dll (which is needed by L"SECRET.exe") not found\n'
               b'WebView2 runtime was not found\n'
               b'You must install .NET to run this application.\n')
        result = hints(log * 30)
        self.assertEqual(len(result), 4)
        for message, expected in zip(result, ('.NET', 'WebView2', 'Visual C++', 'DirectX')):
            self.assertIn(expected, message)
            for private in ('SECRET', 'private', 'untrusted.invalid', '\x1b', '\x07'):
                self.assertNotIn(private, message)
        self.assertEqual(hints(log + b'x' * 65536), [])
        self.assertEqual(hints(b'x' * 65536 + b'\n' + log), result)
