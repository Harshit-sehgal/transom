/* Colour emoji stored as PNG bitmaps (CBDT/CBLC): the face must offer PNG and hand out the picture of a glyph, as browsers ask for it. */
#define COBJMACROS
#include <windows.h>
#include <initguid.h>
#include <dwrite_3.h>
#include <stdio.h>
#include <string.h>
#define T(e) do{ if(!(e)){printf("CHECK FAILED line %d: %s\n",__LINE__,#e);return 1;} }while(0)
static IDWriteFontFace4*face(IDWriteFactory*f,const WCHAR*name){
  IDWriteFontCollection*c; IDWriteFontFamily*m; IDWriteFont*n; IDWriteFontFace*a; IDWriteFontFace4*r=NULL; UINT32 i; BOOL e=FALSE;
  IDWriteFactory_GetSystemFontCollection(f,&c,FALSE); IDWriteFontCollection_FindFamilyName(c,name,&i,&e); if(!e) return NULL;
  IDWriteFontCollection_GetFontFamily(c,i,&m); IDWriteFontFamily_GetFirstMatchingFont(m,400,5,0,&n); IDWriteFont_CreateFontFace(n,&a);
  IDWriteFontFace_QueryInterface(a,&IID_IDWriteFontFace4,(void**)&r); return r; }
int main(void){
  IDWriteFactory*f; IDWriteFontFace4*e,*t; UINT16 g[2],s; UINT32 ch[2]={0x1f600,' '},a='a',i; DWRITE_GLYPH_IMAGE_FORMATS fm; DWRITE_GLYPH_IMAGE_DATA d; void*ctx;
  T(!DWriteCreateFactory(DWRITE_FACTORY_TYPE_SHARED,&IID_IDWriteFactory,(IUnknown**)&f));
  T((e=face(f,L"Noto Color Emoji"))); T(IDWriteFontFace4_IsColorFont(e));
  T(!IDWriteFontFace4_GetGlyphIndices(e,ch,2,g)); T(g[0]);
  T(IDWriteFontFace4_GetGlyphImageFormats(e)&DWRITE_GLYPH_IMAGE_FORMATS_PNG);
  T(!IDWriteFontFace4_GetGlyphImageFormats_(e,g[0],0,~0u,&fm)); T(fm==DWRITE_GLYPH_IMAGE_FORMATS_PNG);
  T(!IDWriteFontFace4_GetGlyphImageFormats_(e,g[0],1,2,&fm)); T(!(fm&DWRITE_GLYPH_IMAGE_FORMATS_PNG));
  T(!IDWriteFontFace4_GetGlyphImageFormats_(e,0,0,~0u,&fm)); T(!fm);
  for(i=0;i<3;i++){ static const UINT32 pp[]={16,109,500}; const BYTE*p;
    T(!IDWriteFontFace4_GetGlyphImageData(e,g[0],pp[i],DWRITE_GLYPH_IMAGE_FORMATS_PNG,&d,&ctx)); p=d.imageData;
    printf("ppem %u: %u bytes, %ux%u, em %u, left %ld,%ld right %ld,%ld\n",pp[i],d.imageDataSize,d.pixelSize.width,d.pixelSize.height,d.pixelsPerEm,d.horizontalLeftOrigin.x,d.horizontalLeftOrigin.y,d.horizontalRightOrigin.x,d.horizontalRightOrigin.y);
    T(d.imageDataSize>100&&!memcmp(p,"\x89PNG",4)); T(!memcmp(p+d.imageDataSize-8,"IEND",4));
    T((p[18]<<8|p[19])==d.pixelSize.width&&(p[22]<<8|p[23])==d.pixelSize.height); T(d.pixelsPerEm==109);
    T(d.horizontalLeftOrigin.y>d.pixelSize.height/2&&d.horizontalLeftOrigin.y<=d.pixelSize.height); T(d.horizontalRightOrigin.x>100);
    IDWriteFontFace4_ReleaseGlyphImageData(e,ctx); }
  ctx=(void*)1; T(IDWriteFontFace4_GetGlyphImageData(e,0xffff,16,DWRITE_GLYPH_IMAGE_FORMATS_PNG,&d,&ctx)); T(!ctx);
  /* an ordinary font has outlines and no picture */
  T((t=face(f,L"Noto Sans"))); T(!IDWriteFontFace4_IsColorFont(t)); T(!IDWriteFontFace4_GetGlyphIndices(t,&a,1,&s));
  T(!IDWriteFontFace4_GetGlyphImageFormats_(t,s,0,~0u,&fm)); T(fm==DWRITE_GLYPH_IMAGE_FORMATS_TRUETYPE);
  T(IDWriteFontFace4_GetGlyphImageData(t,s,16,DWRITE_GLYPH_IMAGE_FORMATS_PNG,&d,&ctx));
  puts("CHECK OK"); return 0; }
