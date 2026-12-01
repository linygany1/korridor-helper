"""Read Unity native objects (positions, camera) from KORRIDOR memory. Read-only.

Managed UnityEngine.Object +0x10 = m_CachedPtr -> native object.
Native Component +GO_OFF -> native GameObject; GameObject component list -> Transform (first entry).
Transform -> TransformHierarchy + index; world position = local TRS composed up the parent chain.
Offsets differ between Unity versions, so they are discovered and validated at runtime (discover()).
"""
import math
import struct

CACHED_PTR = 0x10


def qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz)


def qrot(q, v):
    x, y, z, w = q
    vx, vy, vz = v
    # v' = v + 2w(q x v) + 2 q x (q x v)
    cx, cy, cz = y * vz - z * vy, z * vx - x * vz, x * vy - y * vx
    cx2, cy2, cz2 = y * cz - z * cy, z * cx - x * cz, x * cy - y * cx
    return (vx + 2 * (w * cx + cx2), vy + 2 * (w * cy + cy2), vz + 2 * (w * cz + cz2))


class Native:
    def __init__(self, game):
        self.g = game
        self.lay = None          # discovered layout

    # ------------------------------------------------------------ discovery
    def discover(self, managed_component):
        """Find GameObject / Transform / hierarchy offsets from one live managed component."""
        g = self.g
        nat = g.q(managed_component + CACHED_PTR)
        if not nat:
            return None
        for go_off in (0x20, 0x30, 0x28, 0x38, 0x40):          # Unity 6000.2: 0x20
            go = g.q(nat + go_off)
            if not go:
                continue
            for comp_off, cnt_off, stride in ((0x20, 0x30, 0x10), (0x30, 0x40, 0x10), (0x38, 0x48, 0x10)):
                arr, cnt = g.q(go + comp_off), g.i32(go + cnt_off)
                if not arr or not 0 < cnt < 64:
                    continue
                # our component must be in the list
                comps = [g.q(arr + i * stride + 8) for i in range(cnt)]
                if nat not in comps:
                    continue
                tr = comps[0]
                for h_off in (0x28, 0x38, 0x40, 0x30):
                    hier, idx = g.q(tr + h_off), g.i32(tr + h_off + 8)
                    if not hier or not 0 <= idx < 100000:
                        continue
                    for trs_off, par_off in ((0x18, 0x20), (0x20, 0x28), (0x28, 0x30)):
                        trs, par = g.q(hier + trs_off), g.q(hier + par_off)
                        if not trs or not par:
                            continue
                        p = g.i32(par + idx * 4)
                        if not -1 <= p < idx + 100000:
                            continue
                        rot = struct.unpack('<4f', g.bytes(trs + idx * 0x30 + 0x10, 16) or b'\0' * 16)
                        n = sum(c * c for c in rot)
                        sc = struct.unpack('<3f', g.bytes(trs + idx * 0x30 + 0x20, 12) or b'\0' * 12)
                        if abs(n - 1) < 1e-3 and all(abs(s) < 1e4 for s in sc) and self._chain_ok(par, idx):
                            self.lay = dict(go=go_off, comp=comp_off, cnt=cnt_off, stride=stride, hier=h_off,
                                            trs=trs_off, par=par_off)
                            return self.lay
        return None

    def _chain_ok(self, par, idx):
        for _ in range(64):
            p = self.g.i32(par + idx * 4)
            if p == -1:
                return True
            if not 0 <= p < 1_000_000:
                return False
            idx = p
        return False

    # ------------------------------------------------------------ reading
    def transform_of(self, managed_component):
        g, L = self.g, self.lay
        nat = g.q(managed_component + CACHED_PTR)
        if not nat or not L:
            return None
        cache = self.__dict__.setdefault('_tr_cache', {})
        hit = cache.get(managed_component)
        if hit and hit[0] == nat:
            return hit[1]                  # same native object as before: its Transform has not changed
        go = g.q(nat + L['go'])
        arr = g.q(go + L['comp']) if go else 0
        tr = g.q(arr + L['stride'] - 8) if arr else 0
        if tr:
            if len(cache) > 2000:
                cache.clear()
            cache[managed_component] = (nat, tr)
        return tr

    def world(self, transform_native):
        """World position + rotation of a native Transform."""
        g, L = self.g, self.lay
        b = g.bytes(transform_native + L['hier'], 12)            # hierarchy pointer + index in one read
        if not b:
            return None
        hier, idx = struct.unpack('<Qi', b)
        lo, hi = min(L['trs'], L['par']), max(L['trs'], L['par'])
        hb = g.bytes(hier + lo, hi - lo + 8) if hier else None   # trs + parents arrays in one read
        if not hb:
            return None
        trs = struct.unpack_from('<Q', hb, L['trs'] - lo)[0]
        par = struct.unpack_from('<Q', hb, L['par'] - lo)[0]
        if not trs or not par:
            return None
        pos, rot = (0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0)
        chain = []
        guard = 0
        while idx >= 0 and guard < 64:
            b = g.bytes(trs + idx * 0x30, 0x30)
            if not b:
                return None
            chain.append(struct.unpack('<4f4f4f', b))
            idx = g.i32(par + idx * 4)
            guard += 1
        # compose from root to leaf
        scale = (1.0, 1.0, 1.0)
        for t in reversed(chain):          # root -> leaf: world = parent.rot * (parent.scale * local) + parent.pos
            lp, lr, ls = t[0:3], t[4:8], t[8:11]
            p2 = qrot(rot, (lp[0] * scale[0], lp[1] * scale[1], lp[2] * scale[2]))
            pos = (pos[0] + p2[0], pos[1] + p2[1], pos[2] + p2[2])
            rot = qmul(rot, lr)
            scale = (scale[0] * ls[0], scale[1] * ls[1], scale[2] * ls[2])   # ignores skew (fine for this game)
        return pos, rot

    def position(self, managed_component):
        tr = self.transform_of(managed_component)
        w = self.world(tr) if tr else None
        return w[0] if w else None


def project(cam_pos, cam_rot, fov_deg, width, height, p):
    """Unity perspective camera: looks along +Z of its rotation, vertical fov. Returns screen (x, y) or None."""
    inv = (-cam_rot[0], -cam_rot[1], -cam_rot[2], cam_rot[3])
    v = qrot(inv, (p[0] - cam_pos[0], p[1] - cam_pos[1], p[2] - cam_pos[2]))
    if v[2] <= 0.05:
        return None
    f = 1.0 / math.tan(math.radians(fov_deg) / 2)
    aspect = width / height
    x = v[0] / v[2] * f / aspect
    y = v[1] / v[2] * f
    return (width / 2 * (1 + x), height / 2 * (1 - y))


def is_descendant(nat, child_tr, ancestor_tr):
    """True if native Transform child_tr is ancestor_tr or below it (same TransformHierarchy, parent chain)."""
    g, L = nat.g, nat.lay
    if not child_tr or not ancestor_tr or not L:
        return False
    h1, i1 = g.q(child_tr + L['hier']), g.i32(child_tr + L['hier'] + 8)
    h2, i2 = g.q(ancestor_tr + L['hier']), g.i32(ancestor_tr + L['hier'] + 8)
    if h1 != h2:
        return False
    par = g.q(h1 + L['par'])
    for _ in range(128):
        if i1 == i2:
            return True
        if i1 < 0:
            return False
        i1 = g.i32(par + i1 * 4)
    return False
