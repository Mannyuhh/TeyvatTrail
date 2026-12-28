"""Terrain-art localization using non-renderable feature descriptors only.
Reference views are georeferenced against HoYoLAB artwork. Learned views are accepted only after independent artwork matches.
No screenshots, map tiles or game artwork are saved or distributed by this module.
"""
from pathlib import Path
import math, os
import cv2 as cv
import numpy as np

class TerrainAtlas:
    def __init__(self,seed=None,cache=None,max_learned=20):
        self.seed=Path(seed) if seed else None;self.cache=Path(cache) if cache else None
        self.refs=[];self.max_learned=max_learned;self.last_match_official=False
        self.detector=cv.SIFT_create(nfeatures=1800,contrastThreshold=.012,edgeThreshold=12)
        self.matcher=cv.BFMatcher(cv.NORM_L2)
        for path,learned in [(self.seed,False),(self.cache,True)]:
            if path and path.is_file():
                try:
                    with np.load(path,allow_pickle=False) as data:
                        views=data['view'];points=data['xy'];descriptors=data['desc'];metas=data['meta']
                        for j,meta in enumerate(metas):
                            mask=views==j;xy=points[mask];desc=descriptors[mask]
                            if len(xy)>=12 and desc.shape==(len(xy),128) and np.all(np.isfinite(xy)) and np.all(np.isfinite(meta)):
                                self.refs.append((xy.astype(np.float32),desc.astype(np.float32),meta.astype(np.float64),learned))
                except (ValueError,OSError,KeyError):pass
    def features(self,frame,icons=None):
        h,w=frame.shape[:2];factor=.5
        gray=cv.cvtColor(cv.resize(frame,(round(w*factor),round(h*factor)),interpolation=cv.INTER_AREA),cv.COLOR_BGR2GRAY)
        mask=np.zeros((h,w),np.uint8);mask[56:h-55,58:w-32]=255
        mask[:183,:249]=0;mask[610:,:135]=0;mask[647:,max(0,w-300):]=0
        # Waypoint symbols are independent from terrain; cut them out explicitly.
        if icons is not None:
            for x,y in icons:cv.circle(mask,(round(x),round(y)),21,0,-1)
        mask=cv.resize(mask,(gray.shape[1],gray.shape[0]),interpolation=cv.INTER_NEAREST)
        kp,desc=self.detector.detectAndCompute(gray,mask)
        if desc is None or len(kp)<12:return None
        pts=np.array([k.pt for k in kp],np.float32)/factor
        return pts,desc.astype(np.float32)
    @staticmethod
    def footprint(fit,w,h):
        s,x,y=fit[:3];return np.array([(w/2-x)/s,(h/2-y)/s,s,w/s],np.float64)
    def learn(self,features,fit,shape,learned=True):
        if features is None:return False
        h,w=shape[:2];meta=self.footprint(fit,w,h)
        for _,_,old,_ in self.refs:
            if math.dist(meta[:2],old[:2])<min(meta[3],old[3])*.23 and abs(math.log(meta[2]/old[2]))<.27:return False
        xy,desc=features;s,tx,ty=fit[:3]
        if len(xy)<70:return False
        world=((xy-[tx,ty])/s).astype(np.float32)
        self.refs.append((world,desc,meta,learned))
        if learned:
            while sum(r[3] for r in self.refs)>self.max_learned:
                self.refs.pop(next(i for i,r in enumerate(self.refs) if r[3]))
            if self.cache:
                try:self.save(self.cache,learned_only=True)
                except OSError:pass
        return True
    def save(self,path,learned_only=False):
        refs=[r for r in self.refs if r[3] or not learned_only]
        if not refs:return
        path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix('.tmp')
        with tmp.open('wb') as f:
            np.savez_compressed(f,xy=np.concatenate([r[0] for r in refs]),desc=np.concatenate([np.clip(r[1],0,255).astype(np.uint8) for r in refs]),
                                meta=np.array([r[2] for r in refs]),view=np.concatenate([np.full(len(r[0]),i,np.int16) for i,r in enumerate(refs)]))
        os.replace(tmp,path)
    def match(self,features,shape,prior=None):
        self.last_match_official=False
        if features is None or not self.refs:return None
        h,w=shape[:2];screen,desc=features;results=[]
        refs=self.refs
        if prior:
            meta=self.footprint(prior,w,h)
            refs=sorted(refs,key=lambda r:math.dist(meta[:2],r[2][:2])/max(meta[3],r[2][3])+abs(math.log(meta[2]/r[2][2]))*.3)
        for world,reference,meta,learned in refs:
            pairs=self.matcher.knnMatch(desc,reference,k=2)
            good=[a for pair in pairs if len(pair)==2 for a,b in [pair] if a.distance<.81*b.distance and a.distance<330]
            # Unique reference correspondences; repetitive coastlines must not vote twice.
            unique={}
            for m in sorted(good,key=lambda m:m.distance):unique.setdefault(m.trainIdx,m)
            good=list(unique.values())
            if len(good)<18:continue
            a=np.array([world[m.trainIdx] for m in good],np.float32);b=np.array([screen[m.queryIdx] for m in good],np.float32)
            mat,inliers=cv.estimateAffinePartial2D(a,b,method=cv.RANSAC,ransacReprojThreshold=3.4,maxIters=500,confidence=.995,refineIters=10)
            if mat is None or inliers is None:continue
            ok=inliers.ravel().astype(bool);a=a[ok];b=b[ok];n=len(a)
            if n<18 or n<len(good)*.52 or max(np.ptp(b,axis=0))<160 or min(np.ptp(b,axis=0))<85:continue
            if abs(mat[0,1])>abs(mat[0,0])*.018:continue
            a0=a-a.mean(0);b0=b-b.mean(0);den=np.sum(a0*a0)
            if den<1:continue
            s=float(np.sum(a0*b0)/den);t=b.mean(0)-s*a.mean(0)
            if not .055<s<2.8:continue
            res=np.linalg.norm(a*s+t-b,axis=1);quality=float(np.median(res))
            if quality>2.5:continue
            results.append((n,quality,(s,float(t[0]),float(t[1]),n,len(good)),not learned))
            # A large, geographically distributed consensus is sufficient, and
            # avoiding the rest of the cache keeps the background refresh bounded.
            if n>=75 and n>=len(good)*.74:break
        if not results:return None
        results.sort(key=lambda r:(-r[0],r[1]));best=results[0];fit=best[2]
        for n,q,other,official in results[1:]:
            if n<best[0]*.8:break
            c1=self.footprint(fit,w,h);c2=self.footprint(other,w,h)
            if math.dist(c1[:2],c2[:2])*fit[0]>30 or abs(math.log(fit[0]/other[0]))>.035:return None
        self.last_match_official=best[3]
        return fit
