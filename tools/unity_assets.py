"""Minimal read-only parser for Unity SerializedFile (.assets) v22 (Unity 6), no type trees.

Lists objects, resolves MonoBehaviour -> script class name via MonoScript objects.
Only reads files.
"""
import os
import struct


class Reader:
    def __init__(self, b, pos=0, le=True):
        self.b, self.p, self.e = b, pos, '<' if le else '>'

    def u(self, fmt):
        v = struct.unpack_from(self.e + fmt, self.b, self.p)
        self.p += struct.calcsize(fmt)
        return v[0] if len(v) == 1 else v

    def cstr(self):
        e = self.b.index(b'\0', self.p)
        s = self.b[self.p:e].decode('utf-8', 'replace')
        self.p = e + 1
        return s

    def align(self, n=4):
        self.p = (self.p + n - 1) // n * n

    def string(self):
        n = self.u('i')
        s = self.b[self.p:self.p + n].decode('utf-8', 'replace')
        self.p += n
        self.align()
        return s

    def pptr(self):
        return self.u('i'), self.u('q')


class SerializedFile:
    def __init__(self, path):
        self.path = path
        self.name = os.path.basename(path)
        b = self.b = open(path, 'rb').read()
        r = Reader(b, 0, le=False)
        r.u('I'); r.u('I')
        self.version = r.u('I')
        r.u('I')
        endian = r.u('B'); r.p += 3
        assert self.version >= 22, self.version
        r.u('I'); r.u('Q')
        self.data_offset = r.u('Q'); r.u('Q')
        r = Reader(b, r.p, le=(endian == 0))
        self.unity = r.cstr()
        r.u('i')
        tt = r.u('?')
        assert not tt, 'type tree present: use a real parser'
        self.types = []
        for _ in range(r.u('i')):
            cid = r.u('i'); r.u('B'); sidx = r.u('h')
            if cid == 114:
                r.p += 16
            r.p += 16
            self.types.append((cid, sidx))
        self.objects = []
        for _ in range(r.u('i')):
            r.align()
            pid = r.u('q'); start = r.u('Q'); size = r.u('I'); tid = r.u('i')
            self.objects.append(dict(pid=pid, start=self.data_offset + start, size=size,
                                     cid=self.types[tid][0]))
        self.scripts = []
        for _ in range(r.u('i')):
            fi = r.u('i'); r.align(); lid = r.u('q')
            self.scripts.append((fi, lid))
        self.externals = []
        for _ in range(r.u('i')):
            r.cstr(); r.p += 16; r.u('i')
            self.externals.append(r.cstr())
        self.by_pid = {o['pid']: o for o in self.objects}

    def reader(self, obj):
        return Reader(self.b, obj['start'])


def load_dir(data_dir):
    files = {}
    for fn in os.listdir(data_dir):
        p = os.path.join(data_dir, fn)
        if os.path.isfile(p) and (fn.endswith('.assets') or fn.startswith('level') or fn == 'globalgamemanagers'):
            try:
                files[fn] = SerializedFile(p)
            except Exception as ex:  # noqa
                print('skip', fn, ex)
    return files


def script_names(files):
    """(file name, pathID) of every MonoScript -> 'Namespace.ClassName'"""
    out = {}
    for f in files.values():
        for o in f.objects:
            if o['cid'] != 115:
                continue
            r = f.reader(o)
            r.string()          # m_Name
            r.u('i')            # m_ExecutionOrder
            r.p += 16           # m_PropertiesHash
            cls = r.string(); ns = r.string(); asm = r.string()
            out[(f.name, o['pid'])] = (ns + '.' if ns else '') + cls
    return out


def resolve_file(f, file_id):
    if file_id == 0:
        return f.name
    return os.path.basename(f.externals[file_id - 1])


def monobehaviours(files, scripts):
    """yield (file, obj, class_name, name, reader positioned after m_Name)"""
    for f in files.values():
        for o in f.objects:
            if o['cid'] != 114:
                continue
            r = f.reader(o)
            r.pptr(); r.u('B'); r.align(); fid, pid = r.pptr()
            name = r.string()
            cls = scripts.get((resolve_file(f, fid), pid), '?')
            yield f, o, cls, name, r
