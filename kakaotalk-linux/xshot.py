#!/usr/bin/env python3
# Capture an X window (default root) via XGetImage; ffmpeg x11grab renders KakaoTalk windows black.
import ctypes, ctypes.util, sys, subprocess
x11=ctypes.cdll.LoadLibrary(ctypes.util.find_library('X11'))
x11.XOpenDisplay.restype=ctypes.c_void_p
class XI(ctypes.Structure):
    _fields_=[('width',ctypes.c_int),('height',ctypes.c_int),('xoffset',ctypes.c_int),('format',ctypes.c_int),
      ('data',ctypes.c_void_p),('byte_order',ctypes.c_int),('bitmap_unit',ctypes.c_int),('bitmap_bit_order',ctypes.c_int),
      ('bitmap_pad',ctypes.c_int),('depth',ctypes.c_int),('bytes_per_line',ctypes.c_int),('bits_per_pixel',ctypes.c_int),
      ('red_mask',ctypes.c_ulong),('green_mask',ctypes.c_ulong),('blue_mask',ctypes.c_ulong)]
x11.XGetImage.restype=ctypes.POINTER(XI)
from PIL import Image
d=x11.XOpenDisplay(b':4')
out=sys.argv[1]; wid=int(sys.argv[2],16) if len(sys.argv)>2 else 0
if wid==0:
    root=subprocess.check_output(['xwininfo','-root']).decode()
    wid=int([l for l in root.splitlines() if 'Window id' in l][0].split()[3],16)
info=subprocess.check_output(['xwininfo','-id',hex(wid)]).decode()
w=int([l for l in info.splitlines() if 'Width:' in l][0].split()[-1]); h=int([l for l in info.splitlines() if 'Height:' in l][0].split()[-1])
img=x11.XGetImage(ctypes.c_void_p(d),ctypes.c_ulong(wid),0,0,w,h,ctypes.c_ulong(0xffffffff),2)
xi=img.contents
buf=ctypes.string_at(xi.data, xi.bytes_per_line*h)
Image.frombuffer('RGB',(w,h),buf,'raw','BGRX',xi.bytes_per_line,1).save(out)
