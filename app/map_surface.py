"""Antialiased, genuinely translucent map sprites on one native layered window."""
import ctypes as C
from ctypes import wintypes as W
import math,struct
from functools import lru_cache
from map_vision import np
from edge_guide import U,G,H,Blend
import windows

@lru_cache(maxsize=1024)
def marker_sprite(radius,color,found,diamond,fx=0,fy=0):
    """Premultiplied BGRA, pixel-area sampled at 4x. Subpixel phase in quarters."""
    r=float(radius);spread=min(3.,max(2.,.43*r))
    pad=math.ceil(r+(2 if found else spread+1));n=2*pad+1;k=4
    ys,xs=np.mgrid[:n*k,:n*k].astype(np.float32)
    xs=(xs+.5)/k-.5-pad-fx/4;ys=(ys+.5)/k-.5-pad-fy/4
    if diamond=="shrine":
        # Original shrine silhouette: peaked top, straight sides, soft base.
        sd=np.maximum.reduce([np.abs(xs)-.76*r, -ys-.88*r, ys-.80*r,
                              (np.abs(xs)-(ys+.88*r)*1.25)/1.6])
        d=r+sd
    else:d=(np.abs(xs)+np.abs(ys)) if diamond else np.hypot(xs,ys)
    edge=np.clip((r+.8-d)/1.65,0,1);edge=edge*edge*(3-2*edge)
    body=np.array([int(color[i:i+2],16) for i in (1,3,5)],np.float32)
    rgba=np.empty((n*k,n*k,4),np.float32)
    if found:
        # The collected state stays exactly as subdued and translucent as before.
        alpha=edge*.42
        rgba[:,:,:3]=body[::-1]*alpha[:,:,None]
    else:
        depth=np.clip((r-d)/max(1.,r*.42),0,1)
        rim=body*.80
        rgb=rim+depth[:,:,None]*(body-rim)
        gleam=np.exp(-((xs+.16*r)**2+(ys+.20*r)**2)/(2*max(1.,r*.36)**2))*.58
        rgb=rgb+gleam[:,:,None]*(np.array([238.,255.,240.])-rgb)
        # A fine luminous rim and small colored bloom, not a larger solid dot.
        rimlight=.28*np.exp(-.5*((d-r*.78)/max(.7,r*.15))**2)
        rgb=rgb+rimlight[:,:,None]*(np.array([238.,255.,240.])-rgb)
        core=edge*.97
        dist=np.maximum(0.,d-r)
        fall=np.clip(1-dist/spread,0,1)
        bloom=.48*fall*fall*(3-2*fall)*(1-core)
        halo_rgb=body*.91+np.array([239.,255.,242.])*.09
        alpha=core+bloom
        rgba[:,:,:3]=rgb[:,:,::-1]*core[:,:,None]+halo_rgb[::-1]*bloom[:,:,None]
    rgba[:,:,3]=alpha*255
    # Averaging premultiplied channels preserves real transparency at the edge.
    pixels=rgba.reshape(n,k,n,k,4).mean(axis=(1,3))
    out=np.round(pixels).astype(np.uint8)
    out[out[:,:,3]<3]=0
    out[:,:,:3]=np.minimum(out[:,:,:3],out[:,:,3:4])
    out.setflags(write=False)
    return out

def phase(value):
    q=round(value*4)
    return q//4,q%4

def sprite_blit(dest,x,y,r,color,found,diamond):
    ix,fx=phase(x);iy,fy=phase(y)
    sprite=marker_sprite(round(r,2),color,found,diamond,fx,fy)
    n=sprite.shape[0];half=n//2;left=ix-half;top=iy-half
    h,w=dest.shape[:2];x0=max(0,left);y0=max(0,top);x1=min(w,left+n);y1=min(h,top+n)
    if x0>=x1 or y0>=y1:return
    src=sprite[y0-top:y1-top,x0-left:x1-left]
    region=dest[y0:y1,x0:x1]
    # Keep the most opaque complete premultiplied pixel at overlaps. This
    # avoids compound darkening/muddy colors when dots nearly coincide and
    # reduces each tiny sprite copy to one vectorized native operation.
    # BGRA is little-endian, so the alpha byte dominates unsigned comparison.
    dst32=region.view('<u4');src32=src.view('<u4')
    np.maximum(dst32,src32,out=dst32)

class MapSurface:
    def __init__(self,callback):
        self.callback=callback;self.hwnd=self.dc=self.bmp=self.old=None
        self.mouse=None;self.pixels=None;self.dims=None;self.visible=False;self.last=None
    def _allocate(self,w,h):
        self.close()
        try:
            # No WS_EX_TRANSPARENT: nonzero alpha is hit-testable, blank pixels
            # pass through to the actual map. No activation or taskbar entry.
            self.hwnd=U.CreateWindowExW(0x08080088,'Static','Teyvat Trail map markers',0x80000100,0,0,w,h,None,None,None,None)
            if not self.hwnd:raise C.WinError(C.get_last_error())
            U.SetWindowDisplayAffinity(self.hwnd,0x11)
            self.mouse=windows.OverlayMouse(None,None,self.callback,hwnd=self.hwnd)
            if not self.mouse.handles:raise RuntimeError('Map marker mouse subclass unavailable')
            self.dc=G.CreateCompatibleDC(None);bits=C.c_void_p()
            info=C.create_string_buffer(struct.pack('<IiiHHIIiiII',40,w,-h,1,32,0,0,0,0,0,0))
            self.bmp=G.CreateDIBSection(self.dc,info,0,C.byref(bits),None,0)
            if not self.bmp or not bits:raise C.WinError(C.get_last_error())
            self.old=G.SelectObject(self.dc,self.bmp)
            self.buffer=(C.c_ubyte*(w*h*4)).from_address(bits.value)
            self.pixels=np.ctypeslib.as_array(self.buffer).reshape(h,w,4)
            self.dims=(w,h)
        except Exception:self.close();raise
    def paint(self,rect,specs):
        x,y,w,h=map(int,rect)
        if not specs:self.hide();return
        if self.dims!=(w,h):self._allocate(w,h)
        # Quantized subpixel positions make stationary frames cheap to skip.
        signature=(x,y,w,h,tuple((key,round(px*4),round(py*4),round(r,2),color,found,diamond) for key,px,py,r,color,found,diamond in specs))
        if signature==self.last and self.visible:return
        self.pixels.fill(0)
        for _,px,py,r,color,found,diamond in specs:sprite_blit(self.pixels,px,py,r,color,found,diamond)
        pt=W.POINT(x,y);size=W.SIZE(w,h);src=W.POINT(0,0)
        if not U.UpdateLayeredWindow(self.hwnd,None,C.byref(pt),C.byref(size),self.dc,C.byref(src),0,C.byref(Blend(0,0,255,1)),2):
            self.hide();raise C.WinError(C.get_last_error())
        self.last=signature
        if not self.visible:
            U.SetWindowPos(self.hwnd,H(-1),0,0,0,0,0x0013|0x0040)
            self.visible=True
    def hide(self):
        if self.visible and self.hwnd:U.ShowWindow(self.hwnd,0)
        self.visible=False;self.last=None
    def close(self):
        self.hide()
        if self.mouse:self.mouse.close();self.mouse=None
        if self.hwnd:U.DestroyWindow(self.hwnd);self.hwnd=None
        self.pixels=None;self.buffer=None
        if self.dc and self.old:G.SelectObject(self.dc,self.old)
        if self.bmp:G.DeleteObject(self.bmp);self.bmp=None
        if self.dc:G.DeleteDC(self.dc);self.dc=None
        self.old=None;self.dims=None
