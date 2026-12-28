"""最小の Mapbox Vector Tile (MVT v2) デコーダ。標準ライブラリのみ。

使い方: decode_tile(bytes) -> {layer_name: [ {type, properties, geometry(タイル座標のリング列)} ]}
geometry は外輪・内輪を含むリングのリスト（タイル座標系、extent 基準）。
"""
import gzip


def _varint(buf, pos):
    result = 0
    shift = 0
    while True:
        b = buf[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not (b & 0x80):
            return result, pos
        shift += 7


def _fields(buf):
    pos = 0
    while pos < len(buf):
        key, pos = _varint(buf, pos)
        field_no, wire = key >> 3, key & 7
        if wire == 0:
            val, pos = _varint(buf, pos)
            yield field_no, wire, val
        elif wire == 2:
            ln, pos = _varint(buf, pos)
            yield field_no, wire, buf[pos:pos + ln]
            pos += ln
        elif wire == 5:
            yield field_no, wire, buf[pos:pos + 4]
            pos += 4
        elif wire == 1:
            yield field_no, wire, buf[pos:pos + 8]
            pos += 8
        else:
            raise ValueError(f"unknown wire type {wire}")


def _value(buf):
    import struct
    out = None
    for no, wire, v in _fields(buf):
        if no == 1:
            out = v.decode("utf-8")
        elif no == 2:
            out = struct.unpack("<f", v)[0]
        elif no == 3:
            out = struct.unpack("<d", v)[0]
        elif no in (4, 5, 6):
            out = v
        elif no == 7:
            out = bool(v)
    return out


def _geometry(cmds):
    rings = []
    ring = []
    x = y = 0
    i = 0
    while i < len(cmds):
        cmd = cmds[i] & 7
        count = cmds[i] >> 3
        i += 1
        if cmd in (1, 2):  # MoveTo / LineTo
            for _ in range(count):
                dx = (cmds[i] >> 1) ^ -(cmds[i] & 1)
                dy = (cmds[i + 1] >> 1) ^ -(cmds[i + 1] & 1)
                i += 2
                x += dx
                y += dy
                if cmd == 1 and ring:
                    rings.append(ring)
                    ring = []
                ring.append((x, y))
        elif cmd == 7:  # ClosePath
            if ring:
                ring.append(ring[0])
                rings.append(ring)
                ring = []
    if ring:
        rings.append(ring)
    return rings


def decode_tile(data):
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    layers = {}
    for no, wire, v in _fields(data):
        if no != 3:
            continue
        name = None
        keys, values, features = [], [], []
        extent = 4096
        for fno, fwire, fv in _fields(v):
            if fno == 1:
                name = fv.decode("utf-8")
            elif fno == 2:
                features.append(fv)
            elif fno == 3:
                keys.append(fv.decode("utf-8"))
            elif fno == 4:
                values.append(_value(fv))
            elif fno == 5:
                extent = fv
        def _packed(b):
            vals, pos = [], 0
            while pos < len(b):
                v, pos = _varint(b, pos)
                vals.append(v)
            return vals

        out = []
        for fv in features:
            ftype, tags, geom = 0, [], []
            # このデータセットは v1 形式（type=3, geometry=4）。v2（type=1, geometry=3）にも対応する
            raw = list(_fields(fv))
            geom_no = 4 if any(g == 4 for g, _, _ in raw) else 3
            for gno, gwire, gv in raw:
                if gno == 2:
                    tags = _packed(gv) if gwire == 2 else tags + [gv]
                elif gno == geom_no:
                    geom = _packed(gv) if gwire == 2 else geom + [gv]
                elif gno == 3 and geom_no == 4 and gwire == 0:
                    ftype = gv
                elif gno == 1 and geom_no == 3:
                    ftype = gv
            props = {}
            it = iter(tags)
            for k_i, v_i in zip(it, it):
                props[keys[k_i]] = values[v_i]
            out.append({"type": ftype, "properties": props, "rings": _geometry(geom), "extent": extent})
        layers[name] = out
    return layers
