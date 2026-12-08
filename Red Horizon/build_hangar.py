"""Red Horizon / ARES-07 — self-contained, metre-scale Blender prototype.
Run with Blender --background --factory-startup --python build_hangar.py.
No downloaded assets; repeated components share mesh data.
"""
import bpy, math, random, os, json, hashlib
from mathutils import Vector
from math import pi, sin, cos

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, '输出')
os.makedirs(OUT, exist_ok=True)
random.seed(71)

# 可调参数：增加灯光倍数会提亮室内。建筑位置在下方按米定义。
STAIR_WIDTH = 2.2
LIGHT_MULTIPLIER = 1.0
RENDER_SAMPLES = int(os.environ.get('RH_SAMPLES', '48'))
RENDER_WIDTH = int(os.environ.get('RH_WIDTH', '1600'))

bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)
for c in list(bpy.data.collections):
    if c.users == 0 or c.name == 'Collection': bpy.data.collections.remove(c)
scene = bpy.context.scene
scene.unit_settings.system = 'METRIC'
scene.unit_settings.scale_length = 1.0
scene.unit_settings.length_unit = 'METERS'
cols = {}
for name in ['Architecture','Aircraft','Machinery','Props','Structural','Environment','Lighting','Cameras','Review_Guides']:
    c=bpy.data.collections.new(name); scene.collection.children.link(c); cols[name]=c
roof=bpy.data.collections.new('Roof_Modules'); cols['Architecture'].children.link(roof); cols['Roof_Modules']=roof

def mat(name, color, metal=0, rough=.6, noise=False, emit=0):
    m=bpy.data.materials.new(name); m.diffuse_color=(*color,1); m.use_nodes=True
    n=m.node_tree.nodes; l=m.node_tree.links; bs=n.get('Principled BSDF')
    bs.inputs['Base Color'].default_value=(*color,1)
    bs.inputs['Metallic'].default_value=metal; bs.inputs['Roughness'].default_value=rough
    if emit:
        bs.inputs['Emission Color'].default_value=(*color,1); bs.inputs['Emission Strength'].default_value=emit
    if noise:
        tex=n.new('ShaderNodeTexNoise'); tex.inputs['Scale'].default_value=3.7; tex.inputs['Detail'].default_value=2
        coord=n.new('ShaderNodeTexCoord'); l.new(coord.outputs['Generated'],tex.inputs['Vector'])
        ramp=n.new('ShaderNodeValToRGB')
        ramp.color_ramp.elements[0].position=.22; ramp.color_ramp.elements[0].color=(*(v*.52 for v in color),1)
        ramp.color_ramp.elements[1].position=.78; ramp.color_ramp.elements[1].color=(*(v*1.13 for v in color),1)
        l.new(tex.outputs['Fac'],ramp.inputs[0]); l.new(ramp.outputs[0],bs.inputs['Base Color'])
        bump=n.new('ShaderNodeBump'); bump.inputs['Strength'].default_value=.18; bump.inputs['Distance'].default_value=.035
        l.new(tex.outputs['Fac'],bump.inputs['Height']); l.new(bump.outputs[0],bs.inputs['Normal'])
    return m

steel=mat('Metal | aged graphite',(.115,.145,.16),.72,.65,True)
edge=mat('Metal | exposed edges',(.26,.29,.29),.8,.48)
dark=mat('Mechanisms | carbon black',(.027,.036,.042),.55,.7)
wall=mat('Wall | dusty grey alloy',(.235,.245,.23),.45,.82,True)
red=mat('Armor | oxidised oxblood',(.27,.065,.037),.65,.65,True)
rust=mat('Damage | rusted copper',(.23,.1,.047),.5,.8,True)
yellow=mat('Markings | faded safety ochre',(.7,.43,.095),.2,.7,True)
white=mat('Markings | aged ivory',(.63,.65,.56),.15,.75)
floor=mat('Floor | stained concrete',(.14,.16,.16),.12,.9,True)
# World-space dirt stays metre-sized across the 60 m slab and its modules.
fn=floor.node_tree.nodes;fl=floor.node_tree.links
geo=fn.new('ShaderNodeNewGeometry')
for node in fn:
    if node.type=='TEX_NOISE':
        fl.new(geo.outputs['Position'],node.inputs['Vector']);node.inputs['Scale'].default_value=.65;node.inputs['Detail'].default_value=3
    if node.type=='VALTORGB':
        node.color_ramp.elements[0].color=(.046,.053,.051,1)
        node.color_ramp.elements[1].color=(.16,.175,.16,1)
sand=mat('Mars | iron oxide dust',(.30,.105,.049),.05,.95,True)
rock=mat('Mars | basalt outcrop',(.16,.074,.043),.05,.9,True)
rubber=mat('Rubber | cracked tyre',(.016,.02,.022),.05,.96)
glass=mat('Glass | cockpit blue black',(.008,.025,.032),.15,.19)
window=mat('Glass | control room',(.16,.26,.27),0,.08)
window.node_tree.nodes.get('Principled BSDF').inputs['Transmission Weight'].default_value=.8
wn=window.node_tree.nodes;wl=window.node_tree.links
transparent=wn.new('ShaderNodeBsdfTransparent');transparent.inputs[0].default_value=(.94,.98,.98,1)
mix=wn.new('ShaderNodeMixShader');mix.inputs[0].default_value=.82
wl.new(wn.get('Principled BSDF').outputs[0],mix.inputs[1]);wl.new(transparent.outputs[0],mix.inputs[2]);wl.new(mix.outputs[0],wn.get('Material Output').inputs['Surface'])
cyan=mat('Light | emergency cyan',(.15,.8,.9),.1,.4,False,3)
warm=mat('Light | service sodium', (1,.53,.19),.1,.4,False,4)
screen=mat('Screen | standby phosphor',(.1,.6,.57),0,.5,False,1.8)

cache={}
def link_obj(o,collection):
    for c in list(o.users_collection): c.objects.unlink(o)
    cols[collection].objects.link(o)
    return o

def bevel(o,width=.04):
    if width:
        b=o.modifiers.new('Machined edge bevel','BEVEL'); b.width=width; b.segments=2
        b.limit_method='ANGLE'
    return o

def box(name,loc,size,material=steel,collection='Architecture',bev=.035,rot=None):
    key=(tuple(round(s,5) for s in size),material.name if material else '',bev)
    if key in cache:
        source=cache[key]; o=source.copy(); o.data=source.data; cols[collection].objects.link(o)
        # The source object may later gain an array or rotation. Instances share
        # mesh geometry, never another assembly's construction modifiers.
        for modifier in list(o.modifiers):
            if modifier.type != 'BEVEL': o.modifiers.remove(modifier)
    else:
        bpy.ops.mesh.primitive_cube_add(size=1)
        o=bpy.context.object; o.scale=size
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        if material:o.data.materials.append(material)
        bevel(o,bev); link_obj(o,collection); cache[key]=o
    o.name=name; o.location=loc
    o.rotation_euler=rot or (0,0,0)
    return o

def mesh(name,verts,faces,material,collection='Aircraft',bev=.025):
    me=bpy.data.meshes.new(name+'_Mesh'); me.from_pydata(verts,[],faces); me.update()
    ob=bpy.data.objects.new(name,me); cols[collection].objects.link(ob)
    if material:me.materials.append(material)
    bevel(ob,bev); return ob

def beam(name,a,b,w=.12,d=None,material=steel,collection='Structural'):
    a,b=Vector(a),Vector(b)
    o=box(name,(a+b)/2,(w,d or w,(b-a).length),material,collection,min(w*.12,.025))
    o.rotation_euler=(b-a).to_track_quat('Z','Y').to_euler(); return o

