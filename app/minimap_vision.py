"""Minimap terrain GPS. Matches captured circular HUD artwork to georeferenced
HoYoLAB feature descriptors; no game process or inputs are accessed."""
import math,time,concurrent.futures,threading
from functools import lru_cache
from pathlib import Path
from map_vision import cv,np
from map_art import TerrainAtlas


class MinimapPart(tuple):
    def __new__(cls,gray,mask,center,match_mask,heading=None):
        obj=super().__new__(cls,(gray,mask,center))
        obj.match_mask=match_mask;obj.heading=heading;obj._detail=None;obj._features={}
        return obj


@lru_cache(maxsize=8)
def hud_geometry(mw,mh):
    cx=mw/2;cy=mh/2;size=min(mw,mh);radius=size*.45
    yy,xx=np.ogrid[:mh,:mw];rad=np.hypot(xx-cx,yy-cy)
    angle=np.degrees(np.arctan2(xx-cx,-(yy-cy)))
    mask=((rad<=radius)&(rad>=radius*.31)).astype(np.uint8)*255
    match_mask=((rad<=radius)&(rad>=radius*.25)).astype(np.uint8)*255
    return rad,angle,mask,match_mask

def minimap_crop(frame,layout,require_arrow=True):
    h,w=frame.shape[:2];f=h/1080
    x,y,mw,mh=[round(v*f) for v in layout];cx=mw/2;cy=mh/2
    if min(mw,mh)<75 or x<0 or y<0 or x+mw>w or y+mh>h:return None
    crop=frame[y:y+mh,x:x+mw];b,g,r=cv.split(crop.astype(np.int16))
    # Colour is only a visibility cue. Arrow rotation changes its shape and
    # centroid, so do not require a fixed bounding box or use its point as GPS.
    cyan=((b>145)&(g>110)&(r<125)&(b-r>72)&(g-r>55)).astype(np.uint8)
    rad,angle,base_mask,base_match=hud_geometry(mw,mh);size=min(mw,mh)
    _,_,stats,centers=cv.connectedComponentsWithStats(cyan)
    arrow=any(.00065*mw*mh<=area<=.045*mw*mh and max(ww,hh)<=.28*size
              and math.dist(c,(cx,cy))<size*.12
              for (_,_,ww,hh,area),c in zip(stats[1:],centers[1:]))
    # A bright cyan core also survives partial blending with a cone/terrain.
    core=(b>185)&(g>155)&(r<95)&(b-r>110)&(g-r>85)
    arrow=arrow or (np.count_nonzero(core&(rad<size*.085))>=max(5,round(size*size*.00065))
                    and np.count_nonzero(core&(rad<size*.19))<size*size*.045)
    if require_arrow and not arrow:return None
    gray=cv.cvtColor(crop,cv.COLOR_BGR2GRAY)
    mask=base_mask.copy();match_mask=base_match.copy()
    # Exclude the entire rotating translucent camera cone, including a margin
    # outside both edges. Its angle is never used as a terrain coordinate.
    from edge_guide import camera_heading
    heading=camera_heading(frame,layout)
    if heading is not None:
        relative=np.abs((angle-heading+180)%360-180)
        mask[relative<=54]=0
        # SIFT is invariant to much of the cone's uniform tint; retain
        # interior terrain for absolute matches, remove moving radial edges.
        match_mask[(relative>=38)&(relative<=52)]=0
    # Avoid individual marker graphics; leave large cyan terrain intact.
    icons=np.zeros_like(mask)
    for (ix,iy,iw,ih,area),c in zip(stats[1:],centers[1:]):
        if area<=size*size*.025 and iw<=size*.22 and ih<=size*.22:
            cv.rectangle(icons,(ix,iy),(ix+iw,iy+ih),255,-1)
    excluded=cv.dilate(icons,np.ones((5,5),np.uint8))>0
    mask[excluded]=0;match_mask[excluded]=0
    return MinimapPart(gray,mask,(cx,cy),match_mask,heading)


