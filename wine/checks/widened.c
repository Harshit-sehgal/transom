/* Bounds of stroked shapes. The UI compositor asks for them for every outlined shape (a progress ring, an icon);
 * on an error it throws its graphics device away and makes another one, at every frame. */
#define COBJMACROS
#define INITGUID
#include <windows.h>
#include <d2d1.h>
#include <math.h>
#include <stdio.h>
static int bad;
static void is(const char *what,HRESULT hr,D2D1_RECT_F r,float l,float t,float R,float b)
{
    const float e=.06f; int ok=hr==S_OK&&fabsf(r.left-l)<e&&fabsf(r.top-t)<e&&fabsf(r.right-R)<e&&fabsf(r.bottom-b)<e; if(!ok)bad++;
    printf("%s %-26s hr %#lx {%.2f %.2f %.2f %.2f} want {%.2f %.2f %.2f %.2f}\n",ok?"ok  ":"FAIL",what,hr,r.left,r.top,r.right,r.bottom,l,t,R,b);
}
static ID2D1Factory *f; static D2D1_RECT_F r;
static ID2D1StrokeStyle *style(D2D1_CAP_STYLE c,D2D1_LINE_JOIN j,float limit)
{ D2D1_STROKE_STYLE_PROPERTIES p={c,c,c,j,limit}; ID2D1StrokeStyle *s=0; ID2D1Factory_CreateStrokeStyle(f,&p,NULL,0,&s); return s; }
static ID2D1Geometry *path(D2D1_FIGURE_END end,const D2D1_POINT_2F *p,int n)
{ ID2D1PathGeometry *g; ID2D1GeometrySink *s; ID2D1Factory_CreatePathGeometry(f,&g); ID2D1PathGeometry_Open(g,&s);
  ID2D1GeometrySink_BeginFigure(s,p[0],D2D1_FIGURE_BEGIN_HOLLOW); ID2D1GeometrySink_AddLines(s,p+1,n-1); ID2D1GeometrySink_EndFigure(s,end); ID2D1GeometrySink_Close(s); return (ID2D1Geometry*)g; }
typedef HRESULT (WINAPI *widened)(void*,float,ID2D1StrokeStyle*,const D2D1_MATRIX_3X2_F*,float,D2D1_RECT_F*); /* mingw's macro lacks an argument */
#define W(g,w,s,m) ((widened)((ID2D1Geometry*)(g))->lpVtbl->GetWidenedBounds)((g),w,s,m,0.01f,&r)
#define B(g,m) ID2D1Geometry_GetBounds((ID2D1Geometry*)(g),m,&r)
int main(void)
{
    ID2D1EllipseGeometry *e; ID2D1RectangleGeometry *q; ID2D1RoundedRectangleGeometry *rr; ID2D1TransformedGeometry *t; ID2D1PathGeometry *o; ID2D1GeometrySink *os; ID2D1Geometry *g; HRESULT hr;
    D2D1_ELLIPSE ed={{10,20},5,8}; D2D1_RECT_F rd={10,20,30,40}; D2D1_ROUNDED_RECT rrd={{10,20,30,40},4,4};
    D2D1_MATRIX_3X2_F m={{{2,0,0,3,1,1}}}; float c=sqrtf(.5f); D2D1_MATRIX_3X2_F rot={{{c,c,-c,c,0,0}}};
    D2D1_POINT_2F line[]={{0,0},{10,0}}, ell[]={{0,0},{10,0},{10,10}}, sharp[]={{0,0},{10,0},{0,1}};
    D2D1CreateFactory(D2D1_FACTORY_TYPE_SINGLE_THREADED,&IID_ID2D1Factory,NULL,(void**)&f);
    ID2D1Factory_CreateEllipseGeometry(f,&ed,&e); ID2D1Factory_CreateRectangleGeometry(f,&rd,&q); ID2D1Factory_CreateRoundedRectangleGeometry(f,&rrd,&rr);
    hr=B(e,NULL); is("ellipse bounds",hr,r,5,12,15,28); hr=B(e,&m); is("ellipse bounds scaled",hr,r,11,37,31,85);
    hr=B(rr,NULL); is("rounded bounds",hr,r,10,20,30,40); hr=B(rr,&m); is("rounded bounds scaled",hr,r,21,61,61,121);
    hr=W(e,2,NULL,NULL); is("ellipse",hr,r,4,11,16,29); hr=W(e,2,NULL,&m); is("ellipse scaled",hr,r,9,34,33,88);
    hr=W(q,2,NULL,NULL); is("rectangle",hr,r,9,19,31,41); hr=W(rr,2,NULL,NULL); is("rounded",hr,r,9,19,31,41);
    ID2D1Factory_CreateTransformedGeometry(f,(ID2D1Geometry*)q,&m,&t); hr=W(t,2,NULL,NULL); is("transformed",hr,r,20,60,62,122);
    g=path(D2D1_FIGURE_END_OPEN,line,2); hr=W(g,2,NULL,NULL); is("line, flat",hr,r,0,-1,10,1);
    hr=W(g,2,style(D2D1_CAP_STYLE_ROUND,D2D1_LINE_JOIN_ROUND,10),NULL); is("line, round",hr,r,-1,-1,11,1);
    hr=W(g,2,style(D2D1_CAP_STYLE_SQUARE,D2D1_LINE_JOIN_ROUND,10),NULL); is("line, square",hr,r,-1,-1,11,1);
    hr=W(g,2,style(D2D1_CAP_STYLE_ROUND,D2D1_LINE_JOIN_ROUND,10),&rot); is("line, round, turned",hr,r,-1,-1,10*c+1,10*c+1);
    g=path(D2D1_FIGURE_END_OPEN,ell,3); hr=W(g,2,NULL,NULL); is("corner, miter",hr,r,0,-1,11,10);
    g=path(D2D1_FIGURE_END_OPEN,sharp,3); hr=W(g,2,style(D2D1_CAP_STYLE_FLAT,D2D1_LINE_JOIN_BEVEL,10),NULL); is("sharp, bevel",hr,r,-.1f,-1,10.1f,2);
    hr=W(g,2,style(D2D1_CAP_STYLE_FLAT,D2D1_LINE_JOIN_ROUND,10),NULL); is("sharp, round",hr,r,-.1f,-1,11,2);
    hr=W(g,2,style(D2D1_CAP_STYLE_FLAT,D2D1_LINE_JOIN_MITER_OR_BEVEL,10),NULL); is("sharp, over the limit",hr,r,-.1f,-1,10.1f,2);
    hr=W(g,2,style(D2D1_CAP_STYLE_FLAT,D2D1_LINE_JOIN_MITER_OR_BEVEL,30),NULL); is("sharp, under the limit",hr,r,-.1f,-1,30.05f,2);
    ID2D1Factory_CreatePathGeometry(f,&o); ID2D1PathGeometry_Open(o,&os); hr=W(o,2,NULL,NULL); if(hr!=D2DERR_WRONG_STATE){bad++;printf("FAIL open path hr %#lx\n",hr);}
    printf("done, %d bad\n",bad); return bad;
}
