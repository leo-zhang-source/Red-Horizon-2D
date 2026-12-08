"""Independent geometry checks against the saved Blender scene, not input only."""
import bpy, os, json, math
from mathutils import Vector

ROOT=os.path.dirname(os.path.abspath(__file__))
OUT=os.path.join(ROOT,'输出')
with open(os.path.join(OUT,'design_metrics.json')) as f:design=json.load(f)
scene=bpy.context.scene
dg=bpy.context.evaluated_depsgraph_get()
checks=[]
def record(name,ok,detail):checks.append(dict(check=name,pass_check=bool(ok),detail=detail))
def cast(a,b):
    a,b=Vector(a),Vector(b);delta=b-a
    if delta.length<.00001:return None
    hit,co,no,index,obj,matrix=scene.ray_cast(dg,a,delta.normalized(),distance=delta.length)
    return (obj.name,list(co)) if hit else None

required=['Architecture','Aircraft','Machinery','Props','Structural','Environment','Lighting']
record('Required collections',all(n in bpy.data.collections for n in required),required)
bad=[o.name for o in scene.objects if o.name.startswith(('Cube.','Cylinder.','Sphere.','Plane.'))]
record('Meaningful object names',not bad,bad)
record('Metric units',scene.unit_settings.system=='METRIC' and scene.unit_settings.scale_length==1,'1 Blender unit = 1 metre')
record('Final saved build identity',scene.get('VerifiedBuild')=='ARES07_FINAL_20260907',{'file':bpy.data.filepath,'tag':scene.get('VerifiedBuild'),'generator_sha256':scene.get('GeneratorSHA256')})
corners=[]
for o in bpy.data.collections['Aircraft'].objects:
    if o.type=='MESH':corners.extend(o.matrix_world @ Vector(v) for v in o.bound_box)
mins=[min(v[i] for v in corners) for i in range(3)];maxs=[max(v[i] for v in corners) for i in range(3)]
dims=[round(maxs[i]-mins[i],3) for i in range(3)]
record('Aircraft dimensions',8<=dims[1]<=12 and dims[0]<13 and maxs[2]<7,{'xyz_m':dims,'max_height':maxs[2]})
record('Landing gear grounded',abs(mins[2])<.03,{'lowest_aircraft_point':mins[2]})
record('Human-height camera',abs(bpy.data.objects['Camera_01_Player_175cm'].location.z-1.75)<.001,'1.75m')

# The clear door is sampled through the wall thickness using the full craft span.
door_hits=[]
for x in [-5.5,-4,-2,0,2,4,5.5]:
    for z in [.15,1,2,3,4,4.75]:
        h=cast((x,-32,z),(x,-27.5,z))
        if h:door_hits.append(h)
record('Aircraft can pass jammed door',not door_hits,door_hits or '11m span x 4.75m height clear through door thickness')

# 70cm wide standing corridor. Horizontal sweeps at 4 body heights,
# followed by floor and vertical headroom samples every <=0.6 metres.
route_results={}
for name,points in design['routes'].items():
    collisions=[];floor_gaps=[];head_hits=[];samples=0
    for a0,b0 in zip(points,points[1:]):
        a,b=Vector(a0),Vector(b0);v=b-a;side=Vector((-v.y,v.x,0)).normalized()
        for height in [.16,.55,1.1,1.70]:
            for off in [-.35,0,.35]:
                p=a+side*off+Vector((0,0,height));q=b+side*off+Vector((0,0,height))
                h=cast(p,q)
                if h:collisions.append(h)
        n=math.ceil(v.length/.6)
        for k in range(n+1):
            p=a.lerp(b,k/n);samples+=1
            floorhit=cast(p+Vector((0,0,.1)),p-Vector((0,0,.18)))
            if not floorhit:floor_gaps.append(list(p))
            hh=cast(p+Vector((0,0,.15)),p+Vector((0,0,1.8)))
            if hh:head_hits.append(hh)
    result={'swept_clearance_width_m':.7,'floor_samples':samples,'collisions':collisions,'floor_gaps':floor_gaps,'headroom_hits':head_hits}
    route_results[name]=result
    record('Route / '+name,not(collisions or floor_gaps or head_hits),result)

