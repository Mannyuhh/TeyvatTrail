"""Native screen capture, game window location and global hotkeys."""
import ctypes as C
from ctypes import wintypes as W
import queue
import threading
import struct
import os
import time
import math

user = C.WinDLL("user32", use_last_error=True)
gdi = C.WinDLL("gdi32", use_last_error=True)
def signature(lib, name, result, args):
    func=getattr(lib,name); func.restype=result; func.argtypes=args; return func
H=W.HANDLE
signature(user,"GetDC",H,[H])
signature(user,"ReleaseDC",C.c_int,[H,H])
signature(user,"GetForegroundWindow",H,[])
signature(user,"GetAncestor",H,[H,W.UINT])
signature(user,"GetWindowTextW",C.c_int,[H,W.LPWSTR,C.c_int])
signature(user,"GetWindowThreadProcessId",W.DWORD,[H,C.POINTER(W.DWORD)])
signature(user,"SetForegroundWindow",W.BOOL,[H])
signature(user,"IsWindow",W.BOOL,[H])
signature(user,"GetClientRect",W.BOOL,[H,C.POINTER(W.RECT)])
signature(user,"ClientToScreen",W.BOOL,[H,C.POINTER(W.POINT)])
signature(user,"GetWindowLongW",C.c_long,[H,C.c_int])
signature(user,"SetWindowLongW",C.c_long,[H,C.c_int,C.c_long])
signature(user,"SetWindowDisplayAffinity",W.BOOL,[H,W.DWORD])
signature(gdi,"CreateCompatibleDC",H,[H])
signature(gdi,"CreateCompatibleBitmap",H,[H,C.c_int,C.c_int])
signature(gdi,"SelectObject",H,[H,H])
signature(gdi,"DeleteObject",W.BOOL,[H])
signature(gdi,"DeleteDC",W.BOOL,[H])
signature(gdi,"StretchBlt",W.BOOL,[H,C.c_int,C.c_int,C.c_int,C.c_int,H,C.c_int,C.c_int,C.c_int,C.c_int,W.DWORD])
signature(gdi,"SetStretchBltMode",C.c_int,[H,C.c_int])
signature(gdi,"GetDIBits",C.c_int,[H,H,W.UINT,W.UINT,C.c_void_p,C.c_void_p,W.UINT])
try: user.SetProcessDpiAwarenessContext(C.c_void_p(-4))
except Exception:
    try: user.SetProcessDPIAware()
    except Exception: pass

def game_rect(hwnd=None):
    hwnd=hwnd or user.GetForegroundWindow()
    if not hwnd: return None
    title=C.create_unicode_buffer(512); user.GetWindowTextW(hwnd,title,512)
    if not any(s in title.value.lower() for s in ("genshin impact","原神")): return None
    rect=W.RECT(); point=W.POINT()
    if not user.GetClientRect(hwnd,C.byref(rect)) or not user.ClientToScreen(hwnd,C.byref(point)): return None
    return point.x,point.y,rect.right,rect.bottom

def own_foreground():
    hwnd=user.GetForegroundWindow();pid=W.DWORD()
    if not hwnd:return False
    user.GetWindowThreadProcessId(hwnd,C.byref(pid))
    return pid.value==os.getpid()

def return_game_focus(hwnd):
    if hwnd and user.IsWindow(hwnd):user.SetForegroundWindow(hwnd)

def panel_style(window):
    hwnd=user.GetAncestor(window.winfo_id(),2)
    style=user.GetWindowLongW(hwnd,-20)
    # Interactive, no taskbar button; unlike the passive HUD, accepts input.
    user.SetWindowLongW(hwnd,-20,(style | 0x80) & ~(0x20 | 0x08000000 | 0x40000))
    user.SetWindowDisplayAffinity(hwnd,0x11)

def overlay_style(window,interactive=False):
    hwnd=user.GetAncestor(window.winfo_id(),2)
    style=user.GetWindowLongW(hwnd,-20)
    style=style | 0x08000000 | 0x80000 | 0x80
    user.SetWindowLongW(hwnd,-20,(style & ~0x20) if interactive else (style | 0x20))
    return bool(user.SetWindowDisplayAffinity(hwnd,0x11))

