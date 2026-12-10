"""Offline manager for the existing IW6 BC3 atlas, retaining game glyph metrics."""
import io
import json
import re
import struct
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from glk_core import TOKEN, sha

IMAGE = "gamefonts_pc.iw6Image"
FONT_ZONE = re.compile(r"zone/(?:[A-Za-z0-9_-]+/)?eng_code_post_gfx(?:_mp)?\.ff")


def assets(tool, ff):
    from glk_core import dump
    images = dump(tool, ff, "image", "gamefonts_pc")
    fonts = dump(tool, ff, "font", "*")
    metrics = {k: json.loads(v.decode("utf-8-sig")) for k,v in fonts.items() if k.endswith(".json")}
    image = images[IMAGE]
    w,h = struct.unpack_from("<HH",image,50)
    if struct.unpack_from("<I",image,30)[0]!=77 or w%4 or h%4 or len(image)!=131+w*h:
        raise ValueError("Expected an inline BC3 IW6 atlas with one 2D surface")
    return image,w,h,metrics


def rect(g,w,h):
    x,y=round(g["s0"]*w),round(g["t0"]*h)
    return x,y,x+g["pixelWidth"],y+g["pixelHeight"]


def alpha_bits(a,b):
    if a>b:
        return [a,b,*[((7-i)*a+i*b)//7 for i in range(1,7)]]
    return [a,b,*[((5-i)*a+i*b)//5 for i in range(1,5)],0,255]


def edit_alpha(pixels,w,x,y,opacity):
    offset=((y//4)*(w//4)+(x//4))*16
    choices=alpha_bits(pixels[offset],pixels[offset+1])
    bit=3*((y%4)*4+x%4)
    existing=int.from_bytes(pixels[offset+2:offset+8],"little")
    best=min(range(8),key=lambda i:abs(choices[i]-opacity))
    updated=(existing&~(7<<bit))|(best<<bit)
    pixels[offset+2:offset+8]=updated.to_bytes(6,"little")


def prepare(game, tool, rel, font_path, characters):
    from glk_core import ff_path
    if not FONT_ZONE.fullmatch(rel):
        raise ValueError("Select eng_code_post_gfx.ff or eng_code_post_gfx_mp.ff")
    ff=ff_path(game,rel)
    image,w,h,metrics=assets(tool,ff)
    chars={ord(c) for c in characters if not c.isspace()}
    if not chars:
        raise ValueError("Provide the stored glyphs to replace")
    pixels=bytearray(image[131:])
    touched=set()
    available={g["letter"] for f in metrics.values() for g in f["glyphs"]}
    if missing:=chars-available:
        raise ValueError("Atlas has no slots for "+", ".join(f"U+{c:04X}" for c in sorted(missing)))
    for name, font in sorted(metrics.items()):
        if "Digital" in name:
            continue
        face=ImageFont.truetype(str(font_path),font["pixelHeight"])
        for g in font["glyphs"]:
            c=g["letter"]
            if c not in chars or not g["pixelWidth"] or not g["pixelHeight"]:
                continue
            x,y,right,bottom=rect(g,w,h)
            if min(x,y)<0 or right>w or bottom>h:
                raise ValueError("Glyph UV outside atlas")
            if (x,y,right,bottom) in touched:
                continue
            box=face.getbbox(chr(c),anchor="ls")
            if not box or box[0]==box[2] or box[1]==box[3]:
                raise ValueError(f"Font has no visible glyph for U+{c:04X}")
            mask=Image.new("L",(box[2]-box[0],box[3]-box[1]))
            ImageDraw.Draw(mask).text((-box[0],-box[1]),chr(c),font=face,fill=255,anchor="ls")
            mask=mask.resize((right-x,bottom-y),Image.Resampling.LANCZOS)
            for dy in range(mask.height):
                for dx in range(mask.width):
                    edit_alpha(pixels,w,x+dx,y+dy,mask.getpixel((dx,dy)))
            touched.add((x,y,right,bottom))
    if pixels==image[131:]:
        raise ValueError("No atlas pixels changed")
    return {"file":rel, "atlas_sha256":sha(image[131:]), "new_sha256":sha(pixels),
            "characters":"".join(chr(c) for c in sorted(chars)), "slots":len(touched)},bytes(pixels)


def replace_atlas(body, old, new):
    if len(old)!=len(new) or body.count(old)!=1:
        raise ValueError("Atlas cannot be located as one fixed-size payload")
    return body.replace(old,new,1)


def preview(image,w,h,font,text,width,rtl,stored=False):
    from glk_core import wrapped
    glyphs={g["letter"]:g for g in font["glyphs"]}
    advance={k:g["dx"] for k,g in glyphs.items()}
    rendered=text if stored else wrapped(text,rtl,width,advance)
    atlas=Image.frombytes("RGBA",(w,h),image[131:],"bcn",3).getchannel("A")
    lines=rendered.split("\n")
    height=font["pixelHeight"]+10
    canvas=Image.new("RGB",(width,height*len(lines)+10),"#20242c")
    skipped=set()
    for i,line in enumerate(lines):
        clean=TOKEN.sub("",line)
        size=sum(advance.get(ord(c),10) for c in clean)
        x=max(0,width-size-4) if rtl else 4
        y=height*(i+1)-6
        color="white"
        for item in re.findall(r"\^\d|\[\{[^}]+\}\]|&&\d+|.",line):
            if re.fullmatch(r"\^\d",item):
                color={"^1":"#ff6868","^2":"#65e199","^3":"#ffd570"}.get(item,"white")
                continue
            if len(item)!=1:
                continue
            g=glyphs.get(ord(item))
            if not g:
                skipped.add(item)
                x+=10
                continue
            if g["pixelWidth"] and g["pixelHeight"]:
                mask=atlas.crop(rect(g,w,h))
                canvas.paste(color,(x+g["x0"],y+g["y0"]),mask)
            x+=g["dx"]
    return canvas,rendered,skipped


GLYPH = struct.Struct("<H5b x 4f")
GLYPH_FIELDS = ("letter","x0","y0","dx","pixelWidth","pixelHeight","s0","t0","s1","t1")


def glyph_bytes(glyphs):
    return b"".join(GLYPH.pack(*(g[k] for k in GLYPH_FIELDS)) for g in glyphs)


def insert_font_records(body, metrics, spec):
    if not spec.get("add_glyphs"):
        return body, metrics
    normal = metrics["normalFont.json"]
    glyphs = normal["glyphs"]
    extra = spec["add_glyphs"]
    if {g["letter"] for g in extra} & {g["letter"] for g in glyphs}:
        raise ValueError("Requested glyph is already allocated")
    name = normal["fontName"].encode()+b"\0"
    signature = glyph_bytes(glyphs)
    combined = sorted([*glyphs,*extra],key=lambda x:x["letter"])
    needle = name+signature
    if body.count(needle)!=1:
        raise ValueError("Unknown or ambiguous IW6 font layout")
    pos=body.index(needle)
    old_count=pos-28
    if struct.unpack_from("<i",body,old_count)[0]!=len(glyphs):
        raise ValueError("Font count header mismatch")
    edited=body[:old_count]+struct.pack("<i",len(combined))+body[old_count+4:pos]+name+glyph_bytes(combined)+body[pos+len(needle):]
    return edited, metrics | {"normalFont.json":normal | {"glyphs":combined}}


def prepare_slots(game, tool, rel, font_path, characters):
    from glk_core import ff_path
    if not FONT_ZONE.fullmatch(rel):
        raise ValueError("Select a supported font FF")
    original,w,h,metrics=assets(tool,ff_path(game,rel))
    alpha=Image.frombytes("RGBA",(w,h),original[131:],"bcn",3).getchannel("A")
    blocked=alpha.point(lambda a:255 if a else 0)
    mask=ImageDraw.Draw(blocked)
    for font in metrics.values():
        for g in font["glyphs"]:
            x,y,r,b=rect(g,w,h)
            if r>x and b>y:
                mask.rectangle((x,y,r-1,b-1),fill=255)
    normal=metrics["normalFont.json"]
    known={g["letter"] for g in normal["glyphs"]}
    requested=sorted({ord(c) for c in characters if not c.isspace()})
    if not requested or any(c in known or c>65535 for c in requested):
        raise ValueError("Enter new BMP code points only")
    face=ImageFont.truetype(str(font_path),normal["pixelHeight"])
    output=bytearray(original[131:])
    glyphs=[]
    for c in requested:
        x0,y0,x1,y1=face.getbbox(chr(c),anchor="ls")
        gw,gh=x1-x0,y1-y0
        dx=round(face.getlength(chr(c)))
        if not 0<gw<=127 or not 0<gh<=127 or not 0<dx<=127:
            raise ValueError(f"Unsupported glyph size for U+{c:04X}")
        bw,bh=(gw+11)//4*4,(gh+11)//4*4
        found=None
        for yy in range(0,h-bh+1,bh):
            for xx in range(0,w-bw+1,bw):
                if not blocked.crop((xx,yy,xx+bw,yy+bh)).getbbox():
                    found=xx,yy
                    break
            if found:
                break
        if not found:
            raise ValueError("No unused BC3 atlas rectangle fits the glyph")
        xx,yy=found
        tile=Image.new("RGBA",(bw,bh),(255,255,255,0))
        ImageDraw.Draw(tile).text((4-x0,4-y0),chr(c),font=face,fill="white",anchor="ls")
        buf=io.BytesIO()
        tile.save(buf,format="DDS",pixel_format="DXT5")
        blocks=buf.getvalue()[128:]
        if len(blocks)!=bw*bh:
            raise ValueError("Unexpected BC3 encoder output")
        stride=bw*4
        for i in range(bh//4):
            start=((yy//4+i)*(w//4)+(xx//4))*16
            output[start:start+stride]=blocks[i*stride:(i+1)*stride]
        mask.rectangle((xx,yy,xx+bw-1,yy+bh-1),fill=255)
        x,y=xx+4,yy+4
        glyphs.append(dict(letter=c,x0=x0,y0=y0,dx=dx,pixelWidth=gw,pixelHeight=gh,
                           s0=x/w,t0=y/h,s1=(x+gw)/w,t1=(y+gh)/h))
    return {"file":rel,"atlas_sha256":sha(original[131:]),"new_sha256":sha(output),
            "add_glyphs":glyphs,"slots":len(glyphs)},bytes(output)

