"""Screen-only camera heading and per-pixel-alpha chest direction indicators."""
import ctypes as C
from ctypes import wintypes as W
import math
import struct
import time
from functools import lru_cache
import windows
from map_vision import cv, np
from trail_motion import TrailMotion

def angle_delta(a,b):
    return (a-b+180)%360-180

@lru_cache(maxsize=8)
def polar_maps(mw,mh):
    cy,cx=(mh-1)/2,(mw-1)/2
    a=np.deg2rad(np.arange(360));radii=np.linspace(.22,.72,32)*min(mw,mh)/2
    return ((cx+radii[:,None]*np.sin(a)).astype('float32'),(cy-radii[:,None]*np.cos(a)).astype('float32'))

def camera_heading(frame, layout):
    """Read the translucent camera sector, not the blue character arrow."""
    h,w=frame.shape[:2]; f=h/1080
    x,y,mw,mh=[round(v*f) for v in layout]
    if x<0 or y<0 or x+mw>w or y+mh>h or min(mw,mh)<50:return None
    crop=frame[y:y+mh,x:x+mw]
    # Only run on HUD frames with the turquoise player arrow near the centre.
    cy,cx=(mh-1)/2,(mw-1)/2
    p=crop[max(0,int(cy)-10):int(cy)+11,max(0,int(cx)-10):int(cx)+11].astype(np.int16)
    b,g,r=cv.split(p)
    if np.count_nonzero((b>150)&(g>120)&(r<100)&(b-r>85)&(g-r>70))<5:return None
    mx,my=polar_maps(mw,mh)
    polar=cv.remap(crop,mx,my,cv.INTER_LINEAR).astype('float32')
    v=polar.min(axis=2)*.8+polar.mean(axis=2)*.2
    # A white/grey lighting sector has two straight radial boundaries and
    # consistently less saturated terrain within the sector.
    padded=np.concatenate((v[:,-100:],v,v[:,:100]),axis=1)
    sums=np.pad(np.cumsum(padded,axis=1),((0,0),(1,0)))
    base=np.arange(360)+100
    def band(lo,hi):
        return (sums[:,base+hi+1]-sums[:,base+lo])/(hi-lo+1)
    edge=np.median(band(3,9)-band(-9,-3),axis=0)
    best=None
    combined=np.full(360,-1e6)
    for width in range(38,49,2):
        left=np.roll(edge,width);right=-np.roll(edge,-width)
        inner=np.median(band(-width+10,width-10),axis=0)
        outer=np.median((band(-width-30,-width-9)+band(width+9,width+30))/2,axis=0)
        contrast=inner-outer
        score=np.minimum(left,right)+.20*np.maximum(left,right)+.85*contrast
        valid=(left>9)&(right>9)&(contrast>9)
        score=np.where(valid,score,-1e6)
        combined=np.maximum(combined,score)
        i=int(np.argmax(score))
        if best is None or score[i]>best[0]:best=(float(score[i]),i)
    quality,angle=best
    other=float(combined[np.abs((np.arange(360)-angle+180)%360-180)>25].max())
    if quality<27 or quality-other<8:return None
    return float(angle)

def map_player_position(frame,fit):
    """Return world coordinates from a unique full-map cyan player marker."""
    if not fit:return None
    b,g,r=cv.split(frame.astype(np.int16))
    mask=((b>170)&(g>155)&(r<85)&(b-r>105)&(g-r>95)).astype(np.uint8)
    _,_,stats,cent=cv.connectedComponentsWithStats(mask)
    hits=[]
    h,w=frame.shape[:2]
    for (x,y,ww,hh,area),c in zip(stats[1:],cent[1:]):
        if 16<=ww<=34 and 16<=hh<=34 and 170<=area<=470 and .35<area/(ww*hh)<.75 and 18<y<h-30 and 65<x<w-45:
            hits.append(c)
    if len(hits)!=1:return None
    px,py=hits[0];s,tx,ty,*_=fit
    return (float((ty-py)/s),float((tx-px)/s)) if s>0 else None

MAX_EDGE_DISTANCE=500.0
HEADING_UNSET=object()

def chest_distance(p,position):
    return math.hypot(p['x']-position[0],p['y']-position[1])

def distance_alpha(distance):
    # Linear falloff; fade the core AND halo with the same native blend factor.
    if distance>=MAX_EDGE_DISTANCE:return 0
    return max(1,min(255,round(255*(1-max(0,distance)/MAX_EDGE_DISTANCE))))

def nearest_chests(points,position,status):
    eligible=[]
    for p in points:
        if p.get('category')!='Chest' or status(p['id'])!='Unvisited':continue
        d=chest_distance(p,position)
        if .001<=d<MAX_EDGE_DISTANCE:eligible.append((d,p))
    return [p for _,p in sorted(eligible,key=lambda item:(item[0],item[1]['id']))[:3]]