def cyl(name,loc,r,depth,material=steel,collection='Machinery',axis=(0,0,1),vertices=16):
    bpy.ops.mesh.primitive_cylinder_add(vertices=vertices,radius=r,depth=depth,location=loc)
    o=bpy.context.object; o.name=name; link_obj(o,collection); o.data.materials.append(material)
    o.rotation_euler=Vector(axis).to_track_quat('Z','Y').to_euler(); bevel(o,min(.035,r*.08)); return o

def tube(name,a,b,r=.07,material=dark,collection='Machinery'):
    return cyl(name,(Vector(a)+Vector(b))/2,r,(Vector(b)-Vector(a)).length,material,collection,Vector(b)-Vector(a))

def cable(name,points,r=.035,material=dark,collection='Machinery'):
    cu=bpy.data.curves.new(name+'_Path','CURVE');cu.dimensions='3D';cu.resolution_u=12;cu.bevel_depth=r;cu.bevel_resolution=2
    sp=cu.splines.new('BEZIER');sp.bezier_points.add(len(points)-1)
    for p,co in zip(sp.bezier_points,points):p.co=co;p.handle_left_type='AUTO';p.handle_right_type='AUTO'
    o=bpy.data.objects.new(name,cu);cols[collection].objects.link(o);cu.materials.append(material);return o

def text_obj(name,body,loc,size=.5,material=white,rot=(pi/2,0,0),collection='Architecture',align='CENTER'):
    cu=bpy.data.curves.new(name+'_Font','FONT');cu.body=body;cu.size=size;cu.extrude=.0008;cu.align_x=align;cu.align_y='CENTER'
    o=bpy.data.objects.new(name,cu);cols[collection].objects.link(o);o.location=loc;o.rotation_euler=rot;cu.materials.append(material);return o

def rail(name,a,b,z,collection='Structural'):
    # z is the walking surface; 1.10 m guard + mid rail + continuous toe plate.
    a,b=Vector(a),Vector(b);n=max(1,math.ceil((b-a).length/1.6))
    for i in range(n+1):
        p=a.lerp(b,i/n);beam(name+'_Post_%02d'%i,(p.x,p.y,z+.02),(p.x,p.y,z+1.1),.065,material=yellow,collection=collection)
    for h in [.55,1.1]:beam(name+'_Rail',(*a,z+h),(*b,z+h),.055,material=yellow,collection=collection)
    beam(name+'_ToePlate',(*a,z+.08),(*b,z+.08),.13,.045,material=steel,collection=collection)

stairs_meta=[]
def stairs(name,x,y,z0,z1,width,n,run,collection='Structural'):
    rise=(z1-z0)/n; tread=run/n
    # ascending +Y, each riser lands exactly at next level
    ob=box(name+'_TreadModule',(x,y+tread/2,z0+rise-.05),(width,tread,.1),steel,collection,.014)
    arr=ob.modifiers.new('Repeated treads | %.3fm rise'%rise,'ARRAY');arr.count=n;arr.use_relative_offset=False;arr.use_constant_offset=True;arr.constant_offset_displace=(0,tread,rise)
    nosing=box(name+'_YellowNosing',(x,y+.032,z0+rise+.003),(width,.045,.012),yellow,collection,.002)
    arr=nosing.modifiers.new('Repeated safety nosing','ARRAY');arr.count=n;arr.use_relative_offset=False;arr.use_constant_offset=True;arr.constant_offset_displace=(0,tread,rise)
    for side in [-1,1]:
        sx=x+side*(width/2+.06)
        beam(name+'_Stringer',(sx,y,z0+.04),(sx,y+run,z1-.04),.18,.26)
        beam(name+'_Handrail',(sx,y,z0+1.05),(sx,y+run,z1+1.1),.055,material=yellow)
        beam(name+'_MidRail',(sx,y,z0+.52),(sx,y+run,z1+.56),.045,material=yellow)
        for i in range(0,n+1,4):
            yy=y+i*tread;zz=z0+i*rise
            beam(name+'_RailPost',(sx,yy,zz),(sx,yy,zz+1.1),.055,material=yellow)
    stairs_meta.append(dict(name=name,x=x,y=y,z0=z0,z1=z1,width=width,n=n,run=run,rise=rise,tread=tread))

def light(name,loc,color,power,size,target,shape='DISK',size_y=None):
    d=bpy.data.lights.new(name,'AREA');d.energy=power*LIGHT_MULTIPLIER;d.color=color;d.shape=shape;d.size=size
    if size_y and shape=='RECTANGLE':d.size_y=size_y
    o=bpy.data.objects.new(name,d);cols['Lighting'].objects.link(o);o.location=loc;o.rotation_euler=(Vector(target)-o.location).to_track_quat('-Z','Y').to_euler()
    # Invisible photographic fill sources must not appear as giant disks in glass;
    # the modeled industrial diffusers still provide their physical reflections.
    o.visible_glossy=False
    return o

def floor_line(name,x,y,dx,dy,material=yellow): return box(name,(x,y,.0015),(dx,dy,.003),material,'Architecture',.0005)

# ---------------------------------------------------------------------------
# STRUCTURAL SHELL: 36 x 60 x 15, 6 m structural bays. Roof is separately managed.
# ---------------------------------------------------------------------------
box('Hangar_Foundation',(0,0,-.35),(37,61,.7),floor)
for ix in range(6):
    for iy in range(10):
        box('FloorSlab_%02d_%02d'%(ix,iy),(-15+ix*6,-27+iy*6,-.025),(5.96,5.96,.045),floor,bev=.008)
for s in [-1,1]:
    for i in range(10):
        y=-27+i*6
        for j in range(3):
            if s==-1 and i==8 and j in [1,2]:continue
            box('Hangar_%s_WallPanel_%02d_%d'%('West' if s<0 else 'East',i,j),(s*18.22,y,2.5+j*5),(.44,5.94,4.94),wall,bev=.025)
        box('Wall_ImpactPlinth',(s*17.96,y,.8),(.25,5.96,1.6),steel)
        box('Wall_OxbloodServiceBand',(s*17.94,y,3.05),(.045,5.88,.46),red,bev=.006)
        for yy in [y-2,y+2]:
            box('Wall_VerticalRib',(s*17.9,yy,7.5),(.18,.085,14.5),steel)
    for i in range(11):
        y=-30+i*6
        box('Column_Foot',(s*17.55,y,.24),(1.05,1.15,.48),dark,'Structural')
        box('Column_Web',(s*17.55,y,7.5),(.32,.55,15),steel,'Structural')
        for xx in [s*17.55-.3,s*17.55+.3]:box('Column_IFlange',(xx,y,7.5),(.15,.85,15),edge,'Structural')
        box('Column_SafetySleeve',(s*17.55,y,1.05),(.85,.9,.95),yellow,'Structural')
        for z in [2,8,13.2]:box('Column_BoltedJoint',(s*17.15,y,z),(.12,.95,.64),rust,'Structural')
        # roof truss supports are anchored to the side columns, not floating
        if s==-1:
            for z in [13.5,14.85]:beam('RoofTruss_Chord_%02d'%i,(-17.55,y,z),(17.55,y,z),.24,.3)
            for k in range(12):
                x=-17.55+k*2.925
                beam('RoofTruss_Diagonal',(x,y,13.5 if k%2==0 else 14.85),(x+2.925,y,14.85 if k%2==0 else 13.5),.115,.16)
    # longitudinal crane rails carried by corbels on every column
    box('Crane_RunwayRail', (s*15.65,0,11.85),(.25,60,.28),edge,'Structural')
    for y in range(-30,31,6):
        box('Crane_RunwayCorbel',(s*16.55,y,11.52),(2.6,.48,.38),steel,'Structural')
        beam('Crane_CorbelBrace',(s*17.55,y,10.1),(s*15.65,y,11.48),.17)