def terrain_detail(gray):
    # Local contrast is approximately invariant to the cone's translucent
    # white tint, including frames where its direction is not measurable.
    a=gray.astype(np.float32)
    mean=cv.GaussianBlur(a,(0,0),2.6)
    variance=np.maximum(0,cv.GaussianBlur(a*a,(0,0),2.6)-mean*mean)
    return np.clip(128+36*(a-mean)/(np.sqrt(variance)+4),0,255).astype(np.uint8)


def part_detail(part):
    cached=getattr(part,"_detail",None)
    if cached is None:
        cached=terrain_detail(part[0])
        if hasattr(part,"_detail"):part._detail=cached
    return cached

ERODE7=np.ones((7,7),np.uint8)
def flow_features(part,wide=False):
    key=bool(wide);cache=getattr(part,"_features",None)
    if cache is not None and key in cache:return cache[key]
    mask=getattr(part,"match_mask",part[1]) if wide else part[1]
    mask=cv.erode(mask,ERODE7);a=part_detail(part)
    points=cv.goodFeaturesToTrack(a,220,.008,max(4,min(a.shape)/40),mask=mask)
    value=(mask,points)
    if cache is not None:cache[key]=value
    return value

def overlap_score(a,b,m,n,delta=(0.,0.)):
    # Compare only mutually visible terrain, translated into the new frame.
    h,w=a.shape
    q=np.asarray(delta)
    mat=q[:2].astype(np.float32) if q.ndim==2 else np.array([[1,0,q[0]],[0,1,q[1]]],np.float32)
    old=cv.warpAffine(a,mat,(w,h))
    valid=(cv.warpAffine(m,mat,(w,h),flags=cv.INTER_NEAREST)>0)&(n>0)
    valid=cv.erode(valid.astype(np.uint8),np.ones((3,3),np.uint8))>0
    if valid.sum()<max(160,a.size*.10):return -1.
    x=old[valid].astype(np.float32);y=b[valid].astype(np.float32)
    x-=x.mean();y-=y.mean()
    norm=np.linalg.norm(x)*np.linalg.norm(y)
    return float(np.dot(x,y)/norm) if norm>0 and x.std()>4 and y.std()>4 else -1.


