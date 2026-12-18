"""Small, local KiCad PCB S-expression importer.

The importer intentionally covers the common board primitives used for a
preflight preview. It is an approximation and does not replace Gerber review.
"""
from __future__ import annotations
import math, os, re
from dataclasses import dataclass, field
from . import gerber as G

_TOKEN = re.compile(r'\(|\)|"(?:\\.|[^"\\])*"|[^\s()]+')

def _unquote(s):
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        # Keep UTF-8 reference/value text intact. KiCad escapes quotes and
        # backslashes, while unicode_escape would corrupt non-ASCII labels.
        return s[1:-1].replace(r'\"', '"').replace(r'\\', '\\')
    return s

def _parse_atom(s):
    s = _unquote(s)
    if re.fullmatch(r"[-+]?\d+", s):
        try: return int(s)
        except ValueError: pass
    try:
        return float(s)
    except ValueError:
        return s

def parse_sexpr(text: str):
    """Parse a bounded KiCad-style list into nested Python lists."""
    toks = _TOKEN.findall(text)
    root, stack, cur = [], [], None
    for tok in toks:
        if tok == '(':
            node = []
            if cur is not None:
                cur.append(node)
                stack.append(cur)
            else:
                root.append(node)
                stack.append(root)
            cur = node
        elif tok == ')':
            if stack:
                cur = stack.pop()
        else:
            if cur is None:
                root.append(_parse_atom(tok))
            else:
                cur.append(_parse_atom(tok))
    return root[0] if len(root) == 1 and isinstance(root[0], list) else root

def _head(node):
    return node[0] if isinstance(node, list) and node else None

def _children(node, name):
    return [x for x in (node or []) if isinstance(x, list) and x and x[0] == name]

def _one(node, name):
    a = _children(node, name)
    return a[0] if a else None

def _num(v, default=0.0):
    try: return float(v)
    except (TypeError, ValueError): return default

def _xy(node, name='at'):
    n = _one(node, name)
    return (_num(n[1]), _num(n[2])) if n and len(n) >= 3 else None

def _layer(node):
    n = _one(node, 'layer')
    return str(n[1]) if n and len(n) > 1 else ''

def _map_layer(layer):
    layer = str(layer or '')
    if layer in ('F.Cu', 'F.Adhes'): return G.TOP_CU
    if layer in ('B.Cu', 'B.Adhes'): return G.BOT_CU
    if layer == 'F.Mask': return G.TOP_MASK
    if layer == 'B.Mask': return G.BOT_MASK
    if layer == 'F.Paste': return G.TOP_PASTE
    if layer == 'B.Paste': return G.BOT_PASTE
    if re.fullmatch(r'In\d+\.Cu', layer): return G.INNER_CU
    if layer == 'Edge.Cuts': return G.OUTLINE
    if layer == 'F.SilkS': return G.TOP_SILK
    if layer == 'B.SilkS': return G.BOT_SILK
    if layer.endswith('.Cu') and layer not in ('F.Cu', 'B.Cu'):
        return G.INNER_CU
    return G.OTHER

def _transform(p, origin, angle=0.0):
    a = math.radians(angle or 0.0)
    x, y = p
    return (origin[0] + x * math.cos(a) - y * math.sin(a),
            origin[1] + x * math.sin(a) + y * math.cos(a))

def _bbox(points):
    if not points: return None
    xs, ys = zip(*points)
    return (min(xs), min(ys), max(xs), max(ys))

def _stroke_width(node):
    n = _one(node, 'stroke')
    return _num(n[n.index('width') + 1], 0.1) if n and 'width' in n else 0.1