for ix in range(6):
    for iy in range(10):
        if ix==0 and iy==8: continue
        box('Roof_InsulatedModule_%d_%d'%(ix,iy),(-15+6*ix,-27+6*iy,15.12),(5.94,5.94,.24),steel,'Roof_Modules')
for x in range(-15,16,6):box('RearWall_Module',(x,30.22,7.5),(5.94,.44,15),wall)
box('RearWall_Band',(0,29.96,3),(36,.12,.52),red)
text_obj('RearWall_BayIdentity','ARES  /  07',(0,29.93,9.7),2.35,white)
text_obj('RearWall_FacilityType','FLIGHT MAINTENANCE  //  RED HORIZON',(0,29.90,7.75),.55,yellow)
text_obj('RearWall_Warning','PRESSURE SEAL OFFLINE',(0,29.88,6.75),.32,white)
# service hatch at rear, for functional context
box('Rear_PersonnelDoor',(8,29.89,1.25),(1.3,.16,2.5),dark)
box('Rear_PersonnelDoor_Inset',(8,29.78,1.3),(1.08,.05,2.1),steel)
text_obj('Rear_DoorSign','UTILITIES',(8,29.72,2.85),.23)

# MAIN DOOR: designed opening 20 x 10, damaged clear passage > 13 m x 7 m.
for x in [-14,14]:box('Door_SidePier',(x,-30,7.5),(8,1.1,15),wall)
box('Door_Lintel',(0,-30,12.6),(20,1.1,4.8),steel)
for x in [-10.4,10.4]:
    box('Door_GuideHousing',(x,-29.32,5.25),(.7,.85,10.5),dark)
    tube('Door_HydraulicCylinder',(x,-28.8,.8),(x,-28.8,5.6),.22,steel)
    tube('Door_HydraulicPiston',(x,-28.8,5.4),(x,-28.8,9.5),.105,edge)
    box('Door_TrackAnchor',(x,-28.85,.25),(1,1.2,.5),rust)
for j in range(3):
    box('Door_JammedOverheadLeaf_%d'%j,(-1.35,-29.57,7.95+j*.82),(17.25,.56,.79),red,rot=(0,math.radians(-4),math.radians(1.5)))
    box('Door_LeafStiffener_%d'%j,(-1.35,-29.23,7.95+j*.82),(17.25,.15,.14),edge,rot=(0,math.radians(-4),math.radians(1.5)))
box('Door_BuckledSideLeaf',(8.4,-28.8,3.9),(2.8,.6,7.8),red,rot=(math.radians(-6),math.radians(-8),math.radians(-5)))
for x in range(-9,10,2):box('Door_ThresholdRail',(x,-29.9,.012),(1.7,1.3,.025),edge,bev=.004)
text_obj('Door_Identity','07  //  DEPLOYMENT',(0,-29.38,12.45),1.05,white,rot=(pi/2,0,pi))
# exterior apron and low terrain — real geometry visible through the damaged door
box('Exterior_LaunchApron',(0,-38,-.24),(28,16,.48),floor,'Environment')
for x in [-8,8]:box('Apron_EdgeStripe',(x,-38,.009),(.16,15,.02),yellow,'Environment')
box('Mars_DesertBase',(0,-100,-.6),(260,150,.8),sand,'Environment',.1)
def mound(name,x,y,sx,sy,h,material=sand):
    N=14;verts=[(x,y,h)]
    for ring in [.43,1]:
        for i in range(N):
            a=2*pi*i/N;rr=random.uniform(.88,1.12)
            verts.append((x+sx*ring*cos(a)*rr,y+sy*ring*sin(a)*rr,(h*.52*random.uniform(.7,1.1) if ring<1 else -.006)))
    faces=[]
    for i in range(N):faces.append((0,1+i,1+(i+1)%N));faces.append((1+i,N+1+i,N+1+(i+1)%N,1+(i+1)%N))
    return mesh(name,verts,faces,material,'Environment',0)
mound('Door_DustDrift_West',-9.8,-28,3,6,.7)
mound('Door_DustDrift_East',9.7,-29,3.2,5.5,1.0)
mound('Door_DustTongue',-5,-23,2.2,5,.12)
for i in range(20):
    x=random.uniform(-85,85);y=random.uniform(-115,-53)
    mound('Mars_Ridge_%02d'%i,x,y,random.uniform(8,18),random.uniform(6,13),random.uniform(3,12),rock if i%3==0 else sand)

# FLOOR LOGIC: maintenance rectangle, central tow lane, rear service road.
for x in [-7,7]:floor_line('MaintenanceBay_LongEdge',x,0,.14,17)
for y in [-8.5,8.5]:floor_line('MaintenanceBay_EndEdge',0,y,14,.14)
for y in range(-27,-10,3):floor_line('AircraftTowLane_CenterDash',0,y,.12,1.4,white)
for x in [-6,6]:floor_line('DoorApproach_Edge',x,-20,.09,18,white)
for x in range(-15,16,3):floor_line('RearServiceRoad_Dash',x,16,1.5,.1,white)
for y in [-8.6,8.6]:
    for x in [-6.4,6.4]:
        for k in range(6):box('BayCorner_HazardStripe',(x+(k-2.5)*.17,y,.03),(.10,.72,.012),yellow,bev=.001,rot=(0,0,-.5))
text_obj('Floor_MaintenanceDesignation','SERVICE  07',(0,-9.5,.031),.86,yellow,rot=(0,0,0))
text_obj('Floor_TowWarning','KEEP CLEAR',(0,-17,.031),.6,white,rot=(0,0,0))
text_obj('Floor_StoresDesignation','02 / STORES',(-11,19,.03),.65,yellow,rot=(0,0,0))
for x in [-1.3,1.3]:
    for i in range(8):floor_line('OldLandingGear_Skid',x+random.uniform(-.07,.07),-10-i*1.7,.13,1.1,dark)
# covered maintenance trench under the aft hull; never an unmarked floor hole
box('ServiceTrench_Frame',(0,4,.035),(1.8,5,.07),dark,'Machinery')
gr=box('ServiceTrench_GrateModule',(0,1.6,.087),(1.75,.075,.055),edge,'Machinery',.008)
arr=gr.modifiers.new('Repeated trench grating','ARRAY');arr.count=25;arr.use_relative_offset=False;arr.use_constant_offset=True;arr.constant_offset_displace=(0,.2,0)

# ---------------------------------------------------------------------------
# AIRCRAFT — 11.8 m long, 10.8 m span, 4.65 m maximum height incl. tail.
# Faceted loft, swept armor wings, separate engine internals and landing gear.
# ---------------------------------------------------------------------------
def loft(name,sections,material):
    vs=[]
    for y,w,bot,top in sections:
        vs += [(-w*.67,y,bot),(w*.67,y,bot),(w,y,bot+.22),(w,y,top-.19),(w*.63,y,top),(-w*.63,y,top),(-w,y,top-.19),(-w,y,bot+.22)]
    fs=[tuple(range(7,-1,-1))]
    for j in range(len(sections)-1):
        for k in range(8):fs.append((j*8+k,j*8+(k+1)%8,(j+1)*8+(k+1)%8,(j+1)*8+k))
    fs.append(tuple((len(sections)-1)*8+k for k in range(8)))
    return mesh(name,vs,fs,material)

