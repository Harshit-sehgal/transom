/* Prints the glyph runs DirectWrite makes of a text: font, characters, glyphs and advances. A tool, not a check. */
#define COBJMACROS
#include <initguid.h>
#include <windows.h>
#include <stdio.h>
#include <dwrite_3.h>
static HRESULT WINAPI qi(IDWriteTextRenderer*i,REFIID r,void**o){*o=i;return S_OK;} static ULONG WINAPI ar(IDWriteTextRenderer*i){return 1;}
static HRESULT WINAPI sn(IDWriteTextRenderer*i,void*c,BOOL*d){*d=TRUE;return S_OK;} static HRESULT WINAPI tr(IDWriteTextRenderer*i,void*c,DWRITE_MATRIX*m){DWRITE_MATRIX x={1,0,0,1};*m=x;return S_OK;}
static HRESULT WINAPI pp(IDWriteTextRenderer*i,void*c,FLOAT*p){*p=1;return S_OK;}
static HRESULT WINAPI gr(IDWriteTextRenderer*i,void*c,FLOAT x,FLOAT y,DWRITE_MEASURING_MODE m,const DWRITE_GLYPH_RUN*r,const DWRITE_GLYPH_RUN_DESCRIPTION*d,IUnknown*e)
{ UINT32 k; IDWriteFontFace2*f; IDWriteFontFace_QueryInterface(r->fontFace,&IID_IDWriteFontFace2,(void**)&f); printf("  run at %.1f colour %d chars %u:",x,IDWriteFontFace2_IsColorFont(f),d->stringLength);
  for(k=0;k<d->stringLength;k++) printf(" %04x",d->string[k]); printf(" glyphs"); for(k=0;k<r->glyphCount;k++) printf(" %u(%.1f)",r->glyphIndices[k],r->glyphAdvances[k]); puts(""); return S_OK; }
static HRESULT WINAPI ul(IDWriteTextRenderer*i,void*c,FLOAT x,FLOAT y,const DWRITE_UNDERLINE*u,IUnknown*e){return S_OK;} static HRESULT WINAPI st(IDWriteTextRenderer*i,void*c,FLOAT x,FLOAT y,const DWRITE_STRIKETHROUGH*u,IUnknown*e){return S_OK;}
static HRESULT WINAPI io(IDWriteTextRenderer*i,void*c,FLOAT x,FLOAT y,IDWriteInlineObject*u,BOOL a,BOOL b,IUnknown*e){return S_OK;}
static IDWriteTextRendererVtbl vt={qi,ar,ar,sn,tr,pp,gr,ul,st,io}; static IDWriteTextRenderer rr={&vt};
int main(void){ static const WCHAR*t[]={L"1\xfe0f\x20e3",L"a1\xfe0f\x20e3",L"12 1\xfe0f\x20e3",L"12 1\xfe0f\x20e3 3",L"a\xd83d\xde00 b",L"abc \xd83d\xdc69\x200d\xd83d\xdcbb x",L"\xd83d\xdc69\x200d\xd83d\xdcbb",L"\xd83d\xdc4d\xd83c\xdffd",L"a \xd83c\xddee\xd83c\xddf3 \x2764\xfe0f b"}; int i; IDWriteFactory*f; IDWriteTextFormat*tf; IDWriteTextLayout*l;
  DWriteCreateFactory(DWRITE_FACTORY_TYPE_SHARED,&IID_IDWriteFactory,(IUnknown**)&f); IDWriteFactory_CreateTextFormat(f,L"Noto Sans",NULL,400,0,5,32,L"en-us",&tf);
  for(i=0;i<9;i++){ printf("text %d\n",i); IDWriteFactory_CreateTextLayout(f,t[i],lstrlenW(t[i]),tf,900,60,&l); IDWriteTextLayout_Draw(l,NULL,&rr,0,0); } return 0; }
