"""Screenshot-only world map registration using georeferenced HoYoLAB artwork.
No game memory, game inputs, remote service or map image is required.
"""
from pathlib import Path
import json, math, sys, time, concurrent.futures
sys.path.insert(0,str(Path(__file__).resolve().parent/'vendor'/'vision'))
import cv2 as cv
import numpy as np
cv.setNumThreads(1)
from map_art import TerrainAtlas

class MapVision:
    def __init__(self,waypoints,cache_dir=None):
        self.points=np.array([[-p['y'],-p['x']] for p in waypoints if p['scene']==3 and p['name']=='Teleport Waypoint'],dtype=np.float64)
        self.delta=self.points[None,:,:]-self.points[:,None,:]
        self.norm=np.maximum(np.sum(self.delta*self.delta,axis=2),1e-8)
        self.templates={}
        for key,t in json.loads((Path(__file__).parent/'data/map_vision.json').read_text()).items():
            h,w=t['shape'];self.templates[key]=(np.array(t['bgr'],np.uint8).reshape(h,w,3),np.array(t['mask'],np.uint8).reshape(h,w))
        self.terrain=TerrainAtlas(Path(__file__).parent/"data/official-art.npz",Path(cache_dir)/"official-art-cache-v1.npz" if cache_dir else None)
        self.terrains={"teyvat":self.terrain};self.active_map="teyvat";self.cache_dir=cache_dir
        self.alignment_source="HoYoLAB artwork"
        self.pool=concurrent.futures.ThreadPoolExecutor(max_workers=1,thread_name_prefix='MapVision')
        self.future=None;self.result=None;self.reference=None;self.last_try=0;self.generation=0
        self.prev_gray=None;self.pose=(1.,0.,0.);self.last_absolute=0;self.motion_failures=0
        self.last_local=0;self.frame_id=0;self.last_local_frame=-1
    @staticmethod
    def frame(raw,w,h):return np.frombuffer(raw,np.uint8).reshape(h,w,4)[:,:,:3].copy()
    def score(self,im,name):
        p,m=self.templates[name];r=cv.matchTemplate(im,p,cv.TM_SQDIFF_NORMED,mask=m);r[~np.isfinite(r)]=10;return r
    def is_map(self,frame):
        h,w=frame.shape[:2]
        if h!=720 or w<800:return False
        close=self.score(frame[:62,max(0,w-87):w-18], 'close').min()
        zoom=self.score(frame[273:318,:55], 'zoom').min()
        # Two fixed world-map controls must both be present. The map UI scales with height.
        return close<.13 and zoom<.20
    def observations(self,frame):
        r=self.score(frame,'waypoint');p,_=self.templates['waypoint'];h,w=frame.shape[:2];ph,pw=p.shape[:2]
        out=[]
        for _ in range(90):
            lo,_,(x,y),_=cv.minMaxLoc(r)
            if lo>.058:break
            r[max(0,y-15):y+16,max(0,x-15):x+16]=10
            x+=pw/2;y+=ph/2
            if 65<x<w-25 and 8<y<h-15 and not (x<245 and y<175):out.append((x,y))
        return np.array(out,dtype=np.float64).reshape(-1,2)
    def register(self,frame,obs=None):
        obs=self.observations(frame) if obs is None else obs;n=len(obs)
        if n<6:return None
        # Match observed pair directions to known north-up map waypoint geometry.
        # Scores count distinct spatially distributed matches, not just dense clusters.
        pairs=[]
        for i in range(min(n,9)):
            for j in range(i+1,min(n,16)):
                d=obs[j]-obs[i];length=np.linalg.norm(d)
                if length>110:pairs.append((length,i,j))
        pairs.sort(reverse=True); selected=[];used=set()
        for _,i,j in pairs:
            if len(selected)>=7:break
            if (i in used and j in used) and len(selected)>2:continue
            selected.append((i,j));used.update([i,j])
        candidates=[]
        for i,j in selected:
            d=obs[j]-obs[i];sc=(self.delta@d)/self.norm
            err=np.sum((self.delta*sc[:,:,None]-d)**2,axis=2)
            ii,jj=np.where((sc>.055)&(sc<2.8)&(err<25))
            for a,b in zip(ii,jj):
                s=sc[a,b];t=obs[i]-s*self.points[a]
                delta=(((obs-t)[:,None,:]-s*self.points[None,:,:])**2).sum(2)
                ix=delta.argmin(1);m=delta[np.arange(n),ix];ok=m<49
                count=len(set(ix[ok]))
                if count<max(6,math.ceil(n*.55)):continue
                if np.max(np.ptp(obs[ok],axis=0))<170:continue
                q=self.points[ix[ok]]; z=obs[ok];q0=q-q.mean(0);z0=z-z.mean(0)
                s2=np.sum(q0*z0)/np.sum(q0*q0);t2=z.mean(0)-s2*q.mean(0)
                residual=np.sum((q*s2+t2-z)**2,axis=1);inliers=residual<36
                if inliers.sum()<max(6,math.ceil(n*.55)):continue
                candidates.append((int(inliers.sum()),float(np.mean(residual[inliers])),float(s2),float(t2[0]),float(t2[1])))
            if candidates and max(c[0] for c in candidates)>=n*.85:break
        if not candidates:return None
        candidates.sort(key=lambda c:(-c[0],c[1]));best=candidates[0]
        # Reject fundamentally different solutions of near-equal quality.
        for c in candidates[1:]:
            if c[0]<best[0]-1:break
            if (abs(c[2]/best[2]-1)>.08 or math.hypot(c[3]-best[3],c[4]-best[4])>45) and c[1]<best[1]+3:return None
        return best[2],best[3],best[4],best[0],n
    def set_map(self,name):
        if name==self.active_map:return
        if name not in self.terrains:
            self.terrains[name]=TerrainAtlas(Path(__file__).parent/"data"/f"official-art-{name}.npz",
                Path(self.cache_dir)/f"official-art-cache-{name}.npz" if self.cache_dir else None)
        self.active_map=name;self.terrain=self.terrains[name];self.reset()

    def register_art(self,frame,prior=None):
        """Absolute localization from official terrain descriptors only.

        No waypoint icons or waypoint positions participate in the fit. If the
        viewport has insufficient distinctive art, return no solution.
        """
        terrain=self.terrain
        features=terrain.features(frame)
        fit=terrain.match(features,frame.shape,prior)
        if fit:
            official=terrain.last_match_official
            if official and fit[3]>=85 and fit[3]>=.75*fit[4]:
                terrain.learn(features,fit,frame.shape)
            return fit,"HoYoLAB artwork" if official else "Verified local artwork"
        return None,"searching for artwork"
    @staticmethod
    def fingerprint(frame):
        h,w=frame.shape[:2];return cv.resize(frame[120:h-85, int(w*.18):int(w*.84)],(90,45),interpolation=cv.INTER_AREA).astype(np.int16)
    @staticmethod
    def motion_frame(frame):
        return cv.cvtColor(cv.resize(frame,(frame.shape[1]//2,360),interpolation=cv.INTER_AREA),cv.COLOR_BGR2GRAY)
    @staticmethod
    def estimate_motion(prev,now):
        """Estimate north-up screen similarity with pyramidal flow and robust inliers.
        Work at half resolution; convert translations back to 720px reference.
        """
        if prev.shape!=now.shape:return None
        h,w=prev.shape
        mask=np.zeros_like(prev);mask[48:h-45, max(45,int(w*.10)):w-32]=255
        # Avoid stationary notification controls, region label, and zoom slider.
        mask[:90,:130]=0
        if float(np.mean(cv.absdiff(prev,now)[55:h-50,80:w-40]))<.065:return (1.,0.,0.)
        pts=cv.goodFeaturesToTrack(prev,260,.008,8,mask=mask,blockSize=5)
        if pts is None or len(pts)<12:return None
        nxt,ok,_=cv.calcOpticalFlowPyrLK(prev,now,pts,None,winSize=(25,25),maxLevel=3,
                                        criteria=(cv.TERM_CRITERIA_EPS|cv.TERM_CRITERIA_COUNT,20,.02))
        if nxt is None:return None
        back,bok,_=cv.calcOpticalFlowPyrLK(now,prev,nxt,None,winSize=(25,25),maxLevel=3)
        if back is None:return None
        valid=(ok.ravel()>0)&(bok.ravel()>0)&(np.linalg.norm((back-pts).reshape(-1,2),axis=1)<1.6)
        a=pts.reshape(-1,2)[valid];b=nxt.reshape(-1,2)[valid]
        if len(a)<12:return None
        mat,inl=cv.estimateAffinePartial2D(a,b,method=cv.RANSAC,ransacReprojThreshold=1.6,maxIters=150,confidence=.98,refineIters=8)
        if mat is None:return None
        good=inl.ravel().astype(bool);a=a[good];b=b[good]
        if len(a)<12 or len(a)<len(valid[valid])*.40 or max(np.ptp(a,axis=0))<80:return None
        if abs(mat[0,1])>.016 or abs(mat[1,0])>.016:return None
        a0=a-a.mean(0);b0=b-b.mean(0);den=np.sum(a0*a0)
        if den<1:return None
        scale=float(np.sum(a0*b0)/den);tx,ty=b.mean(0)-scale*a.mean(0)
        res=np.linalg.norm(a*scale+[tx,ty]-b,axis=1)
        if not .72<scale<1.42 or float(np.median(res))>1.2 or abs(tx)>w*.42 or abs(ty)>h*.42:return None
        return scale,float(tx*2),float(ty*2)
    @staticmethod
    def compose(a,b):
        """a after b, both (scale, x translation, y translation)."""
        return a[0]*b[0],a[0]*b[1]+a[1],a[0]*b[2]+a[2]
    @staticmethod
    def inverse(a):return 1/a[0],-a[1]/a[0],-a[2]/a[0]
    def local_register(self,frame,predicted,radius=15):
        """Re-lock to actual waypoint pixels around predicted locations. This is much
        cheaper than a global constellation search and works even at close zoom.
        The prior is used only to choose ROIs, not as the measured coordinates.
        """
        if predicted is None:return None
        s,tx,ty=predicted[:3];h,w=frame.shape[:2]
        xy=self.points*s+[tx,ty];p,m=self.templates['waypoint'];ph,pw=p.shape[:2]
        valid=(xy[:,0]>70)&(xy[:,0]<w-25)&(xy[:,1]>18)&(xy[:,1]<h-22)
        # Avoid menus, pop-ups/noisy top-left notifications and native controls.
        valid&=~((xy[:,0]<245)&(xy[:,1]<175))
        indices=np.flatnonzero(valid);q=[];z=[];used=[]
        # Spread the checks over the viewport, rather than biasing one dense town.
        if len(indices)>55:indices=indices[np.linspace(0,len(indices)-1,55,dtype=int)]
        for i in indices:
            x,y=xy[i];x0=max(0,int(x-pw/2-radius));x1=min(w,int(x+pw/2+radius+1));y0=max(0,int(y-ph/2-radius));y1=min(h,int(y+ph/2+radius+1))
            if x1-x0<pw or y1-y0<ph:continue
            r=self.score(frame[y0:y1,x0:x1],'waypoint');lo,_,(a,b),_=cv.minMaxLoc(r)
            if lo>.067:continue
            found=np.array([x0+a+pw/2,y0+b+ph/2])
            if any(np.linalg.norm(found-u)<8 for u in used):continue
            used.append(found);q.append(xy[i]);z.append(found)
        if len(q)<3:return None
        a=np.array(q,np.float32);b=np.array(z,np.float32)
        mat,inl=cv.estimateAffinePartial2D(a,b,method=cv.RANSAC,ransacReprojThreshold=4.0,maxIters=100,confidence=.98)
        if mat is None or inl is None:return None
        ok=inl.ravel().astype(bool);a=a[ok];b=b[ok]
        if len(a)<3 or len(a)<math.ceil(len(q)*.6) or max(np.ptp(a,axis=0))<100:return None
        if abs(mat[0,1])>.012:return None
        a0=a-a.mean(0);b0=b-b.mean(0);den=np.sum(a0*a0)
        if den<1:return None
        scale=float(np.sum(a0*b0)/den);t=b.mean(0)-scale*a.mean(0)
        residual=np.linalg.norm(a*scale+t-b,axis=1)
        if not .94<scale<1.06 or float(np.median(residual))>2.5:return None
        center_shift=np.linalg.norm(np.array([w/2,h/2])*(scale-1)+t)
        if center_shift>radius*1.6:return None
        fit=self.compose((scale,float(t[0]),float(t[1])),predicted[:3])
        return (*fit,len(a),len(q))
    def scan(self,frame):
        now=time.monotonic();self.frame_id+=1;gray=self.motion_frame(frame)
        if self.prev_gray is not None:
            delta=self.estimate_motion(self.prev_gray,gray)
            if delta is None:
                # A jump or layer change invalidates old coordinates; never
                # use waypoint geometry to rescue an unverified art transform.
                self.generation+=1;self.pose=(1.,0.,0.);self.result=None
                self.last_try=0;self.motion_failures+=1
            else:
                self.pose=self.compose(delta,self.pose)
                if self.result:self.result=(*self.compose(delta,self.result[:3]),*self.result[3:])
        self.prev_gray=gray
        if self.future and self.future.done():
            try:g,snapshot_pose,snapshot_frame,res,source=self.future.result()
            except Exception:g,snapshot_pose,snapshot_frame,res,source=-1,None,-1,None,"searching for artwork"
            self.future=None
            if g==self.generation and res:
                # Carry the independently art-registered screenshot forward
                # by the measured terrain motion to this exact render frame.
                correction=self.compose(self.pose,self.inverse(snapshot_pose))
                predicted=(*self.compose(correction,res[:3]),*res[3:])
                self.result=predicted;self.last_absolute=now;self.alignment_source=source
        interval=.30 if self.result else .08
        if self.future is None and now-self.last_try>=interval:
            self.last_try=now;g=self.generation;snapshot_pose=self.pose;snapshot_frame=self.frame_id
            prior=self.result
            def task():
                result,source=self.register_art(frame,prior)
                return g,snapshot_pose,snapshot_frame,result,source
            self.future=self.pool.submit(task)
        # Never keep extrapolating markers through unrecognized terrain.
        if self.result and now-self.last_absolute>3.0:self.result=None
        return self.result
    def reset(self):
        self.generation+=1;self.result=None;self.reference=None;self.last_try=0;self.prev_gray=None;self.pose=(1.,0.,0.);self.last_absolute=0;self.last_local=0;self.last_local_frame=-1
    def close(self):self.pool.shutdown(wait=False,cancel_futures=True)

def map_void_mask(frame):
    """Find the dark, smooth, cyan-edged blank parts of the current game map.

    This is not a water/land classifier: ordinary richly colored teal water
    remains eligible, including genuine chest sites along shores. Start from
    low-saturation fog cores and extend only nearby, through smooth fog-like
    pixels. Work at half resolution for low-cost, frame-synchronous clipping.
    """
    h,w=frame.shape[:2]
    small=cv.resize(frame,(max(1,w//2),max(1,h//2)),interpolation=cv.INTER_AREA)
    b,g,r=cv.split(small.astype(np.int16))
    gray=cv.cvtColor(small,cv.COLOR_BGR2GRAY).astype(np.float32)
    detail=cv.boxFilter(np.abs(gray-cv.GaussianBlur(gray,(5,5),.8)),-1,(5,5))
    seed=((b>=g+4)&(b<82)&(g<59)&(r<55)&(g>=r-9)&(g-r<27)&(detail<1.8)).astype(np.uint8)
    kernel=np.ones((3,3),np.uint8)
    seed=cv.morphologyEx(seed,cv.MORPH_CLOSE,kernel)
    n,labels,stats,_=cv.connectedComponentsWithStats(seed)
    good=stats[:,4]>=45;good[0]=False
    core=good[labels].astype(np.uint8)
    if not core.any():return np.zeros((h,w),dtype=bool)
    candidate=(b>=g+3)&(g>=r-10)&(r<64)&(b<125)&(g-r<74)&(detail<3.5)
    near=cv.distanceTransform(1-core,cv.DIST_L2,3)<14
    grow=cv.morphologyEx(((candidate&near)|(core>0)).astype(np.uint8),cv.MORPH_CLOSE,kernel)
    n,labels,_,_=cv.connectedComponentsWithStats(grow)
    good=np.bincount(labels[core>0],minlength=n)>0;good[0]=False
    mask=cv.dilate(good[labels].astype(np.uint8),kernel)
    return cv.resize(mask,(w,h),interpolation=cv.INTER_NEAREST).astype(bool)

def map_marker_area(x,y,width):
    """Exclude fixed map controls and opaque HUD panels."""
    return not ((x<244 and y<176) or (x<56 and 278<y<442) or (x<130 and y>610) or (x>width-300 and y>647) or (x>width-618 and y<57))

def visible_chests(points,status,transform,width,height,show_found=False,void_mask=None):
    scale,tx,ty,*_=transform
    for p in points:
        if p.get('category') not in ('Chest','Oculus','Shrine'):continue
        state=status(p['id'])
        if state in ('Collected','Already collected') and not show_found:continue
        x=tx-p['y']*scale;y=ty-p['x']*scale
        if 0<=x<width and 0<=y<height:
            if void_mask is not None and void_mask[int(y),int(x)]:continue
            yield p,x,y,state

class SurfaceAvailability:
    """Session-only exclusions for navigation: never change chest progress."""
    def __init__(self):
        self.blocked=set();self.pending=set()
    def reset_observation(self):self.pending.clear()
    def observe(self,points,fit,mask):
        if fit is None:return
        h,w=mask.shape;hidden=set();clear=set()
        # Only strong interior evidence may alter navigation; the wider mask
        # clips map markers immediately, even right against the fog boundary.
        inner=cv.erode(mask.astype(np.uint8),np.ones((9,9),np.uint8))
        outer=cv.dilate(mask.astype(np.uint8),np.ones((9,9),np.uint8))
        for p,x,y,_ in visible_chests(points,lambda _: 'Unvisited',fit,w,h,True):
            if not map_marker_area(x,y,w) or not (5<=x<w-5 and 5<=y<h-5):continue
            key=p['id'];ix=int(x);iy=int(y)
            if inner[iy,ix]:hidden.add(key)
            elif not outer[iy,ix]:clear.add(key)
        self.blocked.update(self.pending&hidden)
        self.blocked.difference_update(clear)
        self.pending=hidden
    def eligible(self,points):return [p for p in points if p['id'] not in self.blocked]