body=loft('Aircraft_Main',[(-6.2,.22,1.63,2.0),(-4.5,.82,1.43,2.45),(-2.8,1.3,1.42,2.9),(.3,1.45,1.42,2.82),(3.8,1.2,1.6,2.74),(5.3,.9,1.83,2.5)],red)
body['Role']='Primary focal point / retired military strike craft'
loft('Aircraft_BellyKeel',[(-5.4,.32,1.35,1.62),(-2.6,.9,1.13,1.58),(2.8,.88,1.32,1.67),(4.7,.5,1.62,1.91)],dark)
canopy_frame=loft('Aircraft_CanopyArmoredFrame',[(-4.38,.55,2.26,2.50),(-2.4,.94,2.67,3.6),(-.68,.88,2.72,3.48)],edge)
canopy_frame.scale.x=.9;canopy_frame.location.z=-.12
loft('Aircraft_CanopyGlass',[(-4.21,.5,2.4,2.56),(-2.38,.865,2.8,3.59),(-.79,.80,2.87,3.44)],glass)
beam('Aircraft_CanopyCenterSpine',(0,-4.29,2.56),(0,-2.39,3.64),.055,material=dark,collection='Aircraft')
beam('Aircraft_CanopyRearHoop',(-.85,-2.32,3.49),(.85,-2.32,3.49),.075,material=dark,collection='Aircraft')
box('Aircraft_DorsalAccessPlate',(0,1.55,2.89),(1.38,2.8,.12),steel,'Aircraft',.08)
for y in [.5,.9,1.3,1.7,2.1,2.5]:box('Aircraft_DorsalCoolingLouver',(0,y,2.985),(1.05,.13,.11),dark,'Aircraft',.015)

def prism_xy(name,pts,z,thick,material,collection='Aircraft'):
    vs=[(x,y,z) for x,y in pts]+[(x,y,z+thick) for x,y in pts];n=len(pts)
    fs=[tuple(range(n-1,-1,-1)),tuple(range(n,n*2))]
    fs += [(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)]
    return mesh(name,vs,fs,material,collection,.045)
for s in [-1,1]:
    pts=[(s*1.05,-1.5),(s*2.5,-.8),(s*5.4,1.9),(s*5.1,3.1),(s*1.05,2.4)]
    prism_xy('Aircraft_%s_SweptWing'%('Port' if s<0 else 'Starboard'),pts,2.01,.30,red)
    prism_xy('Aircraft_WingLeadingWear',[(s*2.55,-.64),(s*5.32,1.91),(s*5.18,2.09),(s*2.52,-.37)],2.325,.025,edge)
    prism_xy('Aircraft_WingServicePanel',[(s*2.5,.05),(s*4.25,1.5),(s*4,2.55),(s*2.5,2.14)],2.33,.035,steel)
    box('Aircraft_FlapHinge',(s*3.6,2.58,2.35),(1.55,.12,.10),dark,'Aircraft',.015,rot=(0,0,s*.18))
    # engines cylindrical along Y, armored rectangular housings around them
    cyl('Aircraft_EngineCore',(s*2.15,2.15,2.03),.66,5.45,dark,'Aircraft',(0,1,0),24)
    box('Aircraft_EngineArmor',(s*2.15,1.0,2.31),(1.46,3.0,1.04),red,'Aircraft',.17)
    box('Aircraft_IntakeSurround',(s*2.15,-.67,2.18),(1.42,.36,1.2),edge,'Aircraft',.10)
    box('Aircraft_IntakeDark',(s*2.15,-.866,2.18),(1.18,.055,.88),dark,'Aircraft',.05)
    for k in range(6):box('Aircraft_IntakeVane',(s*2.15+(k-2.5)*.17,-.91,2.18),(.045,.035,.80),steel,'Aircraft',.003)
    for y in [2.7,3.25,3.8,4.35,4.8]:
        cyl('Aircraft_EngineBand',(s*2.15,y,2.03),.705,.13,edge,'Aircraft',(0,1,0),24)
    # concentric exhaust retains readable hollow appearance
    cyl('Aircraft_ExhaustRim',(s*2.15,4.97,2.03),.76,.28,steel,'Aircraft',(0,1,0),24)
    cyl('Aircraft_ExhaustRecess',(s*2.15,5.119,2.03),.63,.03,dark,'Aircraft',(0,1,0),24)
    cyl('Aircraft_ExhaustInner',(s*2.15,5.14,2.03),.3,.035,rust,'Aircraft',(0,1,0),16)
    # tail fins with actual thickness, not planes
    vs=[(s*1.3,3.0,2.6),(s*1.3,4.95,2.6),(s*1.85,4.7,4.65),(s*1.85,3.9,4.5)]
    vs += [(x+s*.17,y,z) for x,y,z in vs]
    mesh('Aircraft_CantedTailFin',vs,[(0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)],red)
    # hardpoint with empty rail, gun pod at wing root
    box('Aircraft_EmptyWeaponRail',(s*4.1,1.45,1.79),(.22,1.75,.2),dark,'Aircraft')
    tube('Aircraft_GunBarrel',(s*1.43,-2.3,1.62),(s*1.43,-4.05,1.62),.09,dark,'Aircraft')
    box('Aircraft_GunReceiver',(s*1.43,-1.65,1.68),(.35,1.3,.32),steel,'Aircraft')
    # wing stencils and armoring seams
    text_obj('Aircraft_WingSerial','07',(s*3.8,1.62,2.383),.78,white,(0,0,-s*.3),'Aircraft')
    for j in range(4):box('Aircraft_FuselageArmorSeam',(s*1.41,-.3+j*.72,2.51),(.024,.036,.36),dark,'Aircraft',.002)
    box('Aircraft_RescueStripe',(s*1.07,-2.8,2.49),(.13,.7,.08),yellow,'Aircraft',.01)
# starboard access panel removed: its ribs, conduit and pump remain visible
for j in range(5):beam('Aircraft_ExposedEngineRib',(2.02,2.85+j*.30,2.62),(2.7,2.85+j*.3,2.34),.085,material=rust,collection='Aircraft')
cable('Aircraft_ExposedHydraulicLine',[(2.69,2.4,2.4),(2.93,3.1,2.63),(2.63,4.2,2.24)],.045,yellow,'Aircraft')
# articulated three-point landing gear, tyres touch ground
for name,x,y in [('Nose',0,-4.3),('Port',-2.15,2.7),('Starboard',2.15,2.7)]:
    tube('Aircraft_'+name+'_GearPiston',(x,y,.48),(x,y+.23,1.8),.11,edge,'Aircraft')
    beam('Aircraft_'+name+'_GearBrace',(x,y+.75,1.64),(x,y,.58),.10,material=steel,collection='Aircraft')
    for off in [-.18,.18]:
        cyl('Aircraft_'+name+'_Tyre',(x+off,y,.40),.4,.24,rubber,'Aircraft',(1,0,0),20)
        cyl('Aircraft_'+name+'_WheelHub',(x+off*1.7,y,.40),.18,.018,edge,'Aircraft',(1,0,0),16)
    for yy in [y-.53,y+.53]:box('Aircraft_WheelChock',(x,yy,.11),(.85,.2,.22),yellow,'Machinery',.025)

# ---------------------------------------------------------------------------
# MAINTENANCE: port access platform, starboard robot, overhead engine crane.
# ---------------------------------------------------------------------------
box('MaintenancePlatform_Port_Deck',(-7.65,0,1.57),(2.3,5.8,.16),steel,'Machinery')
for x in [-8.55,-6.75]:
    for y in [-2.3,2.3]:
        beam('MaintenancePlatform_Leg',(x,y,.2),(x,y,1.54),.11,material=steel,collection='Machinery')
        cyl('MaintenancePlatform_Caster',(x,y,.17),.17,.13,rubber,'Machinery',(1,0,0))
    beam('MaintenancePlatform_CrossBrace',(x,-2.3,.35),(x,2.3,1.5),.065,collection='Machinery')
