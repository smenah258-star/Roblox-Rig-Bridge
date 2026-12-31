"""Run the Studio update operators in a disposable, factory-startup Blender."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import zipfile
import bpy

root = Path(__file__).resolve().parents[1]
package = root
if "--rrb-zip" in sys.argv:
    package = Path(tempfile.mkdtemp(prefix="rrb-update-"))
    with zipfile.ZipFile(sys.argv[sys.argv.index("--rrb-zip") + 1]) as z:
        z.extractall(package / "blender_extension")
sys.path[:0] = [str(package), str(root / "tests")]
import blender_extension
from blender_extension import addon, cinematic_scene as shot, cinematic_ui as ui, cinematic_lights as lights
from blender_extension.cinematic_update import update_scene
from cinematic_samples import valid_scene, visual_node


def close(a,b):
    assert max(abs(a[i][j]-b[i][j]) for i in range(4) for j in range(4)) < 1e-5, (a,b)


def get(role, identifier):
    objects = [obj for obj in shot.role_objects(origin, role) if obj["rrb_scene_object_id"] == identifier]
    assert len(objects)==1, (role,identifier,len(objects))
    return objects[0]


def counts():
    return tuple(len(store) for store in (bpy.data.objects, bpy.data.collections, bpy.data.materials,
                bpy.data.meshes, bpy.data.armatures, bpy.data.lights, scene.timeline_markers))


def receive(source, refresh=False):
    addon._ensure_state().queue_scene(dict(source, _rrb_update_only=True))
    assert ui.process_queue() and not bpy.ops.rrb.import_cinematic.poll()
    assert bpy.ops.rrb.update_cinematic(refresh=refresh)=={"FINISHED"} and ui._pending is None
    assert "_rrb_update_only" not in shot.cached_scene(scene)


bpy.ops.wm.read_factory_settings(use_empty=True)
addon._start=lambda *args: None
blender_extension.register()
scene=bpy.context.scene
scene.rrb_settings.workflow="CINEMATIC"
scene.rrb_settings.stud_scale=.28
first=valid_scene()
second=first["actors"].pop()
first["atmosphere"]=[dict(kind="Lighting",id="studio",name="Lighting",values=dict(ClockTime=13.))]
origin=shot.import_cinematic_scene(first,stud_scale=.28)
# Just showing the native channels must not suppress the later ClockTime refresh.
lights.organize_channels(get("ATMOSPHERE","studio"),prepare=True)
assert lights.channels_only(get("ATMOSPHERE","studio"))
origin.location.x=7
cam=scene.camera
cam.location.z+=.4
cam.keyframe_insert("location",frame=1)
prop=get("PROP","testProp")
prop.location.x+=1.
prop.keyframe_insert("location",frame=3)
prop.location.x+=2.
prop.keyframe_insert("location",frame=14)
rig=get("ACTOR","player")
rig.keyframe_insert("location",frame=4)
scene.frame_end,scene.render.fps=66,24
scene.frame_set(14)
bpy.context.view_layer.objects.active=rig
bpy.ops.object.mode_set(mode='POSE')
pose=prop.matrix_world.copy()
actions=[obj.animation_data.action for obj in (prop,rig,cam)]
room=get("ENVIRONMENT","room")
floor=get("ENVIRONMENT","floor")
mesh=floor.data
piece=get("PROP_VISUAL","testProp-mesh")
previous=piece.data
initial=room.matrix_basis.copy()
scene.timeline_markers.new("My own marker",frame=32)
added=deepcopy(first)
added["actors"].append(second)
added["atmosphere"][0]["values"]["ClockTime"]=18.
nodes=added["environment"]["nodes"]
nodes[0].update(id="vis-floor", parent_id="vis-room",size=[1.,3.,7.],color=[.3,.1,.2])
nodes[1]["id"]="vis-room"
nodes[1]["local_transform"][0]=6.
nodes[0]["local_transform"][0]=7.
nodes.append(visual_node("vis-new","Sibling",parent="vis-room"))
updated=added["animated_props"][0]
updated["nodes"][0]["id"]="vis-handled"
updated["nodes"][0]["size"]=[1,6,1]
updated["nodes"].append(visual_node("vis-extra","New part",transform=deepcopy(updated["local_transform"])))
additional=deepcopy(first["animated_props"][0])
additional.update(id="later",name="Another prop")
additional["nodes"][0].update(id="vis-other",name="Other")
added["animated_props"].append(additional)
added["sounds"]=[dict(asset_id="rbxassetid://300",name="Fx",channel="VISUAL",source_id="sound",
                       frame=10,end_frame=30,volume=.6,offset=0.)]
matrix=deepcopy(updated["local_transform"])
matrix[0]+=1.
added["lights"]=[dict(id="light",kind="PointLight",name="Lamp",color=[1.,.5,.1],range=10.,brightness=2.,
                      enabled=True,shadows=False,local_transform=matrix,target_id="testProp")]
receive(added)
assert bpy.context.object==rig and bpy.context.mode=="POSE"
bpy.ops.object.mode_set(mode='OBJECT')
assert floor==get("ENVIRONMENT","vis-floor") and floor.data==mesh
assert piece==get("PROP_VISUAL","vis-handled") and piece.data==previous
assert get("ATMOSPHERE","studio")[lights.PREFIX+"ClockTime"]==13
assert get("ENVIRONMENT","vis-new").parent==room
assert get("PROP_VISUAL","vis-extra").parent==prop
assert get("ACTOR","actorB") and get("PROP","later")
close(room.matrix_basis,initial)
close(get("LIGHT","light").matrix_world,pose @ shot._matrix(updated["local_transform"],.28).inverted() @ shot._matrix(matrix,.28,camera=True))
assert (scene.frame_current,scene.frame_end,scene.render.fps)==(14,66,24)
assert len(scene.timeline_markers)==2 and scene.camera==cam
stable=counts()
receive(added)
assert counts()==stable
receive(added,True)
assert counts()==stable, (counts(),stable)
assert floor.data!=mesh and piece.data!=previous
close(room.matrix_basis,shot._matrix(nodes[1]["local_transform"],.28))
close(floor.matrix_world,origin.matrix_world @ shot._matrix(nodes[0]["local_transform"],.28))
assert get("ATMOSPHERE","studio")[lights.PREFIX+"ClockTime"]==18
close(prop.matrix_world,pose)
assert all(ob.animation_data.action==action for ob,action in zip((prop,rig,cam),actions))
assert scene.timeline_markers.get("My own marker") and scene.camera==cam
newmesh=floor.data
receive(added,True)
assert counts()==stable and floor.data==newmesh
assert not shot.validate_blender_scene(origin).errors
result=shot.export_cinematic_animation(origin)
assert len(result["actors"])==len(result["animated_props"])==2 and len(result["sounds"])==1
assert len(result["lights"])==len(result["atmosphere"])==len(result["cameras"])==1
print("Same ID, pose mode, current frame, stable parents, lights, audio, additive and refresh OK")

# A broken attachment fails after meshes, members and cache have been staged.
bad=deepcopy(added)
bad["animated_props"].append(dict(additional,id="fail",nodes=[visual_node("vis-fail","Fail")]))
bad["environment"]["nodes"][0]["size"][0]=9.
bad["environment"]["nodes"][1]["local_transform"][1]=72.
bad["lights"].append(dict(added["lights"][0],id="bad",target_id="missing"))
bad["atmosphere"][0]["values"]["ClockTime"]=2.
old=scene["rrb_cinematic_sources"]
members=shot.expected_members(origin)
for source in (bad,dict(added,scene_id="different")):
    try:
        update_scene(origin,source,refresh=True)
    except ValueError:
        pass
    else:
        raise AssertionError("A broken or unrelated payload was accepted")
    assert counts()==stable and floor.data==newmesh and scene["rrb_cinematic_sources"]==old
    assert shot.expected_members(origin)==members
    assert get("ATMOSPHERE","studio")[lights.PREFIX+"ClockTime"]==18
    close(room.matrix_basis,shot._matrix(nodes[1]["local_transform"],.28))
    assert all(ob.animation_data.action==action for ob,action in zip((prop,rig,cam),actions))

with tempfile.TemporaryDirectory() as folder:
    path=str(Path(folder)/"merged.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path,load_ui=False,use_scripts=False)
    scene=bpy.context.scene
    origin=shot.scene_origin()
    stable=counts()
    receive(added,True)
    assert counts()==stable and len(shot.role_objects(origin,"ACTOR"))==2
    assert get("PROP","testProp").animation_data.action and scene.camera.animation_data.action
    assert len(shot.export_cinematic_animation(origin)["sounds"])==1
# Existing Blender animation, exact OBJ geometry and removed objects stay put.
actor=get("ACTOR","actorB")
free=get("PROP","later")
floor=get("ENVIRONMENT","vis-floor")
floor["rrb_geometry_source"]="studio_scene_obj"
exact_mesh=floor.data
cam=scene.camera
locked=get("ACTOR","player")
original=locked.matrix_basis.copy()
modified=deepcopy(added)
for entry in modified["actors"]:
    for part in entry["rig"]["parts"]:
        part["cframe"][0]+=41.
modified["environment"]["nodes"][0]["size"][2]=20.
modified["environment"]["nodes"].pop()
modified["animated_props"][1]["local_transform"][1]=15.
modified["animated_props"][1]["nodes"][0]["local_transform"][1]=15.
target=modified["actors"][1]["rig"]
target_root=next(p["cframe"] for p in target["parts"] if p["id"]==target["root_part_id"])
receive(modified,True)
close(locked.matrix_basis,original)
close(actor.matrix_basis,shot._matrix(target_root,.28))
close(free.matrix_basis,shot._matrix(modified["animated_props"][1]["local_transform"],.28))
assert floor.data==exact_mesh and get("ENVIRONMENT","vis-new") and scene.camera==cam
# Pre-upgrade scenes may contain many same-name Parts at identical transforms.
legacy=valid_scene()
legacy.update(scene_id="legacy",actors=[],animated_props=[],cameras=[],export_camera=False)
legacy["environment"]["nodes"]=[visual_node("a","Part"),visual_node("b","Part")]
origin=shot.import_cinematic_scene(legacy)
later=deepcopy(legacy)
later["environment"]["nodes"]=[visual_node("vis-a","Part"),visual_node("vis-b","Part"),visual_node("vis-c","Box")]
changes=update_scene(origin,later)
assert changes["added"]==1 and changes["ambiguous"]==2 and len(shot.role_objects(origin,"ENVIRONMENT"))==3
assert update_scene(origin,later)["added"]==0
blender_extension.unregister()
print("RRB_UPDATE_OK: real operators, rollback after late failure, save/reload and export")
