"""Preview skin for surfaces whose original bind weights were unavailable.

Positions are in armature rest space. The generated groups live only in
Blender. Animation export always uses the original Roblox joint hierarchy.
"""
from .ui_language import tr
from collections import defaultdict

import numpy as np


def _segments(armature, host_name):
    """Follow only Bone descendants of the host, never sibling Motor6D pivots."""
    host = armature.data.bones.get(host_name)
    if not host:
        return []
    stack = list(host.children)
    result = []
    while stack:
        bone = stack.pop()
        if not bone.get("rrb_is_bone", True):
            continue
        children = list(bone.children)
        stack.extend(children)
        head = bone.head_local
        for child in children:
            if (child.head_local - head).length > 1e-6:
                result.append((bone.name, head, child.head_local))
        if not children:
            # A terminal joint still influences the tip beyond its pivot.
            direction = head - bone.parent.head_local
            tail = head + direction * 0.4 if bone.parent != host and direction.length > 1e-6 else bone.tail_local
            result.append((bone.name, head, tail))
    return result


def _weights(vertices, edges, segments):
    """Four nearest joint segments with one smoothing pass along surface edges."""
    n = len(vertices)
    names = list(dict.fromkeys(s[0] for s in segments))
    ids = {name: i for i, name in enumerate(names)}
    width = min(4, len(names))
    nearest = np.empty((n, width), dtype=np.int32)
    influence = np.empty((n, width), dtype=np.float32)
    start = np.asarray([tuple(a) for _, a, _ in segments], dtype=np.float32)
    end = np.asarray([tuple(b) for _, _, b in segments], dtype=np.float32)
    delta = end - start
    length2 = np.maximum((delta * delta).sum(axis=1), 1e-14)
    radius2 = max(float(np.median(length2)) * 0.012, 1e-12)
    # Bound intermediate arrays even for the largest supported rigs.
    step = max(32, 240_000 // len(segments))
    for first in range(0, n, step):
        sl = slice(first, first + step)
        p = vertices[sl, None, :] - start
        projection = np.einsum("vsi,si->vs", p, delta) / length2
        p -= np.clip(projection, 0, 1)[:, :, None] * delta
        dist = np.einsum("vsi,vsi->vs", p, p)
        if len(names) != len(segments):
            # A branching joint can have several segments but only one group.
            combined = np.full((len(p), len(names)), np.inf, dtype=np.float32)
            for i, (name, _, _) in enumerate(segments):
                target = combined[:, ids[name]]
                np.minimum(target, dist[:, i], out=target)
            dist = combined
        idx = np.argpartition(dist, width - 1, axis=1)[:, :width]
        d = np.take_along_axis(dist, idx, axis=1) + radius2
        w = (d.min(axis=1, keepdims=True) / d) ** 2
        nearest[sl] = idx
        influence[sl] = w / w.sum(axis=1, keepdims=True)
    if len(edges):
        # Aggregate only nearby groups. No dense vertex-by-bone weight matrix.
        a, b = edges.T
        dst, src = np.concatenate((a, b)), np.concatenate((b, a))
        count = np.bincount(dst, minlength=n)
        original = influence.copy()
        for column in range(width):
            same = nearest[dst, column, None] == nearest[src]
            adjacent = (same * original[src]).sum(axis=1)
            sums = np.bincount(dst, weights=adjacent, minlength=n)
            influence[:, column] += sums / np.maximum(count, 1)
    influence[influence < 0.005] = 0
    influence /= influence.sum(axis=1, keepdims=True)
    return names, nearest, influence


def bind_estimated(obj, armature, part, names):
    host = part.get("skin_host_id", part["id"])
    segments = _segments(armature, names.get(host, ""))
    if not segments:
        raise ValueError(tr('Для расчёта весов нужен скелет. Отправьте риг из Studio заново.'))
    vertices = np.empty((len(obj.data.vertices), 3), dtype=np.float32)
    edges = np.empty((len(obj.data.edges), 2), dtype=np.int32)
    obj.data.vertices.foreach_get("co", vertices.ravel())
    obj.data.edges.foreach_get("vertices", edges.ravel())
    group_names, nearest, weights = _weights(vertices, edges, segments)
    # Batch writes by group and quantized weight. Distribute the rounding
    # remainder to the largest influence so every vertex still sums to one.
    amounts = np.rint(weights * 1024).astype(np.int32)
    amounts[np.arange(len(vertices)), weights.argmax(axis=1)] += 1024 - amounts.sum(axis=1)
    buckets = defaultdict(list)
    for vertex, column in zip(*np.nonzero(amounts)):
        buckets[int(nearest[vertex, column]), int(amounts[vertex, column])].append(int(vertex))
    obj.vertex_groups.clear()
    groups = {i: obj.vertex_groups.new(name=group_names[i]) for i in sorted({key[0] for key in buckets})}
    for (index, amount), rows in buckets.items():
        groups[index].add(rows, amount / 1024, "REPLACE")
    obj["rrb_weight_source"] = "estimated"
