/* AddMappings(): copied system fallback must map text; earlier custom mappings keep priority; no-neutral fallback must not crash. */
#define COBJMACROS
#include <windows.h>
#include <initguid.h>
#include <dwrite_3.h>
#include <stdio.h>
static const WCHAR*text=L"abc\x4e00"; static UINT32 len=4;
static HRESULT WINAPI qi(IDWriteTextAnalysisSource*i,REFIID r,void**o){*o=i;return S_OK;}
static ULONG WINAPI ar(IDWriteTextAnalysisSource*i){return 1;}
static HRESULT WINAPI at(IDWriteTextAnalysisSource*i,UINT32 p,const WCHAR**t,UINT32*l){*t=p<len?text+p:NULL;*l=p<len?len-p:0;return S_OK;}
static HRESULT WINAPI be(IDWriteTextAnalysisSource*i,UINT32 p,const WCHAR**t,UINT32*l){*t=p?text:NULL;*l=p;return S_OK;}
static DWRITE_READING_DIRECTION WINAPI rd(IDWriteTextAnalysisSource*i){return 0;}
static HRESULT WINAPI ln(IDWriteTextAnalysisSource*i,UINT32 p,UINT32*l,const WCHAR**n){*l=len-p;*n=L"en-us";return S_OK;}
static HRESULT WINAPI ns(IDWriteTextAnalysisSource*i,UINT32 p,UINT32*l,IDWriteNumberSubstitution**n){*l=len-p;*n=NULL;return S_OK;}
static IDWriteTextAnalysisSourceVtbl vt={qi,ar,ar,at,be,rd,ln,ns}; static IDWriteTextAnalysisSource src={&vt};
#define T(e) do{ if(!(e)){printf("CHECK FAILED line %d: %s\n",__LINE__,#e);return 1;} }while(0)
int main(void){
  IDWriteFactory2*f; IDWriteFontFallback*sys,*fb,*fb2,*only; IDWriteFontFallbackBuilder*b; IDWriteFont*font; UINT32 n; float s;
  DWRITE_UNICODE_RANGE r={'a','c'}; const WCHAR*fam=L"Noto Sans";
  T(!DWriteCreateFactory(DWRITE_FACTORY_TYPE_SHARED,&IID_IDWriteFactory2,(IUnknown**)&f));
  T(!IDWriteFactory2_GetSystemFontFallback(f,&sys));
  T(!IDWriteFactory2_CreateFontFallbackBuilder(f,&b));
  T(IDWriteFontFallbackBuilder_AddMappings(b,NULL)==E_INVALIDARG);
  T(!IDWriteFontFallbackBuilder_AddMapping(b,&r,1,&fam,1,NULL,NULL,NULL,2.0f));
  T(!IDWriteFontFallbackBuilder_AddMappings(b,sys)); T(!IDWriteFontFallbackBuilder_CreateFontFallback(b,&fb));
  IDWriteFontFallbackBuilder_Release(b);
  T(!IDWriteFactory2_CreateFontFallbackBuilder(f,&b)); T(!IDWriteFontFallbackBuilder_AddMappings(b,fb));
  T(!IDWriteFontFallbackBuilder_CreateFontFallback(b,&fb2));
  T(!IDWriteFontFallback_MapCharacters(fb2,&src,0,4,NULL,NULL,400,0,5,&n,&font,&s));
  printf("custom: n=%u font=%p scale=%f\n",n,font,s); T(font&&n==3&&s==2.0f);
  {UINT32 n1,n2;IDWriteFont*a,*c;float x;
   T(!IDWriteFontFallback_MapCharacters(sys,&src,3,1,NULL,NULL,400,0,5,&n1,&a,&x));
   T(!IDWriteFontFallback_MapCharacters(fb2,&src,3,1,NULL,NULL,400,0,5,&n2,&c,&x)); printf("cjk: sys %p copy %p\n",a,c); T(n1==n2&&!a==!c);}
  IDWriteFontFallbackBuilder_Release(b);
  T(!IDWriteFactory2_CreateFontFallbackBuilder(f,&b)); T(!IDWriteFontFallbackBuilder_AddMapping(b,&r,1,&fam,1,NULL,L"ja-jp",NULL,1.0f));
  T(!IDWriteFontFallbackBuilder_CreateFontFallback(b,&only));
  T(!IDWriteFontFallback_MapCharacters(only,&src,0,4,NULL,NULL,400,0,5,&n,&font,&s)); T(!font);
  /* emoji: whole sequences go to one font: thumbs up with skin tone, family of three with joiners, red heart with selector; a plain heart is not an emoji */
  { static const struct { const WCHAR*s; UINT32 n; } e[]={{L"\xd83d\xdc4d\xd83c\xdffd x",4},{L"\xd83d\xdc68\x200d\xd83d\xdc69\x200d\xd83d\xdc67 x",8},{L"\x2764\xfe0f x",2},{L"\x2705 x",1}}; int i; BOOL color; IDWriteFont2*f2;
    for(i=0;i<4;i++){ text=e[i].s; len=lstrlenW(text); T(!IDWriteFontFallback_MapCharacters(sys,&src,0,len,NULL,NULL,400,0,5,&n,&font,&s)); printf("emoji %d: n=%u font=%p\n",i,n,font); T(font&&n==e[i].n);
      T(!IDWriteFont_QueryInterface(font,&IID_IDWriteFont2,(void**)&f2)); color=IDWriteFont2_IsColorFont(f2); T(color); }
    text=L"\x2764 x"; len=3; T(!IDWriteFontFallback_MapCharacters(sys,&src,0,len,NULL,NULL,400,0,5,&n,&font,&s)); T(!font||(!IDWriteFont_QueryInterface(font,&IID_IDWriteFont2,(void**)&f2)&&!IDWriteFont2_IsColorFont(f2))); }
  puts("CHECK OK"); return 0; }
