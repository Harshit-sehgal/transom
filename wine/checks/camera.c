/* WoW64 camera format enumeration must return a NULL pUnk without starting a stream.
 * Needs a V4L2 source. Run only in a disposable prefix with camera permission.
 * i686-w64-mingw32-gcc camera.c -o camera.exe -lole32 -lstrmiids -luuid */
#define COBJMACROS
#include <windows.h>
#include <dshow.h>
#include <stdio.h>

#define ok(call) do { HRESULT hr = (call); if (hr != S_OK) { \
    printf("FAIL %s hr=%08lx\n", #call, (unsigned long)hr); return 1; } } while (0)

static int check_type(const char *name, AM_MEDIA_TYPE *type)
{
    if (!type || type->pUnk || type->cbFormat < sizeof(VIDEOINFOHEADER) || !type->pbFormat ||
        !IsEqualGUID(&type->formattype,&FORMAT_VideoInfo)) {
        printf("FAIL %s camera media type missing, invalid or non-null pUnk\n",name);
        return 1;
    }
    const BITMAPINFOHEADER *bmi = &((VIDEOINFOHEADER *)type->pbFormat)->bmiHeader;
    printf("format %s width=%ld height=%ld bpp=%u pUnk=NULL\n",name,bmi->biWidth,bmi->biHeight,bmi->biBitCount);
    int invalid = !bmi->biWidth || !bmi->biHeight || !bmi->biBitCount;
    CoTaskMemFree(type->pbFormat);
    CoTaskMemFree(type);
    return invalid;
}

int main(void)
{
    ICreateDevEnum *dev;
    IEnumMoniker *list;
    IMoniker *camera;
    IBaseFilter *source;
    IEnumPins *pins;
    IPin *pin;
    AM_MEDIA_TYPE *type;
    setbuf(stdout, NULL);
    ok(CoInitializeEx(NULL, COINIT_MULTITHREADED));
    ok(CoCreateInstance(&CLSID_SystemDeviceEnum,NULL,CLSCTX_INPROC_SERVER,&IID_ICreateDevEnum,(void **)&dev));
    ok(ICreateDevEnum_CreateClassEnumerator(dev,&CLSID_VideoInputDeviceCategory,&list,0));
    ok(IEnumMoniker_Next(list,1,&camera,NULL));
    ok(IMoniker_BindToObject(camera,NULL,NULL,&IID_IBaseFilter,(void **)&source));
    ok(IBaseFilter_EnumPins(source,&pins));
    ok(IEnumPins_Next(pins,1,&pin,NULL));
    IEnumMediaTypes *types;
    puts("camera IPin::EnumMediaTypes");
    ok(IPin_EnumMediaTypes(pin,&types));
    ok(IEnumMediaTypes_Next(types,1,&type,NULL));
    if (check_type("IEnumMediaTypes::Next",type)) return 4;
    ok(IEnumMediaTypes_Reset(types));
    IEnumMediaTypes_Release(types);
    IPin_Release(pin);
    IEnumPins_Release(pins);
    IBaseFilter_Release(source);
    IMoniker_Release(camera);
    IEnumMoniker_Release(list);
    ICreateDevEnum_Release(dev);
    CoUninitialize();
    puts("PASS camera allow");
    return 0;
}
