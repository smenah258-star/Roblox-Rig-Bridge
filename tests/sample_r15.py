"""Synthetic Motor6D avatar for isolated Blender control rig / export tests."""
from blender_extension.player_placeholder import player_placeholder_payload


def sample_r15(straight=False, offset=True):
    rig = player_placeholder_payload()
    rig.update(name="R15", parts=[], motors=[], root_part_id="HumanoidRootPart")
    centers = {}

    def cf(v):
        return [*v, 1, 0, 0, 0, 1, 0, 0, 0, 1]

    def delta(a, b):
        return [v - w for v, w in zip(a, b)]

    def add(name, parent, center, size, pivot=None):
        centers[name] = center
        rig["parts"].append(dict(id=name, name=name, class_name="Part", cframe=cf(center), size=list(size),
                                 transparency=float(parent is None), color=([.13,.59,.78] if "Torso" in name
                                 else [.28,.35,.52] if "Leg" in name or "Foot" in name else [.84,.87,.94])))
        if parent:
            rig["motors"].append(dict(id="m"+name, name=name+"Joint", part0_id=parent, part1_id=name,
                                      c0=cf(delta(pivot, centers[parent])), c1=cf(delta(pivot, center))))

    add("HumanoidRootPart", None, (0, 2.4, 0), (2, 2, 1))
    add("LowerTorso", "HumanoidRootPart", (0, 2.2, 0), (1.96,.38,.94), (0,2,0))
    add("UpperTorso", "LowerTorso", (0, 3.2, 0), (2,1.56,1), (0,2.4,0))
    add("Head", "UpperTorso", (0, 4.5, 0), (1.35,.96,1.1), (0,4,0))
    for side, sign in (("Left", -1), ("Right", 1)):
        x, z = 1.5 * sign, 0 if straight else .012
        add(side+"UpperArm", "UpperTorso", (x,3.51,0), (.92,.94,.93), (sign if offset else x,3.76,0))
        add(side+"LowerArm", side+"UpperArm", (x,2.65,0), (.85,.7,.88), (x,3.03,z))
        add(side+"Hand", side+"LowerArm", (x,2.15,0), (.84,.24,.89), (x,2.28,0))
        x = .5 * sign
        add(side+"UpperLeg", "LowerTorso", (x,1.59,0), (.94,.8,.94), (x,2,0))
        add(side+"LowerLeg", side+"UpperLeg", (x,.71,0), (.9,.88,.9), (x,1.17,-z))
        add(side+"Foot", side+"LowerLeg", (x,.12,-.12), (.9,.24,1.19), (x,.25,0))
    return rig