def capture(x,y,w,h,outw=None,outh=None):
    """Return top-down BGRX screen pixels. Capture only requested screen region."""
    outw=outw or w; outh=outh or h
    if min(w,h,outw,outh)<=0: raise ValueError("Empty capture")
    src=user.GetDC(None); dest=gdi.CreateCompatibleDC(src)
    bmp=gdi.CreateCompatibleBitmap(src,outw,outh)
    old=gdi.SelectObject(dest,bmp)
    try:
        gdi.SetStretchBltMode(dest,4)
        if not gdi.StretchBlt(dest,0,0,outw,outh,src,x,y,w,h,0x00CC0020):
            raise OSError("Screen capture failed")
        gdi.SelectObject(dest,old)
        info=C.create_string_buffer(struct.pack("<IiiHHIIiiII",40,outw,-outh,1,32,0,0,0,0,0,0))
        pixels=C.create_string_buffer(outw*outh*4)
        if not gdi.GetDIBits(dest,bmp,0,outh,pixels,info,0): raise OSError("Bitmap read failed")
        return pixels.raw
    finally:
        gdi.SelectObject(dest,old); gdi.DeleteObject(bmp); gdi.DeleteDC(dest); user.ReleaseDC(None,src)

def gray(x,y,w,h,n=72):
    b=capture(x,y,w,h,n,n)
    return [(29*b[i]+150*b[i+1]+77*b[i+2])>>8 for i in range(0,len(b),4)]

def save_bmp(path,rect):
    x,y,w,h=rect
    raw=capture(x,y,w,h)
    # Negative height stores top-down screen rows.
    header=struct.pack("<2sIHHI",b"BM",54+len(raw),0,0,54)
    dib=struct.pack("<IiiHHIIiiII",40,w,-h,1,32,0,len(raw),0,0,0,0)
    with open(path,"wb") as f: f.write(header+dib+raw)

class Hotkeys:
    def __init__(self):
        self.events=queue.Queue()
        self.thread=threading.Thread(target=self.run,daemon=True)
        self.thread.start()
    def run(self):
        keys={1:0x30,2:0x31,3:0x32,4:0x33,5:0x34,6:0x35}
        for id,key in keys.items():
            if not user.RegisterHotKey(None,id,0x0001|0x4000,key):
                self.events.put(("error",f"Alt+{key-0x30} unavailable"))
        msg=W.MSG()
        while user.GetMessageW(C.byref(msg),None,0,0)>0:
            if msg.message==0x312: self.events.put(("key",int(msg.wParam)))

# Passive left-button observation; right-button routing only on visible map markers.
signature(user,"GetCursorPos",W.BOOL,[C.POINTER(W.POINT)])
signature(user,"GetAsyncKeyState",C.c_short,[C.c_int])
signature(user,"SetWindowPos",W.BOOL,[H,H,C.c_int,C.c_int,C.c_int,C.c_int,W.UINT])

def popup_style(window):
    hwnd=user.GetAncestor(window.winfo_id(),2)
    style=user.GetWindowLongW(hwnd,-20)
    user.SetWindowLongW(hwnd,-20,(style|0x80|0x08000000)&~(0x20|0x40000))
    user.SetWindowDisplayAffinity(hwnd,0x11)
    user.SetWindowPos(hwnd,H(-1),0,0,0,0,0x0001|0x0002|0x0010|0x0020)
    return hwnd

def cursor_state():
    p=W.POINT();user.GetCursorPos(C.byref(p))
    return (p.x,p.y),{button:bool(user.GetAsyncKeyState(vk)&0x8000) for button,vk in (("left",0x01),("right",0x02))}

# Native input for our own layered overlay only; no system-wide hooks.
comctl=C.WinDLL('comctl32',use_last_error=True)
SUBCLASS=C.WINFUNCTYPE(C.c_ssize_t,H,W.UINT,W.WPARAM,W.LPARAM,C.c_size_t,C.c_size_t)
signature(comctl,'SetWindowSubclass',W.BOOL,[H,SUBCLASS,C.c_size_t,C.c_size_t])
signature(comctl,'RemoveWindowSubclass',W.BOOL,[H,SUBCLASS,C.c_size_t])
signature(comctl,'DefSubclassProc',C.c_ssize_t,[H,W.UINT,W.WPARAM,W.LPARAM])
signature(user,'SetCapture',H,[H])
signature(user,'ReleaseCapture',W.BOOL,[])
signature(user,'GetCapture',H,[])

