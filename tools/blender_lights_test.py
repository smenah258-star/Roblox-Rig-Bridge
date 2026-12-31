"""Isolated native Blender export and control tests for local lights."""
from pathlib import Path
import sys, json, tempfile, zipfile
import bpy
root = Path(__file__).resolve().parents[1]
package = root
if "--rrb-zip" in sys.argv:
    package = Path(tempfile.mkdtemp(prefix="rrb-light-test-"))
    with zipfile.ZipFile(sys.argv[sys.argv.index("--rrb-zip") + 1]) as z:
        z.extractall(package / "blender_extension")
sys.path[:0] = [str(package), str(root/"tests")]
import blender_extension
from blender_extension import cinematic_lights as l
from blender_extension.cinematic_scene import import_cinematic_scene, export_cinematic_animation, role_objects, actor_entries
from cinematic_samples import valid_scene
from blender_extension import addon
bpy.ops.wm.read_factory_settings(use_empty=True)
addon._start = lambda *args: None
blender_extension.register()
for kind, fields in l.ATMOSPHERE_FIELDS.items():
    data = {"rrb_scene_role": "ATMOSPHERE", "rrb_light_kind": kind, **{l.PREFIX+k: 1 for k in fields}}
    assert dict(l.editable_fields(data)) == {k: k for k in fields}
scene=bpy.context.scene
scene.rrb_settings.workflow = 'CINEMATIC'
payload=valid_scene()
rig=payload["actors"][0]
prop=payload["animated_props"][0]
payload["lights"]=[]
for i,kind in enumerate(l.KINDS):
    data=dict(id="lamp"+str(i), name="Test"+str(i),kind=kind,color=[.2,.7,1.], range=35.0,brightness=3., enabled=True,shadows=False,local_transform=[2,4,6,1,0,0,0,1,0,0,0,1])
    if i==0: data.update(target_id=rig["id"], part_id=rig["rig"]["parts"][-1]["id"])
    if i==1: data.update(target_id=prop["id"],angle=45.)
    if i==2: data.update(angle=90.,width=4.,height=1.)
    payload["lights"].append(data)
payload["atmosphere"]=[
    dict(kind="Lighting",id="studioLighting",name="Lighting",values=dict(ClockTime=23.,GlobalShadows=True,Ambient=[0.,.5,.9])),
    dict(kind="Atmosphere",id="horizon",name="Blue haze",values=dict(Density=.3,Haze=1.2,Color=[1.,.6,.4]))
]
origin=import_cinematic_scene(payload,stud_scale=.28)
scene.frame_set(0)
lights=role_objects(origin,"LIGHT")

def close(a, b, eps=2e-5):
    assert len(a)==len(b) and max(abs(x-y) for x,y in zip(a,b)) < eps, (a,b)


def tracks(data):
    return {item["name"]:item["keyframes"] for item in data["lights"]}


assert len(lights)==3
for lamp, expected in zip(lights,payload["lights"]):
    assert lamp.type=='LIGHT' and lamp.data.type == l.KINDS[expected["kind"]]
    assert lamp.data.energy > 0 and abs(lamp.data.cutoff_distance-9.8)<1e-4
    assert all(fc.driver.is_valid for fc in lamp.data.animation_data.drivers)
static=export_cinematic_animation(origin)
for entry, expected in zip(static["lights"],payload["lights"]):
    assert len(entry["keyframes"])==1 and entry["kind"]==expected["kind"]
    key=entry["keyframes"][0]
    close(key["cframe"], expected["local_transform"])
    close(key["color"], expected["color"])
    for prop_key in ("enabled","shadows","brightness","range","angle","width","height"):
        assert key.get(prop_key)==expected.get(prop_key)
print("Light types, native preview drivers, non-unit scale and static track compression OK")

op=bpy.ops.rrb.cinematic_light
# Same-scene import only adds missing items from a real Studio package.
import copy
from blender_extension.cinematic_scene import add_scene_media
updated=copy.deepcopy(payload)
for i,name in enumerate(("PointLight","SpotLight","SurfaceLight")):
    record=dict(payload["lights"][i],name=name,id="external-"+name)
    record.pop("target_id",None)
    record.pop("part_id",None)
    updated["lights"].append(record)
updated["sounds"]=[dict(asset_id="rbxassetid://300",name="Fx",channel="VISUAL",speed=1.5,looped=True,
    source_id="existing",frame=0,end_frame=30,volume=.6,offset=0.)]
