/* A shader reads an alpha-only (A8) texture. Windows gives (0,0,0,a). A shader that gets alpha 1 instead draws
 * masks, round borders and shadows as solid black. */
#define COBJMACROS
#include <initguid.h>
#include <windows.h>
#include <stdio.h>
#include <d3d11.h>
#include <d3dcompiler.h>
#define MUST(x) do { HRESULT h_ = (x); if (FAILED(h_)) { printf("FAIL %s %#lx\n", #x, h_); return 1; } } while (0)
static const char vs[] = "float4 main(uint i : SV_VertexID) : SV_Position { return float4(i == 2 ? 3 : -1, i == 1 ? 3 : -1, 0, 1); }";
static const char *ps[] = {
    "Texture2D t; float4 main(float4 p : SV_Position) : SV_Target { return t.Load(int3(0, 0, 0)); }",
    "Texture2D t; SamplerState s; float4 main(float4 p : SV_Position) : SV_Target { return t.Sample(s, float2(.5, .5)); }",
};
int main(void)
{
    pD3DCompile compile = (void *)GetProcAddress(LoadLibraryA("d3dcompiler_47.dll"), "D3DCompile");
    DXGI_FORMAT fmt[] = {DXGI_FORMAT_A8_UNORM, DXGI_FORMAT_R8_UNORM};
    const char *fname[] = {"A8", "R8"}, *pname[] = {"Load", "Sample"};
    BYTE want[2][4] = {{0, 0, 0, 0x80}, {0x80, 0, 0, 0xff}}, texel[4] = {0x80, 0x80, 0x80, 0x80};
    ID3D11Device *d; ID3D11DeviceContext *c; ID3D11Texture2D *rt, *st, *t; ID3D11RenderTargetView *rtv; ID3D11ShaderResourceView *srv;
    ID3D11VertexShader *v; ID3D11PixelShader *p; ID3D11SamplerState *smp; ID3DBlob *b, *err;
    D3D11_TEXTURE2D_DESC td = {4, 4, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_RENDER_TARGET};
    D3D11_SAMPLER_DESC sd = {D3D11_FILTER_MIN_MAG_MIP_POINT, 3, 3, 3, 0, 1, D3D11_COMPARISON_NEVER, {0}, 0, D3D11_FLOAT32_MAX};
    D3D11_VIEWPORT vp = {0, 0, 4, 4, 0, 1}; D3D11_MAPPED_SUBRESOURCE map; D3D11_SUBRESOURCE_DATA init = {texel, 2, 0};
    int bad = 0, f, k;
    if (!compile) { puts("FAIL no D3DCompile"); return 1; }
    MUST(D3D11CreateDevice(NULL, D3D_DRIVER_TYPE_HARDWARE, NULL, 0, NULL, 0, D3D11_SDK_VERSION, &d, NULL, &c));
    MUST(ID3D11Device_CreateTexture2D(d, &td, NULL, &rt)); MUST(ID3D11Device_CreateRenderTargetView(d, (ID3D11Resource *)rt, NULL, &rtv));
    td.Usage = D3D11_USAGE_STAGING; td.BindFlags = 0; td.CPUAccessFlags = D3D11_CPU_ACCESS_READ; MUST(ID3D11Device_CreateTexture2D(d, &td, NULL, &st));
    MUST(compile(vs, sizeof(vs) - 1, NULL, NULL, NULL, "main", "vs_4_0", 0, 0, &b, &err));
    MUST(ID3D11Device_CreateVertexShader(d, ID3D10Blob_GetBufferPointer(b), ID3D10Blob_GetBufferSize(b), NULL, &v));
    MUST(ID3D11Device_CreateSamplerState(d, &sd, &smp));
    ID3D11DeviceContext_VSSetShader(c, v, NULL, 0); ID3D11DeviceContext_IASetPrimitiveTopology(c, D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    ID3D11DeviceContext_OMSetRenderTargets(c, 1, &rtv, NULL); ID3D11DeviceContext_RSSetViewports(c, 1, &vp); ID3D11DeviceContext_PSSetSamplers(c, 0, 1, &smp);
    for (f = 0; f < 2; f++) for (k = 0; k < 2; k++)
    {
        D3D11_TEXTURE2D_DESC tt = {2, 2, 1, 1, fmt[f], {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_SHADER_RESOURCE};
        BYTE *got;
        MUST(ID3D11Device_CreateTexture2D(d, &tt, &init, &t)); MUST(ID3D11Device_CreateShaderResourceView(d, (ID3D11Resource *)t, NULL, &srv));
        MUST(compile(ps[k], strlen(ps[k]), NULL, NULL, NULL, "main", "ps_4_0", 0, 0, &b, &err));
        MUST(ID3D11Device_CreatePixelShader(d, ID3D10Blob_GetBufferPointer(b), ID3D10Blob_GetBufferSize(b), NULL, &p));
        ID3D11DeviceContext_PSSetShader(c, p, NULL, 0); ID3D11DeviceContext_PSSetShaderResources(c, 0, 1, &srv);
        ID3D11DeviceContext_Draw(c, 3, 0);
        ID3D11DeviceContext_CopyResource(c, (ID3D11Resource *)st, (ID3D11Resource *)rt); MUST(ID3D11DeviceContext_Map(c, (ID3D11Resource *)st, 0, D3D11_MAP_READ, 0, &map));
        got = map.pData;
        if (abs(got[0] - want[f][0]) > 1 || abs(got[1] - want[f][1]) > 1 || abs(got[2] - want[f][2]) > 1 || abs(got[3] - want[f][3]) > 1)
        { bad++; printf("FAIL %s %s: got %02x %02x %02x %02x, want %02x %02x %02x %02x\n", fname[f], pname[k], got[0], got[1], got[2], got[3], want[f][0], want[f][1], want[f][2], want[f][3]); }
        ID3D11DeviceContext_Unmap(c, (ID3D11Resource *)st, 0);
    }
    printf("done, %d bad of 4\n", bad); return bad;
}