for st in design['stairs']:
    errors=[]
    for k in range(st['n']):
        y=st['y']+(k+.5)*st['tread'];top=st['z0']+(k+1)*st['rise']
        for dx in [-.35,0,.35]:
            a=(st['x']+dx,y,top+.14);b=(st['x']+dx,y,top-.2)
            h=cast(a,b)
            if not h or abs(h[1][2]-top)>.035:errors.append({'step':k,'expected_top':top,'hit':h})
            hh=cast((st['x']+dx,y,top+.15),(st['x']+dx,y,top+1.85))
            if hh:errors.append({'step':k,'headroom':hh})
    record('Stairs / '+st['name'],not errors and st['rise']<=.18 and st['tread']>=.26,{'rise_m':st['rise'],'tread_m':st['tread'],'width_m':st['width'],'errors':errors})

# Continuous landing and platform edges: elevations must agree, no extra riser.
connections=[('Lower flight to mid landing',(13.9,-8.18,2.6),(13.9,-6.43,2.6)),
             ('Upper flight to top landing',(13.9,-1.58,5.2),(13.9,.59,5.2)),
             ('Top landing to catwalk',(13.9,.55,5.2),(13.9,.8,5.2)),
             ('Catwalk through control doorway',(13.9,10.4,5.2),(11.6,10.4,5.2))]
for name,a,b in connections:
    errs=[]
    for k in range(21):
        p=Vector(a).lerp(Vector(b),k/20);h=cast(p+Vector((0,0,.12)),p-Vector((0,0,.12)))
        if not h or abs(h[1][2]-p.z)>.04:errs.append(h)
    record('Connection / '+name,not errs,errs or 'Walking surfaces continuous within 4cm tolerance')

record('Stair array counts',[len([m for m in o.modifiers if m.type=='ARRAY']) for o in scene.objects if '_TreadModule' in o.name]==[1,1,1],
       {o.name:[m.count for m in o.modifiers if m.type=='ARRAY'] for o in scene.objects if '_TreadModule' in o.name})
supports=[o for o in scene.objects if o.name.startswith(('Catwalk_Column','ControlRoom_LoadColumn','TopLanding_Support')) and 'Foot' not in o.name]
record('Supported elevated structures',len(supports)>=20,{'load_columns':len(supports),'footings':'Floor anchored with knee braces and under-deck bearers'})
features=['Aircraft_Main','Robot_ServiceBase','Crane_HoistTrolley','ControlRoom_Floor','Catwalk_East','Door_BuckledSideLeaf','Damage_TornWallPanel','Damage_TiltedLiftDeck','Damage_DetachedLightHousing','Door_DustDrift_West','StorageRack_0_Shelf']
record('Required functional / abandonment areas',all(n in bpy.data.objects for n in features),features)
stats={'objects':len(scene.objects),'meshes':len(bpy.data.meshes),'shared_mesh_instances':sum(1 for o in scene.objects if o.type=='MESH' and o.data.users>1),
       'cameras':len([o for o in scene.objects if o.type=='CAMERA']),
       'evaluated_triangles':sum(sum(len(p.vertices)-2 for p in o.evaluated_get(dg).data.polygons) for o in scene.objects if o.type=='MESH')}
report={'passed':all(c['pass_check'] for c in checks),'checks':checks,'stats':stats,
        'scope':'Geometric route sweeps and measurement checks; not an engine playtest or complete mesh intersection proof.'}
with open(os.path.join(OUT,'geometry_audit.json'),'w') as f:json.dump(report,f,indent=2,ensure_ascii=False)
for c in checks:print(('PASS' if c['pass_check'] else 'FAIL'),c['check'],json.dumps(c['detail'],ensure_ascii=False)[:900])
print('AUDIT_RESULT',report['passed'],stats)
