"""Exercise the actual Wine clipboard conversion functions without a compositor."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class Bitmap(unittest.TestCase):
    @unittest.skipUnless(shutil.which('cc'), 'needs a host C compiler')
    def test_packed_dib_roundtrip(self):
        patch = next((Path(__file__).resolve().parents[1] / 'wine/patches').glob('0162-*.patch')).read_text()
        functions = patch[patch.index('+/* Accept only packed'):patch.index(' /* Order is important')]
        code = '\n'.join(line[1:] for line in functions.splitlines() if line.startswith('+'))
        limit = next(line[1:] for line in patch.splitlines() if line.startswith('+#define TRANSFER_LIMIT '))
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / 'bitmap'
            subprocess.run(['cc', '-std=c11', '-Wall', '-Werror', '-x', 'c', '-', '-o', binary],
                           input=HEADERS + limit + '\n' + code + TESTS, text=True, check=True)
            subprocess.run([binary], check=True)


HEADERS = """
#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#define BI_RGB 0
typedef uint64_t ULONGLONG;
typedef struct __attribute__((packed)) {
    uint16_t bfType;
    uint32_t bfSize, reserved, bfOffBits;
} BITMAPFILEHEADER;
typedef struct {
    uint32_t biSize;
    int32_t biWidth, biHeight;
    uint16_t biPlanes, biBitCount;
    uint32_t biCompression, biSizeImage, x, y, biClrUsed, important;
} BITMAPINFOHEADER;
"""

TESTS = """
int main(void) {
    struct { BITMAPINFOHEADER h; unsigned char payload[32]; } dib = {
        .h = {40, 2, -2, 1, 24}, .payload = {1, 2, 3}
    };
    size_t len, n;
    memset(dib.payload + 16, 0xff, 16);
    BITMAPFILEHEADER *bmp = export_bitmap(&dib, sizeof dib, &len);
    assert(bmp && len == 70 && bmp->bfSize == len && bmp->bfOffBits == 54);
    for (size_t i = 0; i < len; i++) assert(!import_bitmap(bmp, i, &n));
    bmp->bfOffBits++;
    assert(!import_bitmap(bmp, len, &n));
    bmp->bfOffBits--;
    assert(import_bitmap(bmp, len, &n) == bmp && n == 56 && !memcmp(bmp, &dib, n));
    free(bmp);
    dib.h.biBitCount = 32;
    assert(packed_dib_size(&dib, 56) == 56 && !packed_dib_size(&dib, 55));
    dib.h.biSizeImage = 15;
    assert(!packed_dib_size(&dib, sizeof dib));
    dib.h.biSizeImage = 0;
    dib.h.biHeight = INT32_MIN;
    assert(!packed_dib_size(&dib, SIZE_MAX));
    dib.h.biHeight = dib.h.biWidth = 65536;
    assert(!packed_dib_size(&dib, SIZE_MAX));
    dib.h.biHeight = dib.h.biWidth = 1;
    dib.h.biCompression = 1;
    assert(!packed_dib_size(&dib, sizeof dib));
}
"""
