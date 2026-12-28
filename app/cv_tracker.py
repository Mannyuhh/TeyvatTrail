"""Optional screenshot-only cvAutoTrack 7.9.5 backend in a separate process."""
import ctypes as C
import json
import math
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

DLL=Path(__file__).resolve().parent/"vendor"/"cvAutoTrack"/"cvAutoTrack.dll"
PREFIX="TRAILCV "

def world_position(raw, map_id):
    """TianLi surface coordinates -> in-game horizontal (X,Z).

    The published GIA coordinate model uses swapped axes, inverted directions,
    a 2:1 scale, and the reference center (793.9, -1237.8).
    https://github.com/infstellar/genshin_impact_assistant/blob/main/source/map/extractor/convert.py
    """
    if map_id != 0 or not all(math.isfinite(v) for v in raw):return None
    east,south=raw
    return (-1237.8-south)/2,(793.9-east)/2

def world_to_screen_delta(dx,dy):
    """In-game X increases north, Z increases west."""
    return -dy,-dx

def fit_transform(samples):
    """Fit a signed, axis-aligned uniform scale and translation from two well-spaced pairs.
    Both axes must have significant motion to determine their signs reliably.
    Additional pairs must agree with the fit to within 35 world units.
    """
    if len(samples)<2: return None
    a,b=max(((a,b) for i,a in enumerate(samples) for b in samples[i+1:]),
            key=lambda pair:math.hypot(pair[0][0][0]-pair[1][0][0],pair[0][0][1]-pair[1][0][1]))
    rx=b[0][0]-a[0][0];ry=b[0][1]-a[0][1]
    wx=b[1][0]-a[1][0];wy=b[1][1]-a[1][1]
    if min(abs(rx),abs(ry))<60 or min(abs(wx),abs(wy))<25:return None
    sx=wx/rx;sy=wy/ry
    if not math.isclose(abs(sx),abs(sy),rel_tol=.12):return None
    scale=(abs(wx*rx)+abs(wy*ry))/(rx*rx+ry*ry)
    sx=math.copysign(scale,sx);sy=math.copysign(scale,sy)
    ox=sum(s[1][0]-s[0][0]*sx for s in samples)/len(samples)
    oy=sum(s[1][1]-s[0][1]*sy for s in samples)/len(samples)
    fit=[sx,sy,ox,oy]
    if any(math.dist(convert_position(s[0],fit),s[1])>35 for s in samples):return None
    return fit

def convert_position(raw,fit):
    sx,sy,ox,oy=fit
    return raw[0]*sx+ox,raw[1]*sy+oy