rail('MaintenancePlatform_PortOuter',(-8.8,-2.9),(-8.8,2.9),1.65,'Machinery')
rail('MaintenancePlatform_PortRear',(-8.8,2.9),(-6.5,2.9),1.65,'Machinery')
stairs('MaintenancePlatform_Access',-7.65,-5.6,0,1.65,1.15,10,2.7,'Machinery')
for o in cols['Machinery'].objects:
    if o.name.startswith('MaintenancePlatform_'): o.location.x += .85
stairs_meta[-1]['x'] += .85
# tool bench behind the platform; components are accessible from the inside
box('ToolBench_Worktop',(-10,3.4,1.04),(3.5,.9,.16),edge,'Machinery')
for x in [-11.45,-8.55]:box('ToolBench_Pedestal',(x,3.4,.5),(.45,.8,1),steel,'Machinery')
box('ToolBench_Backboard',(-10,3.84,1.65),(3.5,.08,1.1),dark,'Machinery')
for i in range(7):
    beam('ToolBench_HangingTool',(-11.2+i*.4,3.76,1.45),(-11.2+i*.4,3.76,1.98),.06,material=edge,collection='Props')
    box('ToolBench_ToolHead',(-11.2+i*.4,3.76,1.95),(.19,.06,.1),edge,'Props',.009)
box('ServicePower_Cabinet',(-10,-1,.8),(1.3,.9,1.6),red,'Machinery')
for z in [.5,.7,.9,1.1]:box('ServicePower_CoolingSlot',(-10,-1.46,z),(.9,.025,.055),dark,'Machinery',.001)
cable('PowerCable_ToAircraft',[(-9.4,-1,.4),(-9,-2,.10),(-8.9,-3,.09),(-6.1,-3.3,.09),(-3.5,-2.2,.08),(-1.2,-2.1,1.7)],.032)
# robot positioned to reach the exposed starboard engine
box('Robot_ServiceBase',(6.8,3.7,.25),(1.9,2,.5),yellow,'Machinery',.10)
cyl('Robot_RotaryBase',(6.8,3.7,.73),.60,.5,dark)
robotpoints=[(6.8,3.7,1.0),(6.7,3.7,2.45),(5.2,3.5,3.6),(3.45,3.4,2.87),(2.78,3.55,2.55)]
for i in range(len(robotpoints)-1):
    beam('Robot_ArmSegment_%d'%i,robotpoints[i],robotpoints[i+1],.36 if i<2 else .22,material=yellow,collection='Machinery')
    cyl('Robot_Pivot_%d'%i,robotpoints[i],.28 if i<2 else .18,.47,steel,axis=(0,1,0))
    if i<3:cable('Robot_HydraulicHose',[Vector(robotpoints[i])+Vector((0,.28,0)),Vector(robotpoints[i]).lerp(Vector(robotpoints[i+1]),.5)+Vector((0,.36,.18)),Vector(robotpoints[i+1])+Vector((0,.28,0))],.035)
for s in [-1,1]:beam('Robot_ToolJaw',(2.78,3.55+s*.13,2.55),(2.53,3.55+s*.13,2.43),.075,material=edge,collection='Machinery')
# crane spans both runway rails over the aft aircraft engine; twin wheels on each end
for y in [2.0,3.8]:box('Crane_BridgeGirder',(0,y,11.8),(31.5,.42,.85),yellow,'Machinery')
for x in [-15.65,15.65]:
    box('Crane_EndCarriage',(x,2.9,12.04),(.8,3.2,.65),steel,'Machinery')
    for y in [1.75,4.05]:cyl('Crane_RunwayWheel',(x,y,11.94),.3,.20,dark,'Machinery',(1,0,0))
box('Crane_HoistTrolley',(2.15,2.9,12.28),(2.2,2.6,.56),red,'Machinery')
cyl('Crane_WinchDrum',(2.15,2.9,11.7),.35,1.2,steel,axis=(1,0,0))
for x in [1.85,2.45]:tube('Crane_LoadCable',(x,2.9,11.5),(x,2.9,5.4),.022,dark)
box('Crane_HookBlock',(2.15,2.9,5.2),(.8,.45,.48),yellow,'Machinery')
cable('Crane_UnloadedHook',[(2.15,2.9,5),(2.15,2.9,4.74),(2.4,2.9,4.65),(2.57,2.9,4.88)],.067,edge)
text_obj('Crane_LoadRating','ARES HEAVY INDUSTRIES  /  12 t',(0,1.776,11.86),.4,dark,collection='Machinery')
# removed armor rests on low cradle, itself a functional low cover
box('EnginePanelCradle_Base',(7.7,-3.6,.24),(2.9,1.65,.48),steel,'Machinery')
box('Aircraft_RemovedEngineCowl',(7.7,-3.6,.79),(2.8,1.35,.55),red,'Machinery',.16,rot=(0,.12,0))
for x in [6.7,8.7]:box('EnginePanelCradle_Support',(x,-3.6,.63),(.15,1.5,.38),yellow,'Machinery')

# ---------------------------------------------------------------------------
# VERTICAL ROUTE: 2 flights, landing, continuous east catwalk and control room.
# ---------------------------------------------------------------------------
stairs('EastStair_Lower',13.9,-13,0,2.6,STAIR_WIDTH,15,4.8)
box('EastStair_MidLanding',(13.9,-7.3,2.5),(2.6,1.8,.2),steel,'Structural')
stairs('EastStair_Upper',13.9,-6.4,2.6,5.2,STAIR_WIDTH,15,4.8)
box('EastStair_TopLanding',(13.9,-.5,5.1),(2.6,2.2,.2),steel,'Structural')
for xx in [12.6,15.2]:rail('MidLanding_Guard',(xx,-8.2),(xx,-6.4),2.6)
for x in [12.8,15.0]:
    for y in [-8,-6.6]:beam('StairLanding_Support',(x,y,0),(x,y,2.4),.16)
    for y in [-1.5,.5]:beam('TopLanding_Support',(x,y,0),(x,y,5.0),.18)
# east walk x=12.6..15.2 from y=.6..19.4, with gap in inner guard at control door
box('Catwalk_East',(13.9,10,5.09),(2.6,18.8,.22),steel,'Structural')
for x in [12.65,15.15]:box('Catwalk_LongitudinalBearer',(x,10,4.81),(.2,18.8,.34),edge,'Structural')
for y in [1,5,9,13,17,19.2]:
    box('Catwalk_CrossBearer',(13.9,y,4.84),(2.8,.18,.30),steel,'Structural')
    for x in [12.8,15]:
        box('Catwalk_ColumnFoot',(x,y,.10),(.52,.52,.2),dark,'Structural')
        beam('Catwalk_Column',(x,y,.20),(x,y,4.9),.18)
        beam('Catwalk_KneeBrace',(x,y,3.7),(13.9,y,4.83),.12)
rail('Catwalk_OuterGuard',(15.2,.6),(15.2,19.4),5.2)
rail('Catwalk_InnerGuard_South',(12.6,.6),(12.6,9.65),5.2)
rail('Catwalk_InnerGuard_North',(12.6,11.15),(12.6,19.4),5.2)
rail('Catwalk_NorthEnd',(12.6,19.4),(15.2,19.4),5.2)
rail('TopLanding_OuterGuard',(15.2,-1.6),(15.2,.6),5.2)
rail('TopLanding_InnerGuard',(12.6,-1.6),(12.6,.6),5.2)
for y in [2,6,10,14,18]:box('Catwalk_WalkingStrip',(13.9,y,5.213),(.10,2.5,.018),yellow,'Structural',.001)
# control room extends into the hall, with supported floor and open doorway from catwalk
box('ControlRoom_Floor',(9.6,10.4,5.02),(6,7.2,.36),steel)
box('ControlRoom_Roof',(9.6,10.4,8.8),(6.15,7.35,.23),steel,'Roof_Modules')
for x in [6.8,12.4]:
    for y in [7,13.8]:
        box('ControlRoom_ColumnFoot',(x,y,.12),(.8,.8,.24),dark,'Structural')
        beam('ControlRoom_LoadColumn',(x,y,.24),(x,y,5.0),.29)
        beam('ControlRoom_KneeBrace',(x,y,3.7),(x+(1 if x<9 else -1),y,4.89),.16)
        beam('ControlRoom_FramePost',(x,y,5.2),(x,y,8.7),.16)
