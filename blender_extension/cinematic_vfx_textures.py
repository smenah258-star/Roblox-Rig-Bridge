"""Packed Studio VFX images, deterministic atlas sampling and textured viewport drawing."""

from hashlib import sha256
import math
from typing import NamedTuple

import bpy
from mathutils import Vector


def load_images(source, records):
    """Resolve references within one packet, sharing packed images by content across updates."""
    from .rig_import import _create_embedded_images
    if not source or not source.get("vfx_textures"):
        return {}
    refs = {r.get("preview", {}).get("texture_ref") for r in records}
    cached = {img.get("rrb_vfx_digest"): img for img in bpy.data.images
              if img.get("rrb_vfx_digest") and img.packed_file and not img.is_dirty}
    result = {}
    for record in source["vfx_textures"]:
        key = record["id"]
        if key not in refs:
            continue
        digest = sha256(f'{record["width"]}x{record["height"]}:'.encode())
        digest.update(record["rgba_base64"].encode())
        fingerprint = digest.hexdigest()
        image = cached.get(fingerprint)
        if image is None:
            # Preserve the original straight RGBA samples for the viewport shader.
            try:
                image = _create_embedded_images({"textures": [record]}, None, None, raw_channels=True).get(key)
            except (RuntimeError, MemoryError):
                image = None
            if not image:
                continue
            image.name = "RRB VFX " + fingerprint[:10]
            image["rrb_vfx_digest"] = fingerprint
            cached[fingerprint] = image
        result[key] = image
    return result


def fits(image, atlas):
    if not image:
        return False
    width, height = image.size
    return width > 0 and height > 0 and (not atlas or (
        width >= atlas["columns"] and height >= atlas["rows"]
        and width % atlas["columns"] == height % atlas["rows"] == 0))


def _random_frame(seed, tick, length):
    # Random access, including on backwards scrubs. No persistent RNG state.
    value = math.sin((seed+tick*0.61803398875)*1234.56)*43758.5453
    return int((value-math.floor(value))*length)


def frames(atlas, age, seconds, seed, rate):
    """Current cell, optional crossfade target and mix. The grid starts at the top left."""
    count = atlas["columns"]*atlas["rows"]
    if count == 1:
        return 0, 0, 0.
    start = min(count-1, int(seed*count)) if atlas.get("random_start") else 0
    mode = atlas["mode"]
    clock = max(0., seconds*rate)
    if abs(clock-round(clock)) < 1.e-7:
        clock = round(clock)
    tick = math.floor(clock)
    if mode == "OneShot":
        current = min(count-1, start + int(age*(count-start)+1.e-7))
    elif mode == "PingPong":
        period = 2*(count-1)
        pos = (start+tick) % period
        current = min(pos, period-pos)
    elif mode == "Random":
        current = _random_frame(seed, tick, count) if tick else start
        return current, _random_frame(seed, tick+1, count), clock-tick
    else:
        current = (start+tick) % count
    return current, current, 0.


def cell(index, columns, rows, width, height):
    # The Studio buffer is top-down. The Blender importer flips the entire image once.
    # Inset by half a texel so bilinear sampling never borrows a neighboring frame.
    col, row = index % columns, rows-1-index//columns
    dx, dy = .5/width, .5/height
    return (col/columns+dx, row/rows+dy, (col+1)/columns-dx, (row+1)/rows-dy)


class Sprite(NamedTuple):
    image: object
    uv: tuple
    next_uv: tuple
    blend: float
    angle: float
    stretch: float
    orientation: str
    velocity: Vector
    offset: float


def sprite(image, hints, age, seconds, rng, velocity, squash, unit):
    atlas = hints.get("flipbook")
    current = following = (-1., -1., 1., 1.)
    mix = 0.
    if image:
        columns = rows = 1
        a = b = 0
        if atlas:
            columns, rows = atlas["columns"], atlas["rows"]
            a, b, mix = frames(atlas, age, seconds, rng.random(), rng.uniform(*atlas["fps"]))
        current = cell(a, columns, rows, *image.size)
        following = current if a == b else cell(b, columns, rows, *image.size)
    angle = math.radians(rng.uniform(*hints.get("rotation", (0., 0.)))
                         + seconds*rng.uniform(*hints.get("spin", (0., 0.))))
    return Sprite(image, current, following, mix, angle, 2.**min(6., max(-6., squash)),
                  hints.get("orientation", "FacingCamera"), velocity, unit*hints.get("offset", 0.))