assert add_scene_media(origin,updated)==(3,0,1)
assert add_scene_media(origin,updated)==(0,0,0)
assert len(role_objects(origin,"LIGHT"))==6
def choose(name):
    assert op(command="SELECT",name_key=name)=={"FINISHED"}
    return bpy.context.active_object

def prepare(obj):
    assert op(command="CHANNELS")=={"FINISHED"}
    curves = l.cinematic_props._curves(obj)
    assert curves and all(c.group and not c.keyframe_points for c in curves)
    assert l.channels_only(obj) and l.static(obj,origin)
    assert op(command="CHANNELS")=={"FINISHED"}
    assert len(curves)==len(l.cinematic_props._curves(obj))
    return curves

for name,prop,value in (("Lighting","ClockTime",1.),("Blue haze","Density",.8)):
    scene.frame_set(0)
    obj=choose(name)
    curves=prepare(obj)
    assert all(c.data_path.startswith('["rrb_light_') for c in curves)
    assert op(command="KEY")=={"FINISHED"}
    assert not l.channels_only(obj)
    scene.frame_set(10)
    obj["rrb_light_"+prop]=value
    assert op(command="KEY")=={"FINISHED"}
scene.frame_set(0)
choose("SpotLight")
spot=bpy.context.active_object
curves=prepare(spot)
assert {c.group.name for c in curves} >= {"Brightness","Color","Angle","Location"}
camera=role_objects(origin,"CAMERA")[0]
scene.rrb_light_target=camera
assert op(command="SNAP")=={"FINISHED"}
close(spot.matrix_world.translation, camera.matrix_world.translation)
camera.keyframe_insert("location",frame=0)
camera.location.x+=2.8
camera.keyframe_insert("location", frame=30)
handle=role_objects(origin,"PROP")[0]
handle.keyframe_insert("location", frame=0)
handle.location.z+=1.4
handle.keyframe_insert("location",frame=30)
player=actor_entries(origin)[0]
arm=player["source"]
bone=arm.pose.bones[player["rig"]["bone_name_by_part"][rig["rig"]["parts"][-1]["id"]]]
bone.rotation_mode="XYZ"
bone.keyframe_insert("rotation_euler",frame=0)
bone.rotation_euler.z+=.56
bone.keyframe_insert("rotation_euler",frame=30)
scene.frame_set(0)
assert op(command="KEY")=={"FINISHED"}
scene.frame_set(9)
spot["rrb_light_enabled"]=False
spot["rrb_light_color"]=[1.,0.,.2]
spot["rrb_light_shadows"]=True
spot["rrb_light_brightness"]=9.
spot["rrb_light_range"]=33.
spot["rrb_light_angle"]=121.
assert op(command="KEY")=={"FINISHED"}
scene.frame_set(10)
assert not spot.data.energy and spot.data.use_shadow
out=export_cinematic_animation(origin,sample_step=5)
assert scene.frame_current==10
assert out["sounds"][0]["speed"]==1.5 and out["sounds"][0]["looped"] and out["sounds"][0]["source_id"]=="existing"
density=next(x for x in out["atmosphere"] if x["id"]=="horizon")["keyframes"][-1]["values"]["Density"]
assert abs(density-.8)<1e-6, density
authored=tracks(out)
pose=authored[spot.name]
assert {8,9}<={k["frame"] for k in pose}
switch=next(k for k in pose if k["frame"]==9)
assert not switch["enabled"] and switch["shadows"] and switch["brightness"]==9 and switch["range"]==33 and switch["angle"]==121
close(switch["color"],[1,0,.2])
for key in pose:
    cam=next(k for k in out["cameras"][0]["keyframes"] if k["frame"]==key["frame"])
    close(key["cframe"],cam["cframe"])