# front-facing glazing towards door, side glazing towards aircraft
box('ControlRoom_FrontSill',(9.6,6.84,5.81),(6,.16,1.22),red)
box('ControlRoom_FrontHeader',(9.6,6.84,8.40),(6,.20,.60),steel)
for x in [7.42,8.88,10.34,11.8]:
    box('ControlRoom_FrontGlass',(x,6.85,7.28),(1.38,.028,1.74),window,bev=.001)
    box('ControlRoom_FrontMullion',(x-.71,6.81,7.28),(.065,.12,1.80),edge)
box('ControlRoom_WestSill',(6.65,10.4,5.81),(.17,7.2,1.22),red)
box('ControlRoom_WestHeader',(6.65,10.4,8.4),(.22,7.2,.6),steel)
for y in [7.76,9.52,11.28,13.04]:
    box('ControlRoom_WestGlass',(6.65,y,7.28),(.028,1.66,1.74),window,bev=.001)
    box('ControlRoom_WestMullion',(6.60,y-.87,7.28),(.12,.07,1.8),edge)
box('ControlRoom_BackWall',(9.6,13.96,6.98),(6,.15,3.56),wall)
# east wall leaves a real 1.5 x 2.35 m doorway at y=9.65..11.15
for y,depth in [(8.225,2.85),(12.575,2.85)]:box('ControlRoom_EastWall',(12.52,y,6.98),(.16,depth,3.56),wall)
box('ControlRoom_DoorLintel',(12.52,10.4,8.16),(.2,1.5,1.2),steel)
box('ControlRoom_DoorThreshold',(12.53,10.4,5.21),(.3,1.5,.018),yellow,bev=.001)
text_obj('ControlRoom_FrontSign','OPS  /  07',(9.6,6.725,5.84),.47,white)
for x in [7.5,9.05,10.6]:
    box('ControlConsole_Base',(x,7.55,5.70),(1.3,.85,1),dark,'Machinery')
    box('ControlConsole_Desk',(x,7.46,6.27),(1.42,1,.16),steel,'Machinery',.045,rot=(.17,0,0))
    box('ControlConsole_DisplayHousing',(x,7.75,6.7),(.95,.14,.58),dark,'Machinery',.03,rot=(-.15,0,0))
    box('ControlConsole_StandbyScreen',(x,7.84,6.7),(.8,.02,.43),screen,'Machinery',.01,rot=(-.15,0,0))
    for k in range(3):box('ControlConsole_StatusLine',(x,7.861,6.60+k*.10),(.60-k*.1,.008,.018),cyan,'Props',.001)
    cyl('ControlChair_Pedestal',(x,8.85,5.47),.20,.5,dark,'Props')
    box('ControlChair_Seat',(x,8.85,5.75),(.6,.6,.13),dark,'Props')
    box('ControlChair_Back',(x,9.10,6.08),(.6,.13,.64),dark,'Props')
box('ControlRoom_Rack',(11.6,13.35,6.28),(1.2,.75,2.1),dark,'Machinery')
for z in [5.55,5.85,6.15,6.45,6.75]:box('ControlRoom_ServerTray',(11.6,12.95,z),(1.05,.04,.19),steel,'Machinery')
light('ControlRoom_CeilingGlow',(9.6,10,8.5),(.18,.66,.72),550,3,(9.6,9,5.5))

# NARROW WEST SERVICE AISLE: columns/wall at -18; racks at -14.5, 2.1m clear.
for y in [-11,-7,-3]:
    box('West_ServiceManifold',(-14.45,y,1.13),(1.6,2.3,2.26),steel,'Machinery',.07)
    for z in [.6,1,1.4,1.8]:box('West_ManifoldAccess',(-15.28,y,z),(.04,1.9,.3),dark,'Machinery')
    cyl('West_ManifoldValve',(-15.4,y,1.1),.17,.08,red,axis=(1,0,0))
for z in [3.65,4.05]:
    tube('West_WallPipe',(-17.64,-24,z),(-17.64,21,z),.1,edge)
    for y in range(-24,22,3):box('West_PipeClamp',(-17.7,y,z),(.4,.13,.4),rust,'Machinery')
text_obj('West_ServiceAisleSign','SERVICE ACCESS',(-17.80,-15,2.5),.32,white,rot=(pi/2,0,pi/2))

# STORAGE: small, functional racks and transport crates in rear-west quarter.
def crate(name,x,y,z=0,w=1.5,d=1.0,h=.95,material=steel):
    box(name+'_Body',(x,y,z+h/2),(w,d,h),material,'Props',.08)
    box(name+'_Lid',(x,y,z+h-.035),(w+.05,d+.05,.11),edge,'Props',.025)
    for xx in [x-w*.34,x+w*.34]:
        box(name+'_ReinforcingBand',(xx,y,z+h/2),(.075,d+.08,h+.015),dark,'Props',.01)
    box(name+'_IDLabel',(x,y-d/2-.008,z+h*.6),(w*.4,.013,.17),yellow,'Props',.002)
    for xx in [x-w*.35,x+w*.35]:box(name+'_Foot',(xx,y,z+.055),(.17,d,.11),dark,'Props',.01)

for rid,y in enumerate([22.2,26.7]):
    for x in [-15.8,-10.2]:
        for yy in [y-.8,y+.8]:beam('StorageRack_%d_Upright'%rid,(x,yy,0),(x,yy,3.95),.12,material=edge,collection='Props')
    for z in [.18,1.5,2.85]:
        box('StorageRack_%d_Shelf'%rid,(-13,y,z),(5.85,1.8,.12),steel,'Props')
        box('StorageRack_ShelfLip',(-13,y-.89,z+.07),(5.85,.05,.20),yellow,'Props')
        for j,x in enumerate([-15,-13,-11]):
            if rid==0 and z>2 and j==1:
                cyl('Storage_SpareTurbine',(x,y,z+.55),.48,1.2,steel,'Props',(0,1,0),20)
                cyl('Storage_TurbineRecess',(x,y-.61,z+.55),.37,.03,dark,'Props',(0,1,0))
            else:crate('Storage_Ammo_%d_%d_%d'%(rid,int(z*10),j),x,y,z+.06,1.55,1.2,.87,red if j==1 else steel)
    beam('StorageRack_Diagonal',(-15.8,y+.8,.2),(-10.2,y+.8,3.85),.065,material=steel,collection='Props')
text_obj('Stores_Identification','02  /  ORDNANCE',(-13,29.93,4.4),.72,yellow)
# Three natural cover islands, with routes between them and wing envelope.
crate('Cover_SealedAmmoPallet',-8,-12,0,2.4,1.2,1.15,steel)
crate('Cover_SealedAmmoPalletUpper',-8,-12,1.15,1.65,.95,.6,red)
crate('Cover_TransitSpares',6,-11,0,2.6,1.3,1.1,red)
box('Cover_EngineTransportCradle',(-6,12,.37),(3.2,1.8,.74),steel,'Machinery')
cyl('Cover_SpareEngine',(-6,12,1.22),.68,2.75,rust,'Machinery',(1,0,0),20)
for x in [-7,-5]:beam('Cover_EngineCradleUpright',(x,11.25,.35),(x,11.25,1.25),.12,material=yellow,collection='Machinery')