class Tracker:
    def __init__(self,profile_dir):
        self.profile_dir=Path(profile_dir)
        self.proc=None;self.inbox=queue.Queue();self.handle=None
        self.last_request=0;self.last_reply=0;self.ready=False
        self.sample=None;self.status="Waiting for game";self.failures=0;self.retry_at=0
    def stop(self):
        p=self.proc;self.proc=None;self.ready=False;self.sample=None;self.handle=None
        if p and p.poll() is None:
            try:p.terminate()
            except OSError:pass
    def start(self,handle):
        self.stop()
        self.handle=handle;self.inbox=queue.Queue()
        if not DLL.is_file():
            self.status="cvAutoTrack DLL missing";self.retry_at=time.monotonic()+30;return
        self.profile_dir.mkdir(parents=True,exist_ok=True)
        exe=Path(sys.executable)
        if exe.name.lower()=="pythonw.exe":exe=exe.with_name("python.exe")
        self.proc=subprocess.Popen([str(exe),"-u",str(Path(__file__).resolve()),"--worker",str(handle)],
                                   stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                                   text=True,encoding="utf-8",errors="replace",cwd=str(self.profile_dir),
                                   creationflags=0x08000000)
        p=self.proc;inbox=self.inbox
        def reader():
            try:
                for line in p.stdout:
                    if line.startswith(PREFIX):
                        try:inbox.put(json.loads(line[len(PREFIX):]))
                        except ValueError:pass
            finally:inbox.put({"type":"closed"})
        threading.Thread(target=reader,daemon=True).start()
        self.status="Starting cvAutoTrack";self.last_request=0;self.last_reply=time.monotonic()
    def poll(self,handle):
        now=time.monotonic()
        if not self.proc or self.handle!=handle or self.proc.poll() is not None:
            if now>=self.retry_at:
                try:self.start(handle)
                except OSError as e:self.status=f"cvAutoTrack could not start: {e}";self.retry_at=now+10
            return None
        while not self.inbox.empty():
            event=self.inbox.get_nowait();kind=event.get("type")
            self.last_reply=now
            if kind=="ready":
                self.ready=True;self.status="cvAutoTrack ready";self.failures=0
            elif kind=="position":
                self.sample=(event["x"],event["y"],event["map"],now);self.failures=0
                self.status="Position recognized"
            elif kind=="miss":
                self.sample=None;self.failures+=1
                code=event.get('error','unknown')
                self.status=(f"Game window not found ({code})" if code in (10,101) else f"Window capture unavailable ({code})" if code in (10001,10013) else f"Minimap not recognized ({code})")
            elif kind in ("closed","error"):
                self.status=event.get("message","cvAutoTrack worker stopped")
                self.stop();self.retry_at=now+10;return None
        # One request at a time. A stuck native call cannot hang the UI.
        if now-self.last_reply>(25 if self.ready else 90):
            self.status="cvAutoTrack timed out";self.stop();self.retry_at=now+10;return None
        if self.ready and now-self.last_request>=.5 and self.last_reply>=self.last_request:
            try:self.proc.stdin.write("scan\n");self.proc.stdin.flush();self.last_request=now
            except (OSError, BrokenPipeError):self.stop();self.retry_at=now+10
        return self.sample if self.sample and now-self.sample[3]<2.5 else None

def worker(handle):
    def send(**event):print(PREFIX+json.dumps(event),flush=True)
    d=None;initialized=False
    try:
        d=C.WinDLL(str(DLL))
        def bind(name,args,restype=C.c_bool):
            f=getattr(d,name);f.argtypes=args;f.restype=restype;return f
        init=bind("init",[]);uninit=bind("uninit",[])
        bind("SetDisableFileLog",[])()
        ver=bind("GetCompileVersion",[C.c_char_p,C.c_int])
        buf=C.create_string_buffer(128);ver(buf,len(buf))
        if not init():raise RuntimeError("Native initialization failed")
        initialized=True
        sethandle=bind("SetHandle",[C.c_longlong])
        # Automatic resolution is more reliable on current Windows; the parent
        # still gates scans on the foreground Genshin window.
        sethandle(0)
        bitblt=bind("SetUseBitbltCaptureMode",[]);dx11=bind("SetUseDx11CaptureMode",[])
        bitblt()
        get=bind("GetPositionOfMap",[C.POINTER(C.c_double),C.POINTER(C.c_double),C.POINTER(C.c_int)])
        err=bind("GetLastErr",[],C.c_int)
        send(type="ready",version=buf.value.decode("ascii",errors="replace"))
        misses=0
        for line in sys.stdin:
            if line.strip()!="scan":continue
            x=C.c_double();y=C.c_double();map_id=C.c_int()
            ok=get(C.byref(x),C.byref(y),C.byref(map_id))
            if ok and math.isfinite(x.value) and math.isfinite(y.value):
                misses=0;send(type="position",x=x.value,y=y.value,map=map_id.value)
            else:
                misses+=1
                code=err()
                if misses==4:dx11();sethandle(0)
                elif misses==8:sethandle(handle)
                elif misses==12:bitblt();sethandle(0);misses=0
                send(type="miss",error=code)
    except Exception as e:send(type="error",message=str(e))
    finally:
        if initialized:
            try:d.uninit()
            except Exception:pass

if __name__=="__main__" and len(sys.argv)==3 and sys.argv[1]=="--worker":worker(int(sys.argv[2]))