assert len(authored["Test2"])==1
assert abs(authored["Test1"][-1]["cframe"][1]-9)<1e-4
assert authored["Test0"][0]["cframe"]!=authored["Test0"][-1]["cframe"]
print("Camera, prop, actor, sparse key transitions and stepped booleans OK")
before=spot.matrix_world.copy()
assert op(command="DETACH")=={"FINISHED"}
close(spot.matrix_world.translation,before.translation)
assert spot.parent == origin
scene.frame_set(30)
close(spot.matrix_world.translation,before.translation)
scene.frame_set(0)
choose("PointLight")
extra=bpy.context.active_object
scene.rrb_light_target=arm
scene.rrb_light_bone=bone.name
before=extra.matrix_world.copy()
assert op(command="BIND")=={"FINISHED"}
close(before.translation,extra.matrix_world.translation)
assert extra["rrb_light_actor"]==player["id"]
assert op(command="DETACH")=={"FINISHED"}
assert extra.parent==origin
scene.rrb_light_target=handle
assert op(command="SNAP")=={"FINISHED"}
close(extra.matrix_world.translation,handle.matrix_world.translation)
choose("SurfaceLight")
assert bpy.context.active_object.data.type=="AREA"
surface=bpy.context.active_object
surface.keyframe_insert(data_path=l._path("brightness"),frame=4,group="Яркость")
surface.keyframe_insert(data_path=l._path("range"),frame=5,group="Artist")
assert op(command="CHANNELS")=={"FINISHED"}
old={c.data_path:c for c in l.cinematic_props._curves(surface) if c.keyframe_points}
assert len(old)==2 and old[l._path("range")].group.name=="Artist"
assert old[l._path("brightness")].group.name=="Brightness"
assert old[l._path("brightness")].keyframe_points[0].co.x==4
assert not l.channels_only(surface)

marker=bpy.data.objects.new("Start",None)
scene.collection.objects.link(marker)
marker.location.x=2.8
origin["rrb_player_start_object"]=marker.name
placed=export_cinematic_animation(origin)
aligned=tracks(placed)
old=out["actors"][0]["root_motion"]["keyframes"][0]["cframe"]
new=placed["actors"][0]["root_motion"]["keyframes"][0]["cframe"]
assert abs(new[0]-10)<.001
assert abs(aligned["Test0"][0]["cframe"][0]-authored["Test0"][0]["cframe"][0]-(new[0]-old[0]))<.001
close(aligned["Test2"][0]["cframe"],authored["Test2"][0]["cframe"])
print("Bind, detach, snap and custom player start compensation OK")
(root/"artifacts"/"cinematic_lights_roundtrip.json").write_text(json.dumps(out),encoding="utf-8")
# Verify native parenting, custom properties, drivers and keys survive a .blend
# round trip with script auto-execution disabled. Use only the isolated test dir.
from blender_extension.cinematic_scene import scene_origin
with tempfile.TemporaryDirectory() as test_dir:
    path = str(Path(test_dir)/"lights.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False)
    origin = scene_origin()
    bpy.context.scene.frame_set(0)
    loaded = role_objects(origin, "LIGHT")
    assert len(loaded) == len(placed["lights"])
    for lamp in loaded:
        assert lamp.parent and all(c.driver.is_valid for c in lamp.data.animation_data.drivers)
    assert bpy.ops.rrb.cinematic_light(command="SELECT",name_key="SpotLight")=={"FINISHED"}
    assert bpy.context.active_object.data.energy > 0
    bpy.context.scene.frame_set(9)
    assert bpy.context.active_object.data.energy == 0
    again = tracks(export_cinematic_animation(origin))
    assert again.keys() == aligned.keys()
    for name, keys in again.items():
        assert [key["frame"] for key in keys] == [key["frame"] for key in aligned[name]]
        for key, saved in zip(keys, aligned[name]):
            close(key["cframe"],saved["cframe"])
            assert key["enabled"] == saved["enabled"]
print("Scene selection, keyed controls, driver and binding persistence OK")
# A scene with just one media role does not need a dummy Actor or camera.
for role in ("sounds","atmosphere","lights"):
    only=valid_scene()
    only.update(scene_id="isolated-"+role,actors=[],animated_props=[],export_camera=False,cameras=[])
    only["environment"]["nodes"]=[]
    only[role]=copy.deepcopy(updated[role][-1:])
    target=import_cinematic_scene(only)
    result=export_cinematic_animation(target)
    assert len(result[role])==1 and not any(result[k] for k in ("actors","animated_props","cameras"))
    if role=="sounds":
        from blender_extension import cinematic_sounds as cues
        current=bpy.context.scene
        cues.add(current,target,"Old marker","301",17,volume=.06)
        only["sounds"].append(dict(only["sounds"][0],asset_id="rbxassetid://301",source_id="door"))
        assert add_scene_media(target,only)==(0,0,0)
        kept=cues.collect(current,target)[-1]
        assert kept["source_id"]=="door" and kept["frame"]==17 and abs(kept["volume"]-.06)<1e-6
blender_extension.unregister()
print("RRB_BLENDER_LIGHTS_OK")