# ABANDONMENT: localized structural failure, displaced panels, snapped lights.
# Damage is isolated to west rear (x<-12, y>17) away from the vertical route.
box('Damage_TornWallPanel',(-16.35,21.25,1.3),(.22,4.7,3.1),rust,rot=(.17,-.68,-.10))
beam('Damage_BuckledWallStud',(-17.9,20.3,5.1),(-15.25,21,2.0),.17,material=rust)
beam('Damage_BuckledWallStudReturn',(-15.25,21,2),(-17.6,23.5,.24),.17,material=rust)
box('Damage_FallenRoofPanel',(-14.5,18.2,.36),(4.1,2.5,.18),steel,rot=(.16,.08,-.38))
mound('Damage_InteriorDustPile',-16,21.5,2,3,.45)
for i in range(17):
    x=random.uniform(-17,-12.7);y=random.uniform(17,20.8)
    box('Damage_MetalDebris_%02d'%i,(x,y,.11+random.random()*.06),(random.uniform(.14,.8),random.uniform(.13,.5),.12),rust,'Props',.015,rot=(0,0,random.random()*pi))
# broken mobile lift: deck visibly lists onto a grounded support and debris
box('Damage_MaintenanceLiftChassis',(-11.2,15,.2),(2.6,1.6,.4),steel,'Machinery')
beam('Damage_LiftScissorA',(-12.1,15,.4),(-10.3,15,1.52),.12,material=rust,collection='Machinery')
beam('Damage_LiftScissorB',(-10.3,15,.4),(-11.95,15,1.25),.12,material=rust,collection='Machinery')
box('Damage_TiltedLiftDeck',(-11.2,15,1.45),(2.9,1.8,.16),steel,'Machinery',.03,rot=(0,-.16,.04))
box('Damage_ToppledToolCabinet',(-13.5,17,.60),(1.2,.8,1.3),red,'Props',.04,rot=(0,pi/2,.25))
cable('Damage_HangingPowerCable',[(-17.7,20,12),(-16.8,20,9),(-15.8,20.4,5.6),(-16.15,20.5,4.4)],.045)
cable('Damage_LampSuspensionA',[(-10,20,13.5),(-10,20,10.0)],.023,edge)
cable('Damage_LampSuspensionB',[(-7,20,13.5),(-8,20,8.5)],.023,edge)
beam('Damage_DetachedLightHousing',(-10,20,10),(-8,20,8.5),.26,.42,material=dark,collection='Props')
# small bolts/latches and patches are limited to functional assemblies
for i in range(22):
    x=random.uniform(-6,6);y=random.uniform(-6,7)
    # flat oil stains provide history without obstructing walking space
    if abs(x)<3:mound('Floor_OilStain',x,y,random.uniform(.12,.6),random.uniform(.2,.8),.007,dark)

# HUMAN SCALE MANNEQUIN: maintenance pressure suit, precisely 1.75 m tall.
def human(x,y):
    for sx in [-.13,.13]:
        box('ScaleHuman_Boot',(x+sx,y-.07,.075),(.19,.32,.15),dark,'Props',.04)
        beam('ScaleHuman_Leg',(x+sx,y,.18),(x+sx,y,.84),.145,material=red,collection='Props')
    box('ScaleHuman_Pelvis',(x,y,.88),(.40,.25,.24),dark,'Props',.06)
    box('ScaleHuman_Torso',(x,y,1.20),(.45,.29,.48),yellow,'Props',.075)
    for s in [-1,1]:
        beam('ScaleHuman_UpperArm',(x+s*.28,y,1.37),(x+s*.33,y,1.08),.12,material=red,collection='Props')
        beam('ScaleHuman_Forearm',(x+s*.33,y,1.08),(x+s*.34,y-.08,.87),.105,material=red,collection='Props')
    bpy.ops.mesh.primitive_uv_sphere_add(segments=16,ring_count=8,radius=1,location=(x,y,1.575))
    o=bpy.context.object;o.name='ScaleHuman_Helmet_175cm';o.scale=(.165,.15,.175);link_obj(o,'Props');o.data.materials.append(white)
    box('ScaleHuman_Visor',(x,y-.136,1.60),(.24,.055,.13),glass,'Props',.05)
human(4.8,-7.5)

# PRACTICAL LIGHTS: service pools, dark corners, warm Mars entrance.
for y in [-19,-7,6,19]:
    for x in [-9,9]:
        if x==-9 and y==19:continue
        for yy in [y-.9,y+.9]:tube('Lamp_Hanger',(x,yy,13.5),(x,yy,10.7),.022,edge,'Lighting')
        box('Lamp_IndustrialHousing',(x,y,10.55),(.58,2.5,.25),dark,'Lighting')
        box('Lamp_WorkingDiffuser',(x,y,10.41),(.38,2.28,.028),warm if y==-19 else cyan,'Lighting',.008)
        light('Lamp_Area_%s_%s'%(x,y),(x,y,10.35),(1,.63,.32) if y==-19 else (.52,.76,.84),1700 if y in [-7,6] else 1000,3,(x,y,0),'RECTANGLE',2)
light('Mars_Entrance_Key',(-3,-34,8),(1,.48,.24),16000,13,(0,0,1),'RECTANGLE',8)
light('Aircraft_Service_Key',(-3,-5,9),(.57,.76,1),2800,7,(0,0,1.7))
light('Aircraft_Warm_Rim',(5,7,9),(1,.49,.24),3300,5,(0,0,2))
light('West_RoofBreach_Daylight',(-16,21,14.6),(1,.48,.27),4200,4,(-13,19,0))
light('Hangar_SoftBounce',(0,12,12),(.51,.62,.73),1000,14,(0,12,0))
for y in [-22,-10,2,14,26]:
    for s in [-1,1]:
        box('Wall_EmergencyFixture',(s*17.8,y,3.5),(.18,1,.32),dark,'Lighting')
        box('Wall_EmergencyStrip',(s*17.69,y,3.5),(.025,.82,.08),warm,'Lighting',.001)
world=bpy.data.worlds.new('Mars_DustSky');scene.world=world;world.use_nodes=True
world.node_tree.nodes['Background'].inputs[0].default_value=(.28,.14,.08,1)
world.node_tree.nodes['Background'].inputs[1].default_value=.08
sky=world.node_tree.nodes.new('ShaderNodeBackground');sky.inputs[0].default_value=(.43,.22,.12,1);sky.inputs[1].default_value=.8
lp=world.node_tree.nodes.new('ShaderNodeLightPath');wm=world.node_tree.nodes.new('ShaderNodeMixShader')
world.node_tree.links.new(lp.outputs['Is Camera Ray'],wm.inputs[0]);world.node_tree.links.new(world.node_tree.nodes['Background'].outputs[0],wm.inputs[1]);world.node_tree.links.new(sky.outputs[0],wm.inputs[2]);world.node_tree.links.new(wm.outputs[0],world.node_tree.nodes['World Output'].inputs['Surface'])
sun_data=bpy.data.lights.new('Mars_LowSun','SUN');sun_data.energy=1.5;sun_data.color=(1,.63,.38);sun_data.angle=.12
sun=bpy.data.objects.new('Mars_LowSun',sun_data);cols['Lighting'].objects.link(sun);sun.rotation_euler=(.45,-.5,-.3)

def camera(name,loc,target,lens):
    d=bpy.data.cameras.new(name);o=bpy.data.objects.new(name,d);cols['Cameras'].objects.link(o);o.location=loc;o.rotation_euler=(Vector(target)-o.location).to_track_quat('-Z','Y').to_euler();d.lens=lens;d.clip_end=400;return o