class MinimapVision:
    def __init__(self):
        self.atlas=None;self.pool=concurrent.futures.ThreadPoolExecutor(max_workers=1,thread_name_prefix='MinimapArt');self.future=None
        self.atlas_lock=threading.Lock();self.heading=None;self.next_global=0;self.det=cv.SIFT_create(nfeatures=750,contrastThreshold=.006,edgeThreshold=12)
        self.generation=0;self.next_try=0;self.last_result=None;self.prior=None;self.last_stamp=0;self.prev=None;self.offset=np.zeros(2);self.index=None;self.flow_miss_at=0;self.last_arrow_at=0;self.anchor_part=None;self.pose=np.eye(3);self.key_part=None;self.key_pose=np.eye(3);self.key_stamp=0;self.key_promotions=0;self.last_anchor_promotions=0;self.pending_anchor=None;self.conflicted=False
    def close(self):self.pool.shutdown(wait=False,cancel_futures=True)
    def reset(self):
        self.heading=None;self.next_global=0;self.generation+=1;self.next_try=0;self.last_result=None;self.prior=None;self.last_stamp=0;self.prev=None;self.offset=np.zeros(2);self.flow_miss_at=0;self.last_arrow_at=0;self.anchor_part=None;self.pose=np.eye(3);self.key_part=None;self.key_pose=np.eye(3);self.key_stamp=0;self.key_promotions=0;self.last_anchor_promotions=0;self.pending_anchor=None;self.conflicted=False
    def init_atlas(self):
        if self.index is not None:return
        with self.atlas_lock:
            if self.index is not None:return
            self.atlas=TerrainAtlas(Path(__file__).parent/'data/minimap-art.npz')
            if not self.atlas.refs:return
            desc=np.concatenate([r[1] for r in self.atlas.refs]);self.owners=np.repeat(np.arange(len(self.atlas.refs)),[len(r[1]) for r in self.atlas.refs])
            self.index=cv.flann_Index(desc,dict(algorithm=1,trees=4));self.index_desc=desc
    def warmup(self):
        self.pool.submit(self.init_atlas)
    def match(self,part,prior=None,trusted=False):
        if part is None:return None
        self.init_atlas()
        if self.index is None:return None
        gray,mask,center=part;mask=getattr(part,"match_mask",mask);h,w=gray.shape;results=[]
        allrefs=self.atlas.refs
        near=[]
        if prior is not None:
            pos=np.array([-prior[1],-prior[0]])
            near=sorted(range(len(allrefs)),key=lambda i:np.linalg.norm(allrefs[i][2][:2]-pos)/max(allrefs[i][2][3],1))[:12]
        for factor in ((.75,1.,.55,1.25) if min(h,w)>=180 else (1.,1.5,.8)):
            img=cv.resize(gray,None,fx=factor,fy=factor);m=cv.resize(mask,img.shape[::-1],interpolation=cv.INTER_NEAREST)
            kp,d=self.det.detectAndCompute(img,m)
            if d is None or len(kp)<10:continue
            border=cv.distanceTransform(m,cv.DIST_L2,3)
            clean=[i for i,k in enumerate(kp) if border[min(m.shape[0]-1,max(0,round(k.pt[1]))),min(m.shape[1]-1,max(0,round(k.pt[0])))]>=min(3,max(1,k.size*.22))]
            if len(clean)<10:continue
            kp=[kp[i] for i in clean];d=np.ascontiguousarray(d[clean])
            screen=np.array([k.pt for k in kp],np.float32)/factor
            indices,dist=self.index.knnSearch(d,4,params=dict(checks=48))
            votes=np.zeros(len(allrefs),np.float32)
            for ids,ds in zip(indices,dist):
                for idx,dd in zip(ids,ds):
                    if idx>=0 and dd<330**2:votes[self.owners[idx]]+=1/(1+float(dd)/30000)
            ranked=np.argsort(-votes)[:24].tolist()
            quick=list(dict.fromkeys(ranked[:8]+near[:4]))
            candidates=list(dict.fromkeys(quick+near+ranked))
            local_results=[];tile_matches={}
            for i,idx in enumerate(candidates):
                if trusted and prior is not None and i==len(quick) and local_results:
                    # Search all best global-vote and closest geographic views
                    # before using a trusted fast lane. The regular full scan
                    # still runs periodically or immediately after a lost fix.
                    best=max(local_results,key=lambda v:(v[0],-v[1]))
                    conflict=any(v[0]>=max(10,best[0]*.8) and math.dist(v[2],best[2])>45 for v in local_results)
                    if best[0]>=20 and best[1]<1.0 and math.dist(best[2],prior)<23 and not conflict:break
                world,ref,meta,_=allrefs[idx]
                pairs=self.atlas.matcher.knnMatch(d,ref,k=2)
                good=[a for pair in pairs if len(pair)==2 for a,b in [pair] if a.distance<.83*b.distance and a.distance<330]
                unique={}
                for a in sorted(good,key=lambda m:m.distance):unique.setdefault(a.trainIdx,a)
                good=list(unique.values())
                if len(good)>=3:tile_matches[idx]=[(m.queryIdx,world[m.trainIdx],float(m.distance)) for m in good]
                if len(good)<7:continue
                a=np.array([world[m.trainIdx] for m in good],np.float32);b=np.array([screen[m.queryIdx] for m in good],np.float32)
                mat,inl=cv.estimateAffinePartial2D(a,b,method=cv.RANSAC,ransacReprojThreshold=1.8,maxIters=500,confidence=.995)
                if mat is None:continue
                ok=inl.ravel().astype(bool);n=int(ok.sum());a=a[ok];b=b[ok]
                if n<7 or n<len(good)*.48 or min(np.ptp(b,axis=0))<min(w,h)*.19:continue
                scale=float(np.hypot(*mat[0,:2]));angle=float(np.degrees(np.arctan2(mat[1,0],mat[0,0])))
                if not .10<scale<1.8 or abs(angle)>5:continue
                err=float(np.median(np.linalg.norm(a@mat[:,:2].T+mat[:,2]-b,axis=1)))
                if err>1.3:continue
                east,south=np.linalg.solve(mat[:,:2],np.array(center)-mat[:,2]);pos=(-float(south),-float(east))
                results.append((n,err,pos,scale,angle,factor))
                local_results.append((n,err,pos,scale,angle,factor))
            # A minimap can straddle official tile boundaries. A single tile
            # may contain too few matches even when two adjoining tiles agree.
            if not local_results or max(r[0] for r in local_results)<15:
                for idx in list(tile_matches)[:12]:
                    meta=allrefs[idx][2];pool={}
                    for j,items in tile_matches.items():
                        other=allrefs[j][2]
                        if math.dist(meta[:2],other[:2])>(meta[3]+other[3])*.82:continue
                        for qi,xy,distance in items:
                            if qi not in pool or distance<pool[qi][1]:pool[qi]=(xy,distance)
                    if len(pool)<12:continue
                    a=np.array([v[0] for v in pool.values()],np.float32)
                    b=np.array([screen[i] for i in pool],np.float32)
                    mat,inl=cv.estimateAffinePartial2D(a,b,method=cv.RANSAC,ransacReprojThreshold=1.6,maxIters=700,confidence=.995)
                    if mat is None or inl is None:continue
                    ok=inl.ravel().astype(bool);n=int(ok.sum());a=a[ok];b=b[ok]
                    if n<12 or n<len(pool)*.5 or min(np.ptp(b,axis=0))<min(w,h)*.30:continue
                    scale=float(np.hypot(*mat[0,:2]));angle=float(np.degrees(np.arctan2(mat[1,0],mat[0,0])))
                    if not .10<scale<1.8 or abs(angle)>5:continue
                    err=float(np.median(np.linalg.norm(a@mat[:,:2].T+mat[:,2]-b,axis=1)))
                    if err>1.1:continue
                    east,south=np.linalg.solve(mat[:,:2],np.array(center)-mat[:,2]);pos=(-float(south),-float(east))
                    results.append((n,err,pos,scale,angle,factor))
            # Require a strong fit, or agreement between independently scaled queries.
            if results and max(r[0] for r in results)>=15:break
        if not results:return None
        results.sort(key=lambda r:(-r[0],r[1]));best=results[0]
        n,err,pos,scale,angle,factor=best
        if any(r[0]>=max(10,n*.8) and math.dist(r[2],pos)>45 for r in results[1:]):return None
        agrees=any(r[5]!=factor and math.dist(r[2],pos)<12 and abs(r[3]/scale-1)<.06 for r in results[1:])
        if n<12 and not (n>=7 and agrees):return None
        return pos,scale,angle,n
    @staticmethod
    def displacement(before,after):
        mat=MinimapVision.estimate_motion(before,after)
        if mat is None:return None
        c=np.array([*before[2],1.])
        return (mat@c)[:2]-c[:2]

    @staticmethod
    def estimate_motion(before,after,prediction=None):
        a=part_detail(before);b=part_detail(after)
        if a.shape!=b.shape:return None
        m,points=flow_features(before);n=cv.erode(after[1],ERODE7)
        # Fast bounded LK still performs the same forward-backward and
        # photometric checks. If rejected, run the original deeper search.
        result=MinimapVision._estimate(a,b,m,n,points,prediction,fast=True)
        if result is not None:return result
        # Camera turns can reduce the intersection of the strict cone masks.
        # Try the independently validated wider mask with the previous pose
        # prediction, then keep the original deep search for hard cases.
        ma,pa=flow_features(before,True);mb=cv.erode(getattr(after,"match_mask",after[1]),ERODE7)
        if prediction is not None and (hasattr(before,"match_mask") or hasattr(after,"match_mask")):
            candidate=MinimapVision._estimate(a,b,ma,mb,pa,prediction,fast=True)
            if candidate is not None:
                center=np.array([a.shape[1]/2,a.shape[0]/2,1.])
                if np.linalg.norm((candidate@center)[:2]-(prediction@center)[:2])<3.5:return candidate
        result=MinimapVision._estimate(a,b,m,n,points,None,fast=False)
        if result is None:result=MinimapVision._estimate(a,b,ma,mb,pa,None,fast=False)
        return result

    @staticmethod
    def _estimate(a,b,m,n,points,prediction=None,fast=False):
        # Masks and features are already prepared and cached per keyframe.
        h,w=a.shape;side=min(w,h);center=np.array([w/2,h/2,1.])
        max_move=side*.26
        if points is not None and len(points)>=6:
            level=2 if fast else 3
            criteria=(cv.TERM_CRITERIA_COUNT|cv.TERM_CRITERIA_EPS,16 if fast else 30,.015 if fast else .01)
            seed=None;flags=0
            if fast and prediction is not None:
                seed=(points.reshape(-1,2)@prediction[:2,:2].T+prediction[:2,2]).astype(np.float32).reshape(-1,1,2)
                flags=cv.OPTFLOW_USE_INITIAL_FLOW
            nxt,st,_=cv.calcOpticalFlowPyrLK(a,b,points,seed,winSize=(21,21),maxLevel=level,criteria=criteria,flags=flags)
            if nxt is not None:
                back,ok,_=cv.calcOpticalFlowPyrLK(b,a,nxt,points.copy() if fast else None,winSize=(21,21),maxLevel=level,criteria=criteria,flags=cv.OPTFLOW_USE_INITIAL_FLOW if fast else 0)
                if back is not None and ok is not None:
                    p=nxt.reshape(-1,2);valid=np.isfinite(p).all(axis=1)
                    q=np.round(np.nan_to_num(p)).astype(np.int32)
                    inside=(q[:,0]>=0)&(q[:,0]<w)&(q[:,1]>=0)&(q[:,1]<h)
                    q[:,0]=np.clip(q[:,0],0,w-1);q[:,1]=np.clip(q[:,1],0,h-1)
                    good=(st.ravel()>0)&(ok.ravel()>0)&valid&inside&(n[q[:,1],q[:,0]]>0)&(np.linalg.norm((back-points).reshape(-1,2),axis=1)<1.45)
                    src=points.reshape(-1,2)[good];dst=p[good]
                    if len(src)>=6:
                        candidates=[]
                        delta=dst-src;med=np.median(delta,axis=0)
                        inliers=np.linalg.norm(delta-med,axis=1)<1.5
                        if inliers.sum()>=max(6,len(delta)*.58):
                            move=np.median(delta[inliers],axis=0)
                            mat=np.eye(3);mat[:2,2]=move
                            if np.linalg.norm(move)<=max_move:
                                quality=overlap_score(a,b,m,n,mat)
                                if quality>.64:candidates.append((quality,mat))
                        if len(src)>=9 and min(np.ptp(src,axis=0))>side*.24:
                            fit,ok=cv.estimateAffinePartial2D(src,dst,method=cv.RANSAC,ransacReprojThreshold=1.2,maxIters=150,confidence=.995,refineIters=10)
                            if fit is not None and ok is not None:
                                hits=ok.ravel().astype(bool);scale=np.hypot(*fit[0,:2]);angle=math.degrees(math.atan2(fit[1,0],fit[0,0]))
                                mat=np.vstack((fit,[0,0,1]))
                                shift=np.linalg.norm((mat@center)[:2]-center[:2])
                                if hits.sum()>=max(8,len(src)*.6) and .84<scale<1.19 and abs(angle)<15 and shift<=max_move:
                                    quality=overlap_score(a,b,m,n,mat)
                                    # Prefer translation unless zoom/rotation has independent image support.
                                    if quality>.72 and (not candidates or ((abs(scale-1)>.025 or abs(angle)>2.) and quality>candidates[0][0]+.035)):
                                        candidates.append((quality,mat))
                        if candidates:
                            result=max(candidates,key=lambda x:x[0])[1]
                            shift=np.linalg.norm((result@center)[:2]-center[:2])
                            if shift<.07 and np.linalg.norm(result[:2,:2]-np.eye(2))<.001:return np.eye(3)
                            return result
        if fast:return None
        common=(m>0)&(n>0)
        if np.count_nonzero(common)<a.size*.10:return None
        aa=np.where(common,a.astype(np.float32)-128,0);bb=np.where(common,b.astype(np.float32)-128,0)
        move,response=cv.phaseCorrelate(aa,bb)
        quality=overlap_score(a,b,m,n)
        if response>.10 and np.linalg.norm(move)<=max_move:
            mat=np.eye(3);mat[:2,2]=move
            if overlap_score(a,b,m,n,mat)>max(.76,quality+.006):return mat
        if quality>.965:return np.eye(3)
        return None

    @staticmethod
    def world_matrix(fix,center):
        pos,scale,angle,_=fix
        t=math.radians(angle);c=math.cos(t)*scale;s=math.sin(t)*scale
        m=np.array([[c,-s,0.],[s,c,0.],[0,0,1.]],np.float64)
        m[:2,2]=np.array(center)-m[:2,:2]@np.array([-pos[1],-pos[0]])
        return m

    @staticmethod
    def current_fix(fix,anchor_pose,current_pose,anchor_center,current_center):
        transform=current_pose@np.linalg.inv(anchor_pose)@MinimapVision.world_matrix(fix,anchor_center)
        east,south=np.linalg.solve(transform[:2,:2],np.array(current_center)-transform[:2,2])
        scale=float(np.hypot(*transform[0,:2]));angle=math.degrees(math.atan2(transform[1,0],transform[0,0]))
        return ((-float(south),-float(east)),scale,angle,fix[3])

    @staticmethod
    def near_identical(before,after):
        a,m,_=before;b,n,_=after
        if a.shape!=b.shape:return False
        a=part_detail(before);b=part_detail(after)
        if overlap_score(a,b,m,n)>.965:return True
        ma=getattr(before,'match_mask',m);mb=getattr(after,'match_mask',n)
        return (ma is not m or mb is not n) and overlap_score(a,b,ma,mb)>.975
    def poll(self,frame,layout,prior=None):
        now=time.monotonic();part=minimap_crop(frame,layout)
        arrow_seen=part is not None
        if arrow_seen:self.last_arrow_at=now
        elif self.prev is not None and (now-self.last_arrow_at<1.4 or (self.last_result and now-self.last_stamp<1.4)):
            # An arrow that briefly blends with the cone is not proof that the
            # minimap vanished. Demand independent terrain evidence instead.
            part=minimap_crop(frame,layout,require_arrow=False)
        if part is None:
            if self.prev is not None or self.last_result:self.reset()
            return None,False
        if self.prev is not None:
            if self.key_part is None:
                self.key_part=self.prev;self.key_pose=self.pose.copy();self.key_stamp=now
            mat=self.estimate_motion(self.key_part,part,self.pose@np.linalg.inv(self.key_pose))
            if mat is not None:
                self.pose=mat@self.key_pose
                center=np.array([*self.key_part[2],1.])
                shift=np.linalg.norm((mat@center)[:2]-center[:2])
                scale=np.hypot(*mat[0,:2])
                # Reuse a keyframe instead of adding noisy frame-to-frame
                # deltas; even very slow movement accumulates visibly.
                if shift>min(part[0].shape)*.18 or abs(scale-1)>.04 or abs(math.degrees(math.atan2(mat[1,0],mat[0,0])))>3.:
                    self.key_part=part;self.key_pose=self.pose.copy();self.key_stamp=now;self.key_promotions+=1
            else:
                mat=self.estimate_motion(self.prev,part)
                if mat is not None:
                    self.pose=mat@self.pose;self.key_part=part;self.key_pose=self.pose.copy();self.key_stamp=now;self.key_promotions+=1
                elif self.near_identical(self.prev,part):
                    # Keep the last verified frame/pose. Advancing a frame on
                    # an unmeasured change drops slow motion from the integral.
                    part=self.prev
                else:
                    self.reset()
                    if not arrow_seen:return None,False
                    self.last_arrow_at=now
        elif not arrow_seen:return None,False
        if self.key_part is None:self.key_part=part;self.key_pose=self.pose.copy();self.key_stamp=now
        self.prev=part;self.heading=getattr(part,"heading",None)
        if self.future and self.future.done():
            try:gen,stamp,origin,anchor_part,fix,promotions=self.future.result()
            except Exception:gen,stamp,origin,anchor_part,fix,promotions=-1,0,None,None,None,0
            self.future=None
            if gen==self.generation and fix and now-stamp<2.2 and self.key_promotions-promotions<=5:
                # Match the captured anchor directly to the CURRENT terrain when
                # its footprint still overlaps, eliminating accumulated error
                # and render lag caused by asynchronous matching.
                relative=self.pose@np.linalg.inv(origin)
                c=np.array([*anchor_part[2],1.])
                shift=np.linalg.norm((relative@c)[:2]-np.array(part[2]))
                if shift<min(part[0].shape)*.22:
                    direct=self.estimate_motion(anchor_part,part,relative)
                    if direct is not None:
                        self.pose=direct@origin
                        self.key_part=part;self.key_pose=self.pose.copy();self.key_stamp=now
                candidate=self.current_fix(fix,origin,self.pose,anchor_part[2],part[2])
                old=None
                if self.last_result and self.anchor_part is not None:
                    p0,s0,a0,n0,t0,o0=self.last_result
                    old=self.current_fix((p0,s0,a0,n0),o0,self.pose,self.anchor_part[2],part[2])
                conflict=old is not None and (math.dist(candidate[0],old[0])*candidate[1]>5 or abs(math.log(candidate[1]/old[1]))>.045 or abs(candidate[2]-old[2])>3)
                confirm=False
                if self.pending_anchor:
                    pf,po,pc=self.pending_anchor
                    expected=self.current_fix(pf,po,self.pose,pc,part[2])
                    confirm=(math.dist(candidate[0],expected[0])*candidate[1]<3 and abs(math.log(candidate[1]/expected[1]))<.03 and abs(candidate[2]-expected[2])<2)
                if conflict and not confirm:
                    self.pending_anchor=(fix,origin,anchor_part[2]);self.conflicted=True;self.next_global=0
                    self.next_try=0
                else:
                    self.pending_anchor=None;self.conflicted=False
                    self.prior=fix[0];self.last_result=(*fix,stamp,origin);self.last_stamp=stamp;self.anchor_part=anchor_part;self.last_anchor_promotions=promotions
        if self.future is None and now>=self.next_try:
            self.next_try=now+.18;gen=self.generation;hint=prior or self.prior;origin=self.pose.copy();trusted=bool(self.last_result and now-self.last_stamp<4 and now<self.next_global)
            if not trusted:self.next_global=now+1.0
            promotions=self.key_promotions
            self.future=self.pool.submit(lambda:(gen,now,origin,part,self.match(part,hint,trusted),promotions))
        return self._verified_fix(part,now),True
    def _verified_fix(self,part,now):
        if self.conflicted:return None
        if self.last_result and self.anchor_part is not None:
            pos,scale,angle,n,stamp,origin=self.last_result
            age=now-self.last_stamp
            # Directly verify stationary artwork against the absolute anchor;
            # while moving, bound the number of extrapolated keyframes.
            relative=self.pose@np.linalg.inv(origin);c=np.array([*self.anchor_part[2],1.])
            shift=np.linalg.norm((relative@c)[:2]-np.array(part[2]))
            stationary=(age>=2.6 and shift<.85 and
                        max(overlap_score(part_detail(self.anchor_part),part_detail(part),self.anchor_part[1],part[1]),
                            overlap_score(part_detail(self.anchor_part),part_detail(part),getattr(self.anchor_part,'match_mask',self.anchor_part[1]),getattr(part,'match_mask',part[1])))>.82)
            if stationary:
                # Retain subpixel motion; never snap to the old position.
                pass
            if (age<2.6 and self.key_promotions-self.last_anchor_promotions<=5) or stationary:
                current=self.current_fix((pos,scale,angle,n),origin,self.pose,self.anchor_part[2],part[2])
                if .075<current[1]<2.8:return (*current,stamp)
        return None
