"""Build assets/fonts/ArabicUI-*.ttf: Tajawal (SIL OFL) plus the symbols it lacks
(arrows, triangles, …) copied from Montserrat (SIL OFL), renamed per the OFL."""
import os
import sys

from fontTools.ttLib import TTFont

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))   # vendored arabic_reshaper

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "fonts_src")
OUT = os.path.join(HERE, "..", "assets", "fonts")
PAIRS = {"Regular": "Montserrat-Regular.ttf", "Medium": "Montserrat-SemiBold.ttf", "Bold": "Montserrat-Bold.ttf"}


def copy_glyph(src, dst, name, done):
    if name in done or name in dst["glyf"].glyphs:
        return done.setdefault(name, name if name in dst["glyf"].glyphs else name)
    g = src["glyf"][name]
    new = name if name not in dst.getGlyphOrder() else name + ".mont"
    done[name] = new
    if g.isComposite():
        for comp in g.components:
            comp.glyphName = copy_glyph(src, dst, comp.glyphName, done)
    dst["glyf"].glyphs[new] = g
    dst["hmtx"].metrics[new] = src["hmtx"].metrics[name]
    dst.setGlyphOrder(dst.getGlyphOrder() + [new])
    return new


def form_glyphs(font):
    """{base glyph: {feature: glyph}} from the font's Arabic single substitutions (isol/init/medi/fina)."""
    gsub = font["GSUB"].table
    out = {}
    for fr in gsub.FeatureList.FeatureRecord:
        if fr.FeatureTag not in ("isol", "init", "medi", "fina"):
            continue
        for li in fr.Feature.LookupListIndex:
            lk = gsub.LookupList.Lookup[li]
            for st in lk.SubTable:
                if lk.LookupType == 7:
                    st = st.ExtSubTable
                for a, b in (getattr(st, "mapping", None) or {}).items():
                    out.setdefault(a, {}).setdefault(fr.FeatureTag, b)
    return out


def add_presentation_forms(font):
    """Map Arabic presentation-form code points (which our reshaper emits) to the right glyphs."""
    from arabic_reshaper.letters import LETTERS_ARABIC
    cmap = font.getBestCmap()
    forms = form_glyphs(font)
    added = 0
    for base, shapes in LETTERS_ARABIC.items():
        g = cmap.get(ord(base))
        if not g:
            continue
        for shape, feat in zip(shapes, ("isol", "init", "medi", "fina")):
            if not shape or ord(shape) in cmap:
                continue
            glyph = forms.get(g, {}).get(feat) or (g if feat == "isol" else None)
            if glyph:
                for t in font["cmap"].tables:
                    if t.isUnicode():
                        t.cmap[ord(shape)] = glyph
                added += 1
    return added


def build(weight, mont):
    dst = TTFont(os.path.join(SRC, f"Tajawal-{weight}.ttf"))
    src = TTFont(os.path.join(HERE, "..", "assets", "fonts", mont))
    have, theirs = dst.getBestCmap(), src.getBestCmap()
    done = {}
    added = 0
    for cp, gname in theirs.items():
        if cp >= 0x2000 and cp not in have:
            new = copy_glyph(src, dst, gname, done)
            for t in dst["cmap"].tables:
                if t.isUnicode():
                    t.cmap[cp] = new
            added += 1
    added += add_presentation_forms(dst)
    dst["maxp"].numGlyphs = len(dst.getGlyphOrder())
    for rec in dst["name"].names:
        if rec.nameID in (1, 3, 4, 6, 16):
            s = rec.toUnicode().replace("Tajawal", "Falcons Arabic")
            rec.string = s if rec.nameID != 6 else s.replace(" ", "")
    if "post" in dst:
        dst["post"].formatType = 3.0       # drop glyph-name table (names may clash)
    dst.save(os.path.join(OUT, f"ArabicUI-{weight}.ttf"))
    return added


if __name__ == "__main__":
    for w, m in PAIRS.items():
        print(w, "added", build(w, m), "symbols")
