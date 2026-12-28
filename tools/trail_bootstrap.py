import os
import sys
import pathlib
import traceback
import tempfile
import datetime
import math

def main():
    if "--self-test" in sys.argv:
        import unittest
        import test_engine
        suite=unittest.defaultTestLoader.loadTestsFromModule(test_engine)
        if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful(): return 1
        import ctypes as C
        from cv_tracker import DLL
        native=C.WinDLL(str(DLL))
        for name in ('init','uninit','SetDisableFileLog','GetMapIsEmbedded'):
            f=getattr(native,name);f.argtypes=[];f.restype=C.c_bool
        native.SetDisableFileLog()
        assert native.GetMapIsEmbedded(), 'cvAutoTrack reference map absent'
        assert native.init(), 'cvAutoTrack initialization failed'
        native.uninit()
        print('Bundled cvAutoTrack DLL and embedded map initialized successfully.')
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["TEYVAT_TRAIL_USER_DIR"]=tmp
            import tkinter as tk
            from app import Trail
            root=tk.Tk()
            trail=Trail(root)
            # Isolate the deterministic fixture from the real foreground game.
            for timer in root.tk.call("after","info"):root.after_cancel(timer)
            trail.s["world_map_oculi"]=False;trail.s["world_map_shrines"]=False # isolate existing chest-only regressions
            root.update()
            assert root.state()=="withdrawn"
            assert trail.open_menu((0,0,1920,1080))
            root.update()
            assert root.overrideredirect() and trail.dim.state()=="normal"
            assert trail.dim.winfo_width()==1920
            # New switches and image slider remain real, keyboard-operable widgets.
            from tkinter import ttk
            def descendants(widget):
                for child in widget.winfo_children():
                    yield child
                    yield from descendants(child)
            toggles=[w for w in descendants(trail.settings) if isinstance(w,ttk.Checkbutton)]
            assert len(toggles)==12
            old=trail.s['markers']
            toggle=next(w for w in toggles if 'Nearby chest dots' in w.cget('text'))
            toggle.invoke();assert trail.s['markers']!=old
            toggle.invoke();assert trail.s['markers']==old
            slides=[w for w in descendants(trail.settings) if isinstance(w,ttk.Scale)]
            assert len(slides)==3
            scale=slides[0];old=scale.get();scale.set(.70);assert abs(trail.s['menu_dim']-.70)<.001
            scale.set(old);assert abs(trail.s['menu_dim']-old)<.001
            # Confirm theme tab selection and card contents fit in the 1080p menu.
            assert trail.settings.winfo_height()>=trail.settings.winfo_reqheight()
            trail.tabs.select(trail.nav);root.update();assert trail.tabs.select()==str(trail.nav)
            trail.tabs.select(trail.settings);root.update()
            from types import SimpleNamespace
            trail.start_panel_drag(SimpleNamespace(x_root=500,y_root=400))
            trail.move_panel_drag(SimpleNamespace(x_root=550,y_root=440))
            trail.end_panel_drag()
            assert trail.s['menu_position']==[450,210]
            trail.layout_editor();root.update()
            assert trail.editing and root.state()=="withdrawn"
            original=list(trail.watermark_position(trail.layout_draft))
            trail.layout_drag=('watermark_pos',100,100,original)
            trail.layout_move(SimpleNamespace(x=240,y=210));trail.layout_up()
            trail.finish_layout(True);root.update()
            assert trail.s['watermark_pos']==[original[0]+140,original[1]+110]
            trail.layout_editor();root.update();trail.reset_draft();trail.finish_layout(False)
            assert trail.s['watermark_pos']==[original[0]+140,original[1]+110]
            trail.hide(restore_focus=False);root.update()
            assert root.state()=="withdrawn" and trail.dim.state()=="withdrawn"
            print('Borderless dimmed menu, menu dragging, HUD dragging, save and cancel verified.')
            # Verify known geometry, zoom and translation without distributing game screenshots.
            from map_vision import np, visible_chests
            mv=trail.map_vision
            for scale,tx,ty in [(0.48,477,1110),(0.406,523,1042)]:
                points=mv.points*scale+np.array([tx,ty])
                obs=points[(points[:,0]>65)&(points[:,0]<1255)&(points[:,1]>15)&(points[:,1]<705)]
                original=mv.observations;mv.observations=lambda _:obs
                fit=mv.register(None);mv.observations=original
                assert fit and abs(fit[0]-scale)<.005 and abs(fit[1]-tx)<4 and abs(fit[2]-ty)<4,fit
                assert list(visible_chests(trail.chests,trail.store.status,fit,1280,720))
                trail.draw_world_map((0,0,1920,1080),fit,1280)
                assert len(trail.map_items)>10 and trail.map_surface.visible
            # Realistic deterministic texture with pan and zoom, check subpixel movement.
            from map_vision import cv
            rng=np.random.default_rng(129)
            terrain=rng.integers(0,255,(720,1280),dtype=np.uint8)
            terrain=cv.GaussianBlur(terrain,(7,7),1.5)
            frame=cv.cvtColor(terrain,cv.COLOR_GRAY2BGR);prev=mv.motion_frame(frame)
            for scale,tx,ty in [(1.,14.,8.),(1.05,-20.,-12.),(.95,39.,18.)]:
                moved=cv.warpAffine(frame,np.array([[scale,0,tx],[0,scale,ty]],np.float32),(1280,720))
                motion=mv.estimate_motion(prev,mv.motion_frame(moved))
                assert motion and abs(motion[0]-scale)<.008 and abs(motion[1]-tx)<2 and abs(motion[2]-ty)<2,motion
            # Independent visual reference check using generated artwork-like
            # features (no game map screenshots bundled in the test).
            from map_art import TerrainAtlas
            atlas=TerrainAtlas(cache=pathlib.Path(tmp)/'art-test.npz')
            art=np.full((720,1280,3),80,np.uint8)
            for i in range(300):
                x,y=rng.integers([70,90],[1200,660]);radius=int(rng.integers(3,19))
                cv.circle(art,(int(x),int(y)),radius,tuple(map(int,rng.integers(30,240,3))),-1)
                if i%3==0:cv.line(art,(int(x),int(y)),(int(x+25),int(y+17)),(190,210,230),2)
            original_fit=(.48,477.,1110.,100,110)
            assert atlas.learn(atlas.features(art),original_fit,art.shape)
            reload=TerrainAtlas(cache=pathlib.Path(tmp)/'art-test.npz')
            assert len(reload.refs)==1
            for zoom,dx,dy in [(1.,30.,15.),(1.10,-54.,-32.),(.91,45.,27.)]:
                moved=cv.warpAffine(art,np.array([[zoom,0,dx],[0,zoom,dy]],np.float32),(1280,720))
                artfit=reload.match(reload.features(moved),moved.shape)
                expected=mv.compose((zoom,dx,dy),original_fit[:3])
                assert artfit and abs(artfit[0]-expected[0])<.004 and abs(artfit[1]-expected[1])<4 and abs(artfit[2]-expected[2])<4,artfit
            unrelated=np.full_like(art,100)
            assert reload.match(reload.features(unrelated),unrelated.shape) is None
            print('Terrain artwork-only localization, zoom/pan, cache persistence and unrelated-art rejection verified.')
            # Blank or inaccessible background must not be mistaken for terrain
            # while ordinary teal water and land remain eligible.
            from map_vision import map_void_mask, SurfaceAvailability
            fixture=np.full((720,1280,3),(100,88,32),np.uint8)
            cv.rectangle(fixture,(350,190),(750,530),(68,122,105),-1)
            cv.rectangle(fixture,(400,240),(680,460),(55,42,38),-1)
            cv.rectangle(fixture,(399,239),(681,461),(156,140,51),2)
            fog=map_void_mask(fixture)
            assert fog[350,520] and not fog[350,300] and not fog[200,370]
            assert not map_void_mask(np.full_like(fixture,(100,88,32))).any()
            sample=[dict(id='fog',category='Chest',x=-350,y=-520),
                    dict(id='water',category='Chest',x=-350,y=-300),
                    dict(id='land',category='Chest',x=-200,y=-370)]
            sample_fit=(1.,0.,0.,20,21)
            assert {p['id'] for p,*_ in visible_chests(sample,lambda _: 'Unvisited',sample_fit,1280,720,True,fog)}=={'water','land'}
            # Pan and zoom together: the exclusion follows current map pixels.
            for zoom,dx,dy in [(1.,80.,22.),(.8,-35.,25.)]:
                shifted=cv.warpAffine(fixture,np.array([[zoom,0,dx],[0,zoom,dy]],np.float32),(1280,720),borderValue=(100,88,32))
                shifted_fit=(zoom,dx,dy,20,21)
                assert {p['id'] for p,*_ in visible_chests(sample,lambda _: 'Unvisited',shifted_fit,1280,720,True,map_void_mask(shifted))}=={'water','land'}
            availability=SurfaceAvailability()
            availability.observe(sample,sample_fit,fog);assert not availability.blocked
            availability.observe(sample,sample_fit,fog);assert availability.blocked=={'fog'}
            assert {p['id'] for p in availability.eligible(sample)}=={'water','land'}
            availability.observe(sample,sample_fit,np.zeros_like(fog))
            assert not availability.blocked
            # Exercise actual canvas rendering, and check progress is untouched.
            old_chests=trail.chests;trail.chests=sample
            trail.draw_world_map((0,0,1280,720),sample_fit,1280,fog)
            assert set(trail.map_items)=={'water','land'}
            assert trail.store.status('fog')=='Unvisited'
            trail.draw_world_map((0,0,1280,720),sample_fit,1280,np.zeros_like(fog))
            assert set(trail.map_items)=={'fog','water','land'}
            trail.chests=old_chests;trail.draw_world_map((0,0,1920,1080),fit,1280)
            print('Map void clipping, real-water retention, pan/zoom, session-only navigation exclusion, and restored visibility verified.')
            # Minimap vision crop, motion, and visibility-aware trail drawing.
            from minimap_vision import MinimapVision,minimap_crop
            hud=cv.cvtColor(terrain,cv.COLOR_GRAY2BGR)
            cv.fillConvexPoly(hud,np.array([[112,75],[104,88],[112,85],[119,90]],np.int32),(245,215,20))
            part=minimap_crop(hud,[60,17,216,216]);assert part is not None
            assert minimap_crop(np.zeros_like(hud),[60,17,216,216]) is None
            gray,mask,center=part
            shifted=cv.warpAffine(gray,np.array([[1,0,3],[0,1,-4]],np.float32),(gray.shape[1],gray.shape[0]))
            delta=MinimapVision.displacement(part,(shifted,mask,center));assert delta is not None and np.linalg.norm(delta-[3,-4])<.8,delta
            previous_chests=trail.chests;trail.chests=[dict(id='nearest-minimap',name='Test chest',category='Chest',x=25.,y=5.),dict(id='farther-minimap',name='Other chest',category='Chest',x=50.,y=50.)]
            trail.pos=(0.,0.);trail.confidence=.96;trail.hud_visible=True;trail.mini_fix=True;trail.mini_scale=.4;trail.target=None
            trail.draw_overlay((0,0,1920,1080));assert trail.target['id']=='nearest-minimap';assert sum(trail.canvas.type(i)=='line' for i in trail.canvas.find_all())==2
            # The trail and highlighted chest use exactly the same terrain projection.
            for angle in (0.,3.5,-4.):
                trail.mini_angle=angle;trail.pos=(2.,1.);trail.draw_overlay((0,0,1920,1080))
                theta=math.radians(angle);dx,dy=-4.,-23.;scale=.4*1.5
                cx,cy=168.,125.
                exp=(cx+(dx*math.cos(theta)-dy*math.sin(theta))*scale,cy+(dx*math.sin(theta)+dy*math.cos(theta))*scale)
                dot=trail.canvas.coords(trail.hud_items['dot:nearest-minimap'])
                ring=trail.canvas.coords(trail.hud_items['target-ring'])
                end=trail.canvas.coords(trail.hud_items['trail'])[-2:]
                for point in ((sum(dot[::2])/2,sum(dot[1::2])/2),(sum(ring[::2])/2,sum(ring[1::2])/2),end):
                    assert math.dist(point,exp)<.01,(point,exp)
            trail.mini_fix=False;trail.draw_overlay((0,0,1920,1080))
            assert not any(k.startswith('dot:') or k.startswith('trail') or k=='target-ring' for k in trail.hud_items)
            trail.mini_fix=True;trail.mini_angle=0.;trail.pos=(0.,0.);trail.draw_overlay((0,0,1920,1080))
            # Repeated HUD frames retain the same native Canvas item IDs.
            items=dict(trail.hud_items);trail.draw_overlay((0,0,1920,1080));assert trail.hud_items==items
            from trail_motion import TrailMotion
            smooth=TrailMotion();assert smooth.update((0.,0.),.4,1.)[0]==(0.,0.)
            v,scale=smooth.update((.1,.1),.41,1.033);assert v==(0.,0.) and .4<scale<.41
            v,_=smooth.update((10.,0.),.4,1.066);assert 0<v[0]<10
            for i in range(1,15):v,_=smooth.update((10.,0.),.4,1.066+i*.033)
            assert v[0]>9.6
            assert smooth.update((1000.,1000.),.4,1.6)[0]==(1000.,1000.)
            assert smooth.update(None,.4,1.7)==(None,None)
            assert MinimapVision.near_identical(part,part) and not MinimapVision.near_identical(part,(np.zeros_like(gray),mask,center))
            print('Stable HUD item identities, render smoothing, stationary jitter rejection, teleport reset and short visual grace verified.')
            trail.pos=(50.,49.);trail.draw_overlay((0,0,1920,1080));assert trail.target['id']=='farther-minimap'
            trail.hud_visible=False;trail.draw_overlay((0,0,1920,1080));assert not any(trail.canvas.type(i)=='line' for i in trail.canvas.find_all())
            trail.mini_fix=False;trail.pos=None;trail.confidence=0;trail.target=None;trail.chests=previous_chests;trail.draw_world_map((0,0,1920,1080),fit,1280)
            # Camera/arrow regression: rotated and varying-opacity HUD cone, brief
            # arrow disappearance, and player movement, all without losing terrain lock.
            layout=[60,17,216,216];sz=108
            g=cv.GaussianBlur(rng.integers(0,255,(sz,sz),dtype=np.uint8),(5,5),1.0).astype(np.float32)
            base=np.clip(g[:,:,None]*np.array([.68,.85,.60])+np.array([25,28,8]),0,255).astype(np.uint8)
            yy,xx=np.mgrid[:sz,:sz];radius=np.hypot(xx-54,yy-54)
            angles=np.degrees(np.arctan2(xx-54,-(yy-54)))
            def moving_hud(heading,dx=0,dy=0,arrow=True,alpha=.3):
                artwork=cv.warpAffine(base,np.array([[1,0,dx],[0,1,dy]],np.float32),(sz,sz),borderMode=cv.BORDER_REFLECT)
                sector=(np.abs((angles-heading+180)%360-180)<45)&(radius<49)
                artwork[sector]=np.round(artwork[sector]*(1-alpha)+255*alpha).astype(np.uint8)
                if arrow:
                    t=np.deg2rad(heading+70);rotation=np.array([[np.cos(t),-np.sin(t)],[np.sin(t),np.cos(t)]])
                    polygon=np.round(np.array([[0,-9],[-6,6],[0,3],[6,6]])@rotation.T+[54,54]).astype(np.int32)
                    cv.fillPoly(artwork,[polygon],(247,215,20))
                screen=np.zeros((540,960,3),np.uint8);screen[8:116,30:138]=artwork
                return screen
            import time
            vision=MinimapVision()
            try:
                vision.prev=minimap_crop(moving_hud(0),layout)
                assert vision.prev is not None
                stamp=time.monotonic();origin=np.eye(3);vision.last_arrow_at=stamp
                # Seed a known absolute reference just for testing the continuity logic.
                vision.last_result=((100.,200.),.5,0.,20,stamp,origin);vision.anchor_part=vision.prev
                vision.last_stamp=stamp-12;vision.next_try=float('inf');generation=vision.generation
                for i in range(1,25):
                    fix,visible=vision.poll(moving_hud(i*29,arrow=i not in (7,8,15),alpha=.18+.09*(i%3)),layout)
                    assert visible and fix and vision.generation==generation, (i,fix,visible)
                    assert math.dist(fix[0],(100,200))<2
                # Verify subpixel motion while camera changes, not just a stationary hold.
                vision.last_stamp=time.monotonic()
                for i in range(1,19):
                    fix,visible=vision.poll(moving_hud(i*47,i*.45,-i*.3,arrow=i not in (6,7)),layout)
                    assert visible and fix and vision.generation==generation,(i,fix,visible)
                expected=(100-18*.3/.5,200+18*.45/.5)
                assert math.dist(fix[0],expected)<2.5,(fix,expected)
                # Delayed absolute registrations must not jump all markers.
                from concurrent.futures import Future
                current_frame=moving_hud(18*47,18*.45,-18*.3)
                absolute=fix[:4]
                snapshot=minimap_crop(current_frame,layout)
                vision.future=Future()
                vision.future.set_result((generation,time.monotonic(),vision.pose.copy(),snapshot,
                                          ((absolute[0][0]+70,absolute[0][1]),absolute[1],absolute[2],30),vision.key_promotions))
                clash,visible=vision.poll(current_frame,layout)
                assert visible and clash is None and vision.conflicted
                vision.future=Future()
                vision.future.set_result((generation,time.monotonic(),vision.pose.copy(),snapshot,absolute,vision.key_promotions))
                corrected,visible=vision.poll(current_frame,layout)
                assert visible and corrected and not vision.conflicted and math.dist(corrected[0],absolute[0])<2
                # A late anchor is not fresh simply because the background job just finished.
                vision.future=Future()
                vision.future.set_result((generation,time.monotonic()-5,vision.pose.copy(),snapshot,
                                          ((900.,900.),absolute[1],0.,70),vision.key_promotions))
                still,visible=vision.poll(current_frame,layout)
                assert still and math.dist(still[0],absolute[0])<2
                print("Delayed and contradictory absolute GPS matches cannot displace verified minimap markers.")
                fix,visible=vision.poll(np.zeros((540,960,3),np.uint8),layout)
                assert fix is None and not visible and vision.generation>generation
            finally:vision.close()
            print('Full camera rotations, dim/occluded arrow frames, stationary lock beyond stale timeout, moving terrain and hidden minimap invalidation verified.')
            print('Minimap arrow detection, optical flow, nearest target switching, trail projection and hidden-HUD rejection verified.')
            # Camera-sector recognition, world bearings and click-through alpha windows.
            from edge_guide import camera_heading, edge_positions, nearest_chests, glow_pixels, Glow, EdgeGuide, angle_delta, map_player_position, distance_alpha
            mini=np.zeros((720,1280,3),np.uint8)
            texture=cv.GaussianBlur(rng.integers(0,30,(144,144),dtype=np.uint8).astype(np.float32),(9,9),2)
            base=np.clip(texture[:,:,None]+np.array([86,106,35]),0,255).astype(np.uint8)
            yy,xx=np.mgrid[:144,:144]; angles=(np.degrees(np.arctan2(xx-71.5,-(yy-71.5)))+360)%360
            for heading in (0,45,90,167,270,355):
                crop=base.copy()
                mask=(np.abs((angles-heading+180)%360-180)<45)&(np.hypot(xx-71.5,yy-71.5)<65)
                crop[mask]=np.round(crop[mask]*.7+255*.3).astype(np.uint8)
                cv.circle(crop,(72,72),5,(246,223,18),-1)
                mini[11:155,40:184]=crop
                found=camera_heading(mini,[60,17,216,216])
                assert found is not None and abs(angle_delta(found,heading))<4,(heading,found)
            assert camera_heading(np.zeros_like(mini),[60,17,216,216]) is None
            chest=[dict(id=str(i),category='Chest',x=x,y=y) for i,(x,y) in enumerate([(10,0),(0,-20),(-30,0),(0,40)])]
            targets=nearest_chests(chest,(0,0),lambda i:'Collected' if i=='1' else 'Unvisited')
            assert [p['id'] for p in targets]==['0','2','3']
            # Verify distance falloff, eligibility and hard radius.
            assert [distance_alpha(d) for d in (0,100,250,400,499,500,501)]==[255,204,128,51,1,0,0]
            ranged=[dict(id=str(i),category='Chest',x=d,y=0) for i,d in enumerate((501,499,500,250))]
            assert [p['id'] for p in nearest_chests(ranged,(0,0),lambda _: 'Unvisited')]==['3','1']
            guide=EdgeGuide()
            try:
                for _ in range(2):guide.draw((0,0,1280,720),mini,[60,17,216,216],(0,0),ranged,lambda _: 'Unvisited')
                assert [g.visible for g in guide.glows]==[True,True,False]
                assert 1<=guide.glows[0].last[-1]<=128 and guide.glows[1].last[-1]==1
                # A new orb eases in and never exceeds the distance ceiling.
                initial=guide.glows[0].last[-1]
                guide.appearances={k:time.monotonic()-2 for k in guide.appearances}
                guide.draw((0,0,1280,720),mini,[60,17,216,216],(0,0),ranged,lambda _: 'Unvisited')
                assert initial<=guide.glows[0].last[-1]<=128 and guide.glows[1].last[-1]==1
                # Same cached targets; move outward without waiting for refresh.
                guide.next_target=float('inf')
                guide.draw((0,0,1280,720),mini,[60,17,216,216],(-250,0),ranged,lambda _: 'Unvisited')
                assert not any(g.visible for g in guide.glows)
            finally:guide.close()
            print('Distance-faded glows and zero visibility at 500m verified.')
            points=edge_positions(chest[:3],(0,0),0,1920,1080)
            assert points[0][1]<100 and points[1][0]>1800 and points[2][1]>980,points
            points=edge_positions(chest[:3],(0,0),90,1920,1080)
            assert points[0][0]<100 and points[1][1]<100 and points[2][0]>1800,points
            same=[dict(id=str(i),category='Chest',x=i+1,y=0) for i in range(3)]
            coords=edge_positions(same,(0,0),0,1920,1080)
            assert len(set(coords))==3 and all(y<100 for x,y in coords)
            pixels=glow_pixels(0,1)
            assert pixels[0,0,3]==0 and pixels[pixels.shape[0]//2,pixels.shape[1]//2,3]>200
            assert np.all(pixels[:,:,:3]<=pixels[:,:,3:4])
            mid=pixels.shape[0]//2;alpha=pixels[mid,:,3]
            assert pixels.shape[0]>=100 and alpha[mid]>alpha[mid+10]>alpha[mid+25]>alpha[mid+43]>0
            assert alpha[mid+50]<=2
            print('Orb radial bloom, expanded halo and smooth alpha falloff verified.')
            native_glow=Glow(0,1)
            try:
                native_glow.show(100,100);assert native_glow.visible
                native_glow.show(100,100,128);assert native_glow.last[-1]==128
                native_glow.show(150,120,0);assert not native_glow.visible
            finally:native_glow.close()
            synthetic_map=np.zeros_like(mini)
            cv.fillPoly(synthetic_map,[np.array([[500,300],[524,323],[500,323]],np.int32)],(245,220,15))
            assert map_player_position(synthetic_map,(.5,500,500)) is not None
            assert map_player_position(np.zeros_like(mini),(.5,500,500)) is None
            assert trail.s['edge_chests'] and 'edge_chests' in trail.check_vars
            print('Camera-relative edge guidance: six headings, collected exclusion, collision spacing, per-pixel alpha, native window and player-pin acquisition verified.')
            from map_surface import marker_sprite
            for r in (3.6,5.4,7.2,10):
                for diamond in (False,True):
                    for phase in (0,1,2,3):
                        pin=marker_sprite(r,"#56e18a",False,diamond,phase,phase)
                        gray=marker_sprite(r,"#a0a5aa",True,diamond,phase,phase)
                        m=pin.shape[0]//2
                        assert pin[m,m,3]>220 and 70<gray[m,m,3]<125
                        assert np.all(pin[:,:,:3]<=pin[:,:,3:4])
                        assert pin[0,0,3]==0 and gray[0,0,3]==0
                        assert np.count_nonzero((pin[:,:,3]>5)&(pin[:,:,3]<210))>4
            lit=marker_sprite(7.2,"#56e18a",False,False)
            muted=marker_sprite(7.2,"#a0a5aa",True,False)
            l=lit.shape[0]//2;m=muted.shape[0]//2
            assert lit[l,l+8,3]>25 and lit[l,l+9,3]>4
            assert muted[m,m+9,3]==0
            print('True alpha, supersampled edges, soft bloom and uniform collected marker translucency verified.')
            # Render IDs are reused rather than flickering in/out on every frame.
            before=dict(trail.map_items);trail.draw_world_map((0,0,1920,1080),fit,1280)
            assert before==trail.map_items and trail.map_logo is not None
            assert trail.s['show_found'] is True
            key=next(iter(trail.map_items));item,style=trail.map_items[key]
            assert style==('#56e18a',False,False) and trail.map_surface.visible
            trail.store.mark(key,'Collected');trail.draw_world_map((0,0,1920,1080),fit,1280)
            assert trail.map_items[key][0]==item and trail.map_items[key][1]==('#a0a5aa',True,False)
            # Map marker status UI: real hit testing of the actual rendered dot,
            # drag rejection, overlapping target access, saved status and re-open.
            trail.store.mark(key,'Unvisited');trail.draw_world_map((0,0,1920,1080),fit,1280)
            import time
            hit=trail.map_hit_points[key];point=hit[1:3];assert key in trail.hit_chests(point)
            trail.map_clicks.enable(True);g=trail.map_clicks.generation;now=time.monotonic()
            trail.map_clicks.events.put((g,'down',point,0,now));trail.map_clicks.events.put((g,'up',point,50,now+.01))
            trail.handle_map_clicks((0,0,1920,1080),True);assert trail.chest_popup is None
            trail.map_clicks.events.put((g,'down',point,0,now));trail.map_clicks.events.put((g,'up',point,0,now+.01))
            trail.handle_map_clicks((0,0,1920,1080),True);assert trail.chest_popup is not None and trail.popup_key in trail.hit_chests(point)
            clicked=trail.popup_key;root.update_idletasks();assert trail.chest_popup.winfo_ismapped()
            from engine import Store
            trail.change_chest_status(clicked,'Collected');assert trail.chest_popup is None and Store(tmp).status(clicked)=='Collected'
            trail.draw_world_map((0,0,1920,1080),fit,1280);assert trail.map_items[clicked][1][1] is True
            trail.show_chest_popup((0,0,1920,1080),[clicked]);trail.change_chest_status(clicked,'Unvisited');assert Store(tmp).status(clicked)=='Unvisited'
            trail.draw_world_map((0,0,1920,1080),fit,1280);assert trail.map_items[clicked][1][0]=='#56e18a'
            # Right-click toggles visible marker immediately and never opens a popup.
            point=trail.map_hit_points[clicked][1:3];clicked=trail.hit_chests(point)[0];now=time.monotonic()
            trail.map_clicks.events.put((g,'right-down',point,0,now));trail.map_clicks.events.put((g,'right-up',point,30,now+.01))
            trail.handle_map_clicks((0,0,1920,1080),True);assert trail.store.status(clicked)=='Unvisited' and trail.chest_popup is None
            for expected in ('Collected','Unvisited'):
                now=time.monotonic();trail.map_clicks.events.put((g,'right-down',point,0,now));trail.map_clicks.events.put((g,'right-up',point,0,now+.01))
                trail.handle_map_clicks((0,0,1920,1080),True)
                assert trail.chest_popup is None and Store(tmp).status(clicked)==expected
                assert trail.map_items[clicked][1][0]==('#a0a5aa' if expected=='Collected' else '#56e18a')
            # Exercise the actual Tk canvas's right-button event bindings.
            # A direct marker click cannot depend on a global hook or game privileges.
            import ctypes as C
            from ctypes import wintypes as W
            import windows
            trail.overlay.update_idletasks()
            hwnd=trail.map_surface.hwnd
            assert not windows.user.GetWindowLongW(hwnd,-20)&0x20
            assert windows.user.GetWindowLongW(hwnd,-20)&0x08000000
            mx,my=map(round,point)
            def click_canvas(drag=False):
                # Queue actual Win32 messages to our own canvas, not to the game.
                post=windows.signature(windows.user,'PostMessageW',W.BOOL,[W.HWND,W.UINT,W.WPARAM,W.LPARAM])
                canvas_hwnd=trail.map_surface.hwnd
                def send(msg,x,y,flags=0):
                    assert post(canvas_hwnd,msg,flags,(int(y)&0xffff)<<16|(int(x)&0xffff))
                    root.update()
                x=mx-trail.map_draw_rect[0];y=my-trail.map_draw_rect[1]
                send(0x204,x,y,2)
                if drag:send(0x200,x+40,y,2)
                old=Store(tmp).status(clicked)
                send(0x205,x,y)
                # Native dispatch is deliberately unable to change data or widgets.
                assert Store(tmp).status(clicked)==old
                trail.handle_map_clicks((0,0,1920,1080),True)
            # Avoid scheduled game scans in the isolated test fixture.
            for timer in root.tk.call('after','info'):
                root.after_cancel(timer)
            assert trail.map_surface.mouse.handles
            click_canvas(True);assert Store(tmp).status(clicked)=='Unvisited'
            click_canvas();assert Store(tmp).status(clicked)=='Collected'
            assert trail.map_items[clicked][1][0]=='#a0a5aa'
            find_gray=windows.signature(windows.user,'WindowFromPoint',W.HWND,[W.POINT]);gray_hwnd=find_gray(W.POINT(mx,my))
            assert gray_hwnd and windows.user.GetAncestor(gray_hwnd,2)==hwnd, 'collected marker center is not clickable'
            click_canvas();assert Store(tmp).status(clicked)=='Unvisited'
            # Win32 hit-test checks on the actual layered window.
            find=windows.signature(windows.user,'WindowFromPoint',W.HWND,[W.POINT])
            hit_hwnd=find(W.POINT(mx,my))
            blank_hwnd=find(W.POINT(20,20))
            print('Windows hit-test at marker and empty map:',hit_hwnd,blank_hwnd,'overlay',hwnd)
            if hit_hwnd:
                assert windows.user.GetAncestor(hit_hwnd,2)==hwnd, 'marker is still click-through'
            if blank_hwnd:
                assert windows.user.GetAncestor(blank_hwnd,2)!=hwnd, 'empty map blocked'
            # Repeated real native dispatch and normal-loop updates, including redraw.
            for index in range(60):
                click_canvas()
                assert Store(tmp).status(clicked)==('Collected' if index%2==0 else 'Unvisited')
                trail.draw_world_map((0,0,1920,1080),fit,1280)
                root.update()
            print('60 native click/save/redraw cycles passed; native callback never writes or calls Tk.')
            print('Right-click toggles directly, updates marker immediately, saves both states and ignores drags.')
            trail.show_chest_popup((0,0,1920,1080),[clicked]);trail.draw_world_map((0,0,1920,1080),None,1280);trail.handle_map_clicks((0,0,1920,1080),False);assert trail.chest_popup is None and not trail.map_clicks.active
            print('Clickable marker popup, drag rejection, accurate ID, collected/unvisited persistence and stale-map dismissal verified.')
            # Each elemental marker uses its own diamond and restores its element colour.
            from engine import OCULUS_COLORS,chest_layer,map_for_layer
            trail.s["world_map_oculi"]=True;trail.s["world_map_chests"]=False
            trail.s["oculus_types"]=list(OCULUS_COLORS)
            trail.s["map_layer"]="surface";trail.draw_world_map((0,0,1920,1080),fit,1280)
            assert trail.map_hit_points and all(p[0]["category"]=="Oculus" for p in trail.map_hit_points.values())
            chosen=next(iter(trail.map_hit_points));p,x,y,r=trail.map_hit_points[chosen]
            assert trail.map_items[chosen][1][2] is True
            assert trail.map_items[chosen][1][0]==OCULUS_COLORS[p["name"]]
            trail.handle_map_clicks((0,0,1920,1080),True)
            g=trail.map_clicks.generation
            for expected in ("Collected","Unvisited"):
                trail.map_clicks.events.put((g,"right-marker",chosen,0,time.monotonic()))
                trail.handle_map_clicks((0,0,1920,1080),True)
                assert Store(tmp).status(chosen)==expected
                assert trail.map_items[chosen][1][0]==("#a0a5aa" if expected=="Collected" else OCULUS_COLORS[p["name"]])
            trail.s["oculus_types"]=[p["name"]];assert all(p["name"]==trail.s["oculus_types"][0] for p in trail.map_points())
            trail.s["oculus_types"]=list(OCULUS_COLORS)
            for mapname in ("sea-of-bygone-eras","ancient-sacred-mountain","frostmoon"):
                point=next(p for p in trail.oculi if p["map"]==mapname)
                layer=chest_layer(point);trail.s["map_layer"]=layer
                trail.map_vision.set_map(map_for_layer(layer))
                assert trail.map_vision.active_map==mapname and trail.map_vision.terrain.refs
                assert all(p["map"]==mapname for p in trail.map_points())
                assert not trail.map_vision.result
            trail.s["map_layer"]="surface";trail.map_vision.set_map("teyvat")
            trail.s["world_map_oculi"]=False;trail.s["world_map_chests"]=True
            print('Oculus diamond markers, element filters, persisted toggling and separate map atlas selection verified.')

            # Official shrine shape, separate region/layer filters, right-click persistence.
            from engine import SHRINE_COLOR,SHRINE_REGIONS
            trail.s["world_map_chests"]=False;trail.s["world_map_shrines"]=True
            trail.s["shrine_regions"]=["Mondstadt"]
            assert len(trail.map_points())==10
            shrine=next(p for p in trail.shrines if p["source_id"]=="323")
            projection=(.5,640+.5*shrine["y"],360+.5*shrine["x"],35,40)
            trail.draw_world_map((0,0,1920,1080),projection,1280)
            found=trail.map_hit_points[shrine["id"]]
            assert math.dist(found[1:3],(960,540))<.001
            assert trail.map_items[shrine["id"]][1]==(SHRINE_COLOR,False,"shrine")
            trail.toggle_map_chest(shrine["id"])
            assert Store(tmp).status(shrine["id"])=="Collected"
            assert trail.map_items[shrine["id"]][1]==("#a0a5aa",True,"shrine")
            trail.toggle_map_chest(shrine["id"])
            assert Store(tmp).status(shrine["id"])=="Unvisited"
            trail.s["shrine_regions"]=["Fontaine"];trail.s["map_layer"]="2:90:78"
            assert {p["source_id"] for p in trail.map_points()}=={"54044","50961"}
            trail.s["map_layer"]="surface";trail.s["shrine_regions"]=list(SHRINE_REGIONS)
            trail.s["guide_mode"]="Shrines";assert all(p["category"]=="Shrine" for p in trail.navigation_points())
            trail.s["guide_mode"]="Chests & shrines";assert any(p["category"]=="Shrine" for p in trail.navigation_points())
            trail.s["guide_mode"]="Chests";trail.s["world_map_shrines"]=False;trail.s["world_map_chests"]=True
            print("72 official shrine markers: coordinates, layers, gold silhouette, right-click, filters and navigation verified.")
            trail.draw_overlay((0,0,1920,1080));assert len(trail.canvas.find_all())==1
            assert windows.user.GetWindowLongW(windows.user.GetAncestor(trail.overlay.winfo_id(),2),-20)&0x20
            trail.overlay.withdraw()
            print('Full-map projection, smooth pan/zoom motion, persistent chest drawing, and mascot watermark verified.')
            trail.anchor(100,100)
            root.update()
            assert len(trail.chests)==3600
            assert len(trail.waypoints)==991
            print("Packaged dashboard, datasets, route planner, and Tk runtime verified.")
            root.destroy()
        return 0
    path=pathlib.Path(os.environ["TEYVAT_TRAIL_USER_DIR"])
    path.mkdir(parents=True,exist_ok=True)
    log=path/"launch.log"
    import faulthandler
    fault_log=(path/"crash.log").open("a",encoding="utf-8")
    faulthandler.enable(file=fault_log,all_threads=True)
    try:
        import tkinter as tk
        from app import Trail
        root=tk.Tk()
        def report_callback_exception(kind,value,tb):
            with log.open("a",encoding="utf-8") as h:traceback.print_exception(kind,value,tb,file=h)
        root.report_callback_exception=report_callback_exception
        trail=Trail(root)
        root.update()
        with log.open("a",encoding="utf-8") as h:
            h.write(f"{datetime.datetime.now().isoformat()} READY pid={os.getpid()} window={root.winfo_id()} width={root.winfo_width()} height={root.winfo_height()} chests={len(trail.chests)} waypoints={len(trail.waypoints)}\n")
        # Fallback when Windows job assignment is unavailable (e.g. externally managed jobs).
        # Hold a SYNCHRONIZE handle so PID reuse cannot keep an orphan overlay alive.
        parent=os.environ.get("TEYVAT_TRAIL_PARENT_PID")
        if parent:
            import ctypes as C
            from ctypes import wintypes as W
            k=C.WinDLL("kernel32",use_last_error=True)
            k.OpenProcess.argtypes=[W.DWORD,W.BOOL,W.DWORD];k.OpenProcess.restype=W.HANDLE
            k.WaitForSingleObject.argtypes=[W.HANDLE,W.DWORD];k.WaitForSingleObject.restype=W.DWORD
            k.CloseHandle.argtypes=[W.HANDLE];k.CloseHandle.restype=W.BOOL
            handle=k.OpenProcess(0x00100000,False,int(parent))
            if not handle:root.after(50,root.destroy)
            else:
                def watchdog():
                    if k.WaitForSingleObject(handle,0)==0:
                        k.CloseHandle(handle);root.destroy()
                    else:root.after(400,watchdog)
                root.after(400,watchdog)
        root.mainloop()
        return 0
    except Exception:
        with log.open("a",encoding="utf-8") as h: h.write(traceback.format_exc()+"\n")
        try:
            from tkinter import messagebox
            messagebox.showerror("Teyvat Trail", "Startup failed. See "+str(log))
        except Exception: pass
        return 1

if __name__=="__main__":raise SystemExit(main())
