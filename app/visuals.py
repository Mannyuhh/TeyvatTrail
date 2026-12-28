"""Original Teyvat Trail visual palette and small anti-aliased control assets."""
import base64
import math
from functools import lru_cache
import tkinter as tk
from map_vision import cv, np

BG="#202b3c"
PANEL="#2c3a4e"
CARD="#28364a"
LINE="#46566c"
TEXT="#f5efdf"
MUTED="#acbbcc"
ACCENT="#e9d3a3"
JADE="#83d8b6"
GREEN="#56e18a"
DARK_GREEN="#1f483c"
HIGHLIGHT="#bfffd7"
COLLECTED="#a0a5aa"

def switch_image(root, selected=False):
    """Render compact native-resolution switches at 4x for clean edges."""
    k=4;h,w=20,36
    img=np.zeros((h*k,w*k,4),np.uint8)
    # OpenCV colour order is BGRA.
    track=(166,202,122,255) if selected else (108,90,73,255)
    cy=h*k//2;r=8*k
    cv.rectangle(img,(10*k,cy-r),(26*k,cy+r),track,-1)
    cv.circle(img,(10*k,cy),r,track,-1,cv.LINE_AA);cv.circle(img,(26*k,cy),r,track,-1,cv.LINE_AA)
    knob=(239,249,231,255) if selected else (191,179,163,255)
    cx=(26 if selected else 10)*k
    cv.circle(img,(cx,cy+1*k),6*k,(68,69,58,180),-1,cv.LINE_AA)
    cv.circle(img,(cx,cy),6*k,knob,-1,cv.LINE_AA)
    img=cv.resize(img,(w,h),interpolation=cv.INTER_AREA)
    # Convert fractional alpha at AA edges to straight alpha for Tk.
    a=img[:,:,3].astype(np.float32);alpha=np.maximum(a,1)/255
    img[:,:,:3]=np.minimum(255,img[:,:,:3]/alpha[:,:,None]).astype(np.uint8)
    ok,png=cv.imencode('.png',img)
    if not ok:raise RuntimeError('Switch image encoding failed')
    return tk.PhotoImage(master=root,data=base64.b64encode(png.tobytes()).decode('ascii'))

def slider_image(root):
    k=4;sz=18;img=np.zeros((sz*k,sz*k,4),np.uint8)
    cv.circle(img,(9*k,9*k),7*k,(54,45,31,255),-1,cv.LINE_AA)
    cv.circle(img,(9*k,9*k),6*k,(165,211,233,255),-1,cv.LINE_AA)
    cv.circle(img,(8*k,8*k),2*k,(209,241,253,255),-1,cv.LINE_AA)
    img=cv.resize(img,(sz,sz),interpolation=cv.INTER_AREA)
    a=img[:,:,3].astype(np.float32);img[:,:,:3]=np.minimum(255,img[:,:,:3]/(np.maximum(a,1)/255)[:,:,None]).astype(np.uint8)
    ok,png=cv.imencode('.png',img)
    if not ok:raise RuntimeError('Slider image encoding failed')
    return tk.PhotoImage(master=root,data=base64.b64encode(png.tobytes()).decode('ascii'))

@lru_cache(maxsize=256)
def mix(a,b,t):
    t=max(0.,min(1.,t));args=[(int(a[i:i+2],16),int(b[i:i+2],16)) for i in (1,3,5)]
    return '#'+''.join(f'{round(x+(y-x)*t):02x}' for x,y in args)

def target_pulse(now):
    return .5+.5*math.sin(now*math.tau/2.5)
