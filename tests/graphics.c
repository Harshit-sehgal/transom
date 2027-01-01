/* Exercise both Windows graphics APIs against a real back buffer. */
#define COBJMACROS
#include <windows.h>
#include <d3d9.h>
#include <GL/gl.h>
#include <stdio.h>

static int opengl(HWND window)
{
    PIXELFORMATDESCRIPTOR pfd = {.nSize = sizeof(pfd), .nVersion = 1,
        .dwFlags = PFD_DRAW_TO_WINDOW | PFD_SUPPORT_OPENGL | PFD_DOUBLEBUFFER,
        .iPixelType = PFD_TYPE_RGBA, .cColorBits = 24};
    HDC dc = GetDC(window);
    HGLRC ctx;
    unsigned char pixel[4] = {0xff, 0, 0xff, 0};
    GLint viewport[4] = {-1, -1, -1, -1};
    GLenum error;
    int format = ChoosePixelFormat(dc, &pfd);
    if (!format || !SetPixelFormat(dc, format, &pfd)) return 10;
    ctx = wglCreateContext(dc);
    if (!ctx || !wglMakeCurrent(dc, ctx)) return 11;
    /* A cached renderer name can survive a lost host GL context. Check
     * live state before the app switches contexts or swaps buffers. */
    glGetIntegerv(GL_VIEWPORT, viewport);
    printf("OpenGL renderer: %s\n", glGetString(GL_RENDERER));
    glClearColor(0, 1, 0, 1);
    glClear(GL_COLOR_BUFFER_BIT);
    glReadPixels(8, 8, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, pixel);
    error = glGetError();
    if (error || viewport[2] <= 8 || viewport[3] <= 8 || pixel[0] || pixel[1] != 255 || pixel[2])
    {
        fprintf(stderr, "OpenGL error %#x, viewport %d x %d, RGBA %u %u %u %u\n",
                error, viewport[2], viewport[3], pixel[0], pixel[1], pixel[2], pixel[3]);
        return 12;
    }
    if (!SwapBuffers(dc)) return 13;
    wglMakeCurrent(NULL, NULL);
    wglDeleteContext(ctx);
    ReleaseDC(window, dc);
    return 0;
}

static int direct3d(HWND window)
{
    IDirect3D9 *api = Direct3DCreate9(D3D_SDK_VERSION);
    IDirect3DDevice9 *device;
    IDirect3DSurface9 *buffer;
    D3DLOCKED_RECT rect;
    D3DPRESENT_PARAMETERS params = {.Windowed = TRUE, .SwapEffect = D3DSWAPEFFECT_DISCARD,
        .BackBufferFormat = D3DFMT_X8R8G8B8, .Flags = D3DPRESENTFLAG_LOCKABLE_BACKBUFFER};
    if (!api) return 20;
    if (FAILED(IDirect3D9_CreateDevice(api, D3DADAPTER_DEFAULT, D3DDEVTYPE_HAL, window,
            D3DCREATE_SOFTWARE_VERTEXPROCESSING, &params, &device))) return 21;
    if (FAILED(IDirect3DDevice9_Clear(device, 0, NULL, D3DCLEAR_TARGET, 0xff336699, 1, 0))) return 22;
    if (FAILED(IDirect3DDevice9_GetBackBuffer(device, 0, 0, D3DBACKBUFFER_TYPE_MONO, &buffer))) return 23;
    if (FAILED(IDirect3DSurface9_LockRect(buffer, &rect, NULL, D3DLOCK_READONLY))) return 24;
    if ((*(DWORD *)rect.pBits & 0xffffff) != 0x336699) return 25;
    IDirect3DSurface9_UnlockRect(buffer);
    IDirect3DSurface9_Release(buffer);
    if (FAILED(IDirect3DDevice9_Present(device, NULL, NULL, NULL, NULL))) return 26;
    IDirect3DDevice9_Release(device);
    IDirect3D9_Release(api);
    return 0;
}

int main(void)
{
    int result;
    HWND window = CreateWindowA("STATIC", "Transom graphics", WS_POPUP | WS_VISIBLE,
                                20, 20, 128, 128, NULL, NULL, NULL, NULL);
    if (!window) return 1;
    result = opengl(window);
    DestroyWindow(window);
    if (result) return result;
    window = CreateWindowA("STATIC", "Transom Direct3D", WS_POPUP | WS_VISIBLE,
                           20, 20, 128, 128, NULL, NULL, NULL, NULL);
    if (!window) return 2;
    result = direct3d(window);
    DestroyWindow(window);
    if (!result) printf("graphics passed %s\n", sizeof(void *) == 8 ? "x86_64" : "i686");
    return result;
}
