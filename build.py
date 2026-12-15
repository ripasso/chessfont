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
BOARD_ADVANCE = BOARD + SQUARE // 2
SVG_SIZE = 45
RULES_PER_SUBTABLE = 8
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

FILES = "abcdefgh"
RANK_GLYPHS = ["one", "two", "three", "four", "five", "six", "seven", "eight"]
SQUARES = [f"{FILES[index % 8]}{8 - index // 8}" for index in range(64)]
PIECE_FILES = {"K": "rknight", "Q": "nrking", "R": "rook4", "B": "bishop", "N": "nightrd", "P": "pawn"}
CONTENTS = ["empty"] + [colour + piece for colour in "wb" for piece in "PNBRQK"]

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
def piece_shapes(content):
    colour = content[0]
    svg = SVG.parse(str(PIECES_DIR / f"{PIECE_FILES[content[1]]}-{colour}.svg")).topicosvg()
    return [(SVG_COLORS[shape.fill.upper()], shape.as_path().d) for shape in svg.shapes()]


def draw_svg_path(d):
    pen = TTGlyphPen(None)
    scale = SQUARE / SVG_SIZE
    flip_into_square = (scale, 0, 0, -scale, 0, SQUARE)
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


def shifted_copy(glyphs, glyph_name, dx, dy):
    pen = TTGlyphPen(glyphs)
    pen.addComponent(glyph_name, (1, 0, 0, 1, dx, dy))
    return pen.glyph()


def empty_glyph():
    return TTGlyphPen(None).glyph()


