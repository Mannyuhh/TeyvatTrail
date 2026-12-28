import tempfile
import unittest
from cv_tracker import fit_transform, convert_position, world_position, world_to_screen_delta

class GPSTests(unittest.TestCase):
    def test_auto_world_conversion(self):
        # Published reference origin and a second distinct coordinate.
        self.assertEqual(world_position((793.9,-1237.8),0),(0,0))
        self.assertEqual(world_position((993.9,-1637.8),0),(200,-100))
        self.assertIsNone(world_position((0,0),1))
        self.assertIsNone(world_position((float('nan'),0),0))
        self.assertEqual(world_to_screen_delta(200,-100),(100,-200))
    def test_transform(self):
        samples=[[[100,200],[50,-40]],[[500,800],[250,-340]]]
        fit=fit_transform(samples)
        self.assertIsNotNone(fit)
        self.assertEqual(convert_position((300,400),fit),(150,-140))
    def test_bad_calibration(self):
        self.assertIsNone(fit_transform([[[0,0],[0,0]],[[100,0],[100,0]]]))
        self.assertIsNone(fit_transform([[[0,0],[0,0]],[[100,100],[50,200]]]))
    def test_inconsistent_third_anchor(self):
        self.assertIsNone(fit_transform([[[0,0],[0,0]],[[1000,1000],[500,500]],[[500,500],[100,300]]]))
import random
from pathlib import Path
from engine import *

class EngineTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.store=Store(self.temp.name)
    def tearDown(self):self.temp.cleanup()
    def test_real_dataset(self):
        ps=load_chests()
        self.assertEqual(len(ps),3600)
        self.assertEqual(len({p["id"] for p in ps}),len(ps))
        self.assertTrue(all(math.isfinite(p["x"]) and math.isfinite(p["y"]) for p in ps))
        self.assertGreater(len(load_waypoints()),900)
    def test_oculi_dataset(self):
        from collections import Counter
        ps=load_oculi()
        self.assertEqual(Counter(p["name"] for p in ps),{"Anemoculus":66,"Geoculus":131,"Electroculus":181,"Dendroculus":271,"Hydroculus":271,"Pyroculus":271,"Lunoculus":271,"Cryoculus":230})
        self.assertEqual(len({p["id"] for p in ps+load_chests()}),len(ps)+3600)
        self.assertEqual(sum(len(layer_points(ps,k)) for k in layer_options(ps)),len(ps))
        self.assertTrue(all(map_for_layer(chest_layer(p))==p["map"] for p in ps))
        self.assertTrue(all((p["x"],p["y"])==official_to_world(p["east"],p["south"]) for p in ps))
    def test_shrine_dataset(self):
        from collections import Counter
        ps=load_shrines()
        self.assertEqual(Counter(p["region"] for p in ps),{"Mondstadt":10,"Liyue":10,"Inazuma":10,"Sumeru":10,"Fontaine":8,"Natlan":10,"Nod-Krai":7,"Snezhnaya":7})
        self.assertEqual(len({p["id"] for p in ps+load_chests()+load_oculi()}),len(ps)+3600+len(load_oculi()))
        self.assertEqual(len(layer_points(ps,"surface")),67)
        self.assertEqual(sum(len(layer_points(ps,k)) for k in layer_options(ps)),72)
        self.assertTrue(all((p["x"],p["y"])==official_to_world(p["east"],p["south"]) for p in ps))
        lookup={p["source_id"]:p for p in ps}
        self.assertEqual((lookup["323"]["east"],lookup["323"]["south"]),(551,943))
        self.assertEqual(chest_layer(lookup["50961"]),"2:90:78")
        self.assertEqual(lookup["50961"]["z_level"],3)
        self.assertEqual(chest_layer(lookup["106749"]),"1:239:356")
        self.store.mark("shrine:323","Collected")
        self.assertEqual(Store(self.temp.name).status("shrine:323"),"Collected")
    def test_depth_layers(self):
        ps=load_chests(); options=layer_options(ps)
        self.assertEqual(len(layer_points(ps,"surface")),2758)
        self.assertEqual(sum(len(layer_points(ps,k)) for k in options if k!="surface"),842)
        self.assertEqual(sum(len(layer_points(ps,k)) for k in options),len(ps))
        for p in ps:
            self.assertEqual((p["x"],p["y"]),official_to_world(p["east"],p["south"]))
        a=dict(id="a",x=0,y=0,depth=1,group=1,floor=1)
        b=dict(id="b",x=0,y=0,depth=1,group=1,floor=2)
        self.assertEqual(layer_points([a,b],chest_layer(a)),[a])
        self.store.mark(ps[0]["id"],"Collected")
        self.assertEqual(Store(self.temp.name).status(ps[0]["id"]),"Collected")
    def test_status_profiles(self):
        self.store.mark("12","Collected");self.assertEqual(Store(self.temp.name).status("12"),"Collected")
        self.store.switch("New");self.assertEqual(self.store.status("12"),"Unvisited")
        self.store.switch("Default");self.assertEqual(self.store.status("12"),"Collected")
    def test_nearest_route(self):
        ps=[dict(id="a",x=0,y=1),dict(id="b",x=4,y=0),dict(id="c",x=1,y=0)]
        self.store.mark("a","Collected")
        self.assertEqual([p["id"] for p in route(ps,(0,0),self.store)],["c","b"])
        self.store.mark("c","Uncertain")
        self.assertEqual(nearest(ps,(0,0),self.store)[0]["id"],"b")
    def test_ranking(self):
        qs=[dict(id="1",reward=60,minutes=10,status="Available"),
            dict(id="2",reward=100,minutes=30,status="Available"),
            dict(id="3",reward=200,minutes=1,status="Available",requires=["1"])]
        self.assertEqual([q["id"] for q,s in rank_quests(qs)],["1","2"])
        qs[0]["status"]="Completed"
        self.assertEqual(rank_quests(qs)[0][0]["id"],"3")
    def test_motion(self):
        n=72;r=random.Random(42);a=[r.randrange(256) for _ in range(n*n)]
        dx=3;dy=-2
        b=[a[(y-dy)*n+x-dx] if 0<=x-dx<n and 0<=y-dy<n else 0 for y in range(n) for x in range(n)]
        m=motion(a,b)
        self.assertEqual(m[:2],(dx,dy));self.assertGreater(m[2],0.99)
        self.assertIsNone(motion([10]*(n*n),[10]*(n*n)))
if __name__=="__main__":unittest.main(verbosity=2)
