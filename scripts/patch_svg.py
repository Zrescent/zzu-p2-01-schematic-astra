"""Edit a self-contained SVG by stable ID. Require an empty destination."""
import hashlib
import json
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

ET.register_namespace("", "http://www.w3.org/2000/svg")
ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")


def edit(raw, changes):
    if not changes or b'<!DOCTYPE' in raw:
        raise ValueError("Empty patch or DTD")
    root = ET.fromstring(raw, parser=ET.XMLParser(
        target=ET.TreeBuilder(insert_comments=True, insert_pis=True)))
    index = {}
    for node in root.iter():
        if not isinstance(node.tag, str):
            continue
        if node.tag.split('}')[-1] in ('script', 'foreignObject', 'image'):
            raise ValueError("Requires manual review of embedded content")
        key = node.get('id')
        if key:
            if key in index:
                raise ValueError("Duplicate ID " + key)
            index[key] = node
    before = ET.tostring(root)
    undo = []
    seen = set()
    for change in changes:
        key, field = change['id'], change['field']
        node = index[key]
        if (key, field) in seen or not change['source'].strip():
            raise ValueError("Repeated target or missing source")
        seen.add((key, field))
        if field == 'text' and node.tag.split('}')[-1] in ('text', 'tspan') and not len(node):
            old = node.text
            node.text = change['after']
        elif field in ('fill', 'stroke', 'd', 'marker-end') and field in node.attrib:
            old = node.get(field)
            node.set(field, change['after'])
        else:
            raise ValueError("Unsupported field or composite text")
        if old != change['before'] or old == change['after'] or not change['after'].strip():
            raise ValueError("Stale, empty or ineffective patch " + key)
        undo.append((node, field, old))
    final = ET.tostring(root, encoding='utf-8', xml_declaration=True)
    for node, field, old in undo:
        if field == 'text':
            node.text = old
        else:
            node.set(field, old)
    if ET.tostring(root) != before:
        raise ValueError("Unexpected structural change")
    ET.fromstring(final)
    return final


def main(src, patch, dest):
    raw = src.read_bytes()
    changes = json.loads(patch.read_text(encoding='utf-8-sig'))
    final = edit(raw, changes)
    dest.mkdir(parents=True, exist_ok=False)
    (dest/'original.svg').write_bytes(raw)
    (dest/'edited.svg').write_bytes(final)
    report = dict(changes=changes, original_sha256=hashlib.sha256(raw).hexdigest(),
                  edited_sha256=hashlib.sha256(final).hexdigest(), rollback_checked=True)
    def save():
        (dest/'audit.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
    save()
    import cairosvg
    import pymupdf
    from PIL import Image, ImageChops
    images = []
    for name, data in [('original', raw), ('edited', final)]:
        png = dest/(name+'.png')
        pdf = dest/(name+'.pdf')
        cairosvg.svg2png(bytestring=data, write_to=str(png), scale=3.125)
        cairosvg.svg2pdf(bytestring=data, write_to=str(pdf))
        with Image.open(png) as im:
            rgba = im.convert('RGBA')
            canvas = Image.new('RGB', im.size, 'white')
            canvas.paste(rgba, mask=rgba.getchannel('A'))
            images.append(canvas)
        with pymupdf.open(pdf) as doc:
            page = doc[0]
            page.get_pixmap()
            report[name] = dict(pixels=canvas.size, points=list(page.rect), fonts=[
                dict(name=f[3], embedded=bool(f[0] and doc.extract_font(f[0])[3]))
                for f in page.get_fonts()])
    if images[0].size != images[1].size:
        raise ValueError('Canvas changed')
    diff = ImageChops.difference(*images)
    report['changed_bounds_px'] = diff.getbbox()
    diff.save(dest/'difference.png')
    save()
    if not report['changed_bounds_px']:
        raise ValueError('Invisible change, inspect CSS and references')


if __name__ == '__main__':
    main(*map(Path, sys.argv[1:]))