def parse_kicad_pcb(text: str) -> dict:
    """Return normalized board geometry from a .kicad_pcb string."""
    root = parse_sexpr(text)
    board = {
        'format': 'kicad_pcb', 'outline': [], 'footprints': [], 'segments': [],
        'vias': [], 'zones': [], 'gerbers': [], 'bbox': None,
        'approximate': True,
    }
    all_points = []
    def add_seg(a, b, width=0.1, layer=G.OUTLINE):
        if a and b:
            board['_geoms'].setdefault(layer, []).append(('seg', a[0], a[1], b[0], b[1], width))
            all_points.extend((a, b))
    board['_geoms'] = {}
    # Board graphics are top-level, while footprints carry local graphics.
    for n in root if isinstance(root, list) else []:
        if not isinstance(n, list): continue
        kind = n[0] if n else ''
        if kind == 'gr_line' and _layer(n) == 'Edge.Cuts':
            a, b = _xy(n, 'start'), _xy(n, 'end'); add_seg(a, b, _stroke_width(n), G.OUTLINE)
            board['outline'].append({'kind':'line', 'start':a, 'end':b})
        elif kind == 'gr_rect' and _layer(n) == 'Edge.Cuts':
            a, b = _xy(n, 'start'), _xy(n, 'end')
            if a and b:
                x1,y1=a; x2,y2=b; pts=[(x1,y1),(x2,y1),(x2,y2),(x1,y2)]
                for p,q in zip(pts, pts[1:]+pts[:1]): add_seg(p,q,_stroke_width(n),G.OUTLINE)
                board['outline'].append({'kind':'rect','start':a,'end':b})
        elif kind == 'gr_arc' and _layer(n) == 'Edge.Cuts':
            a, b = _xy(n,'start'), _xy(n,'end'); m = _xy(n,'mid')
            add_seg(a,b,_stroke_width(n),G.OUTLINE)
            board['outline'].append({'kind':'arc','start':a,'mid':m,'end':b})
        elif kind in ('gr_poly','gr_curve') and _layer(n) == 'Edge.Cuts':
            pts=[]
            pnode = _one(n,'pts')
            for xy in _children(pnode,'xy') if pnode else []:
                if len(xy)>=3: pts.append((_num(xy[1]),_num(xy[2])))
            for p,q in zip(pts, pts[1:]+pts[:1]): add_seg(p,q,_stroke_width(n),G.OUTLINE)
            board['outline'].append({'kind':kind,'points':pts})
        elif kind == 'segment':
            a,b = _xy(n,'start'), _xy(n,'end'); w = _num((_one(n,'width') or [None,0.1])[1],0.1)
            layer = _map_layer(_layer(n)); add_seg(a,b,w,layer)
            board['segments'].append({'start':a,'end':b,'width':w,'layer':_layer(n)})
        elif kind == 'via':
            a = _xy(n,'at'); size = _num((_one(n,'size') or [None,0])[1]); drill = _num((_one(n,'drill') or [None,0])[1])
            board['vias'].append({'at':a,'size':size,'drill':drill,'layers':(_one(n,'layers') or [None])[1:]})
            if a:
                board['_geoms'].setdefault(G.TOP_CU, []).append(('flash',a[0],a[1],size,size,'C'))
                board['_geoms'].setdefault(G.BOT_CU, []).append(('flash',a[0],a[1],size,size,'C'))
                all_points.append(a)
        elif kind in ('footprint', 'module'):
            _parse_footprint(n, board, all_points)
        elif kind == 'zone':
            poly = _one(n,'polygon'); pts=[]
            # KiCad writes (polygon (pts (xy x y) ...)).
            pnode = _one(poly, 'pts') if poly else None
            for xy in _children(pnode, 'xy') if pnode else []:
                if len(xy) >= 3: pts.append((_num(xy[1]), _num(xy[2])))
            # Accept the alternate flattened form used by a few exporters.
            if not pts and poly:
                for xy in _children(poly,'xy'):
                    if len(xy)>=3: pts.append((_num(xy[1]),_num(xy[2])))
            if pts:
                board['zones'].append({'layer':_layer(n),'points':pts})
                board['_geoms'].setdefault(_map_layer(_layer(n)), []).append(('region',tuple(pts)))
                all_points.extend(pts)
    board['bbox'] = _bbox(all_points)
    board['tracks'] = board['segments']
    for layer, geometry in board['_geoms'].items():
        if not geometry: continue
        board['gerbers'].append({'filename': 'kicad-' + layer + '.gbr', 'layer': layer,
                                 'units':'mm','fmt':None,'geometry':geometry,
                                 'bbox': _geom_bbox(geometry), 'has_x2':True})
    board.pop('_geoms', None)
    return board

def _geom_bbox(geometry):
    pts=[]
    for g in geometry:
        if g[0]=='seg': pts.extend(((g[1],g[2]),(g[3],g[4])))
        elif g[0]=='flash': pts.append((g[1],g[2]))
        elif g[0]=='region': pts.extend(g[1])
    return _bbox(pts)

