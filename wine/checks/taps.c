/* ninput: buffered packets must give taps, double taps and secondary taps, and nothing for a drag. */
#include <windows.h>
#include "interactioncontext.h"
#include <stdio.h>
static int tap,dbl,sec,bad; static float ox;
static void CALLBACK cb(void *d,const INTERACTION_CONTEXT_OUTPUT *o){ ox=o->x;
  if(o->interactionId==INTERACTION_ID_TAP){ if(o->arguments.tap.count==2)dbl++; else tap++; }
  else if(o->interactionId==INTERACTION_ID_SECONDARY_TAP) sec++; else bad++; }
static DWORD now=1000;
static void ev(HINTERACTIONCONTEXT c,UINT32 f,int x){ POINTER_INFO p[2]={{0}}; p[0].pointerType=PT_MOUSE;p[0].pointerId=1;p[0].pointerFlags=f;p[0].ptPixelLocation.x=x;p[0].dwTime=now; BufferPointerPacketsInteractionContext(c,1,p); ProcessBufferedPacketsInteractionContext(c);}
static void click(HINTERACTIONCONTEXT c,UINT32 b,int x1,int x2,int ms){ ev(c,POINTER_FLAG_DOWN|POINTER_FLAG_INCONTACT|b,x1); now+=ms; ev(c,POINTER_FLAG_UPDATE|POINTER_FLAG_INCONTACT|b,x2); ev(c,POINTER_FLAG_UP,x2); }
#define T(e) do{ if(!(e)){printf("CHECK FAILED line %d: %s (tap %d dbl %d sec %d bad %d)\n",__LINE__,#e,tap,dbl,sec,bad);return 1;} }while(0)
int main(void){ HINTERACTIONCONTEXT c; INTERACTION_CONTEXT_CONFIGURATION cf[2]={{INTERACTION_ID_TAP,3},{INTERACTION_ID_SECONDARY_TAP,1}};
  T(!CreateInteractionContext(&c)); T(!RegisterOutputCallbackInteractionContext(c,cb,0)); T(!SetInteractionConfigurationInteractionContext(c,2,cf));
  click(c,POINTER_FLAG_FIRSTBUTTON,50,51,60); T(tap==1&&!dbl&&!sec);
  now+=100; click(c,POINTER_FLAG_FIRSTBUTTON,50,50,60); T(tap==1&&dbl==1);
  now+=2000; click(c,POINTER_FLAG_SECONDBUTTON,50,50,700); T(sec==1&&tap==1);
  now+=2000; click(c,POINTER_FLAG_THIRDBUTTON,50,50,60); T(sec==1&&tap==1);
  now+=2000; click(c,POINTER_FLAG_FIRSTBUTTON,50,90,60); click(c,POINTER_FLAG_SECONDBUTTON,50,90,60); T(sec==1&&tap==1&&!bad);
  now+=2000; ev(c,6,50); now+=50; ev(c,6,51); ev(c,2,51); ev(c,2,51); T(tap==2); /* contact-only packets */
  /* one call with a history, newest first */
  { POINTER_INFO p[2]={{0}}; now+=2000; for(int i=0;i<2;i++){p[i].pointerType=PT_MOUSE;p[i].pointerId=1;p[i].dwTime=now;} p[1].pointerFlags=POINTER_FLAG_DOWN|POINTER_FLAG_FIRSTBUTTON; p[0].pointerFlags=POINTER_FLAG_UP;
    T(!BufferPointerPacketsInteractionContext(c,2,p)); T(!ProcessBufferedPacketsInteractionContext(c)); T(tap==3); }
  /* WinUI passes pixels relative to its window but himetric relative to the screen, and takes the output as screen pixels */
  { POINTER_INFO p={0}; UINT dpi=GetDpiForSystem(); p.pointerType=PT_MOUSE;p.pointerId=1; p.ptPixelLocation.x=241; p.ptHimetricLocation.x=500*2540/dpi;
    for(int i=0;i<2;i++){ now+=2000; p.dwTime=now; p.pointerFlags=POINTER_FLAG_DOWN|(i?POINTER_FLAG_SECONDBUTTON:POINTER_FLAG_FIRSTBUTTON); BufferPointerPacketsInteractionContext(c,1,&p); ProcessBufferedPacketsInteractionContext(c);
      p.dwTime=now+50; p.pointerFlags=POINTER_FLAG_UP; ox=0; BufferPointerPacketsInteractionContext(c,1,&p); ProcessBufferedPacketsInteractionContext(c); if(ox!=500){printf("CHECK FAILED: x %f\n",ox);return 1;} } }
  T(!DestroyInteractionContext(c)); puts("CHECK OK"); return 0; }
