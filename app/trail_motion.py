"""Render-only GPS smoothing; never modifies measured position or distance."""
import math,time
class TrailMotion:
    def __init__(self):self.reset()
    def reset(self):self.position=None;self.scale=None;self.stamp=None
    def update(self,position,scale,now=None):
        now=time.monotonic() if now is None else now
        if position is None:self.reset();return None,None
        if self.position is None or math.dist(position,self.position)>75 or now-self.stamp>.5:
            self.position=tuple(position);self.scale=scale
        else:
            dt=max(0,now-self.stamp);a=1-math.exp(-dt/.085);b=1-math.exp(-dt/.16)
            if math.dist(position,self.position)>.3:self.position=tuple(v+(t-v)*a for v,t in zip(self.position,position))
            self.scale=self.scale+(scale-self.scale)*b if self.scale and scale else scale
        self.stamp=now
        return self.position,self.scale
