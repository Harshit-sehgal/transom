/* Two things the text of Firefox needs.
 * 1. The HLSL compiler must not join a cast to float and a cast to uint of the same vector. Expected: 11 22.
 * 2. Text with colour fringes (ClearType) in Firefox: a pixel shader gives a colour and a coverage for each channel, and both go into
 * the blend. Draws black on white with a coverage of 1/4, 1/2 and 3/4 for red, green and blue. Expected: bf 80 40.
 * x86_64-w64-mingw32-gcc -O2 shaders.c -o shaders.exe -ld3d11 -ld3dcompiler -ldxguid */
#define COBJMACROS
#include <windows.h>
#include <d3d11.h>
#include <d3dcompiler.h>
#include <stdio.h>
#include <string.h>

static const char hlsl[] =
"float4 vs(uint i : SV_VertexID) : SV_Position { return float4(i == 2 ? 3 : -1, i == 1 ? 3 : -1, 0, 1); }\n"
"struct two { float4 a : SV_Target0; float4 b : SV_Target1; };\n"
"two ps(float4 p : SV_Position) { two o; o.a = float4(0, 0, 0, 1); o.b = float4(0.25, 0.5, 0.75, 0.75); return o; }\n"
"float4 one(float4 p : SV_Position) : SV_Target0 { return float4(1, 1, 1, 1); }\n"
"cbuffer c { int4 v; };\n"
"float4 cast(float4 p : SV_Position) : SV_Target0 { int4 w = v + v.zzzz; float f = float(w.x); uint u = uint(w.y); return float4(f / 255.0, float(u % 1024) / 255.0, 0, 1); }\n";

static ID3D11Device *dev;
static ID3D11DeviceContext *ctx;

static void *compile(const char *entry, const char *target, SIZE_T *size)
{
    ID3DBlob *code = NULL, *err = NULL;
    if (FAILED(D3DCompile(hlsl, sizeof(hlsl) - 1, NULL, NULL, NULL, entry, target, 0, 0, &code, &err)))
        return printf("%s: %s\n", entry, err ? (char *)ID3D10Blob_GetBufferPointer(err) : "no shader"), NULL;
    *size = ID3D10Blob_GetBufferSize(code);
    return ID3D10Blob_GetBufferPointer(code);
}

