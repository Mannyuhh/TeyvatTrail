"""Teyvat Trail, a local Windows companion. No game process access or input automation."""
import csv
import json
import math
import os
import subprocess
import tempfile
import traceback
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from pathlib import Path
import webbrowser
import engine
from engine import *
import windows
from cv_tracker import Tracker, world_position, world_to_screen_delta
from map_vision import MapVision, visible_chests, map_void_mask, map_marker_area, SurfaceAvailability
from edge_guide import EdgeGuide, map_player_position, HEADING_UNSET
from minimap_vision import MinimapVision
from trail_motion import TrailMotion
from map_surface import MapSurface

from visuals import BG,PANEL,CARD,LINE,TEXT,MUTED,ACCENT,JADE,GREEN,DARK_GREEN,HIGHLIGHT,COLLECTED,switch_image,slider_image,mix,target_pulse
TRANSPARENT="#010203"
def bind_var(w, callback): w.trace_add("write", lambda *_:callback())

class Trail:
    def __init__(self, root):
        self.root=root
        self.store=Store(Path(os.environ.get("TEYVAT_TRAIL_USER_DIR", str(ROOT/"user"))))
        self.s=self.store.settings
        self.chests=load_chests();self.oculi=load_oculi();self.shrines=load_shrines()
        self.layers=layer_options(self.chests+self.oculi+self.shrines);self.s["map_layer"]=self.s.get("map_layer","surface") if self.s.get("map_layer","surface") in self.layers else "surface"
        self.waypoints=load_waypoints()
        self.map_vision=MapVision(self.waypoints,self.store.directory);self.full_map=False;self.map_items={};self.map_cores={};self.map_core_colors={};self.map_hit_points={};self.map_clicks=windows.MapClicks();self.map_surface=MapSurface(self.map_clicks.native_mouse);self.map_draw_rect=None;self.map_press=None;self.map_right_press=None;self.chest_popup=None;self.popup_key=None;self.popup_hwnd=None;self.popup_origin=None;self.popup_game=None;self.map_logo=None;self.overlay_mode=None;self.next_minimap_scan=0;self.next_map_probe=0;self.probe_frame=None;self.probe_rect=None;self.probe_map=False
        self.map_vision.set_map(map_for_layer(self.s["map_layer"]))
        self.surface_availability=SurfaceAvailability();self.next_surface_observation=0
        self.edge_guide=EdgeGuide();self.map_anchor=None;self.map_anchor_candidate=None;self.map_anchor_hits=0;self.next_map_anchor=0;self.next_hud_draw=0
        self.trail_motion=TrailMotion();self.hud_items={}
        self.logo_images={n:tk.PhotoImage(file=str(ROOT/"data"/f"logo-{n}.png")) for n in (24,32,40,48,64,128,256)}
        self.root.iconphoto(True,self.logo_images[64])
        self.pos=None
        self.previous=None
        self.last_rect=None
        self.confidence=0
        self.status="Waiting for the in-game minimap"
        self.target=None;self.manual_target=False
        self.scan_at=0
        self.reacquire_at=0
        self.capture_anchor=False
        self.cv=Tracker(self.store.directory);self.mini=MinimapVision();self.mini.warmup();self.mini_fix=False;self.mini_scale=None;self.mini_angle=0;self.mini_render_ratio=None;self.mini_render_center=None;self.hud_visible=False
        self.cv_candidate=None
        self.cv_fix=False
        self.cv_seen=0
        self.menu_open=False;self.editing=False;self.menu_rect=None;self.game_hwnd=None
        self.menu_since=0;self.modal_windows=[];self.panel_drag=None
        self.root.bind('<Destroy>',lambda e:(self.map_surface.close(),self.map_clicks.close(),self.cv.stop(),self.mini.close(),self.map_vision.close(),self.edge_guide.close()) if e.widget==self.root else None)
        self.hotkeys=windows.Hotkeys()
        self.root.title("Teyvat Trail  |  Exploration companion")
        self.root.withdraw();self.root.overrideredirect(True);self.root.attributes("-topmost",True)
        self.root.geometry("1120x740")
        self.root.configure(bg=BG)
        self.root.protocol("WM_DELETE_WINDOW",self.hide)
        self.style()
        self.build_menu()
        self.dim=tk.Toplevel(root);self.dim.withdraw();self.dim.overrideredirect(True)
        self.dim.configure(bg="#05080b");self.dim.attributes("-alpha",float(self.s['menu_dim']))
        self.dim.attributes("-topmost",True)
        self.dim.bind("<Button-1>",lambda _:self.hide() if not self.editing else None)
        self.root.bind("<Escape>",lambda _:self.hide())
        self.dim.bind("<Escape>",lambda _:self.hide())
        self.editor=None
        self.overlay=tk.Toplevel(root)
        self.overlay.overrideredirect(True)
        self.overlay.attributes("-topmost",True)
        self.overlay.attributes("-transparentcolor",TRANSPARENT)
        self.overlay.configure(bg=TRANSPARENT)
        self.canvas=tk.Canvas(self.overlay,bg=TRANSPARENT,highlightthickness=0)
        self.canvas.pack(fill="both",expand=True)
        self.overlay.update_idletasks()
        self.exclusion=windows.overlay_style(self.overlay)
        self.overlay_mouse=windows.OverlayMouse(self.overlay,self.canvas,self.map_clicks.native_mouse)
        self.map_clicks.native_available=bool(self.overlay_mouse.handles)
        self.map_surface.hide();self.overlay.withdraw()
        self.refresh()
        self.root.after(14 if self.full_map and not self.menu_open else 110,self.tick)

    def style(self):
        st=ttk.Style(self.root); st.theme_use("clam")
        st.configure(".",background=BG,foreground=TEXT,font=("Segoe UI",10),fieldbackground=PANEL,bordercolor=LINE)
        st.configure("TFrame",background=BG)
        st.configure("Card.TFrame",background=CARD)
        st.configure("Card.TLabel",background=CARD,foreground=TEXT)
        st.configure("CardMuted.TLabel",background=CARD,foreground=MUTED,font=("Segoe UI",9))
        st.configure("CardTitle.TLabel",background=CARD,foreground=ACCENT,font=("Segoe UI Semibold",12))
        st.configure("Section.TLabel",background=BG,foreground=ACCENT,font=("Segoe UI Semibold",12))
        st.configure("Status.TLabel",background=PANEL,foreground=JADE,font=("Segoe UI",10),padding=(12,7))
        st.configure("Small.TLabel",background=BG,foreground=MUTED,font=("Segoe UI",9))
        st.configure("Card.Horizontal.TScale",background=ACCENT,troughcolor="#192637",bordercolor=CARD,lightcolor=CARD,darkcolor=CARD,sliderlength=18,sliderthickness=18)
        self.slider_thumb=slider_image(self.root)
        st.element_create("Trail.slider","image",self.slider_thumb,sticky="")
        st.layout("Card.Horizontal.TScale",[("Horizontal.Scale.trough",{"sticky":"we","children":[("Trail.slider",{"side":"left","sticky":""})]})])
        st.configure("TEntry",fieldbackground="#192637",bordercolor=LINE,lightcolor=LINE,darkcolor=LINE,padding=7)
        st.configure("TCombobox",fieldbackground="#192637",background=PANEL,arrowcolor=ACCENT,bordercolor=LINE,lightcolor=LINE,darkcolor=LINE,padding=5)
        st.map("TCombobox",fieldbackground=[("readonly","#192637")],foreground=[("readonly",TEXT)],selectbackground=[("readonly","#192637")],selectforeground=[("readonly",TEXT)])
        self.root.option_add("*TCombobox*Listbox.background",PANEL)
        self.root.option_add("*TCombobox*Listbox.foreground",TEXT)
        self.root.option_add("*TCombobox*Listbox.selectBackground",LINE)
        self.switch_images=[switch_image(self.root,False),switch_image(self.root,True)]
        st.element_create("TrailSwitch","image",self.switch_images[0],("selected",self.switch_images[1]),padding=0,sticky="")
        st.layout("Switch.TCheckbutton",[("Checkbutton.padding",{"sticky":"nswe","children":[("TrailSwitch",{"side":"left","sticky":""}),("Checkbutton.label",{"side":"left","sticky":"w"})]})])
        st.configure("Switch.TCheckbutton",background=CARD,foreground=TEXT,padding=(0,4),font=("Segoe UI",10))
        st.map("Switch.TCheckbutton",foreground=[("active",JADE)],background=[("active",CARD)])
        st.configure("TLabel",background=BG,foreground=TEXT)
        st.configure("Muted.TLabel",foreground=MUTED)
        st.configure("Title.TLabel",font=("Segoe UI",25,"bold"),foreground=TEXT)
        st.configure("Accent.TLabel",font=("Segoe UI",12,"bold"),foreground=ACCENT)
        st.configure("TButton",background=PANEL,foreground=TEXT,padding=(12,8),borderwidth=0,relief="flat",font=("Segoe UI Semibold",10))
        st.map("TButton",background=[("active",LINE)])
        st.configure("Primary.TButton",background=ACCENT,foreground="#293243",padding=(14,9),font=("Segoe UI",10,"bold"))
        st.map("Primary.TButton",background=[("active","#f8e7bd")])
        st.configure("TCheckbutton",background=BG,foreground=TEXT,indicatorbackground=PANEL,indicatorforeground=ACCENT,indicatormargin=(0,0,8,0))
        st.configure("Horizontal.TScale",background=ACCENT,troughcolor=PANEL,bordercolor=BG,lightcolor=ACCENT,darkcolor=ACCENT,sliderlength=15,sliderthickness=15)
        st.configure("TNotebook",background=BG,borderwidth=0,bordercolor=BG,lightcolor=BG,darkcolor=BG,tabmargins=(0,0,0,0))
        self.tab_images=[]
        for color in (BG,CARD,PANEL):
            im=tk.PhotoImage(master=self.root,width=16,height=16);im.put(color,to=(0,0,16,16));self.tab_images.append(im)
        st.element_create("Trail.tab","image",self.tab_images[0],("selected",self.tab_images[1]),("active",self.tab_images[2]),border=1,sticky="nsew")
        st.layout("TNotebook.Tab",[("Trail.tab",{"sticky":"nsew","children":[("Notebook.padding",{"sticky":"nsew","children":[("Notebook.label",{"sticky":""})]})]})])
        st.configure("TNotebook.Tab",background=BG,foreground=MUTED,padding=(22,11),font=("Segoe UI Semibold",10),borderwidth=0,bordercolor=BG,lightcolor=BG,darkcolor=BG)
        st.map("TNotebook.Tab",background=[("selected",CARD),("active",PANEL)],foreground=[("selected",ACCENT),("active",TEXT)])
        st.configure("Treeview",background=PANEL,fieldbackground=PANEL,foreground=TEXT,rowheight=31,borderwidth=0,bordercolor=LINE,lightcolor=LINE,darkcolor=LINE)
        st.configure("Treeview.Heading",background=CARD,foreground=ACCENT,font=("Segoe UI Semibold",10),borderwidth=1,bordercolor=LINE,lightcolor=LINE,darkcolor=LINE,relief="flat")
        st.map("Treeview",background=[("selected","#47636e")])

    def btn(self,parent,text,fn,side="left"):
        b=ttk.Button(parent,text=text,command=fn);b.pack(side=side,padx=(0,8),pady=3);return b
    def label(self,parent,text,style=None):
        w=ttk.Label(parent,text=text,style=style or "TLabel");w.pack(anchor="w",pady=3);return w
    def build_menu(self):
        self.root.configure(highlightbackground=LINE,highlightthickness=1)
        top=ttk.Frame(self.root,padding=(24,16,24,10));top.pack(fill="x")
        logo=ttk.Label(top,image=self.logo_images[64]);logo.pack(side="left",padx=(0,13))
        brand=ttk.Frame(top);brand.pack(side="left")
        title=ttk.Label(brand,text="Teyvat Trail",style="Title.TLabel");title.pack(anchor="w")
        subtitle=ttk.Label(brand,text="Exploration companion",style="Small.TLabel");subtitle.pack(anchor="w")
        drag=ttk.Label(top,text="Drag to move",style="Small.TLabel",cursor="fleur");drag.pack(side="left",padx=22)
        for widget in (top,title,subtitle,brand,drag,logo):
            widget.bind("<ButtonPress-1>",self.start_panel_drag)
            widget.bind("<B1-Motion>",self.move_panel_drag)
            widget.bind("<ButtonRelease-1>",self.end_panel_drag)
        ttk.Button(top,text="Resume game  •  Alt+0",style="Primary.TButton",command=self.hide).pack(side="right")
        self.btn(top,"Exit tracker",self.root.destroy,"right")
        status=ttk.Frame(self.root,padding=(24,0));status.pack(fill="x")
        self.note=ttk.Label(status,style="Status.TLabel",anchor="w");self.note.pack(side="left",fill="x",expand=True)
        self.completion=ttk.Label(status,style="Status.TLabel",anchor="e");self.completion.pack(side="right")
        footer=ttk.Frame(self.root,padding=(24,5,24,12));footer.pack(side="bottom",fill="x")
        for key,action in [("Alt+0 / Esc","Close"),("Alt+1","Collected"),("Alt+2","Missing"),("Alt+3","Toggle HUD"),("Alt+4","Anchor"),("Alt+5","Scan quests")]:
            ttk.Label(footer,text=key,style="Small.TLabel",foreground=ACCENT).pack(side="left",padx=(0,4))
            ttk.Label(footer,text=action,style="Small.TLabel").pack(side="left",padx=(0,18))
        self.tabs=ttk.Notebook(self.root);self.tabs.pack(fill="both",expand=True,padx=24,pady=(12,4))
        self.settings=ttk.Frame(self.tabs,padding=(8,10,8,8));self.tabs.add(self.settings,text="Overlay")
        self.nav=ttk.Frame(self.tabs,padding=14);self.tabs.add(self.nav,text="Exploration")
        self.quest=ttk.Frame(self.tabs,padding=14);self.tabs.add(self.quest,text="Quest planner")
        self.guide=ttk.Frame(self.tabs,padding=14);self.tabs.add(self.guide,text="Data & guides")
        self.build_nav(); self.build_quests(); self.build_settings(); self.build_guides()

    def build_nav(self):
        tools=ttk.Frame(self.nav);tools.pack(fill="x")
        self.btn(tools,"Anchor at waypoint",self.anchor_dialog)
        self.btn(tools,"Manual world position",self.manual_anchor)
        self.btn(tools,"Import markers",self.import_markers)
        self.btn(tools,"Export progress",self.export)
        self.nav_summary=self.label(self.nav,"", "Accent.TLabel")
        ttk.Label(self.nav,text="Scroll to zoom  •  Drag to pan  •  The trail shows direction, not a terrain-safe path.",style="Small.TLabel").pack(side="bottom",anchor="w",pady=(8,0))
        body=ttk.Frame(self.nav);body.pack(fill="both",expand=True)
        body.columnconfigure(0,weight=1);body.columnconfigure(1,weight=0);body.rowconfigure(0,weight=1)
        self.map=tk.Canvas(body,bg="#1a283a",highlightthickness=1,highlightbackground=LINE,width=480,height=260);self.map.grid(row=0,column=0,sticky="nsew")
        self.map.bind("<Configure>",lambda _:self.draw_map())
        self.map.bind("<MouseWheel>",self.zoom_map)
        self.map.bind("<Button-1>",self.click_map)
        self.map.bind("<B1-Motion>",self.pan_map)
        self.map.bind("<ButtonRelease-1>",lambda _:setattr(self,"drag_last",None))
        self.map_zoom=1.0;self.map_center=None; self.drag_last=None
        right=ttk.Frame(body,padding=(12,0,0,0));right.grid(row=0,column=1,sticky="nsew")
        self.label(right,"Next objectives", "Accent.TLabel")
        actions=ttk.Frame(right);actions.pack(side="bottom",fill="x")
        r=ttk.Frame(actions);r.pack(fill="x")
        ttk.Button(r,text="Collected",style="Primary.TButton",command=lambda:self.mark_target("Collected")).pack(side="left",fill="x",expand=True,padx=(0,4),pady=3)
        ttk.Button(r,text="Missing",command=lambda:self.mark_target("Already collected")).pack(side="left",fill="x",expand=True,pady=3)
        r=ttk.Frame(actions);r.pack(fill="x")
        for label,fn in [("Locked",lambda:self.mark_target("Locked")),("Uncertain",lambda:self.mark_target("Uncertain")),("Undo",self.undo)]:
            ttk.Button(r,text=label,command=fn).pack(side="left",fill="x",expand=True,padx=(0,3),pady=3)
        self.target_label=ttk.Label(right,text="Select a marker",style="Muted.TLabel",wraplength=300);self.target_label.pack(side="bottom",anchor="w",pady=5)
        self.route_list=ttk.Treeview(right,columns=("name","dist","status"),show="headings",height=5)
        for key,title,width in [("name","Marker",140),("dist","Distance",70),("status","Status",100)]:
            self.route_list.heading(key,text=title);self.route_list.column(key,width=width,stretch=False)
        self.route_list.pack(fill="both",expand=True)
        self.route_list.bind("<<TreeviewSelect>>",self.select_target)

    def build_quests(self):
        row=ttk.Frame(self.quest);row.pack(fill="x")
        self.btn(row,"Add quest",self.add_quest)
        self.btn(row,"Import quest CSV",self.import_quests)
        self.btn(row,"Edit selected",self.edit_quest)
        self.btn(row,"Scan game (Alt+5)",lambda:self.prepare_scan())
        self.btn(row,"Complete selected",lambda:self.quest_state("Completed"))
        self.qmode=tk.StringVar(value=self.s["mode"])
        ttk.Combobox(row,values=["Primogems","Completion"],state="readonly",textvariable=self.qmode,width=14).pack(side="right")
        bind_var(self.qmode,self.change_mode)
        self.qsummary=self.label(self.quest,"","Accent.TLabel")
        self.qtable=ttk.Treeview(self.quest,columns=("name","reward","time","rate","state"),show="headings")
        for k,t,w in [("name","Quest",330),("reward","Primos",80),("time","Minutes",80),("rate","Primos/hr",100),("state","Status",140)]:
            self.qtable.heading(k,text=t);self.qtable.column(k,width=w)
        self.qtable.pack(fill="both",expand=True)
        self.qtable.bind("<Double-1>",lambda _:self.edit_quest())
        self.quest_empty=tk.Label(self.qtable,text="No quests added yet.\nAdd a quest, import a list, or scan your game.",font=("Segoe UI",11),fg=MUTED,bg=PANEL,justify="center",padx=10,pady=10)
        self.label(self.quest,"Unknown rewards/time are left blank. Imported prerequisites must be completed before a quest is ranked.","Muted.TLabel")

    def build_settings(self):
        self.check_vars={}
        header=ttk.Frame(self.settings);header.pack(fill="x",pady=(0,12))
        intro=ttk.Frame(header);intro.pack(side="left",fill="x",expand=True)
        ttk.Label(intro,text="Overlay settings",style="Section.TLabel").pack(anchor="w",pady=3)
        ttk.Button(header,text="Edit HUD layout",style="Primary.TButton",command=self.layout_editor).pack(side="right")
        cols=ttk.Frame(self.settings);cols.pack(fill="both",expand=True)
        for i in range(3):cols.columnconfigure(i,weight=1,uniform="settings")
        cols.rowconfigure(0,weight=1)
        def card(i,title,subtitle):
            outer=tk.Frame(cols,bg=LINE,padx=1,pady=1);outer.grid(row=0,column=i,sticky="nsew",padx=(0,10) if i<2 else (0,0))
            body=ttk.Frame(outer,padding=(14,12),style="Card.TFrame");body.pack(fill="both",expand=True)
            ttk.Label(body,text=title,style="CardTitle.TLabel").pack(anchor="w")
            ttk.Label(body,text=subtitle,style="CardMuted.TLabel").pack(anchor="w",pady=(3,10))
            return body
        def group(parent,text):
            ttk.Label(parent,text=text,style="CardTitle.TLabel").pack(anchor="w",pady=(8,3))
        def switch(parent,key,label):
            var=tk.BooleanVar(value=self.s[key]);self.check_vars[key]=var
            ttk.Checkbutton(parent,text="  "+label,variable=var,style="Switch.TCheckbutton",command=lambda k=key,v=var:self.set_setting(k,v.get())).pack(anchor="w",fill="x")
        def action(parent,title,fn):
            return ttk.Button(parent,text=title,command=fn)
        hud=card(0,"Minimap & navigation","Live collectible guidance")
        for key,label in [("overlay","Enable overlay"),("line","Trail to nearest target"),("markers","Nearby chest dots"),("edge_chests","Three directional glows"),("watermark","Overlay active icon"),("cv_auto","Automatic minimap GPS")]:switch(hud,key,label)
        group(hud,"Guide to")
        self.guide_mode_var=tk.StringVar(value=self.s["guide_mode"])
        guide_mode=ttk.Combobox(hud,textvariable=self.guide_mode_var,values=("Chests","Shrines","Chests & shrines"),state="readonly",width=22)
        guide_mode.pack(fill="x",pady=(0,2));guide_mode.bind("<<ComboboxSelected>>",self.change_guide_mode)
        group(hud,"Direction controls")
        for key,label in [("flip_x","Invert horizontal"),("flip_y","Invert vertical")]:switch(hud,key,label)
        action(hud,"Restart GPS",self.reset_cv).pack(fill="x",pady=(12,0))
        mp=card(1,"World map","Explore at your own pace")
        for key,label in [("world_map_chests","Chest markers"),("world_map_oculi","Oculus markers"),("world_map_shrines","Shrine markers"),("show_found","Show collected markers")]:switch(mp,key,label)
        filters=ttk.Frame(mp,style="Card.TFrame");filters.pack(fill="x",pady=(6,0))
        action(filters,"Oculus types",self.oculus_filters).pack(side="left",fill="x",expand=True,padx=(0,3))
        action(filters,"Shrine regions",self.shrine_filters).pack(side="left",fill="x",expand=True)
        group(mp,"Map floor")
        self.layer_var=tk.StringVar(value=self.layers[self.s["map_layer"]])
        self.layer_box=ttk.Combobox(mp,textvariable=self.layer_var,values=list(self.layers.values()),state="readonly",width=22)
        self.layer_box.pack(fill="x",pady=(3,5));self.layer_box.bind("<<ComboboxSelected>>",self.change_layer)
        ttk.Label(mp,text="Match the floor displayed in game.",style="CardMuted.TLabel",wraplength=260).pack(anchor="w")
        group(mp,"Marker legend")
        for col,label in [(GREEN,"Available chest"),(COLLECTED,"Collected marker"),("#a9e9ff","Oculus (element color)"),(SHRINE_COLOR,"Shrine of Depths")]:
            row=ttk.Frame(mp,style="Card.TFrame");row.pack(fill="x",pady=2)
            icon=tk.Canvas(row,width=20,height=17,bg=CARD,highlightthickness=0);icon.pack(side="left",padx=(0,5))
            if label.startswith("Oculus"):icon.create_polygon(10,2,16,8,10,14,4,8,fill=col,outline="#192637")
            elif label.startswith("Shrine"):icon.create_polygon(10,1,16,7,16,14,4,14,4,7,fill=col,outline="#192637")
            else:icon.create_oval(4,2,16,14,fill=col,outline="#192637",stipple="gray50" if col==COLLECTED else "")
            ttk.Label(row,text=label,style="CardMuted.TLabel").pack(side="left")
        options=card(2,"Personalize","Appearance and preferences")
        self.slider(options,"Background dimming","menu_dim",.2,.85,lambda v:f"{v:.0%}",card=True)
        self.slider(options,"Manual marker scale","units_per_pixel",.2,3.0,lambda v:f"{v:.2f}",card=True)
        self.slider(options,"Confirmation radius","near",5,80,lambda v:f"{v:.0f} m",card=True)
        action(options,"Reset HUD positions",self.reset_layout).pack(fill="x",pady=(5,0))
        group(options,"Progress profile")
        pr=ttk.Frame(options,style="Card.TFrame");pr.pack(fill="x",pady=3)
        self.profile=tk.StringVar(value=self.s["profile"]);ttk.Entry(pr,textvariable=self.profile,width=12).pack(side="left",fill="x",expand=True,padx=(0,6))
        action(pr,"Switch",self.switch_profile).pack(side="right")
        self.hotkey_info=ttk.Label(options,text="Hotkeys active when registered.",style="CardMuted.TLabel",wraplength=250);self.hotkey_info.pack(anchor="w",pady=(12,0))

    def slider(self,parent,label,key,low,high,fmt,card=False):
        row=ttk.Frame(parent,style="Card.TFrame" if card else "TFrame");row.pack(fill="x",pady=(8,0))
        ttk.Label(row,text=label,style="Card.TLabel" if card else "TLabel").pack(side="left")
        value=tk.StringVar(value=fmt(float(self.s[key])));ttk.Label(row,textvariable=value,style="CardMuted.TLabel" if card else "Muted.TLabel").pack(side="right")
        var=tk.DoubleVar(value=float(self.s[key]))
        def change(raw):
            v=float(raw);self.s[key]=v;value.set(fmt(v))
            if key=="menu_dim" and hasattr(self,"dim"):self.dim.attributes("-alpha",v)
        slide=ttk.Scale(parent,from_=low,to=high,variable=var,command=change,style="Card.Horizontal.TScale" if card else "Horizontal.TScale");slide.pack(fill="x",pady=(4,10))
        slide.bind("<ButtonRelease-1>",lambda _:self.store.save());slide.bind("<KeyRelease>",lambda _:self.store.save())

    def build_guides(self):
        self.label(self.guide,"Integrated datasets","Accent.TLabel")
        self.label(self.guide,f"{len(self.chests):,} chests  •  {len(self.oculi):,} oculi  •  {len(self.shrines)} shrines  •  {len(self.waypoints):,} teleport entries")
        self.label(self.guide,"Select the same map floor as the game. Some puzzle rewards are not included.","Muted.TLabel")
        grid=ttk.Frame(self.guide);grid.pack(fill="both",expand=True,pady=12)
        for col in range(2):grid.columnconfigure(col,weight=1,uniform="guide")
        for row in range(3):grid.rowconfigure(row,weight=1)
        for i,(title,detail,url) in enumerate([
                ("Official interactive map","Explore chest and collectible locations.","https://act.hoyolab.com/ys/app/interactive-map/index.html?lang=en-us"),
                ("Teyvat GPS","Independent live exploration tracker.","https://www.teyvatgps.com/map"),
                ("Genshin Map Overlay","Independent open-source overlay.","https://github.com/FlavioForci/GenshinMapOverlay"),
                ("TH.GL quest database","Browse quest requirements and rewards.","https://genshinimpact.th.gl/db/quests"),
                ("StarDB achievement tracker","Organize achievements and completion.","https://stardb.gg/en/genshin/achievement-tracker"),
                ("HoYoLAB account overview","View your official account progress.","https://www.hoyolab.com/")]):
            outer=tk.Frame(grid,bg=LINE,padx=1,pady=1);outer.grid(row=i//2,column=i%2,sticky="nsew",padx=(0,8) if i%2==0 else (0,0),pady=(0,8))
            card=ttk.Frame(outer,style="Card.TFrame",padding=(14,10));card.pack(fill="both",expand=True)
            ttk.Label(card,text=title,style="CardTitle.TLabel").pack(anchor="w")
            ttk.Label(card,text=detail,style="CardMuted.TLabel").pack(anchor="w",pady=(2,4))
            ttk.Button(card,text="Open",command=lambda u=url:webbrowser.open(u)).pack(anchor="w")
        ttk.Label(self.guide,text="Screen-only tracker. Sources and license details are in README.md.",style="Small.TLabel").pack(anchor="w")

    def oculus_filters(self):
        win=self.modal("Oculus types",410,470)
        settings=self.s.get("oculus_types",list(OCULUS_COLORS))
        values={}
        for name,color in OCULUS_COLORS.items():
            row=ttk.Frame(win,padding=(16,5));row.pack(fill="x")
            tk.Label(row,text="◆",fg=color,bg=BG,font=("Segoe UI",15)).pack(side="left",padx=(0,8))
            v=tk.BooleanVar(value=name in settings);values[name]=v
            ttk.Checkbutton(row,text=f"{name} ({sum(p['name']==name for p in self.oculi)})",variable=v).pack(side="left")
        def save():
            self.s["oculus_types"]=[name for name,v in values.items() if v.get()]
            self.store.save();win.destroy();self.refresh()
        self.btn(win,"Apply filters",save)

    def shrine_filters(self):
        win=self.modal("Shrine regions",410,490)
        values={}
        for region in SHRINE_REGIONS:
            row=ttk.Frame(win,padding=(16,5));row.pack(fill="x")
            v=tk.BooleanVar(value=region in self.s["shrine_regions"]);values[region]=v
            ttk.Checkbutton(row,text=f"{region} ({sum(p['region']==region for p in self.shrines)})",variable=v).pack(side="left")
        def save():
            self.s["shrine_regions"]=[r for r,v in values.items() if v.get()]
            self.target=None;self.manual_target=False
            self.store.save();win.destroy();self.refresh()
        self.btn(win,"Apply filters",save)
    def change_guide_mode(self,event=None):
        self.target=None;self.manual_target=False;self.set_setting("guide_mode",self.guide_mode_var.get())
    def points(self): return self.chests+self.oculi+self.shrines+self.store.profile["custom"]
    def map_points(self):
        types=self.s.get("oculus_types",list(OCULUS_COLORS))
        return [p for p in layer_points(self.points(),self.s.get("map_layer","surface"))
                if (p.get("category")=="Chest" and self.s["world_map_chests"]) or
                   (p.get("category")=="Oculus" and self.s["world_map_oculi"] and p["name"] in types) or
                   (p.get("category")=="Shrine" and self.s["world_map_shrines"] and p["region"] in self.s["shrine_regions"])]
    def navigation_points(self):
        mode=self.s["guide_mode"]
        points=(self.chests+self.store.profile["custom"]) if mode!="Shrines" else []
        if mode!="Chests":
            points=points+[p for p in self.shrines if p["region"] in self.s["shrine_regions"]]
        return self.surface_availability.eligible(layer_points(points,"surface"))
    def change_layer(self,event=None):
        selected=next((k for k,v in self.layers.items() if v==self.layer_var.get()),"surface")
        if selected==self.s.get("map_layer"):return
        self.dismiss_chest_popup();self.s["map_layer"]=selected;self.map_vision.set_map(map_for_layer(selected));self.map_vision.reset();self.target=None;self.map_center=None
        self.store.save();self.status="Map layer: "+self.layers[selected];self.refresh()
    def open_menu(self,rect=None):
        # A real game window is required for the hotkey; self-tests can provide a rect.
        game=windows.game_rect()
        if rect is None:rect=game
        if not rect:return False
        if game:self.game_hwnd=windows.user.GetForegroundWindow()
        self.disable_map_clicks();self.edge_guide.hide();self.menu_open=True;self.menu_rect=rect;self.menu_since=time.monotonic()
        if self.mini_fix:self.pos=None;self.confidence=0;self.target=None
        self.overlay.withdraw();self.cv.stop();self.mini.reset();self.mini_fix=False;self.hud_visible=False;self.previous=None;self.cv_candidate=None;self.cv_seen=0
        self.dim.geometry(self.geo(rect));self.dim.deiconify();self.dim.update_idletasks();windows.panel_style(self.dim)
        self.position_menu();self.root.deiconify();self.root.update_idletasks();windows.panel_style(self.root)
        self.root.lift(self.dim);self.root.focus_force();self.refresh()
        return True

    @staticmethod
    def geo(rect):
        x,y,w,h=rect;return f"{int(w)}x{int(h)}{int(x):+d}{int(y):+d}"

    def position_menu(self):
        x,y,w,h=self.menu_rect;pw=min(1120,w-36);ph=min(740,h-36)
        ttk.Style(self.root).configure("Switch.TCheckbutton",padding=(0,1 if ph<710 else 2))
        f=h/1080; saved=self.s.get("menu_position")
        if saved:
            px,py=x+saved[0]*f,y+saved[1]*f
        else:px,py=x+(w-pw)/2,y+(h-ph)/2
        px=max(x,min(x+w-pw,px));py=max(y,min(y+h-ph,py))
        self.root.geometry(self.geo((px,py,pw,ph)))

    def start_panel_drag(self,e):
        if self.menu_open:self.panel_drag=(e.x_root,e.y_root,self.root.winfo_x(),self.root.winfo_y())

    def move_panel_drag(self,e):
        if not self.panel_drag or not self.menu_rect:return
        sx,sy,px,py=self.panel_drag;x,y,w,h=self.menu_rect;pw=self.root.winfo_width();ph=self.root.winfo_height()
        px=max(x,min(x+w-pw,px+e.x_root-sx));py=max(y,min(y+h-ph,py+e.y_root-sy))
        self.root.geometry(self.geo((px,py,pw,ph)))

    def end_panel_drag(self,e=None):
        if self.panel_drag and self.menu_rect:
            self.root.update_idletasks(); x,y,w,h=self.menu_rect;f=h/1080
            self.s["menu_position"]=[(self.root.winfo_x()-x)/f,(self.root.winfo_y()-y)/f];self.store.save()
        self.panel_drag=None

    def hide(self,restore_focus=True):
        was_open=self.menu_open
        if self.editing:self.finish_layout(True,return_menu=False)
        for win in list(self.modal_windows):
            if win.winfo_exists():win.destroy()
        self.modal_windows.clear()
        self.menu_open=False;self.probe_frame=None;self.next_map_probe=0;self.root.withdraw();self.dim.withdraw();self.store.save()
        if self.cv_fix or self.mini_fix:self.pos=None;self.cv_fix=False;self.mini_fix=False;self.confidence=0;self.target=None
        self.previous=None
        if was_open and restore_focus:windows.return_game_focus(self.game_hwnd)

    def toggle(self):
        if self.menu_open:self.hide()
        else:self.open_menu()

    def set_setting(self,k,v):
        if k=="cv_auto" and not v:
            self.cv.stop();self.mini.reset();self.mini_fix=False;self.cv_fix=False;self.cv_candidate=None;self.pos=None;self.previous=None;self.confidence=0
        self.s[k]=v
        if k in self.check_vars:self.check_vars[k].set(bool(v))
        self.store.save();self.refresh()
    def reset_cv(self):
        self.cv.stop();self.mini.reset();self.mini_fix=False;self.cv_candidate=None;self.cv_seen=0;self.cv_fix=False;self.manual_target=False
        self.pos=None;self.previous=None;self.confidence=0;self.target=None
        self.status="GPS restarted; return to the open world.";self.refresh()
    def reset_layout(self):
        self.s["minimap"]=list(DEFAULTS["minimap"]);self.s["watermark_pos"]=None
        self.previous=None;self.store.save();self.status="HUD positions reset";self.refresh()

    def layout_editor(self):
        if not self.menu_open or self.editing:return
        self.editing=True;self.layout_saved=(list(self.s["minimap"]),self.s["watermark_pos"])
        self.layout_draft={"minimap":list(self.s["minimap"]),"watermark_pos":self.s["watermark_pos"] and list(self.s["watermark_pos"])}
        self.layout_drag=None;self.root.withdraw()
        win=tk.Toplevel(self.root);win.withdraw();win.overrideredirect(True);win.attributes("-topmost",True)
        win.attributes("-transparentcolor",TRANSPARENT);win.configure(bg=TRANSPARENT)
        win.geometry(self.geo(self.menu_rect));self.editor=win
        self.edit_canvas=tk.Canvas(win,bg=TRANSPARENT,highlightthickness=0);self.edit_canvas.pack(fill="both",expand=True)
        self.edit_canvas.bind("<ButtonPress-1>",self.layout_down)
        self.edit_canvas.bind("<B1-Motion>",self.layout_move)
        self.edit_canvas.bind("<ButtonRelease-1>",self.layout_up)
        win.bind("<Escape>",lambda _:self.finish_layout(False))
        toolbar=ttk.Frame(self.edit_canvas,padding=(14,8));self.editor_toolbar=toolbar
        ttk.Label(toolbar,text="EDIT HUD  |  Drag widgets or resize minimap",style="Accent.TLabel").pack(side="left",padx=(0,18))
        self.btn(toolbar,"Reset",self.reset_draft);self.btn(toolbar,"Cancel",lambda:self.finish_layout(False))
        ttk.Button(toolbar,text="Done",style="Primary.TButton",command=lambda:self.finish_layout(True)).pack(side="left")
        win.deiconify();win.update_idletasks();windows.panel_style(win);win.lift(self.dim);win.focus_force()
        self.draw_layout()

    def reset_draft(self):
        self.layout_draft={"minimap":list(DEFAULTS["minimap"]),"watermark_pos":None};self.draw_layout()

    def draw_layout(self):
        c=self.edit_canvas;c.delete("widget");c.delete("toolbar");_,_,w,h=self.menu_rect;f=h/1080
        mm=self.layout_draft['minimap'];a,b,mw,mh=[v*f for v in mm];px,py=[v*f for v in self.watermark_position(self.layout_draft)]
        c.create_oval(a,b,a+mw,b+mh,outline=ACCENT,width=3,tags=("widget","minimap"))
        # Filled handle remains draggable without obscuring the reference minimap.
        c.create_rectangle(a+mw*.13,b+mh*.38,a+mw*.87,b+mh*.62,fill=PANEL,outline=ACCENT,tags=("widget","minimap"))
        c.create_text(a+mw/2,b+mh/2,text="↔  MINIMAP",fill=TEXT,font=("Segoe UI",12,"bold"),tags=("widget","minimap"))
        c.create_rectangle(a+mw-10,b+mh-10,a+mw+10,b+mh+10,outline=TEXT,fill=ACCENT,tags=("widget","resize"))
        c.create_image(px,py,image=self.logo_for(28*f),anchor="nw",tags=("widget","watermark_pos"))
        c.create_rectangle(px-2,py-2,px+30*f,py+30*f,outline=ACCENT,width=1,tags=("widget","watermark_pos"))
        c.create_window(w/2,26,window=self.editor_toolbar,anchor="n",tags=("toolbar",))

    def layout_down(self,e):
        current=self.edit_canvas.find_withtag("current")
        if not current:return
        tags=self.edit_canvas.gettags(current[0]);kind=next((t for t in ("resize","watermark_pos","minimap") if t in tags),None)
        if kind:self.layout_drag=(kind,e.x,e.y,list(self.watermark_position(self.layout_draft) if kind=='watermark_pos' else self.layout_draft['minimap']))

    def layout_move(self,e):
        if not self.layout_drag:return
        kind,x,y,original=self.layout_drag;_,_,w,h=self.menu_rect;f=h/1080;refw=w/f
        dx,dy=(e.x-x)/f,(e.y-y)/f
        if kind=="resize":
            a,b,mw,mh=original;size=max(80,min(520,refw-a,1080-b,max(mw+dx,mh+dy)))
            self.layout_draft["minimap"]=[a,b,size,size]
        else:
            mw,mh=original[2:] if kind=="minimap" else (28,28)
            self.layout_draft[kind]=[max(0,min(refw-mw,original[0]+dx)),max(0,min(1080-mh,original[1]+dy))]+original[2:]
        self.draw_layout()

    def layout_up(self,e=None):self.layout_drag=None

    def finish_layout(self,save,return_menu=True):
        if not self.editing:return
        if save:
            for key,value in self.layout_draft.items():self.s[key]=None if value is None else [round(v,2) for v in value]
            self.store.save();self.previous=None;self.status="HUD layout saved"
        self.editing=False;self.layout_drag=None
        if self.editor:self.editor.destroy();self.editor=None
        if return_menu and self.menu_open:
            self.root.deiconify();self.root.update_idletasks();self.root.lift(self.dim);self.root.focus_force();self.refresh()
            self.menu_since=time.monotonic()

    def switch_profile(self):
        self.cv_candidate=None;self.cv_fix=False;self.cv.stop()
        self.store.switch(self.profile.get());self.surface_availability=SurfaceAvailability();self.pos=None;self.target=None;self.previous=None;self.status="Profile switched; waiting for GPS";self.refresh()
    def change_mode(self):
        self.s["mode"]=self.qmode.get();self.store.save();self.refresh()

    def anchor(self,x,y):
        self.mini.reset();self.mini_fix=False;self.pos=(float(x),float(y));self.previous=None;self.confidence=1;self.manual_target=False
        self.capture_anchor=True
        self.cv_fix=False
        self.cv_candidate=None
        self.store.profile["anchor"]=[float(x),float(y)];self.store.save()
        self.target=None;self.map_center=self.pos;self.map_zoom=6
        self.status="Manual fallback anchored; automatic GPS will take over on recognition." if self.s['cv_auto'] else "Anchored. Tracking resumes when game is focused."
        self.refresh()
    def manual_anchor(self):
        v=simpledialog.askstring("Anchor position","Enter current chest/world coordinates as x,y (see source map).",parent=self.root)
        if v:
            try:x,y=map(float,v.split(","));self.anchor(x,y)
            except ValueError:messagebox.showerror("Anchor","Use two numeric coordinates separated by a comma.")
    def modal(self,title,w,h):
        win=tk.Toplevel(self.root);win.overrideredirect(True);win.attributes("-topmost",True);win.configure(bg=BG,highlightbackground=LINE,highlightthickness=1)
        x,y,rw,rh=self.menu_rect or (0,0,self.root.winfo_screenwidth(),self.root.winfo_screenheight())
        w=min(w,rw-24);h=min(h,rh-24);win.geometry(self.geo((x+(rw-w)//2,y+(rh-h)//2,w,h)))
        bar=ttk.Frame(win,padding=(14,10));bar.pack(fill="x");ttk.Label(bar,text=title,style="Accent.TLabel").pack(side="left")
        self.btn(bar,"Close",win.destroy,"right")
        win.bind("<Escape>",lambda _:win.destroy());self.modal_windows.append(win)
        win.update_idletasks();windows.panel_style(win);win.lift(self.root);win.focus_force();return win
    def anchor_dialog(self):
        win=self.modal("Choose your exact teleport waypoint",670,510)
        self.label(win,"Teleport first, then select the corresponding waypoint. Verify coordinate alignment.","Muted.TLabel")
        search=tk.StringVar();ttk.Entry(win,textvariable=search).pack(fill="x",padx=12)
        tree=ttk.Treeview(win,columns=("name","place","coord"),show="headings")
        for k,t,w in [("name","Name",145),("place","Region / area",300),("coord","Coordinates",180)]:tree.heading(k,text=t);tree.column(k,width=w)
        tree.pack(fill="both",expand=True,padx=12,pady=10)
        lookup={}
        def fill():
            tree.delete(*tree.get_children());lookup.clear();query=search.get().casefold()
            for i,p in enumerate(self.waypoints):
                # Chest source does not specify other scenes, so use surface anchors only.
                if p["scene"]!=3:continue
                desc=p["region"]+" · "+p["area"]
                if query not in (p["name"]+" "+desc+" "+str(p["id"])).casefold():continue
                iid=str(i);lookup[iid]=p
                tree.insert("", "end",iid=iid,values=(p["name"],desc,f'{p["x"]:.1f}, {p["y"]:.1f}'))
        def choose():
            sel=tree.selection()
            if sel:
                p=lookup[sel[0]];self.anchor(p["x"],p["y"]);win.destroy()
        self.btn(win,"Use selected waypoint",choose);tree.bind("<Double-1>",lambda _:choose());bind_var(search,fill);fill()

    def pick_target(self):
        available=nearest(self.navigation_points(), self.pos, self.store)
        if self.manual_target and self.target and chest_layer(self.target)=="surface" and self.target["id"] not in self.surface_availability.blocked and self.store.status(self.target["id"])=="Unvisited":return self.target
        self.manual_target=False
        if available and self.pos and self.target and chest_layer(self.target)=="surface" and self.store.status(self.target['id'])=='Unvisited' and self.target['id'] not in self.surface_availability.blocked:
            current=distance(self.target,self.pos);closest=distance(available[0],self.pos)
            if current-closest<=max(3,min(8,current*.05)):return self.target
        self.target=available[0] if available else None
        return self.target
    def mark_target(self,state,from_hotkey=False):
        t=self.pick_target() if from_hotkey else self.target or self.pick_target()
        if not t:return
        if from_hotkey and not self.pos:return
        if from_hotkey and (self.confidence<0.5 or distance(t,self.pos)>self.s["near"]):
            self.status="Confirmation ignored: target is too far away or location is uncertain.";return
        if state=="Already collected" and not from_hotkey and not messagebox.askyesno("Confirm missing chest","Have you verified this chest is absent, including puzzle/quest conditions?"):return
        self.last_mark=(t["id"],self.store.status(t["id"]))
        self.store.mark(t["id"],state);self.target=None;self.refresh()
    def undo(self):
        if hasattr(self,"last_mark"):
            self.store.mark(*self.last_mark);del self.last_mark;self.refresh()
    def select_target(self,_):
        s=self.route_list.selection()
        if s:
            self.target=next((p for p in self.points() if p["id"]==s[0]),None);self.manual_target=bool(self.target)
            if self.target:self.target_label.config(text=self.target["name"]);self.draw_map()
    def zoom_map(self,e):
        self.map_zoom=max(0.5,min(80,self.map_zoom*(1.25 if e.delta>0 else .8)));self.draw_map()
    def click_map(self,e):
        self.drag_last=(e.x,e.y)
        if getattr(self,"map_coords",None):
            p,d=min(((p,math.hypot(x-e.x,y-e.y)) for p,x,y in self.map_coords),key=lambda t:t[1])
            if d<10:self.target=p;self.manual_target=True;self.target_label.config(text=p["name"]);self.draw_map()
    def pan_map(self,e):
        if self.drag_last and getattr(self,"map_scale",0):
            x,y=self.map_center
            self.map_center=(x-(e.x-self.drag_last[0])/self.map_scale,y-(e.y-self.drag_last[1])/self.map_scale)
            self.drag_last=(e.x,e.y);self.draw_map()
    def draw_map(self):
        c=self.map;c.delete("all");w=c.winfo_width();h=c.winfo_height()
        if w<5 or h<5:return
        points=[p for p in self.points() if p.get("map","teyvat")==map_for_layer(self.s["map_layer"])]
        if not points:return
        if not self.map_center:self.map_center=((min(p["x"] for p in points)+max(p["x"] for p in points))/2,(min(p["y"] for p in points)+max(p["y"] for p in points))/2)
        span=max(max(p["x"] for p in points)-min(p["x"] for p in points),max(p["y"] for p in points)-min(p["y"] for p in points))
        scale=min(w,h)/(span+1)*self.map_zoom;self.map_scale=scale
        def project(p):return (w/2+(p[0]-self.map_center[0])*scale,h/2+(p[1]-self.map_center[1])*scale)
        for i in range(0,w,50):c.create_line(i,0,i,h,fill="#25374a")
        for i in range(0,h,50):c.create_line(0,i,w,i,fill="#25374a")
        self.map_coords=[]
        for p in points:
            state=self.store.status(p["id"])
            if state in ("Collected","Already collected") and not self.s["show_found"]:continue
            x,y=project((p["x"],p["y"]))
            if 0<=x<=w and 0<=y<=h:
                color=self.map_marker_fill(p,state)
                r=max(1.3,min(3.6,1.25*self.map_zoom**.5))
                if p.get("category")=="Oculus":
                    if state=="Unvisited":color=OCULUS_COLORS[p["name"]]
                    rr=r*1.35;c.create_polygon(x,y-rr,x+rr,y,x,y+rr,x-rr,y,fill=color,outline="")
                elif p.get("category")=="Shrine":
                    rr=r*1.6;c.create_polygon(x,y-rr,x+rr*.75,y-rr*.2,x+rr*.75,y+rr*.8,x-rr*.75,y+rr*.8,x-rr*.75,y-rr*.2,fill=color,outline="")
                else:c.create_oval(x-r,y-r,x+r,y+r,fill=color,outline="")
                self.map_coords.append((p,x,y))
        if self.pos:
            x,y=project(self.pos);c.create_oval(x-6,y-6,x+6,y+6,fill=ACCENT,outline="white",width=2)
            if self.target:
                tx,ty=project((self.target["x"],self.target["y"]));c.create_line(x,y,tx,ty,fill=ACCENT,width=2,dash=(6,3));c.create_oval(tx-7,ty-7,tx+7,ty+7,outline=ACCENT,width=2)

    def refresh(self):
        self.note.config(text=self.status)
        ps=self.points();done=sum(self.store.status(p["id"]) in ("Collected","Already collected") for p in ps)
        self.completion.config(text=f"{done:,} / {len(ps):,} collected")
        self.nav_summary.config(text=f"Exploration chart  •  {self.s['profile']}  •  "+("GPS located" if self.cv_fix or self.mini_fix else "Position anchored" if self.pos else "Waiting for minimap"))
        self.pick_target()
        sels=self.route_list.selection();self.route_list.delete(*self.route_list.get_children())
        if self.pos:
            for p in route(self.navigation_points(),self.pos,self.store):
                self.route_list.insert("","end",iid=p["id"],values=(p["name"],f"{distance(p,self.pos):.0f} u",self.store.status(p["id"])))
        if self.target:self.target_label.config(text=self.target["name"])
        else:self.target_label.config(text="No active target")
        self.draw_map();self.refresh_quests()

    def add_quest(self,name=None):
        win=self.modal("Add quest",490,290);fields={}
        for key,label,value in [("name","Quest name",name or ""),("reward","Primogems (optional)",""),("minutes","Minutes (optional)","")]:
            row=ttk.Frame(win,padding=(14,6));row.pack(fill="x");ttk.Label(row,text=label,width=23).pack(side="left")
            v=tk.StringVar(value=value);fields[key]=v;ttk.Entry(row,textvariable=v).pack(side="left",fill="x",expand=True)
        error=self.label(win,"","Muted.TLabel")
        def save():
            try:
                n=fields['name'].get().strip();r=int(fields['reward'].get()) if fields['reward'].get() else None;m=float(fields['minutes'].get()) if fields['minutes'].get() else None
                if not n or (r is not None and r<0) or (m is not None and m<=0):raise ValueError('Enter a name and positive time.')
                self.store.profile['quests'].append(dict(id=str(time.time_ns()),name=n,reward=r,minutes=m,status='Available',requires=[]));self.store.save();self.refresh_quests();win.destroy()
            except ValueError as e:error.config(text=str(e))
        self.btn(win,"Add quest",save)
    def edit_quest(self):
        sel=self.qtable.selection()
        if not sel:return
        q=next((q for q in self.store.profile["quests"] if q["id"]==sel[0]),None)
        if not q:return
        win=self.modal("Edit quest details",580,440)
        fields={}
        for k,label in [("name","Title"),("reward","Primogems (blank if unknown)"),("minutes","Estimated minutes"),("status","Available / Locked / Completed"),("bonus","Estimated incidental Primogems"),("unlocks","Estimated objectives unlocked"),("requires","Prerequisite IDs, separated by ;")]:
            row=ttk.Frame(win,padding=(12,3));row.pack(fill="x")
            ttk.Label(row,text=label,width=29).pack(side="left")
            val=q.get(k,"");val=";".join(val) if isinstance(val,list) else val
            v=tk.StringVar(value="" if val is None else str(val));fields[k]=v
            if k=="status":ttk.Combobox(row,textvariable=v,values=["Available","Locked","Completed"],state="readonly").pack(fill="x",expand=True)
            else:ttk.Entry(row,textvariable=v).pack(fill="x",expand=True)
        def save():
            try:
                new=dict(name=fields["name"].get().strip(),reward=int(fields["reward"].get()) if fields["reward"].get() else None,minutes=float(fields["minutes"].get()) if fields["minutes"].get() else None,status=fields["status"].get(),bonus=int(fields["bonus"].get() or 0),unlocks=int(fields["unlocks"].get() or 0),requires=[x.strip() for x in fields["requires"].get().split(";") if x.strip()])
                if not new["name"] or any(v is not None and v<0 for v in (new["reward"],new["minutes"],new["bonus"],new["unlocks"])):raise ValueError("Enter a name and nonnegative numbers.")
                q.update(new);self.store.save();self.refresh_quests();win.destroy()
            except ValueError as e:messagebox.showerror("Quest",str(e))
        self.label(win,"Quest ID: "+q["id"],"Muted.TLabel")
        self.btn(win,"Save",save)
    def refresh_quests(self):
        qs=self.store.profile["quests"];self.qtable.delete(*self.qtable.get_children())
        ranked=rank_quests(qs,self.s["mode"]);scores={q["id"]:score for q,score in ranked}
        ordered=[q for q,_ in ranked]+[q for q in qs if q["id"] not in scores]
        for q in ordered:
            reward=q.get("reward");mins=q.get("minutes");rate=(reward*60/mins if reward is not None and mins else None)
            state=q["status"]
            if state=="Available" and q["id"] not in scores:state="Prerequisite"
            self.qtable.insert("","end",iid=q["id"],values=(q["name"],reward if reward is not None else "—",mins or "—",round(rate) if rate is not None else "—",state))
        total=sum(q.get("reward") or 0 for q,_ in ranked)
        if qs:self.quest_empty.place_forget()
        else:self.quest_empty.place(relx=.5,rely=.47,anchor="center")
        self.qsummary.config(text=f"{len(ranked)} available quests  ·  {total:,} known Primogems  ·  {total//160} whole wishes")
    def quest_state(self,state):
        sel=self.qtable.selection()
        if sel:
            for q in self.store.profile["quests"]:
                if q["id"]==sel[0]:q["status"]=state
            self.store.save();self.refresh_quests()
    def import_quests(self):
        f=filedialog.askopenfilename(parent=self.root,filetypes=[("CSV","*.csv")]); 
        if not f:return
        try:
            with open(f,encoding="utf-8-sig",newline="") as handle:
                parsed=[]
                for r in csv.DictReader(handle):
                    parsed.append(dict(id=r["id"],name=r["name"],reward=int(r["reward"]) if r.get("reward") else None,minutes=float(r["minutes"]) if r.get("minutes") else None,status=r.get("status") or "Available",requires=[x.strip() for x in r.get("requires","").split(";") if x.strip()],bonus=int(r.get("bonus") or 0),unlocks=int(r.get("unlocks") or 0)))
            known={q["id"] for q in self.store.profile["quests"]}
            for q in parsed:
                if q["id"] not in known:self.store.profile["quests"].append(q);known.add(q["id"])
            self.store.save();self.refresh_quests()
        except Exception as e:messagebox.showerror("Import",str(e))
    def import_markers(self):
        f=filedialog.askopenfilename(parent=self.root,filetypes=[("CSV","*.csv")])
        if not f:return
        try:
            with open(f,encoding="utf-8-sig",newline="") as h:
                rows=[dict(id="custom:"+r["id"],name=r["name"],x=float(r["x"]),y=float(r["y"]),category=r.get("category") or "Marker",reward=int(r["reward"]) if r.get("reward") else None) for r in csv.DictReader(h)]
            known={p["id"] for p in self.points()}
            for p in rows:
                if p["id"] not in known:self.store.profile["custom"].append(p);known.add(p["id"])
            self.store.save();self.refresh()
        except Exception as e:messagebox.showerror("Import",str(e))
    def export(self):
        f=filedialog.asksaveasfilename(parent=self.root,defaultextension=".json",filetypes=[("JSON","*.json")])
        if f:atomic_json(Path(f),self.store.data)
    def prepare_scan(self):
        self.status="Open the Genshin quest list and press Alt+5."
        self.hide()
    def scan_quests(self):
        rect=windows.game_rect()
        if not rect:self.status="Focus Genshin's quest menu before scanning.";return
        self.map_surface.hide();self.overlay.withdraw()
        temp=Path(tempfile.gettempdir())/f"teyvattrail-{os.getpid()}.bmp"
        try:
            windows.save_bmp(temp,rect)
            self.status="Recognizing quest screen…"
            self.ocr=subprocess.Popen(["powershell.exe","-NoProfile","-ExecutionPolicy","Bypass","-File",str(ROOT/"ocr.ps1"),str(temp)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=0x08000000)
            self.ocr_temp=temp;self.root.after(400,self.check_ocr)
        except Exception as e:self.status="OCR capture failed: "+str(e)
    def check_ocr(self):
        if self.ocr.poll() is None:self.root.after(400,self.check_ocr);return
        out,err=self.ocr.communicate();self.ocr_temp.unlink(missing_ok=True)
        self.ocr_review=(out,self.ocr.returncode)
        if windows.game_rect() and self.open_menu():self.show_ocr_review()
        else:self.status="Quest scan ready. Open Alt+0 to review."
    def show_ocr_review(self):
        if not hasattr(self,'ocr_review'):return
        out,code=self.ocr_review;del self.ocr_review;self.tabs.select(self.quest)
        win=self.modal("Review recognized quest names",580,440)
        if code:self.label(win,"OCR unavailable. Paste quest names manually below.","Muted.TLabel")
        self.label(win,"Edit the OCR results to one quest title per line before importing.")
        area=tk.Text(win,bg=PANEL,fg=TEXT,insertbackground=TEXT,font=("Segoe UI",10));area.pack(fill="both",expand=True,padx=12,pady=12);area.insert("1.0",out.decode("utf-8",errors="replace"))
        def save():
            qs=self.store.profile["quests"];existing={q["name"].casefold() for q in qs}
            for line in area.get("1.0","end").splitlines():
                name=line.strip()
                if name and name.casefold() not in existing:
                    qs.append(dict(id=str(time.time_ns()),name=name,reward=None,minutes=None,status="Available",requires=[]));existing.add(name.casefold())
            self.store.save();self.refresh_quests();win.destroy()
        self.btn(win,"Import reviewed names",save)

    def tick(self):
        started=time.perf_counter()
        try:
            while not self.hotkeys.events.empty():
                kind,key=self.hotkeys.events.get_nowait()
                if kind=="error":self.hotkey_info.config(text=str(key));continue
                if key==1:
                    self.toggle()
                    if self.menu_open and not self.editing:self.show_ocr_review()
                elif key==2 and not self.full_map and windows.game_rect():self.mark_target("Collected",True)
                elif key==3 and not self.full_map and windows.game_rect():self.mark_target("Already collected",True)
                elif key==4:self.set_setting("overlay",not self.s["overlay"])
                elif key==5:
                    if not self.editing and (self.menu_open or self.open_menu()):self.anchor_dialog()
                elif key==6 and not hasattr(self,"ocr"):self.scan_quests()
                elif key==6 and self.ocr.poll() is not None:self.scan_quests()
            rect=windows.game_rect()
            if self.chest_popup and not rect and windows.user.GetForegroundWindow()==self.popup_hwnd:
                rect=windows.game_rect(self.popup_game)
            if self.menu_open:
                self.edge_guide.hide()
                if time.monotonic()-self.menu_since>1 and not rect and not windows.own_foreground():
                    self.hide(restore_focus=False)
                else:
                    self.note.config(text=self.status)
                    return
            if rect and self.s["overlay"]:
                # Identify the actual world map from its fixed UI controls before minimap tracking.
                map_width=round(rect[2]*720/rect[3])
                now=time.monotonic()
                # The full-screen map probe runs independently of the small
                # high-resolution minimap capture. Once open, the world map
                # keeps its existing per-frame scan rate.
                if self.full_map or self.probe_frame is None or self.probe_rect!=rect or now>=self.next_map_probe or not self.s['cv_auto']:
                    frame=self.map_vision.frame(windows.capture(*rect,map_width,720),map_width,720)
                    self.probe_frame=frame;self.probe_rect=rect;self.probe_map=self.map_vision.is_map(frame);self.next_map_probe=now+.050
                else:frame=self.probe_frame
                map_open=self.probe_map
                if map_open:
                    self.edge_guide.hide()
                    if not self.full_map:
                        self.map_anchor=None;self.map_anchor_candidate=None;self.map_anchor_hits=0;self.next_map_anchor=0
                        self.surface_availability.reset_observation();self.next_surface_observation=0
                        self.full_map=True;self.cv.stop();self.mini.reset();self.mini_fix=False;self.hud_visible=False;self.pos=None;self.previous=None;self.cv_fix=False;self.cv_candidate=None;self.cv_seen=0;self.confidence=0;self.target=None
                    transform=self.map_vision.scan(frame) if self.s['world_map_chests'] or self.s['world_map_oculi'] or self.s['world_map_shrines'] or self.s['edge_chests'] else None
                    now=time.monotonic()
                    if self.map_vision.active_map=='teyvat' and self.s['map_layer']=='surface' and self.s['edge_chests'] and transform and now>=self.next_map_anchor and now-self.map_vision.last_absolute<1:
                        self.next_map_anchor=now+.15
                        pin=map_player_position(frame,transform)
                        if pin:
                            if self.map_anchor_candidate and math.dist(pin,self.map_anchor_candidate)<15:
                                self.map_anchor_hits+=1
                            else:self.map_anchor_hits=1
                            self.map_anchor_candidate=pin
                            if self.map_anchor_hits>=2:self.map_anchor=pin
                    # Classify the actual current map pixels, never stale artwork,
                    # so unknown terrain is clipped in the same frame as the dots.
                    void_mask=map_void_mask(frame) if transform and self.s['map_layer']=='surface' else None
                    if transform and void_mask is not None and now>=self.next_surface_observation:
                        self.next_surface_observation=now+.20
                        if transform[3]>=6 and now-self.map_vision.last_absolute<1:
                            self.surface_availability.observe(layer_points(self.chests+self.shrines+self.store.profile["custom"],"surface"),transform,void_mask)
                    if self.s['world_map_chests'] or self.s['world_map_oculi'] or self.s['world_map_shrines']:
                        self.draw_world_map(rect,transform,map_width,void_mask);self.handle_map_clicks(rect,bool(transform))
                    else:self.disable_map_clicks();self.overlay.withdraw()
                else:
                    self.disable_map_clicks()
                    if self.full_map:
                        self.full_map=False;self.map_vision.reset();self.previous=None
                        if self.map_anchor:
                            self.pos=self.map_anchor;self.confidence=.9;self.cv_fix=False
                            self.status="Position acquired from the world map";self.target=None
                        self.map_anchor=None;self.map_anchor_candidate=None
                        self.next_hud_draw=0
                    self.update_tracking(rect,frame)
                    self.draw_overlay(rect)
                    if self.map_vision.active_map=='teyvat' and self.s['map_layer']=='surface' and self.s['edge_chests'] and self.hud_visible and self.pos and self.confidence>=.65:
                        self.edge_guide.draw(rect,frame,self.s['minimap'],self.pos,self.navigation_points(),self.store.status,heading=self.mini.heading if self.s['cv_auto'] else HEADING_UNSET)
                    else:self.edge_guide.hide()
            else:
                self.disable_map_clicks();self.edge_guide.hide();self.overlay.withdraw();self.trail_motion.reset();self.probe_frame=None;self.probe_rect=None;self.next_map_probe=0
                if self.hud_visible or self.mini_fix:self.mini.reset()
                self.hud_visible=False
                if self.mini_fix:self.pos=None;self.confidence=0;self.mini_fix=False
                if self.full_map:self.full_map=False;self.map_vision.reset()
                if self.cv.proc:self.cv.stop()
                self.cv_candidate=None;self.cv_seen=0
                if self.cv_fix:
                    self.pos=None;self.confidence=0;self.cv_fix=False
                if self.last_rect:
                    self.previous=None
                    if self.pos:
                        self.status="Tracking paused while game is unfocused. Reanchor after moving or teleporting."
            self.last_rect=rect
            self.note.config(text=self.status)
            if self.root.state()!="withdrawn" and time.monotonic()-self.scan_at>2:
                self.scan_at=time.monotonic();self.refresh()
        except Exception as e:
            try:
                with (self.store.directory/"launch.log").open("a",encoding="utf-8") as log:log.write(traceback.format_exc()+"\n")
            except OSError:pass
            self.disable_map_clicks();self.status="Tracking stopped: "+str(e);self.pos=None;self.previous=None;self.edge_guide.hide();self.overlay.withdraw()
        finally:
            interval=max(1,round(16.7-(time.perf_counter()-started)*1000)) if not self.menu_open and self.last_rect and self.s["overlay"] else 80
            self.root.after(interval,self.tick)

    def minimap_rect(self,rect):
        x,y,w,h=rect;f=h/1080
        mx,my,mw,mh=self.s["minimap"]
        return int(x+mx*f),int(y+my*f),max(1,int(mw*f)),max(1,int(mh*f))
    def update_tracking(self,rect,frame):
        # Read the minimap at native detail, rather than the 720p map scan.
        self.mini_render_ratio=rect[3]/720;self.mini_render_center=None
        mini_frame=frame;layout=self.s['minimap']
        if self.s['cv_auto']:
            try:
                x,y,w,h=self.minimap_rect(rect)
                if x>=rect[0] and y>=rect[1] and x+w<=rect[0]+rect[2] and y+h<=rect[1]+rect[3]:
                    ratio=min(1.,240/max(w,h));ow=max(1,round(w*ratio));oh=max(1,round(h*ratio))
                    mini_frame=MapVision.frame(windows.capture(x,y,w,h,ow,oh),ow,oh)
                    layout=[0,0,1080*ow/oh,1080]
                    self.mini_render_ratio=(w/ow,h/oh)
                    self.mini_render_center=(x-rect[0]+w/2,y-rect[1]+h/2)
            except (OSError,ValueError):pass
        fix,visible=self.mini.poll(mini_frame,layout,self.pos) if self.s['cv_auto'] else (None,True)
        self.hud_visible=visible
        if not visible:
            self.cv.stop();self.pos=None;self.previous=None;self.confidence=0;self.mini_fix=False;self.cv_fix=False;self.target=None
            self.trail_motion.reset();self.status="Waiting for the visible minimap";return
        if fix:
            self.pos,self.mini_scale,self.mini_angle,matches,_=fix
            self.mini_fix=True;self.cv_fix=False;self.confidence=.96;self.previous=None;self.capture_anchor=False
            if self.cv.proc:self.cv.stop()
            self.status=f"Minimap GPS | HoYoLAB artwork | {matches} matches";return
        if self.mini_fix:
            self.pos=None;self.confidence=0;self.previous=None;self.target=None;self.mini_fix=False
        if self.s['cv_auto'] and self.mini.conflicted:
            self.pos=None;self.confidence=0;self.previous=None;self.target=None;self.cv_fix=False
            self.status="Minimap GPS: reconciling conflicting artwork matches"
            return
        if self.s['cv_auto']:
            sample=self.cv.poll(int(windows.user.GetForegroundWindow()))
            if sample:
                x,y,map_id,stamp=sample
                new=world_position((x,y),map_id)
                if new is None:
                    self.pos=None;self.previous=None;self.confidence=0;self.cv_fix=False;self.cv_candidate=None
                    self.status=f"GPS map {map_id} has no linked chest coordinates.";return
                if stamp!=self.cv_seen:
                    self.cv_seen=stamp
                    # Require two distinct, nearby readings before initial lock or a big jump.
                    if not self.cv_fix or self.pos is None or math.dist(self.pos,new)>100:
                        if self.cv_candidate is None or math.dist(self.cv_candidate,new)>50:
                            self.cv_candidate=new;self.pos=None;self.confidence=0;self.cv_fix=False
                            self.status="GPS: confirming location";return
                        self.target=None;self.map_center=new;self.map_zoom=6
                    self.cv_candidate=new
                    self.pos=new;self.confidence=1;self.cv_fix=True;self.previous=None;self.capture_anchor=False
                if self.cv_fix:
                    self.status=f"GPS fix | {self.pos[0]:.0f}, {self.pos[1]:.0f} | cvAutoTrack";return
                self.status="GPS: confirming location";return
            if self.cv_fix:
                self.pos=None;self.confidence=0;self.cv_fix=False;self.previous=None
            self.cv_candidate=None
            if not self.pos:self.status=f"Searching minimap artwork | {self.cv.status}"
        if not self.pos:
            # Reacquire only from locally saved, explicitly calibrated minimap snapshots.
            anchors=self.store.profile.get("visual_anchors",[])
            if not anchors or time.monotonic()-self.reacquire_at<3:return
            self.reacquire_at=time.monotonic()
            current=windows.gray(*self.minimap_rect(rect))
            hits=[]
            for anchor in anchors[-8:]:
                if anchor.get("layout")!=self.s["minimap"]:continue
                m=motion(anchor["pixels"],current)
                if m and m[2]>.93 and m[3]>.08 and abs(m[0])<7 and abs(m[1])<7:hits.append((m[2],anchor,m))
            hits.sort(key=lambda v:v[0],reverse=True)
            if len(hits)==1 or (len(hits)>1 and hits[0][0]-hits[1][0]>.05):
                quality,anchor,m=hits[0];dx,dy,_,_=m
                scale=self.s["minimap"][2]/72*self.s["units_per_pixel"]
                self.pos=(anchor["position"][0]+dy*scale*(-1 if self.s["flip_y"] else 1),anchor["position"][1]+dx*scale*(-1 if self.s["flip_x"] else 1))
                self.previous=current;self.confidence=quality;self.status="Reacquired saved visual anchor"
            return
        if self.last_rect and rect!=self.last_rect:
            self.pos=None;self.previous=None;self.status="Game resized or moved. Reanchor.";return
        current=windows.gray(*self.minimap_rect(rect))
        if self.capture_anchor:
            self.capture_anchor=False
            anchors=self.store.profile.setdefault("visual_anchors",[])
            anchors.append(dict(position=list(self.pos),pixels=current,layout=list(self.s["minimap"])))
            self.store.profile["visual_anchors"]=anchors[-8:]
            self.store.save()
        if self.previous is not None:
            m=motion(self.previous,current)
            if not m or m[2]<0.65 or m[3]<0.025 or abs(m[0])>=8 or abs(m[1])>=8:
                self.pos=None;self.previous=None;self.confidence=0;self.status="Minimap lost. Open a known waypoint and reanchor.";return
            dx,dy,quality,_=m
            scale=self.s["minimap"][2]/72*self.s["units_per_pixel"]
            self.pos=(self.pos[0]+dy*scale*(-1 if self.s["flip_y"] else 1),self.pos[1]+dx*scale*(-1 if self.s["flip_x"] else 1))
            self.confidence=quality;self.status=f"Tracking estimate · {self.pos[0]:.0f}, {self.pos[1]:.0f} · confidence {quality:.0%}"
        self.previous=current
        if self.s['cv_auto'] and not self.cv_fix:
            self.status=f'GPS: {self.cv.status} | relative estimate'
    def watermark_position(self,settings):
        if settings.get("watermark_pos") is not None:return settings['watermark_pos']
        mx,my,mw,mh=settings['minimap'];return [mx+mw*.82,max(0,my-5)]
    def logo_for(self,size):return self.logo_images[min(self.logo_images,key=lambda n:abs(n-size))]
    def prepare_overlay(self,rect,mode):
        x,y,w,h=rect;geo=f"{w}x{h}{x:+d}{y:+d}"
        if self.overlay.geometry()!=geo:self.overlay.geometry(geo)
        if self.overlay.state()=="withdrawn":self.overlay.deiconify();self.overlay.update_idletasks();windows.overlay_style(self.overlay,mode=="map")
        if mode!=self.overlay_mode:
            self.map_surface.hide()
            windows.overlay_style(self.overlay,mode=="map")
            self.overlay_mode=mode;self.canvas.delete("all");self.map_items={};self.map_cores={};self.map_core_colors={};self.map_hit_points={};self.map_logo=None;self.hud_items={};self.trail_motion.reset()
    def paint_map_markers(self):
        if not self.map_draw_rect:return
        rx,ry,_,_=self.map_draw_rect
        specs=[]
        self.map_items={}
        for key,(p,x,y,r) in self.map_hit_points.items():
            state=self.store.status(key);found=state in ("Collected","Already collected")
            if found and not self.s["show_found"]:continue
            fill=self.map_marker_fill(p,state);diamond="shrine" if p.get("category")=="Shrine" else p.get("category")=="Oculus"
            self.map_items[key]=(key,(fill,found,diamond))
            specs.append((key,x-rx,y-ry,r,fill,found,diamond))
        self.map_surface.paint(self.map_draw_rect,specs)
        self.map_clicks.native_available=bool(self.map_surface.mouse and self.map_surface.mouse.handles)

    def draw_world_map(self,rect,transform,map_width,void_mask=None):
        self.prepare_overlay(rect,"map");c=self.canvas;_,_,w,h=rect;f=h/720
        hit_points={}
        if transform:
            for p,x,y,state in visible_chests(self.map_points(),self.store.status,transform,map_width,720,self.s['show_found'],void_mask):
                if not map_marker_area(x,y,map_width):continue
                x*=f;y*=f
                r=max(4.2,5.8*f) if p.get("category")=="Shrine" else max(3.4,5*f) if p.get("category")=="Oculus" else max(2.8,3.6*f)
                hit_points[p['id']]=(p,x+rect[0],y+rect[1],r)
            self.status=f'{self.layers.get(self.s["map_layer"],"Surface")} | World map aligned • {self.map_vision.alignment_source} • {transform[3]} matches • {len(hit_points)} markers'
        else:self.status='World map open • waiting for reliable map artwork alignment'
        self.map_hit_points=hit_points;self.map_draw_rect=rect
        self.paint_map_markers()
        if self.s['watermark']:
            x,y=w/2,56*f;img=self.logo_for(23*f)
            if self.map_logo is None:self.map_logo=c.create_image(x,y,image=img,anchor='n')
            else:c.coords(self.map_logo,x,y);c.itemconfigure(self.map_logo,image=img)
        elif self.map_logo is not None:c.delete(self.map_logo);self.map_logo=None
    def disable_map_clicks(self):
        self.map_surface.hide();self.map_clicks.enable(False);self.map_press=None;self.map_right_press=None;self.dismiss_chest_popup()

    def hit_chests(self,point):
        px,py=point;hits=[]
        for key,(p,x,y,r) in self.map_hit_points.items():
            d=math.hypot(px-x,py-y)
            if d<=max(8,r+3):hits.append((d,key))
        return [key for _,key in sorted(hits)]

    def popup_contains(self,point):
        pop=self.chest_popup
        if not pop:return False
        x,y=point;px,py=pop.winfo_rootx(),pop.winfo_rooty()
        return px<=x<px+pop.winfo_width() and py<=y<py+pop.winfo_height()

    def dismiss_chest_popup(self):
        pop=self.chest_popup;hwnd=self.popup_hwnd;game=self.popup_game
        self.chest_popup=None;self.popup_key=None;self.popup_hwnd=None;self.popup_origin=None;self.popup_game=None
        if pop:
            restore=windows.user.GetForegroundWindow()==hwnd
            pop.destroy()
            if restore:windows.return_game_focus(game)

    def handle_map_clicks(self,rect,aligned):
        if not aligned:self.disable_map_clicks();return
        self.map_clicks.enable(True)
        if self.chest_popup:
            hit=self.map_hit_points.get(self.popup_key)
            if hit is None or math.dist(hit[1:3],self.popup_origin)>max(7,hit[3]+2):self.dismiss_chest_popup()
        hwnd=windows.user.GetForegroundWindow()
        popup=None
        if self.chest_popup:
            pop=self.chest_popup;px,py=pop.winfo_rootx(),pop.winfo_rooty()
            popup=(px,py,px+pop.winfo_width(),py+pop.winfo_height())
        self.map_clicks.set_targets(hwnd,self.map_hit_points,max(5,rect[3]/180),popup)
        while not self.map_clicks.events.empty():
            generation,kind,point,drag,stamp=self.map_clicks.events.get_nowait()
            if generation!=self.map_clicks.generation or time.monotonic()-stamp>.6:continue
            if kind=='right-marker':
                self.toggle_map_chest(point);continue
            right=kind.startswith('right-');kind=kind.removeprefix('right-');press_attr='map_right_press' if right else 'map_press'
            if kind=='down':
                if self.popup_contains(point):setattr(self,press_attr,None);continue
                self.dismiss_chest_popup()
                hits=self.hit_chests(point);setattr(self,press_attr,(point,hits,stamp) if hits else None)
            elif kind=='up':
                press=getattr(self,press_attr);setattr(self,press_attr,None)
                if not press or drag>max(5,rect[3]/180) or stamp-press[2]>.75:continue
                hits=[k for k in self.hit_chests(point) if k in press[1]]
                if hits:
                    if right:self.toggle_map_chest(hits[0])
                    else:self.show_chest_popup(rect,hits)

    @staticmethod
    def map_marker_fill(p,state):
        if state in ("Collected","Already collected"):return "#a0a5aa"
        if state=="Locked":return "#e0bf65"
        if state=="Uncertain":return "#8dd6bf"
        if p.get("category")=="Shrine":return SHRINE_COLOR
        return OCULUS_COLORS.get(p.get("name"),"#56e18a") if p.get("category")=="Oculus" else "#56e18a"

    def toggle_map_chest(self,key):
        """Right-click a visible dot to toggle collected, without a popup."""
        if key not in self.map_hit_points:return
        old=self.store.status(key)
        status='Unvisited' if old in ('Collected','Already collected') else 'Collected'
        self.apply_map_chest_status(key,status)
        if status=='Collected' and not self.s['show_found']:self.map_hit_points.pop(key,None)
        self.paint_map_markers()

    def show_chest_popup(self,rect,keys,index=0):
        keys=[k for k in keys if k in self.map_hit_points]
        if not keys:return
        self.dismiss_chest_popup();index%=len(keys);key=keys[index]
        p,x,y,r=self.map_hit_points[key];self.popup_key=key;self.popup_origin=(x,y);self.popup_game=windows.user.GetForegroundWindow()
        pop=tk.Toplevel(self.root);self.chest_popup=pop;pop.withdraw();pop.overrideredirect(True);pop.attributes('-topmost',True)
        pop.configure(bg=BG,highlightbackground=ACCENT,highlightthickness=1)
        body=ttk.Frame(pop,padding=(10,8));body.pack(fill='both',expand=True)
        header=ttk.Frame(body);header.pack(fill='x')
        ttk.Label(header,text=p['name'],style='Accent.TLabel',wraplength=210).pack(side='left',fill='x',expand=True)
        ttk.Button(header,text='×',command=self.dismiss_chest_popup,width=3).pack(side='right')
        state=self.store.status(key);ttk.Label(body,text='Status: '+state,style='Muted.TLabel').pack(anchor='w',pady=(2,5))
        if len(keys)>1:
            row=ttk.Frame(body);row.pack(fill='x',pady=(0,4));ttk.Button(row,text='‹',width=3,command=lambda:self.show_chest_popup(rect,keys,index-1)).pack(side='left')
            ttk.Label(row,text=f'Overlapping chests: {index+1}/{len(keys)}').pack(side='left',expand=True)
            ttk.Button(row,text='›',width=3,command=lambda:self.show_chest_popup(rect,keys,index+1)).pack(side='right')
        for status in STATUSES:
            label=('✓  ' if state==status else '    ')+status
            ttk.Button(body,text=label,style='Primary.TButton' if status=='Collected' else 'TButton',command=lambda s=status,k=key:self.change_chest_status(k,s)).pack(fill='x',pady=1)
        pop.bind('<Escape>',lambda _:self.dismiss_chest_popup());pop.update_idletasks()
        w,h=pop.winfo_reqwidth(),pop.winfo_reqheight();left,top,gw,gh=rect
        px=x+r+12 if x+r+12+w<=left+gw-8 else x-r-12-w
        py=y-h/2;px=max(left+8,min(px,left+gw-w-8));py=max(top+8,min(py,top+gh-h-8))
        pop.geometry(f'{w}x{h}{round(px):+d}{round(py):+d}');pop.update_idletasks();self.popup_hwnd=windows.popup_style(pop);pop.deiconify();pop.update_idletasks();self.popup_hwnd=windows.popup_style(pop)
        if windows.user.GetForegroundWindow()==self.popup_hwnd:windows.return_game_focus(self.popup_game)

    def change_chest_status(self,key,status):
        # ID from the last truly rendered dot; no guessing based on position.
        if key not in self.map_hit_points or key!=self.popup_key:return
        self.apply_map_chest_status(key,status)

    def apply_map_chest_status(self,key,status):
        old=self.store.status(key)
        if old!=status:self.last_mark=(key,old);self.store.mark(key,status);self.target=None;self.manual_target=False
        self.dismiss_chest_popup();self.status=f'Marker marked: {status}'
        # The hidden dashboard does not need rebuilding during gameplay.
        if self.menu_open:self.refresh()

    def draw_overlay(self,rect):
        self.prepare_overlay(rect,"minimap");c=self.canvas;_,_,w,h=rect;visible=set()
        f=h/1080;mx,my,mw,mh=[v*f for v in self.s["minimap"]]
        cx=mx+mw/2;cy=my+mh/2;radius=min(mw,mh)*.43
        verified=self.mini_fix and self.mini_scale and self.pos
        # Do not draw guessed chest locations after a terrain lock is lost.
        target=self.pick_target() if verified and self.confidence>=.65 and self.hud_visible and self.s['map_layer']=='surface' else None
        ratio=self.mini_render_ratio or h/720
        rx,ry=ratio if isinstance(ratio,tuple) else (ratio,ratio)
        if self.mini_render_center:cx,cy=self.mini_render_center
        def draw(key,kind,coords,**kw):
            visible.add(key)
            if key in self.hud_items:
                item=self.hud_items[key];c.coords(item,*coords);c.itemconfigure(item,**kw)
            else:self.hud_items[key]=getattr(c,'create_'+kind)(*coords,**kw)
        ang=math.radians(self.mini_angle);co,si=math.cos(ang),math.sin(ang)
        def bearing(p):
            dx,dy=p['x']-self.pos[0],p['y']-self.pos[1]
            east,south=world_to_screen_delta(dx,dy)
            return (east*co-south*si)*self.mini_scale*rx,(east*si+south*co)*self.mini_scale*ry
        if target:
            if self.s["markers"]:
                # Anything outside this world-space bounding square cannot
                # project into the minimap, even after the measured rotation.
                reach=radius/(self.mini_scale*min(rx,ry));px,py=self.pos
                for p in self.navigation_points():
                    if abs(p['x']-px)>reach or abs(p['y']-py)>reach:continue
                    if self.store.status(p['id'])!='Unvisited':continue
                    dx,dy=bearing(p)
                    if dx*dx+dy*dy<radius*radius:
                        r=max(2.5,3.3*f);draw('dot:'+p['id'],'oval',(cx+dx-r,cy+dy-r,cx+dx+r,cy+dy+r),fill=self.map_marker_fill(p,"Unvisited"),outline=DARK_GREEN,width=max(1,f))
            dx,dy=bearing(target);mag=math.hypot(dx,dy)
            if self.s["line"] and mag>7*f:
                length=min(radius,mag);tx=cx+dx/mag*length;ty=cy+dy/mag*length
                draw('trail-shadow','line',(cx,cy,tx,ty),fill="#213c36",width=max(4,4.3*f),capstyle='round')
                draw('trail','line',(cx,cy,tx,ty),fill=SHRINE_COLOR if target.get("category")=="Shrine" else "#a6f2c5",width=max(2,2.25*f),arrow="last" if length>14*f else "none",arrowshape=(8*f,10*f,4*f),capstyle='round')
                c.tag_raise(self.hud_items['trail-shadow']);c.tag_raise(self.hud_items['trail'])
                if length>30*f:
                    phase=(time.monotonic()*.65)%1.;t=.18+.64*phase
                    u,v=cx+(tx-cx)*t,cy+(ty-cy)*t
                    glow=math.sin(math.pi*phase)**2;rr=max(1.,(1.1+glow*.65)*f)
                    draw('trail-glint','oval',(u-rr,v-rr,u+rr,v+rr),fill=mix("#a6f2c5","#f2ffdd",glow),outline="")
                    c.tag_raise(self.hud_items['trail-glint'])
            if (self.s["line"] or self.s["markers"]) and mag<radius:
                pulse=target_pulse(time.monotonic());r=max(5,6*f)+pulse*1.35*f
                draw('target-ring','oval',(cx+dx-r,cy+dy-r,cx+dx+r,cy+dy+r),fill='',outline=mix("#d5b981","#fff1bd",pulse),width=max(1,1.5*f))
                c.tag_raise(self.hud_items['target-ring'])
        if self.s['watermark']:
            hx,hy=[v*f for v in self.watermark_position(self.s)];draw('logo','image',(hx,hy),image=self.logo_for(28*f),anchor='nw');c.tag_raise(self.hud_items['logo'])
        for key in self.hud_items.keys()-visible:c.delete(self.hud_items.pop(key))

if __name__=="__main__":
    root=tk.Tk()
    Trail(root)
    root.mainloop()
