"""Feasibility check (not product code): project.json -> OTIO (scenes as pre-rendered clips) -> simulated external edit -> ops."""
import json, sys, opentimelineio as otio
D=sys.argv[1]; P=json.load(open(D+"/project.json"))
FPS=P["format"]["fps"]; RT=lambda s: otio.opentime.RationalTime(round(s*FPS),FPS); TR=lambda a,d: otio.opentime.TimeRange(RT(a),RT(d))
durs={"6e7ada22":6.1,"fd9e20fc":2.5,"a23e842c":4.1}
T=otio.schema.Timeline(name=P["title"],global_start_time=RT(0))
T.metadata["videomk"]={"schema":"videomk.otio-profile/1","project_id":P["project_id"],"rev":P["rev"],"project":"project.json"}
V=otio.schema.Track(name="Scenes",kind=otio.schema.TrackKind.Video); A=otio.schema.Track(name="Narration",kind=otio.schema.TrackKind.Audio)
T.tracks.extend([V,A]); t=0
for i,b in enumerate(P["beats"]):
    d=durs[b["id"]]
    c=otio.schema.Clip(name=f'{b["id"]}|{b["scene"]["type"]}',media_reference=otio.schema.ExternalReference(target_url=f'renders/scenes/{b["id"]}.mp4',available_range=TR(0,d+0.4)),source_range=TR(0.2,d))
    c.metadata["videomk"]={"beat_id":b["id"],"scene_type":b["scene"]["type"],"pointer":f'/beats/{i}'}
    c.markers.append(otio.schema.Marker(name=b["narration"][:40] or "(silent)",marked_range=TR(0.2,0)))
    if i>0: V.append(otio.schema.Transition(name="fade",transition_type=otio.schema.TransitionTypes.SMPTE_Dissolve,in_offset=RT(0.2),out_offset=RT(0.2)))
    V.append(c)
    if b.get("audio"):
        A.append(otio.schema.Clip(name=f'{b["id"]}|narration',media_reference=otio.schema.ExternalReference(target_url=f'media/narration/{b["audio"]["asset"]}.flac',available_range=TR(0,b["audio"]["duration_s"])),source_range=TR(0,b["audio"]["duration_s"])))
    else: A.append(otio.schema.Gap(source_range=TR(0,d)))
otio.adapters.write_to_file(T,D+"/example.otio")
for n,e in (("fcp_xml","fcp7.xml"),("cmx_3600","edl"),("xges","xges")):
    otio.adapters.write_to_file(T.clone(),f"{D}/example.{e}",adapter_name=n)
# --- simulated external edit: shorten scene 2 to 1.5 s, delete scene 3, reorder nothing
E=otio.adapters.read_from_file(D+"/example.otio")
v=[c for c in E.tracks[0] if isinstance(c,otio.schema.Clip)]
v[1].source_range=TR(0.2,1.5)       # a human trimmed the clip in Resolve
v[2].parent().remove(v[2])         # and deleted the last one
otio.adapters.write_to_file(E,D+"/edited.otio")
# --- re-import: diff by beat id -> ops
orig={c.name.split("|")[0]:c for c in T.tracks[0] if isinstance(c,otio.schema.Clip)}
R=otio.adapters.read_from_file(D+"/edited.otio")
new={c.name.split("|")[0]:c for c in R.tracks[0] if isinstance(c,otio.schema.Clip)}
ops=[]
for bid,c in orig.items():
    if bid not in new: ops.append({"op":"delete_beat","id":bid})
    elif abs(new[bid].source_range.duration.to_seconds()-c.source_range.duration.to_seconds())>1/FPS:
        ops.append({"op":"set_hold" if not P["beats"][[b["id"] for b in P["beats"]].index(bid)]["narration"] else "unsupported_trim","id":bid,"seconds":round(new[bid].source_range.duration.to_seconds(),2)})
print(json.dumps(ops))