cam1=camera('Camera_01_Player_175cm',(-5,-17,1.75),(.8,3.3,3.6),23)
cam2=camera('Camera_02_Elevated_Layout',(-11,-25,9.8),(1,5,1.7),20)
cam3=camera('Camera_03_ControlRoom',(7.5,10,6.95),(.5,-1,2.8),20)
camplan=camera('Camera_04_Plan_Review',(0,0,75),(0,0,0),35);camplan.data.type='ORTHO';camplan.data.ortho_scale=69
camdoor=camera('Camera_05_DamagedDoor',(9,-12,2.1),(-1,-31,5.3),23)
scene.camera=cam1
for frame,cam in [(1,cam1),(2,cam2),(3,cam3),(4,camplan),(5,camdoor)]:
    marker=scene.timeline_markers.new(cam.name,frame=frame);marker.camera=cam
scene.frame_end=5;scene.frame_set(1)

# Review guides do not appear in render. Routes checked again by independent rays.
routes={
    'Entry_to_aircraft':[(-2,-28,.05),(-2,-17,.05),(0,-10,.05),(0,-8,.05)],
    'Aircraft_circulation':[(0,-8,.05),(5.9,-8,.05),(9.8,-6,.05),(9.8,8.8,.05),(3.5,9.8,.05),(-5.5,9.8,.05),(-12.4,9.8,.05),(-12.4,-6,.05),(-5,-8,.05),(0,-8,.05)],
    'To_stores':[(-5.5,9.8,.05),(-8.5,9.8,.05),(-8.5,17,.05),(-8.5,24,.05),(-13,24.2,.05)],
    'To_stair':[(0,-17,.05),(11,-17,.05),(13.9,-15,.05),(13.9,-13.2,.05)],
    'West_narrow_service':[(-16,-15,.05),(-16,-10,.05),(-16,-2,.05),(-16,4,.05)],
    'Catwalk_to_control':[(13.9,.8,5.23),(13.9,10.4,5.23),(11.7,10.4,5.23),(9,10.4,5.23)]
}
for name,pts in routes.items():
    o=cable('Route_'+name,pts,.04,cyan,'Review_Guides');o.hide_render=True;o.hide_set(True)
    o['purpose']='Design route, capsule clearance checked; unhide only for layout review.'
cols['Review_Guides'].hide_render=True

# Render / viewport setup.
scene.render.engine='CYCLES';scene.cycles.samples=RENDER_SAMPLES
scene.cycles.use_denoising=True;scene.cycles.max_bounces=6
scene.render.resolution_x=RENDER_WIDTH;scene.render.resolution_y=int(RENDER_WIDTH*0.625);scene.render.resolution_percentage=100
scene.render.image_settings.file_format='PNG'
scene.view_settings.view_transform='AgX';scene.view_settings.exposure=-.15
scene.render.film_transparent=False
scene.render.image_settings.color_mode='RGB'
scene['Design']='RED HORIZON / ARES-07 abandoned Martian military hangar'
scene['Dimensions']='60m long x 36m wide x 15m high; metres, Z up'
scene['PlayableRoute']='Ground -> 30 steps / intermediate landing -> 5.2m catwalk -> 1.5m clear control-room doorway'
scene['PrototypeScope']='Architectural / gameplay blockout; no engine navigation or collision setup yet.'
scene['CameraShortcuts']='Timeline frames 1..5 correspond to named cameras; Numpad 0 enters camera. Frame 4 requires Layout_Review view layer.'
# Paint and stencils stay nearly flush with the walking surface.
for o in scene.objects:
    if o.type=='FONT' and o.name.startswith('Floor_'):o.location.z=.004
    if o.name.startswith('BayCorner_HazardStripe'):
        o.location.z=.002;o.scale.z=.25
# Overhead members stay intact in the main scene, but can be excluded in plan.
for cname,parent,prefixes in [
    ('Overhead_Trusses','Structural',('RoofTruss_',)),
    ('Overhead_Crane','Machinery',('Crane_',)),
    ('Overhead_Runways','Structural',('Crane_RunwayRail',)),
    ('Overhead_LightHousings','Lighting',('Lamp_Hanger','Lamp_IndustrialHousing','Lamp_WorkingDiffuser'))]:
    c=bpy.data.collections.new(cname);cols[parent].children.link(c);cols[cname]=c
    for o in list(cols[parent].objects):
        if o.name.startswith(prefixes):link_obj(o,cname)
# A separate view layer provides a truthful roof-off plan without deleting shell.
scene.view_layers[0].name='Main_Scene'
layout=scene.view_layers.new('Layout_Review')
def exclude_collection(layer_collection,name):
    if layer_collection.name==name: layer_collection.exclude=True
    for child in layer_collection.children:exclude_collection(child,name)
exclude_collection(layout.layer_collection,'Roof_Modules')
for name in ['Overhead_Trusses','Overhead_Crane','Overhead_Runways','Overhead_LightHousings']:
    exclude_collection(layout.layer_collection,name)
layout.use=False
for screen_data in bpy.data.screens:
    for area in screen_data.areas:
        if area.type=='VIEW_3D':
            area.spaces.active.clip_end=500
            area.spaces.active.region_3d.view_perspective='CAMERA'
            area.spaces.active.shading.type='MATERIAL'
            area.spaces.active.overlay.show_extras=False
            area.spaces.active.overlay.show_floor=False
            area.spaces.active.overlay.show_relationship_lines=False
bpy.ops.object.select_all(action='DESELECT')
bpy.context.view_layer.objects.active=body;body.select_set(True)
scene.render.filepath=os.path.join(OUT,'01_玩家视角.png')
blend_path=os.path.join(OUT,'Red_Horizon_ARES07_Final.blend')
scene['VerifiedBuild']='ARES07_FINAL_20260907'
with open(__file__,'rb') as f:scene['GeneratorSHA256']=hashlib.sha256(f.read()).hexdigest()
for filename in ['交付说明.md','build_hangar.py','audit_hangar.py']:
    source_path=os.path.join(ROOT,filename)
    if os.path.isfile(source_path):
        t=bpy.data.texts.new(filename)
        with open(source_path) as f:t.write(f.read())
bpy.ops.wm.save_as_mainfile(filepath=blend_path)
print('BUILD_COMPLETE',len(scene.objects),'objects',len(bpy.data.meshes),'meshes',flush=True)

# Machine-readable design measurements for independent validation.
with open(os.path.join(OUT,'design_metrics.json'),'w') as f:
    json.dump({'hangar':[36,60,15],'aircraft_length':11.5,'aircraft_span':10.8,'aircraft_height':4.65,
        'original_door':[20,10],'minimum_jammed_door_passage':[13,7],
        'stairs':stairs_meta,'routes':routes,'catwalk_top':5.2,'catwalk_width':2.6,
        'control_room_door':[1.5,2.35],'human_height':1.75},f,indent=2)
if os.environ.get('RH_BUILD_ONLY')!='1':
    for cam,filename,frame in [(cam1,'01_玩家视角.png',1),(cam2,'02_高处总览.png',2),(cam3,'03_控制室.png',3),(camdoor,'05_损坏机库门.png',5)]:
        scene.frame_set(frame);scene.camera=cam;scene.render.filepath=os.path.join(OUT,filename)
        bpy.ops.render.render(write_still=True)
    scene.view_layers['Main_Scene'].use=False;layout.use=True
    scene.frame_set(4);scene.camera=camplan
    scene.render.resolution_x=1100;scene.render.resolution_y=1600
    scene.render.filepath=os.path.join(OUT,'04_去顶布局检查.png')
    bpy.ops.render.render(write_still=True)
    scene.view_layers['Main_Scene'].use=True;layout.use=False
    scene.frame_set(1);scene.camera=cam1
    scene.render.resolution_x=RENDER_WIDTH;scene.render.resolution_y=int(RENDER_WIDTH*.625)
    scene.render.filepath=os.path.join(OUT,'01_玩家视角.png')
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)
print('FINISHED',flush=True)
