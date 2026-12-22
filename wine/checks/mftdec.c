/* Browsers without codecs of their own take the H.264 and AAC decoders straight from their DLLs, on a thread where COM was never started. */
#define COBJMACROS
#include <windows.h>
#include <initguid.h>
#include <mfapi.h>
#include <mfidl.h>
#include <mferror.h>
#include <mftransform.h>
#include <wmcodecdsp.h>
#include <stdio.h>
#define T(e) do{ HRESULT h_; if((h_=(e))){printf("CHECK FAILED line %d: %s = %#lx\n",__LINE__,#e,h_);return 1;} }while(0)
#define B(e) do{ if(!(e)){printf("CHECK FAILED line %d: %s\n",__LINE__,#e);return 1;} }while(0)
typedef HRESULT (WINAPI *gco)(REFCLSID,REFIID,void**);
static BYTE buf[200000];
static int run(const char*dll,const GUID*clsid,const char*file,BOOL video){
  IClassFactory*f; IMFTransform*t; IMFMediaType*in,*out; IMFSample*s; IMFMediaBuffer*b; BYTE*p; DWORD n,st,len,total=0,frames=0,pos,size=0; HANDLE h; MFT_OUTPUT_STREAM_INFO si; HRESULT hr; GUID g; int i;
  h=CreateFileA(file,GENERIC_READ,1,0,OPEN_EXISTING,0,0); B(h!=INVALID_HANDLE_VALUE); ReadFile(h,buf,sizeof(buf),&n,0); CloseHandle(h);
  T(((gco)GetProcAddress(LoadLibraryA(dll),"DllGetClassObject"))(clsid,&IID_IClassFactory,(void**)&f)); T(IClassFactory_CreateInstance(f,NULL,&IID_IMFTransform,(void**)&t));
  MFCreateMediaType(&in); IMFMediaType_SetGUID(in,&MF_MT_MAJOR_TYPE,video?&MFMediaType_Video:&MFMediaType_Audio); IMFMediaType_SetGUID(in,&MF_MT_SUBTYPE,video?&MFVideoFormat_H264:&MFAudioFormat_AAC);
  if(video) IMFMediaType_SetUINT64(in,&MF_MT_FRAME_SIZE,320ull<<32|240);
  else { static const BYTE ud[]={1,0,0,0,0,0,0,0,0,0,0,0,0x12,0x08}; IMFMediaType_SetUINT32(in,&MF_MT_AAC_PAYLOAD_TYPE,0); IMFMediaType_SetUINT32(in,&MF_MT_AUDIO_NUM_CHANNELS,1); IMFMediaType_SetUINT32(in,&MF_MT_AUDIO_SAMPLES_PER_SECOND,44100); IMFMediaType_SetBlob(in,&MF_MT_USER_DATA,ud,sizeof(ud)); }
  { IMFAttributes*at; T(IMFTransform_GetAttributes(t,&at)); IMFAttributes_Release(at); }
  T(IMFTransform_SetInputType(t,0,in,0));
  for(i=0;;i++){ T(IMFTransform_GetOutputAvailableType(t,0,i,&out)); IMFMediaType_GetGUID(out,&MF_MT_SUBTYPE,&g); if(IsEqualGUID(&g,video?&MFVideoFormat_NV12:&MFAudioFormat_Float)) break; }
  T(IMFTransform_SetOutputType(t,0,out,0));
  /* one AAC frame at a time, without its 7-byte ADTS header; the video clip in one piece */
  for(pos=0;;pos+=size){ BOOL end=pos>=n; if(end) T(IMFTransform_ProcessMessage(t,MFT_MESSAGE_COMMAND_DRAIN,0));
   else { DWORD skip=video?0:7; size=video?n:((buf[pos+3]&3)<<11|buf[pos+4]<<3|buf[pos+5]>>5);
    T(MFCreateMemoryBuffer(size,&b)); IMFMediaBuffer_Lock(b,&p,0,0); memcpy(p,buf+pos+skip,size-skip); IMFMediaBuffer_Unlock(b); IMFMediaBuffer_SetCurrentLength(b,size-skip);
    MFCreateSample(&s); IMFSample_AddBuffer(s,b); IMFSample_SetSampleTime(s,frames*232200ll); T(IMFTransform_ProcessInput(t,0,s,0)); }
  for(;;){ MFT_OUTPUT_DATA_BUFFER o={0}; T(IMFTransform_GetOutputStreamInfo(t,0,&si)); MFCreateSample(&s); if(!si.cbSize) si.cbSize=1<<20; MFCreateMemoryBuffer(si.cbSize,&b); IMFSample_AddBuffer(s,b); o.pSample=s;
    hr=IMFTransform_ProcessOutput(t,0,1,&o,&st);
    if(hr==MF_E_TRANSFORM_STREAM_CHANGE){ T(IMFTransform_GetOutputAvailableType(t,0,0,&out)); T(IMFTransform_SetOutputType(t,0,out,0)); continue; }
    if(hr==MF_E_TRANSFORM_NEED_MORE_INPUT) break; T(hr); IMFMediaBuffer_GetCurrentLength(b,&len); total+=len; frames++; }
   if(end) break; }
  printf("%s: %lu pieces, %lu bytes\n",dll,frames,total); B(video?frames==50:total>300000); return 0; }
static DWORD WINAPI go(void*x){ return run("msmpeg2vdec.dll",&CLSID_CMSH264DecoderMFT,"src/checks/data/clip.h264",TRUE)+run("msauddecmft.dll",&CLSID_CMSAACDecMFT,"src/checks/data/clip.adts",FALSE); }
int main(void){ DWORD r; HANDLE h; h=CreateThread(0,0,go,0,0,0); WaitForSingleObject(h,60000); GetExitCodeThread(h,&r); puts(r?"FAILED":"CHECK OK"); return r; }