def square_offset(index):
    return (index % 8) * SQUARE, (7 - index // 8) * SQUARE


def is_dark(index):
    return (index % 8 + 8 - index // 8) % 2 == 1


def content_of(piece):
    if piece == ".":
        return "empty"
    return ("w" if piece.isupper() else "b") + piece.upper()


def start_glyphs():
    return [f"{SQUARES[index]}.{content_of(piece)}" for index, piece in enumerate("".join(START_POSITION))]


def move_glyph(origin, target):
    return f"mv.{origin}{target}"


def char_glyph(char):
    return RANK_GLYPHS[int(char) - 1] if char.isdigit() else char


def glyph_class(names):
    return "[" + " ".join(names) + "]"


def features(squares_by_content, moves):
    lines = [
        "languagesystem DFLT dflt;",
        "languagesystem latn dflt;",
        f"@SQUARES = {glyph_class(name for names in squares_by_content.values() for name in names)};",
        f"@MOVES = {glyph_class(move_glyph(o, t) for o, t in moves)};",
        f"@HANDS = {glyph_class(f'hand.{content}' for content in CONTENTS)};",
        f"@SLOTS = {glyph_class(f'slot.{square}' for square in SQUARES)};",
        "@ANY = [@SQUARES @HANDS @MOVES];",
    ]
    for content in CONTENTS:
        lines.append(f"@HOLDING_{content} = {glyph_class(squares_by_content[content])};")
    for square in SQUARES:
        lines.append(f"@FROM_{square} = {glyph_class(move_glyph(o, t) for o, t in moves if o == square)};")
        lines.append(f"@TO_{square} = {glyph_class(move_glyph(o, t) for o, t in moves if t == square)};")
    for content in CONTENTS:
        lines.append(f"lookup SET_{content} {{ sub @SLOTS by {glyph_class(squares_by_content[content])}; }} SET_{content};")
        lines.append(f"lookup HOLD_{content} {{ sub hand by hand.{content}; }} HOLD_{content};")

    typed = glyph_class(char_glyph(c) for c in FILES + "12345678")
    lines.append(f"lookup KEEP {{ sub {typed} by {typed}; }} KEEP;")
    lines.append(f"lookup chain_typing {{ sub [numbersign {typed[1:-1]}] {typed}' lookup KEEP; }} chain_typing;")

    lines.append("lookup read_moves useExtension {")
    for origin, target in moves:
        letters = [char_glyph(c) for c in origin + target]
        lines.append(f"  sub {' '.join(letters)} by {move_glyph(origin, target)};")
    lines.append("} read_moves;")

    lines.append("lookup open_frames useExtension {")
    for origin, target in moves:
        lines.append(f"  sub {move_glyph(origin, target)} by {move_glyph(origin, target)} frame;")
    lines.append("} open_frames;")

    lines.append("lookup lay_boards {")
    lines.append(f"  sub numbersign by {' '.join(start_glyphs())};")
    lines.append(f"  sub frame by hand {' '.join(f'slot.{square}' for square in SQUARES)};")
    lines.append("} lay_boards;")

    lines.append("lookup play_moves useExtension {")
    rules = []
    for index, square in enumerate(SQUARES):
        rest_of_previous_board = " ".join(["@SQUARES"] * (63 - index))
        for content in CONTENTS:
            rules.append(f"  sub @HOLDING_{content} {rest_of_previous_board} @FROM_{square} hand' lookup HOLD_{content};")
    for index, square in enumerate(SQUARES):
        current_board = " ".join(["@SQUARES"] * index)
        rules.append(f"  sub @FROM_{square} @HANDS {current_board} slot.{square}' lookup SET_empty;")
        for content in CONTENTS:
            rules.append(f"  sub @TO_{square} hand.{content} {current_board} slot.{square}' lookup SET_{content};")
    same_square_one_board_back = " ".join(["@ANY"] * 65)
    for content in CONTENTS:
        rules.append(f"  sub @HOLDING_{content} {same_square_one_board_back} @SLOTS' lookup SET_{content};")
    for start in range(0, len(rules), RULES_PER_SUBTABLE):
        lines.extend(rules[start : start + RULES_PER_SUBTABLE])
        lines.append("  subtable;")
    lines.append("} play_moves;")

    lines.append("feature liga { lookup chain_typing; lookup read_moves; lookup open_frames; lookup lay_boards; lookup play_moves; } liga;")
    lines.append(f"feature kern {{ pos @HANDS -{BOARD_ADVANCE}; }} kern;")
    return "\n".join(lines) + "\n"


def build(path=OUTPUT):
    glyphs = {".notdef": empty_glyph(), "space": empty_glyph(), "numbersign": empty_glyph()}
    advances = {".notdef": 500, "space": 500}
    cmap = {0x20: "space", 0x23: "numbersign"}
    for char in FILES + "12345678":
        name = char_glyph(char)
        glyphs[name] = empty_glyph()
        cmap[ord(char)] = name

    for content in CONTENTS[1:]:
        for layer, (_, d) in enumerate(piece_shapes(content)):
            glyphs[f"{content}.layer{layer}"] = draw_svg_path(d)

    color_layers = {}
    squares_by_content = {content: [] for content in CONTENTS}
    for content in CONTENTS:
        for square in SQUARES:
            name = f"{square}.{content}"
            glyphs[name] = empty_glyph()
            squares_by_content[content].append(name)
            if square == "h1":
                advances[name] = BOARD_ADVANCE
    for name in [f"hand.{content}" for content in CONTENTS]:
        glyphs[name] = empty_glyph()
    moves = [(origin, target) for origin in SQUARES for target in SQUARES if origin != target]
    for origin, target in moves:
        glyphs[move_glyph(origin, target)] = empty_glyph()
    for name in ["frame", "hand"] + [f"slot.{square}" for square in SQUARES]:
        glyphs[name] = empty_glyph()

    for content in CONTENTS:
        for index, square in enumerate(SQUARES):
            dx, dy = square_offset(index)
            background = f"{square}.bg"
            if background not in glyphs:
                glyphs[background] = draw_rect(dx, dy, SQUARE)
            name = f"{square}.{content}"
            layers = [(background, DARK_SQUARE if is_dark(index) else LIGHT_SQUARE)]
            if content != "empty":
                for layer, (colour, _) in enumerate(piece_shapes(content)):
                    placed = f"{name}.{layer}"
                    glyphs[placed] = shifted_copy(glyphs, f"{content}.layer{layer}", dx, dy)
                    layers.append((placed, colour))
            color_layers[name] = layers

    for name in glyphs:
        advances.setdefault(name, 0)

    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(list(glyphs))
    fb.setupCharacterMap(cmap)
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
    fb.addOpenTypeFeatures(features(squares_by_content, moves))
    fb.save(path)
    return path


if __name__ == "__main__":
    print(f"wrote {build()}")