def axes(sprite, right, up, normal, radius):
    x, y = right, up
    if sprite.orientation == "FacingCameraWorldUp":
        y = Vector((0., 0., 1.))
        x = y.cross(normal).normalized()
    elif sprite.orientation.startswith("Velocity") and sprite.velocity.length_squared > 1e-10:
        direction = sprite.velocity.normalized()
        x = direction.cross(normal).normalized()
        y = direction if sprite.orientation == "VelocityParallel" else direction.cross(x).normalized()
    if x.length_squared < 1.e-8:
        x, y = right, up
    c, s = math.cos(sprite.angle), math.sin(sprite.angle)
    return ((x*c-y*s)*(radius*sprite.stretch), (x*s+y*c)*(radius/sprite.stretch))


class Ribbon(list):
    """A beam or an uninterrupted trail segment, with U measured along its centerline."""

    def __init__(self, image, hints, unit, phase=0.):
        super().__init__()
        self.image = image
        self.glow = max(0., min(1., hints.get("glow", 0.)))
        self.offset = hints.get("offset", 0.)*unit
        self.phase = phase
        self.unit = unit
        self.mode = hints.get("texture_mode", "Stretch")
        self.length = max(.0001, hints.get("texture_length", 1.))

    def coordinates(self):
        if not self.image:
            return [0.]*len(self)
        distance = [0.]
        prev = None
        for left, right, _ in self:
            mid = (left+right)*.5
            if prev is not None:
                distance.append(distance[-1]+(mid-prev).length/self.unit)
            prev = mid
        scale = self.length/max(1e-6, distance[-1]) if self.mode == "Stretch" else 1./self.length
        return [u*scale+self.phase for u in distance]

# Limit sampler use per draw, preserving the depth order when a shot has many images.
_SLOTS = 8
_shaders = {}


def clear():
    _shaders.clear()


def _shader(textured):
    import gpu
    if textured in _shaders:
        return _shaders[textured]
    interface = gpu.types.GPUStageInterfaceInfo("rrb_vfx_varyings")
    for name in ("color", "uv", "style"):
        interface.smooth("VEC4", name)
    shader = gpu.types.GPUShaderCreateInfo()
    shader.push_constant("MAT4", "view_projection")
    for i, name in enumerate(("position", "tint", "coords", "params")):
        shader.vertex_in(i, "VEC3" if i == 0 else "VEC4", name)
    shader.vertex_out(interface)
    shader.fragment_out(0, "VEC4", "pixel")
    shader.vertex_source("""
        void main() {
            gl_Position = view_projection * vec4(position, 1.0);
            color = tint;
            uv = coords;
            style = params;
        }
    """)
    fetch = "vec4 rrb_fetch(float slot, vec2 p) {\n"
    if textured:
        for i in range(_SLOTS):
            shader.sampler(i, "FLOAT_2D", f"img{i}")
            fetch += f"if (slot < {i+.5}) return textureLod(img{i}, p, 0.0);\n"
    fetch += "return vec4(0.0); }\n"
    shader.fragment_source(fetch + """
        float hash2(vec2 p) {
            vec3 p3 = fract(p.xyx * 0.1031);
            p3 += dot(p3, p3.yzx + 33.33);
            return fract((p3.x + p3.y) * p3.z);
        }
        float cloud(vec2 st) {
            vec2 cell = floor(st);
            vec2 f = fract(st);
            f = f*f*(3.0-2.0*f);
            return mix(mix(hash2(cell), hash2(cell + vec2(1,0)), f.x),
                       mix(hash2(cell+vec2(0,1)), hash2(cell+vec2(1,1)), f.x), f.y);
        }
        void main() {
            float slot = style.x;
            float glow = style.z;
            bool ribbon = style.w < 0.0;
            if (slot > -0.5) {
                vec2 p = ribbon ? vec2(fract(uv.x), uv.y) : uv.xy;
                vec4 texel = rrb_fetch(slot, p);
                texel.rgb *= texel.a;
                if (style.y > 0.0) {
                    vec4 next_texel = rrb_fetch(slot, uv.zw);
                    next_texel.rgb *= next_texel.a;
                    texel = mix(texel, next_texel, style.y);
                }
                // Premultiplied blending interpolates from normal to additive lighting.
                pixel = vec4(texel.rgb * color.rgb * color.a, texel.a * color.a * (1.0 - glow));
            } else if (ribbon) {
                float edge = abs(uv.y*2.0-1.0);
                float alpha = color.a*(1.0-smoothstep(.75,1.0,edge));
                pixel = vec4(color.rgb * (1.1-0.28*edge)*alpha, alpha);
            } else {
                float r = dot(uv.xy, uv.xy);
                if (r > 1.0) discard;
                vec2 p = uv.xy * 2.0 + style.w * 83.0;
                float n = cloud(p)*.60 + cloud(p*2.5)*.26 + cloud(p*6.1)*.14;
                float alpha = (1.0 - smoothstep(.04, .96, r + (0.5-n)*.7)) * (.5+.65*n);
                float hot = exp(-4.0*r);
                vec3 rgb = color.rgb * (.68 + n*.55 + glow*hot) + vec3(.22*hot*glow);
                alpha = color.a * clamp(mix(alpha,hot,glow),0.0,1.0);
                pixel = vec4(rgb*alpha, alpha);
            }
        }
    """)
    result = gpu.shader.create_from_info(shader)
    _shaders[textured] = result
    return result