def edge_positions(chests,pos,heading,width,height):
    """Project world bearings onto an inset screen rectangle; separate coincident dots."""
    f=height/1080
    margin=min(53*f,width*.2,height*.2)
    a,b=width/2-margin,height/2-margin
    ww,hh=2*a,2*b; perimeter=2*(ww+hh)
    occupied=[]; result=[]
    for p in chests:
        east=-(p['y']-pos[1]);north=p['x']-pos[0]
        if math.hypot(east,north)<.001:continue
        theta=math.atan2(east,north)-math.radians(heading)
        vx,vy=math.sin(theta),-math.cos(theta)
        t=min(a/max(abs(vx),1e-9),b/max(abs(vy),1e-9))
        x,y=vx*t+a,vy*t+b
        if abs(y)<1e-4:q=x
        elif abs(x-ww)<1e-4:q=ww+y
        elif abs(y-hh)<1e-4:q=ww+hh+ww-x
        else:q=2*ww+hh+hh-y
        def xy(k):
            k=k%perimeter
            if k<=ww:return k,0
            if k<=ww+hh:return ww,k-ww
            if k<=2*ww+hh:return 2*ww+hh-k,hh
            return 0,perimeter-k
        for offset in (0,46*f,-46*f,92*f,-92*f,138*f,-138*f):
            xx,yy=xy(q+offset)
            if all(math.hypot(xx-u,yy-v)>39*f for u,v in occupied):break
        occupied.append((xx,yy));result.append((margin+xx,margin+yy))
    return result