def _parse_footprint(n, board, all_points):
    origin = _xy(n,'at') or (0.0,0.0)
    atn = _one(n,'at'); angle = _num(atn[3],0.0) if atn and len(atn)>3 else 0.0
    layer = _layer(n)
    fp = {'name': str(n[1]) if len(n)>1 else '', 'at':origin, 'angle':angle, 'layer':layer, 'reference':'', 'value':'', 'pads':[]}
    for t in _children(n,'fp_text'):
        if len(t)>=3 and str(t[1]) in ('reference','value'):
            fp[str(t[1])] = str(t[2])
    for p in _children(n,'pad'):
        pa = _xy(p,'at') or (0.0,0.0); pos = _transform(pa,origin,angle)
        sn = _one(p,'size'); size=(_num(sn[1]),_num(sn[2] if len(sn)>2 else sn[1])) if sn else (0.0,0.0)
        dn = _one(p,'drill'); drill = _num(dn[1]) if dn and len(dn)>1 and not isinstance(dn[1],list) else None
        layers = [str(x) for x in (_one(p,'layers') or [])[1:]]
        pad={'number':str(p[1]) if len(p)>1 else '', 'at':pos, 'size':size, 'drill':drill, 'layers':layers}
        fp['pads'].append(pad); all_points.append(pos)
        target_layers = [G.TOP_CU] if layer.startswith('F.') else [G.BOT_CU]
        if drill is not None or any('*.' in x or x == '*.Cu' for x in layers): target_layers=[G.TOP_CU,G.BOT_CU]
        for gl in target_layers:
            board['_geoms'].setdefault(gl,[]).append(('flash',pos[0],pos[1],size[0],size[1],'R'))
        for ly in layers:
            mapped = _map_layer(ly)
            if mapped in (G.TOP_MASK, G.BOT_MASK, G.TOP_PASTE, G.BOT_PASTE):
                board['_geoms'].setdefault(mapped, []).append(('flash', pos[0], pos[1], size[0], size[1], 'R'))
    board['footprints'].append(fp)

def load_kicad(path: str) -> dict:
    with open(path, encoding='utf-8', errors='replace') as fh: return parse_kicad_pcb(fh.read())

parse_kicad_file = load_kicad
parse_kicad = parse_kicad_pcb

def to_gerber_infos(board: dict) -> list[G.GerberInfo]:
    out=[]
    for item in board.get('gerbers',[]):
        g=G.GerberInfo(filename=item['filename'],layer=item['layer'],units='mm',fmt=None,
                       bbox=item.get('bbox'),geometry=item.get('geometry',[]),has_x2=True)
        g.draw_count=sum(1 for x in g.geometry if x and x[0]=='seg'); g.flash_count=sum(1 for x in g.geometry if x and x[0]=='flash')
        widths=[float(x[5]) for x in g.geometry if x and x[0]=='seg' and len(x)>5 and float(x[5])>0]
        g.min_draw_aperture_mm=min(widths) if widths else None
        g.aperture_count=g.draw_count+g.flash_count
        out.append(g)
    return out

def export_kicad_dru(profile=None) -> str:
    """Render active limits as a KiCad .kicad_dru rules file."""
    from .profile import load_profile
    p = load_profile(profile)
    return """(version 1)\n(rule \"jlc-preflight\"\n  (constraint track_width (min %.3f))\n  (constraint clearance (min %.3f))\n  (constraint hole (min %.3f))\n  (constraint edge_clearance (min %.3f))\n  (constraint silk_clearance (min %.3f))\n)\n""" % (p['trace_mm'], p['spacing_mm'], p['min_hole_mm'], p['edge_mm'], p['silk_mm'])

def export_altium_summary(profile=None) -> str:
    from .profile import load_profile
    p = load_profile(profile)
    rows = [('规则项目','数值(mm)'),('最小线宽',p['trace_mm']),('最小间距',p['spacing_mm']),
            ('最小孔径',p['min_hole_mm']),('边缘间距',p['edge_mm']),('丝印间距',p['silk_mm']),
            ('环宽参考',p['annular_mm'])]
    return 'jlc-preflight Altium 规则摘要（近似参考）\n' + '\n'.join(f'{a}\t{b}' for a,b in rows) + '\n说明：数值来自当前规则档案，最终以板厂下单页和工程审核为准。\n'
