from functools import lru_cache
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.svgLib.path import parse_path
from picosvg.svg import SVG

SQUARE = 250
BOARD = SQUARE * 8
SVG_SIZE = 45
HERE = Path(__file__).parent
PIECES_DIR = HERE / "pieces-svg"
OUTPUT = HERE / "chess.ttf"

START_POSITION = [
    "rnbqkbnr",
    "pppppppp",
    "........",
    "........",
    "........",
    "........",
    "PPPPPPPP",
    "RNBQKBNR",
]

PIECE_FILES = {"K": "rknight", "Q": "nrking", "R": "rook4", "B": "bishop", "N": "nightrd", "P": "pawn"}

LIGHT_SQUARE, DARK_SQUARE, WHITE_PIECE, INK, SPEED_LINES = range(5)
PALETTE = [
    (0.94, 0.85, 0.71, 1.0),
    (0.71, 0.53, 0.39, 1.0),
    (1.0, 1.0, 1.0, 1.0),
    (0.0, 0.0, 0.0, 1.0),
    (0.0, 0.0, 0.0, 0.45),
]
SVG_COLORS = {"#FFF": WHITE_PIECE, "#FFFFFF": WHITE_PIECE, "#000": INK, "#000000": INK, "URL(#SPEED-GRAD)": SPEED_LINES}


@lru_cache(maxsize=None)
def piece_shapes(piece):
    colour = "w" if piece.isupper() else "b"
    svg = SVG.parse(str(PIECES_DIR / f"{PIECE_FILES[piece.upper()]}-{colour}.svg")).topicosvg()
    return [(SVG_COLORS[shape.fill.upper()], shape.as_path().d) for shape in svg.shapes()]


def draw_svg_path(d, dx, dy):
    pen = TTGlyphPen(None)
    scale = SQUARE / SVG_SIZE
    flip_into_square = (scale, 0, 0, -scale, dx, dy + SQUARE)
    parse_path(d, TransformPen(Cu2QuPen(pen, max_err=1.0, reverse_direction=True), flip_into_square))
    return pen.glyph()


def draw_rect(dx, dy, size):
    pen = TTGlyphPen(None)
    pen.moveTo((dx, dy))
    pen.lineTo((dx, dy + size))
    pen.lineTo((dx + size, dy + size))
    pen.lineTo((dx + size, dy))
    pen.closePath()
    return pen.glyph()


def empty_glyph():
    return TTGlyphPen(None).glyph()


def square_name(file, rank_from_top):
    return f"{'abcdefgh'[file]}{8 - rank_from_top}"


def content_name(piece):
    if piece == ".":
        return "empty"
    return ("w" if piece.isupper() else "b") + piece.upper()


def build(path=OUTPUT):
    glyphs = {".notdef": empty_glyph(), "space": empty_glyph(), "numbersign": empty_glyph()}
    advances = {".notdef": 500, "space": 500, "numbersign": 0}
    color_layers = {}
    board_glyphs = []

    for rank_from_top, row in enumerate(START_POSITION):
        for file, piece in enumerate(row):
            square = square_name(file, rank_from_top)
            dx, dy = file * SQUARE, (7 - rank_from_top) * SQUARE
            is_dark = (file + 8 - rank_from_top) % 2 == 1
            base = f"{square}.{content_name(piece)}"
            background = f"{square}.bg"
            glyphs[base] = empty_glyph()
            glyphs[background] = draw_rect(dx, dy, SQUARE)
            layers = [(background, DARK_SQUARE if is_dark else LIGHT_SQUARE)]
            if piece != ".":
                for index, (colour, d) in enumerate(piece_shapes(piece)):
                    layer = f"{base}.{index}"
                    glyphs[layer] = draw_svg_path(d, dx, dy)
                    layers.append((layer, colour))
            color_layers[base] = layers
            board_glyphs.append(base)

    for name in glyphs:
        advances.setdefault(name, 0)
    advances[board_glyphs[-1]] = BOARD + SQUARE // 2

    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(list(glyphs))
    fb.setupCharacterMap({0x20: "space", 0x23: "numbersign"})
    fb.setupGlyf(glyphs)
    glyf = fb.font["glyf"]
    metrics = {}
    for name, advance in advances.items():
        glyph = glyf[name]
        glyph.recalcBounds(glyf)
        metrics[name] = (advance, getattr(glyph, "xMin", 0))
    fb.setupHorizontalMetrics(metrics)
    ascent, descent = BOARD + 100, -100
    fb.setupHorizontalHeader(ascent=ascent, descent=descent)
    fb.setupNameTable({"familyName": "ChessFont", "styleName": "Regular"})
    fb.setupOS2(
        sTypoAscender=ascent,
        sTypoDescender=descent,
        sTypoLineGap=0,
        usWinAscent=ascent,
        usWinDescent=-descent,
        fsSelection=0x40 | 0x80,
        version=4,
    )
    fb.setupPost()
    fb.setupCOLR(color_layers, version=0)
    fb.setupCPAL([PALETTE])
    fb.addOpenTypeFeatures(
        "languagesystem DFLT dflt;\n"
        "languagesystem latn dflt;\n"
        f"feature liga {{ sub numbersign by {' '.join(board_glyphs)}; }} liga;\n"
    )
    fb.save(path)
    return path


if __name__ == "__main__":
    print(f"wrote {build()}")