static int casts(void)
{
    static const int v[4] = {0x11, 0x22, 0, 0};
    D3D11_TEXTURE2D_DESC td = {4, 4, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_RENDER_TARGET};
    D3D11_BUFFER_DESC bd = {16, D3D11_USAGE_DEFAULT, D3D11_BIND_CONSTANT_BUFFER};
    D3D11_SUBRESOURCE_DATA data = {v};
    D3D11_VIEWPORT vp = {0, 0, 4, 4, 0, 1};
    D3D11_MAPPED_SUBRESOURCE map;
    ID3D11Texture2D *rt, *st;
    ID3D11RenderTargetView *rtv;
    ID3D11VertexShader *vs;
    ID3D11PixelShader *ps;
    ID3D11Buffer *cb;
    unsigned char *p;
    SIZE_T size;
    void *code;
    int bad;

    code = compile("vs", "vs_5_0", &size); ID3D11Device_CreateVertexShader(dev, code, size, NULL, &vs);
    code = compile("cast", "ps_5_0", &size); ID3D11Device_CreatePixelShader(dev, code, size, NULL, &ps);
    ID3D11Device_CreateBuffer(dev, &bd, &data, &cb);
    ID3D11Device_CreateTexture2D(dev, &td, NULL, &rt);
    ID3D11Device_CreateRenderTargetView(dev, (ID3D11Resource *)rt, NULL, &rtv);
    ID3D11DeviceContext_OMSetRenderTargets(ctx, 1, &rtv, NULL);
    ID3D11DeviceContext_RSSetViewports(ctx, 1, &vp);
    ID3D11DeviceContext_IASetPrimitiveTopology(ctx, D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    ID3D11DeviceContext_VSSetShader(ctx, vs, NULL, 0);
    ID3D11DeviceContext_PSSetShader(ctx, ps, NULL, 0);
    ID3D11DeviceContext_PSSetConstantBuffers(ctx, 0, 1, &cb);
    ID3D11DeviceContext_Draw(ctx, 3, 0);
    td.Usage = D3D11_USAGE_STAGING; td.BindFlags = 0; td.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    ID3D11Device_CreateTexture2D(dev, &td, NULL, &st);
    ID3D11DeviceContext_CopyResource(ctx, (ID3D11Resource *)st, (ID3D11Resource *)rt);
    ID3D11DeviceContext_Map(ctx, (ID3D11Resource *)st, 0, D3D11_MAP_READ, 0, &map);
    p = map.pData;
    bad = p[0] != 0x11 || p[1] != 0x22;
    printf("casts: %02x %02x%s\n", p[0], p[1], bad ? " WRONG" : "");
    ID3D11DeviceContext_ClearState(ctx);
    return bad;
}

static int draw(UINT width, UINT height, DXGI_FORMAT format, BOOL other_first)
{
    D3D11_TEXTURE2D_DESC td = {width, height, 1, 1, format, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE};
    D3D11_BLEND_DESC bd = {0};
    D3D11_VIEWPORT vp = {0, 0, width, height, 0, 1};
    float white[4] = {1, 1, 1, 1};
    ID3D11Texture2D *rt, *st;
    ID3D11RenderTargetView *rtv;
    ID3D11BlendState *bs;
    ID3D11VertexShader *vs;
    ID3D11PixelShader *ps, *one;
    D3D11_MAPPED_SUBRESOURCE map;
    unsigned char *p, want[3] = {0xbf, 0x80, 0x40};
    int i, x, bad = 0;
    SIZE_T size;
    void *code;

    code = compile("vs", "vs_4_0", &size); ID3D11Device_CreateVertexShader(dev, code, size, NULL, &vs);
    code = compile("ps", "ps_4_0", &size); ID3D11Device_CreatePixelShader(dev, code, size, NULL, &ps);
    code = compile("one", "ps_4_0", &size); ID3D11Device_CreatePixelShader(dev, code, size, NULL, &one);
    ID3D11Device_CreateTexture2D(dev, &td, NULL, &rt);
    ID3D11Device_CreateRenderTargetView(dev, (ID3D11Resource *)rt, NULL, &rtv);
    for (i = 0; i < 8; i++)     /* ANGLE sets all of them, with the mask only for those in use */
    {
        bd.RenderTarget[i].SrcBlend = bd.RenderTarget[i].SrcBlendAlpha = D3D11_BLEND_ONE;
        bd.RenderTarget[i].DestBlend = D3D11_BLEND_INV_SRC1_COLOR;
        bd.RenderTarget[i].DestBlendAlpha = D3D11_BLEND_INV_SRC1_ALPHA;
        bd.RenderTarget[i].BlendOp = bd.RenderTarget[i].BlendOpAlpha = D3D11_BLEND_OP_ADD;
    }
    bd.RenderTarget[0].BlendEnable = TRUE;
    bd.RenderTarget[0].RenderTargetWriteMask = 15;
    ID3D11Device_CreateBlendState(dev, &bd, &bs);
    ID3D11DeviceContext_ClearRenderTargetView(ctx, rtv, white);
    ID3D11DeviceContext_OMSetRenderTargets(ctx, 1, &rtv, NULL);
    ID3D11DeviceContext_RSSetViewports(ctx, 1, &vp);
    ID3D11DeviceContext_IASetPrimitiveTopology(ctx, D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    ID3D11DeviceContext_VSSetShader(ctx, vs, NULL, 0);
    if (other_first)
    {
        ID3D11DeviceContext_PSSetShader(ctx, one, NULL, 0);
        ID3D11DeviceContext_Draw(ctx, 3, 0);
    }
    ID3D11DeviceContext_OMSetBlendState(ctx, bs, NULL, ~0u);
    ID3D11DeviceContext_PSSetShader(ctx, ps, NULL, 0);
    ID3D11DeviceContext_Draw(ctx, 3, 0);

    td.Usage = D3D11_USAGE_STAGING; td.BindFlags = 0; td.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    ID3D11Device_CreateTexture2D(dev, &td, NULL, &st);
    ID3D11DeviceContext_CopyResource(ctx, (ID3D11Resource *)st, (ID3D11Resource *)rt);
    ID3D11DeviceContext_Map(ctx, (ID3D11Resource *)st, 0, D3D11_MAP_READ, 0, &map);
    for (x = 0; x < 2; x++)
    {
        p = (unsigned char *)map.pData + (x ? map.RowPitch * (height - 1) + 4 * (width - 1) : 0);
        for (i = 0; i < 3; i++) bad |= abs(p[format == DXGI_FORMAT_B8G8R8A8_UNORM ? 2 - i : i] - want[i]) > 2;
        printf("%ux%u format %u: %02x %02x %02x %02x%s\n", width, height, format, p[0], p[1], p[2], p[3], bad ? " WRONG" : "");
    }
    ID3D11DeviceContext_ClearState(ctx);
    return bad;
}

int main(void)
{
    int bad;
    if (FAILED(D3D11CreateDevice(NULL, D3D_DRIVER_TYPE_HARDWARE, NULL, D3D11_CREATE_DEVICE_BGRA_SUPPORT, NULL, 0, D3D11_SDK_VERSION, &dev, NULL, &ctx))) return 2;
    bad = casts();
    bad |= draw(64, 64, DXGI_FORMAT_R8G8B8A8_UNORM, FALSE);
    bad |= draw(64, 64, DXGI_FORMAT_R8G8B8A8_UNORM, TRUE);
    bad |= draw(1024, 512, DXGI_FORMAT_B8G8R8A8_UNORM, FALSE);
    printf(bad ? "FAILED\n" : "ok\n");
    return bad;
}