class OverlayMouse:
    def __init__(self,window,canvas,callback,hwnd=None):
        self.callback=callback;self.handles=set();self.native_hwnd=hwnd
        @SUBCLASS
        def proc(hwnd,msg,wp,lp,ident,ref):
            try:
                if msg==0x21:return 3 # MA_NOACTIVATE
                if msg==0x84 and hwnd==self.native_hwnd:return 1 # HTCLIENT on nontransparent pixels
                if msg in (0x204,0x205,0x200):
                    point=W.POINT(C.c_short(lp&0xffff).value,C.c_short((lp>>16)&0xffff).value)
                    user.ClientToScreen(hwnd,C.byref(point))
                    # This callback must NEVER call Tk, save files, or alter a window.
                    # Record the input for the normal UI loop and return immediately.
                    if callback(msg,(point.x,point.y)):return 0
                if msg==0x82:
                    comctl.RemoveWindowSubclass(hwnd,proc,1);self.handles.discard(hwnd)
            except Exception:pass
            return comctl.DefSubclassProc(hwnd,msg,wp,lp)
        self.proc=proc
        for hwnd in ({hwnd} if hwnd else {canvas.winfo_id(),user.GetAncestor(window.winfo_id(),2),window.winfo_id()}):
            if hwnd and comctl.SetWindowSubclass(hwnd,proc,1,0):self.handles.add(hwnd)
    def close(self):
        for hwnd in list(self.handles):
            if user.IsWindow(hwnd):comctl.RemoveWindowSubclass(hwnd,self.proc,1)
        self.handles.clear()

class MapClicks:
    """Passive fallback observation while the full-world map is active."""
    def __init__(self):
        self.active=False;self.closed=False;self.generation=0;self.events=queue.Queue()
        self.snapshot=None;self.native_press=None;self.native_available=False
        threading.Thread(target=self.run,daemon=True).start()
    def set_targets(self,hwnd,points,drag_limit,popup=None):
        self.snapshot=(self.generation,hwnd,time.monotonic(),drag_limit,
                       tuple((key,x,y,r) for key,(_,x,y,r) in points.items()),popup) if self.active else None
    @staticmethod
    def nearest(snapshot,point):
        if not snapshot:return None
        _,_,stamp,_,targets,popup=snapshot
        if time.monotonic()-stamp>.75:return None
        x,y=point
        if popup and popup[0]<=x<popup[2] and popup[1]<=y<popup[3]:return None
        best=None
        for key,px,py,r in targets:
            d=(x-px)**2+(y-py)**2
            if d<=max(8,r+3)**2 and (best is None or (d,key)<best):best=(d,key)
        return best[1] if best else None
    def native_mouse(self,msg,point):
        """Native callback: only immutable geometry, simple state, and queued IDs."""
        snapshot=self.snapshot
        if not self.active or not snapshot:
            self.native_press=None;return False
        now=time.monotonic()
        if msg==0x204:
            key=self.nearest(snapshot,point)
            self.native_press=(snapshot[0],key,point,now,snapshot[3],0) if key is not None else None
            return self.native_press is not None
        press=self.native_press
        if not press:return False
        generation,key,start,stamp,limit,moved=press
        moved=max(moved,math.dist(start,point))
        if msg==0x200:
            self.native_press=(generation,key,start,stamp,limit,moved);return False
        if msg==0x205:
            self.native_press=None
            if generation==snapshot[0] and now-stamp<=.75 and moved<=limit and key==self.nearest(snapshot,point):
                self.events.put((generation,'right-marker',key,0,now))
            return True
        return False

    def enable(self,active):
        active=bool(active)
        if active!=self.active:self.active=active;self.generation+=1
        if not active:self.snapshot=None;self.native_press=None
    def close(self):
        self.closed=True;self.enable(False)
    def run(self):
        import time,math
        prior={};starts={};max_move={};generation=-1
        while not self.closed:
            if not self.active:
                generation=-1;time.sleep(.025);continue
            point,buttons=cursor_state()
            if generation!=self.generation:
                generation=self.generation;prior=buttons.copy();starts.clear();max_move.clear()
            else:
                for button,down in buttons.items():
                    if button=="right" and self.native_available:continue
                    was=prior.get(button,False);start=starts.get(button);prefix='' if button=='left' else 'right-'
                    if down and not was:
                        starts[button]=point;max_move[button]=0;self.events.put((generation,prefix+'down',point,0,time.monotonic()))
                    elif down and start is not None:
                        max_move[button]=max(max_move[button],math.dist(point,start))
                    elif not down and was and start is not None:
                        self.events.put((generation,prefix+'up',point,max(max_move[button],math.dist(point,start)),time.monotonic()));starts.pop(button,None)
                prior=buttons.copy()
            time.sleep(.008)