def glow_pixels(rank,f):
    """A luminous jade orb with a soft bloom; premultiplied BGRA."""
    size=max(32,round(104*f))|1
    yy,xx=np.mgrid[:size,:size];rr=np.hypot(xx-size//2,yy-size//2)/max(f,.1)
    core_radius=8.8-rank*.65
    core=np.exp(-.5*(rr/(core_radius*.72))**4)
    bloom=.60*np.exp(-rr**2/(2*(12.5-rank*.65)**2))
    halo=.26*np.exp(-rr**2/(2*25**2))*np.clip((50-rr)/13,0,1)
    alpha=np.clip(core*.92+bloom*(1-core)+halo*(1-core),0,1)*(1-rank*.10)
    inner=np.exp(-rr**2/(2*(core_radius*.85)**2));outer=np.array([72.,206.,143.]);center=np.array([235.,255.,232.]);rgb=outer+inner[:,:,None]*(center-outer)
    bgra=np.zeros((size,size,4),np.uint8);bgra[:,:,:3]=np.round(rgb[:,:,::-1]*alpha[:,:,None]).astype(np.uint8);bgra[:,:,3]=np.round(alpha*255).astype(np.uint8)
    return bgra

U,G=windows.user,windows.gdi
sig=windows.signature; H=W.HANDLE
class Blend(C.Structure):
    _fields_=[('op',C.c_ubyte),('flags',C.c_ubyte),('alpha',C.c_ubyte),('format',C.c_ubyte)]
sig(U,'CreateWindowExW',H,[W.DWORD,W.LPCWSTR,W.LPCWSTR,W.DWORD,C.c_int,C.c_int,C.c_int,C.c_int,H,H,H,C.c_void_p])
sig(U,'DestroyWindow',W.BOOL,[H])
sig(U,'ShowWindow',W.BOOL,[H,C.c_int])
sig(U,'SetWindowPos',W.BOOL,[H,H,C.c_int,C.c_int,C.c_int,C.c_int,W.UINT])
sig(U,'UpdateLayeredWindow',W.BOOL,[H,H,C.POINTER(W.POINT),C.POINTER(W.SIZE),H,C.POINTER(W.POINT),W.DWORD,C.POINTER(Blend),W.DWORD])
sig(G,'CreateDIBSection',H,[H,C.c_void_p,W.UINT,C.POINTER(C.c_void_p),H,W.DWORD])

class Glow:
    def __init__(self,rank,f):
        self.hwnd=self.dc=self.bmp=self.old=None; self.visible=False;self.last=None
        pixels=glow_pixels(rank,f);self.size=pixels.shape[0]
        try:
            # Layered, transparent to hit testing, no activation, no taskbar entry.
            self.hwnd=U.CreateWindowExW(0x080800A8,'Static','',0x80000000,0,0,self.size,self.size,None,None,None,None)
            if not self.hwnd:raise C.WinError(C.get_last_error())
            U.SetWindowDisplayAffinity(self.hwnd,0x11)
            self.dc=G.CreateCompatibleDC(None)
            bits=C.c_void_p()
            info=C.create_string_buffer(struct.pack('<IiiHHIIiiII',40,self.size,-self.size,1,32,0,0,0,0,0,0))
            self.bmp=G.CreateDIBSection(self.dc,info,0,C.byref(bits),None,0)
            if not self.bmp or not bits:raise C.WinError(C.get_last_error())
            self.old=G.SelectObject(self.dc,self.bmp)
            C.memmove(bits,pixels.ctypes.data,pixels.nbytes)
        except Exception:
            self.close();raise
    def show(self,x,y,opacity=255):
        opacity=max(0,min(255,int(opacity)))
        if opacity==0:self.hide();return
        xy=(round(x-self.size/2),round(y-self.size/2))
        state=(*xy,opacity)
        if state!=self.last or not self.visible:
            pt=W.POINT(*xy);size=W.SIZE(self.size,self.size);src=W.POINT(0,0)
            if not U.UpdateLayeredWindow(self.hwnd,None,C.byref(pt),C.byref(size),self.dc,C.byref(src),0,C.byref(Blend(0,0,opacity,1)),2):
                raise C.WinError(C.get_last_error())
            self.last=state
        if not self.visible:
            U.SetWindowPos(self.hwnd,H(-1),0,0,0,0,0x0013|0x0040)
            self.visible=True
    def hide(self):
        if self.visible:U.ShowWindow(self.hwnd,0);self.visible=False
    def close(self):
        if self.hwnd:U.DestroyWindow(self.hwnd);self.hwnd=None
        if self.dc and self.old:G.SelectObject(self.dc,self.old)
        if self.bmp:G.DeleteObject(self.bmp);self.bmp=None
        if self.dc:G.DeleteDC(self.dc);self.dc=None

class EdgeGuide:
    def __init__(self):
        self.glows=[];self.scale=None;self.heading=None;self.stamp=0;self.candidate=None
        self.targets=[];self.next_target=0;self.motion=TrailMotion();self.appearances={}
    def hide(self,reset=True):
        for g in self.glows:g.hide()
        if reset:self.heading=None;self.candidate=None;self.stamp=0;self.next_target=0;self.motion.reset();self.appearances.clear()
    def close(self):
        for g in self.glows:g.close()
        self.glows=[]
    def draw(self,rect,frame,layout,pos,chests,status,heading=HEADING_UNSET):
        now=time.monotonic()
        raw=camera_heading(frame,layout) if heading is HEADING_UNSET else heading
        if raw is None:
            if now-self.stamp>.25:self.hide();return
        else:
            if self.heading is None:
                if self.candidate is None or abs(angle_delta(raw,self.candidate))>35:
                    self.candidate=raw;self.hide(False);return
                self.heading=raw
            else:
                # Short-arc smoothing; turns remain responsive.
                blend=1-math.exp(-max(now-self.stamp,.01)/.065)
                self.heading=(self.heading+angle_delta(raw,self.heading)*blend)%360
            self.stamp=now
        if self.heading is None:self.hide(False);return
        if now>=self.next_target:
            self.targets=nearest_chests(chests,pos,status);self.next_target=now+.10
        # Recheck every rendered frame, even between target refreshes, so a
        # chest never lingers outside the radius or after it is collected.
        targets=[]
        opacities=[]
        for p in self.targets:
            d=chest_distance(p,pos)
            alpha=distance_alpha(d)
            if d>=.001 and alpha and status(p['id'])=='Unvisited':
                targets.append(p);opacities.append(alpha)
        if not targets:self.hide(False);self.motion.reset();self.appearances.clear();return
        x,y,w,h=rect;f=h/1080
        if self.scale!=f:
            self.close();self.scale=f
            for rank in range(3):self.glows.append(Glow(rank,f))
        visual_pos,_=self.motion.update(pos,1.,now)
        if any(chest_distance(p,visual_pos)<.001 for p in targets):visual_pos=pos
        coords=edge_positions(targets,visual_pos,self.heading,w,h)
        # Ease newly acquired orbs in, but never delay hiding a collected chest
        # or a target beyond the 500m cutoff. No bearing changes are introduced.
        self.appearances={p['id']:self.appearances.get(p['id'],now) for p in targets}
        for i,g in enumerate(self.glows):
            if i<len(coords):
                age=now-self.appearances[targets[i]['id']]
                blend=1-math.exp(-(age+.022)/.085)
                breathe=.97+.03*math.sin(now*math.tau/3.2+i*.7)
                alpha=max(1,round(opacities[i]*blend*breathe))
                g.show(x+coords[i][0],y+coords[i][1],alpha)
            else:g.hide()