def render(data, view_projection, right, up, depth=True):
    """GPU resources belong to Blender. Bind only the currently visible packed images."""
    import gpu
    from gpu_extras.batch import batch_for_shader
    particles, ribbons = data
    if not particles and not ribbons:
        return
    vertices, colors, coords, params, triangles = [], [], [], [], []
    slots, handles = {}, {}
    normal = right.cross(up)

    def flush():
        if not triangles:
            return
        shader = _shader(bool(slots))
        batch = batch_for_shader(shader, "TRIS", {"position": vertices, "tint": colors, "coords": coords,
                                                 "params": params}, indices=triangles)
        shader.bind()
        shader.uniform_float("view_projection", view_projection)
        if slots:
            textures = [handles[img] for img in slots]
            for i in range(_SLOTS):
                shader.uniform_sampler(f"img{i}", textures[i] if i < len(textures) else textures[0])
        batch.draw(shader)
        for values in (vertices, colors, coords, params, triangles, slots):
            values.clear()

    def slot(image):
        if not image:
            return -1
        if image not in handles:
            try:
                handles[image] = gpu.texture.from_image(image)
            except (ValueError, RuntimeError, ReferenceError, MemoryError):
                handles[image] = None
        if handles[image] is None:
            return -1
        if image not in slots and len(slots) == _SLOTS:
            flush()
        return slots.setdefault(image, len(slots))

    state = gpu.state
    blend, test, write = state.blend_get(), state.depth_test_get(), state.depth_mask_get()
    try:
        state.blend_set("ALPHA_PREMULT")
        state.depth_test_set("LESS_EQUAL" if depth else "NONE")
        state.depth_mask_set(False)
        for strip in ribbons:
            if len(strip) < 2:
                continue
            sid = slot(strip.image)
            base = len(vertices)
            offset = normal*strip.offset
            for (left, end, color), u in zip(strip, strip.coordinates()):
                i = len(vertices)
                vertices.extend((left+offset, end+offset))
                colors.extend((color, color))
                coords.extend(((u, 0., 0., 0.), (u, 1., 0., 0.)))
                params.extend(((sid, 0., strip.glow, -1.),)*2)
                if i > base:
                    triangles.extend(((i-2,i-1,i), (i,i-1,i+1)))
        for center, radius, color, seed, glow, item in sorted(particles, key=lambda p: p[0].dot(normal)+p[5].offset):
            sid = slot(item.image)
            x, y = axes(item, right, up, normal, radius)
            pos = center+normal*item.offset
            i = len(vertices)
            vertices.extend((pos-x-y, pos+x-y, pos+x+y, pos-x+y))
            colors.extend((color,)*4)
            params.extend(((sid, item.blend, glow, seed),)*4)
            a, b = (item.uv, item.next_uv) if sid >= 0 else ((-1., -1., 1., 1.),)*2
            coords.extend(((a[0], a[1], b[0], b[1]), (a[2], a[1], b[2], b[1]),
                           (a[2], a[3], b[2], b[3]), (a[0], a[3], b[0], b[3])))
            triangles.extend(((i,i+1,i+2), (i,i+2,i+3)))
        flush()
    finally:
        state.blend_set(blend)
        state.depth_test_set(test)
        state.depth_mask_set(write)
