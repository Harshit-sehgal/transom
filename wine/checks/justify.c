/* GetJustificationOpportunities: one trailing opportunity per cluster, blanks first, none inside joined scripts */
#define COBJMACROS
#include <stdio.h>
#include <initguid.h>
#include <windows.h>
#include <dwrite_1.h>
static int bad;
#define OK(c) do { if (!(c)) { bad++; printf("FAIL line %d: %s\n", __LINE__, #c); } } while (0)
int main(void){ IDWriteFactory *f; IDWriteTextAnalyzer *a; IDWriteTextAnalyzer1 *a1; HRESULT hr; UINT32 arab=0,latn=0,i;
 DWRITE_SHAPING_GLYPH_PROPERTIES p[5]={{0}}; DWRITE_JUSTIFICATION_OPPORTUNITY jo[5]; UINT16 cm[4]={0,2,3,4}; DWRITE_SCRIPT_ANALYSIS sa={0};
 DWriteCreateFactory(0,&IID_IDWriteFactory,(IUnknown**)&f); IDWriteFactory_CreateTextAnalyzer(f,&a); OK(!IDWriteTextAnalyzer_QueryInterface(a,&IID_IDWriteTextAnalyzer1,(void**)&a1));
 for(i=1;i<200;i++){DWRITE_SCRIPT_PROPERTIES sp; sa.script=i; if(IDWriteTextAnalyzer1_GetScriptProperties(a1,sa,&sp)) break; if(!memcmp(&sp.isoScriptCode,"Arab",4))arab=i; if(!memcmp(&sp.isoScriptCode,"Latn",4))latn=i;}
 OK(arab&&latn);
 /* cluster of two glyphs, a blank, a letter, a letter */
 for(i=0;i<5;i++){p[i].isClusterStart=i!=1;p[i].justification=i==2?4:2;} p[1].isZeroWidthSpace=1;
 sa.script=latn; memset(jo,0xff,sizeof(jo)); hr=IDWriteTextAnalyzer1_GetJustificationOpportunities(a1,NULL,0,sa,4,5,L"a bc",cm,p,jo); OK(!hr);
 OK(jo[0].expansionPriority==0); for(i=1;i<5;i++) OK(jo[i].expansionPriority&&jo[i].applyToTrailingEdge&&jo[i].expansionMinimum==0); OK(jo[2].expansionPriority<jo[3].expansionPriority);
 sa.script=arab; OK(!IDWriteTextAnalyzer1_GetJustificationOpportunities(a1,NULL,10,sa,4,5,L"a bc",cm,p,jo)); OK(!jo[1].expansionPriority&&jo[2].expansionPriority&&!jo[3].expansionPriority);
 printf(bad?"CHECK FAILED\n":"CHECK OK\n"); return bad; }
