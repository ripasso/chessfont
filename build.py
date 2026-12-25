from functools import lru_cache
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.svgLib.path import parse_path
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.DefaultTable import DefaultTable
from picosvg.svg import SVG

from engine import LAST_STEPS, ROUND, engine_glyphs, engine_lookups, repeat_round
from legality import (
    FRESH,
    REMEMBERED,
    castling_slot_rules,
    geometry_rules,
    hand_promotion_rules,
    legality_classes,
    ownership_rules,
    passant_slot_rules,
)

SQUARE = 250
BOARD = SQUARE * 8
BOARD_ADVANCE = BOARD + SQUARE // 2
ASCENT, DESCENT = BOARD + 100, -400
SVG_SIZE = 45
RULES_PER_SUBTABLE = 16
MOVES_PER_SUBTABLE = 500
HERE = Path(__file__).parent
PIECES_DIR = HERE / "pieces-svg"
LABEL_FONT = HERE / "fonts" / "DejaVuSans-Bold.ttf"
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
PIECE_FILES = {"K": "king", "Q": "amazon", "R": "rook4", "B": "bishop", "N": "nightrd", "P": "pawn"}
CONTENTS = ["empty"] + [colour + piece for colour in "wb" for piece in "PNBRQK"]
SIDES = {"w": "White", "b": "Black"}
TURNS = [f"turn.{side}.{state}" for side in SIDES for state in ("show", "hide", "illegal", "over")]

FRAME_MOVE, FRAME_HAND, FRAME_GEO, FRAME_OWN, FRAME_GATE, FRAME_FIRST_SLOT = range(6)
FRAME_TURN = FRAME_FIRST_SLOT + 64
FRAME_LENGTH = FRAME_TURN + 1
SEPARATORS = {" ": "space", "-": "hyphen", ",": "comma", "x": "x"}
# a font too short for the engine still opens: CoreText gives a few typed characters too little room to think
BOOK = ["e2e4", "e7e5", "g1f3", "b8c6"]
FULL_SPEED_RUN, FULL_SPEED_SPACED_RUN = 4, 10
MOVE_JOINERS = ["", "hyphen", "x", "space"]

LIGHT_SQUARE, DARK_SQUARE, WHITE_PIECE, INK, SPEED_LINES, LABEL, WARNING, SELECTED, LAST_MOVE = range(9)
PALETTE = [
    (0.94, 0.85, 0.71, 1.0),
    (0.71, 0.53, 0.39, 1.0),
    (1.0, 1.0, 1.0, 1.0),
    (0.0, 0.0, 0.0, 1.0),
    (0.0, 0.0, 0.0, 0.45),
    (0.91, 0.90, 0.88, 1.0),
    (0.96, 0.42, 0.38, 1.0),
    (0.98, 0.80, 0.18, 1.0),
    (0.97, 0.86, 0.25, 0.5),
]
FADES = (0.25, 0.6)
REVEAL_PIECES_FROM = 9
REVEAL_DROP = (90, 25)
REVEAL_STEPS = REVEAL_PIECES_FROM + 8 + len(FADES)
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


def shifted_copy(glyphs, glyph_name, dx, dy, scale=1):
    pen = TTGlyphPen(glyphs)
    pen.addComponent(glyph_name, (scale, 0, 0, scale, dx, dy))
    return pen.glyph()


def empty_glyph():
    return TTGlyphPen(None).glyph()


class Lettering:
    def __init__(self, path):
        self.font = TTFont(path)
        self.glyph_set = self.font.getGlyphSet()
        self.cmap = self.font.getBestCmap()
        self.metrics = self.font["hmtx"].metrics
        self.cap_height = self.font["glyf"][self.cmap[ord("H")]].yMax

    def width(self, text, size):
        scale = size / self.cap_height
        return sum(self.metrics[self.cmap[ord(char)]][0] for char in text) * scale

    def draw(self, pieces):
        pen = TTGlyphPen(None)
        for text, x, y, size in pieces:
            scale = size / self.cap_height
            for char in text:
                name = self.cmap[ord(char)]
                self.glyph_set[name].draw(TransformPen(pen, (scale, 0, 0, scale, x, y)))
                x += self.metrics[name][0] * scale
        return pen.glyph()


def square_offset(index):
    return (index % 8) * SQUARE, (7 - index // 8) * SQUARE


def is_dark(index):
    return (index % 8 + 8 - index // 8) % 2 == 1


def content_of(piece):
    if piece == ".":
        return "empty"
    return ("w" if piece.isupper() else "b") + piece.upper()


def start_glyphs():
    names = [f"{SQUARES[index]}.{content_of(piece)}" for index, piece in enumerate("".join(START_POSITION))]
    return [f"{name}.fresh" if name[:2] in FRESH else name for name in names]


def opened_glyphs():
    """The board after 1. e4, which @ starts from: a lone @ earns too little shaping work in Apple's apps to play it."""
    played = {"e2": "e2.empty.hl", "e3": REMEMBERED["e3"][1], "e4": "e4.wP.hl"}
    return [played.get(name[:2], name) for name in start_glyphs()]


def move_glyph(origin, target):
    return f"mv.{origin}{target}"


def char_glyph(char):
    return RANK_GLYPHS[int(char) - 1] if char.isdigit() else char


def glyph_class(names):
    return "[" + " ".join(names) + "]"


def back_to_previous_board(offset, index):
    return offset + FRAME_LENGTH - FRAME_FIRST_SLOT - index


def back_to_this_board(offset, index):
    return offset - (FRAME_FIRST_SLOT + index)


FRAME_KINDS = ["@MOVES", "@HANDS", "@GEOS", "@OWNS", "@GATES"] + ["@SQUARES"] * 64 + ["@TURNS"]


def backtrack(offset, known):
    return " ".join(
        known.get(distance, FRAME_KINDS[(offset - distance) % FRAME_LENGTH]) for distance in range(max(known), 0, -1)
    )


def coordinate_glyphs(lettering, suffix="coord", squares=SQUARES):
    glyphs, layers = {}, {}
    size = 46
    for index, square in enumerate(squares):
        dx, dy = square_offset(index)
        pieces = []
        if index >= 56:
            pieces.append((square[0], dx + SQUARE - 14 - lettering.width(square[0], size), dy + 12, size))
        if index % 8 == 0:
            pieces.append((square[1], dx + 12, dy + SQUARE - 12 - size, size))
        if pieces:
            name = f"{square}.{suffix}"
            glyphs[name] = lettering.draw(pieces)
            layers[square] = (name, LIGHT_SQUARE if is_dark(index) else DARK_SQUARE)
    return glyphs, layers


def draw_disc(cx, cy, r):
    pen = TTGlyphPen(None)
    d = f"M{cx - r},{cy} A{r},{r} 0 1 0 {cx + r},{cy} A{r},{r} 0 1 0 {cx - r},{cy} Z"
    parse_path(d, Cu2QuPen(pen, max_err=1.0))
    return pen.glyph()


def turn_glyphs(glyphs, lettering):
    left, baseline, size = -BOARD_ADVANCE, -270, 110
    badge = 95
    glyphs["turn.badge"] = draw_disc(left + badge, baseline + size / 2, badge)
    color_layers = {}
    for side, label in SIDES.items():
        pawn_layers = [("turn.badge", LABEL)]
        for layer, (colour, _) in enumerate(piece_shapes(f"{side}P")):
            name = f"turn.{side}.pawn{layer}"
            glyphs[name] = shifted_copy(glyphs, f"{side}P.layer{layer}", left + badge - SQUARE * 0.35, baseline + size / 2 - SQUARE * 0.37, scale=0.7)
            pawn_layers.append((name, colour))
        for state, text, colour in (("show", f"{label} to move", LABEL), ("illegal", "Illegal move – try again", WARNING), ("over", "No moves – game over", LABEL)):
            text_name = f"turn.{side}.{state}.text"
            glyphs[text_name] = lettering.draw([(text, left + 2 * badge + 50, baseline, size)])
            glyphs[f"turn.{side}.{state}"] = empty_glyph()
            color_layers[f"turn.{side}.{state}"] = pawn_layers + [(text_name, colour)]
        glyphs[f"turn.{side}.hide"] = empty_glyph()
    return color_layers


def square_highlights(glyphs):
    color_layers = {}
    thickness = 22
    for index, square in enumerate(SQUARES):
        dx, dy = square_offset(index)
        dx -= BOARD_ADVANCE
        ring = TTGlyphPen(None)
        for x, y, size, clockwise in ((dx, dy, SQUARE, True), (dx + thickness, dy + thickness, SQUARE - 2 * thickness, False)):
            corners = [(x, y), (x, y + size), (x + size, y + size), (x + size, y)]
            corners = corners if clockwise else corners[::-1]
            ring.moveTo(corners[0])
            for corner in corners[1:]:
                ring.lineTo(corner)
            ring.closePath()
        glyphs[f"sel.{square}.ring"] = ring.glyph()
        glyphs[f"sel.{square}"] = empty_glyph()
        glyphs[f"sel.{square}.black"] = empty_glyph()
        color_layers[f"sel.{square}"] = [(f"sel.{square}.ring", SELECTED)]
        color_layers[f"sel.{SQUARES[63 - index]}.black"] = [(f"sel.{square}.ring", SELECTED)]
    return color_layers


def faded(colour, age):
    return colour + len(PALETTE) * (age + 1) if age < len(FADES) else colour


def reveal_palette():
    return PALETTE + [(r, g, b, a * fade) for fade in FADES for r, g, b, a in PALETTE]


def reveal_glyphs(glyphs, coordinate_layers):
    color_layers = {}
    pieces = "".join(START_POSITION)
    for step in range(REVEAL_STEPS):
        layers = []
        for index, square in enumerate(SQUARES):
            file, rank = index % 8, 7 - index // 8
            square_age = step - file - rank
            if square_age < 0:
                continue
            layers.append((f"{square}.bg", faded(DARK_SQUARE if is_dark(index) else LIGHT_SQUARE, square_age)))
            if square in coordinate_layers:
                name, colour = coordinate_layers[square]
                layers.append((name, faded(colour, square_age)))
            piece_age = step - REVEAL_PIECES_FROM - file
            if pieces[index] == "." or piece_age < 0:
                continue
            content = content_of(pieces[index])
            dx, dy = square_offset(index)
            lift = REVEAL_DROP[piece_age] if piece_age < len(REVEAL_DROP) else 0
            for layer, (colour, _) in enumerate(piece_shapes(content)):
                name = f"{square}.{content}.{layer}.drop{lift}"
                glyphs.setdefault(name, shifted_copy(glyphs, f"{content}.layer{layer}", dx, dy + lift))
                layers.append((name, faded(colour, piece_age)))
        glyphs[f"reveal.{step}"] = empty_glyph()
        color_layers[f"reveal.{step}"] = layers
    return color_layers


def reveal_lookups(typed_glyphs):
    steps = [f"reveal.{step}" for step in range(REVEAL_STEPS)]
    lines = [f"@REVEAL = {glyph_class(steps)};", "lookup reveal {"]
    lines.append(f"  ignore sub {glyph_class(['.notdef', 'numbersign'] + typed_glyphs)} space';")
    lines.append(f"  sub {steps[-1]} space' by numbersign;")
    for before, after in zip(steps, steps[1:]):
        lines.append(f"  sub {before} space' by {after};")
    lines.append(f"  sub space' by {steps[0]};")
    lines.append("} reveal;")
    lines.append("lookup hide_earlier_reveals { sub @REVEAL' [@REVEAL numbersign] by blank; } hide_earlier_reveals;")
    return lines


def seen_by_black(name):
    square, content, *state = name.split(".")
    return ".".join([square, content, "black"] + [s for s in state if s == "hl"])


def turn_board_lookups(holding):
    """After @ every board is shown from black's side: each turned square turns the next one."""
    squares = [name for names in holding.values() for name in names]
    rings = [f"sel.{square}" for square in SQUARES]
    lines = [f"@TURNED = {glyph_class(dict.fromkeys(seen_by_black(name) for name in squares))};"]
    lines.append(f"lookup turn_square useExtension {{ sub {glyph_class(squares)} by {glyph_class(seen_by_black(name) for name in squares)}; }} turn_square;")
    lines.append(f"lookup turn_ring useExtension {{ sub {glyph_class(rings)} by {glyph_class(f'{ring}.black' for ring in rings)}; }} turn_ring;")
    lines.append("lookup turn_board useExtension {")
    lines.append("  sub [black @TURNED] @SQUARES' lookup turn_square;")
    lines.append("  sub @TURNED @TURNS @MOVES @HANDS @GEOS @OWNS @GATES @SQUARES' lookup turn_square;")
    lines.append("  sub @TURNED @TURNS sel_ring' lookup turn_ring;".replace("sel_ring", glyph_class(rings)))
    return lines + ["} turn_board;"]


def features(squares_by_content, highlighted_by_content, moves):
    remembered = [name for _, name in REMEMBERED.values()]
    holding = {content: squares_by_content[content] + highlighted_by_content[content] + [n for c, n in REMEMBERED.values() if c == content] for content in CONTENTS}
    lines = [
        "languagesystem DFLT dflt;",
        "languagesystem latn dflt;",
        f"@SQUARES = {glyph_class(name for names in holding.values() for name in names)};",
        f"@MOVES = {glyph_class(move_glyph(o, t) for o, t in moves)};",
        f"@HANDS = {glyph_class(f'hand.{content}' for content in CONTENTS)};",
        "@GEOS = [geo.ok geo.no];",
        "@OWNS = [own.ok own.no];",
        "@GATES = [gate.ok gate.illegal];",
        f"@TURNS = {glyph_class(TURNS)};",
        f"@SLOTS = {glyph_class(f'slot.{square}' for square in SQUARES)};",
        "@ANY = [@SQUARES @HANDS @GEOS @OWNS @GATES @TURNS @MOVES];",
    ]
    for side in SIDES:
        lines.append(f"@{side.upper()}_TO_MOVE = {glyph_class(t for t in TURNS if t.startswith(f'turn.{side}.'))};")
    for content in CONTENTS:
        lines.append(f"@HOLDING_{content} = {glyph_class(holding[content])};")
    for square in SQUARES:
        lines.append(f"@FROM_{square} = {glyph_class(move_glyph(o, t) for o, t in moves if o == square)};")
        lines.append(f"@TO_{square} = {glyph_class(move_glyph(o, t) for o, t in moves if t == square)};")
    for content in CONTENTS:
        lines.append(f"lookup SET_{content} {{ sub @SLOTS by {glyph_class(squares_by_content[content])}; }} SET_{content};")
        lines.append(f"lookup MARK_{content} {{ sub @SLOTS by {glyph_class(highlighted_by_content[content])}; }} MARK_{content};")
        lines.append(f"lookup HOLD_{content} {{ sub hand by hand.{content}; }} HOLD_{content};")
    lines.append(f"lookup REMEMBER {{ sub {glyph_class(f'slot.{square}' for square in REMEMBERED)} by {glyph_class(remembered)}; }} REMEMBER;")
    lines += legality_classes(holding, moves)
    for stage, verdicts in (("GATE", ("ok", "illegal")), ("GEO", ("ok", "no")), ("OWN", ("ok", "no"))):
        for verdict in verdicts:
            glyph = stage.lower()
            lines.append(f"lookup {stage}_{verdict} {{ sub {glyph} by {glyph}.{verdict}; }} {stage}_{verdict};")
    for turn in TURNS:
        lines.append(f"lookup SET_{turn.replace('.', '_')} {{ sub [turn turn.start] by {turn}; }} SET_{turn.replace('.', '_')};")

    typed_glyphs = [char_glyph(c) for c in FILES + "12345678"] + list(SEPARATORS.values())
    typed_glyphs.append("question")
    typed = glyph_class(typed_glyphs)
    lines.append("lookup play_black { sub at by black numbersign; } play_black;")
    lines.append(f"@SEPARATORS = {glyph_class(SEPARATORS.values())};")
    lines.append(f"lookup KEEP {{ sub {typed} by {typed}; }} KEEP;")
    lines.append(f"lookup chain_typing {{ sub [numbersign {typed[1:-1]}] {typed}' lookup KEEP; }} chain_typing;")

    lines += reveal_lookups(typed_glyphs)
    lines.append("lookup read_moves useExtension {")
    for number, (origin, target) in enumerate(moves):
        if number and number % MOVES_PER_SUBTABLE == 0:
            lines.append("  subtable;")
        for joiner in MOVE_JOINERS:
            letters = [char_glyph(c) for c in origin] + ([joiner] if joiner else []) + [char_glyph(c) for c in target]
            lines.append(f"  sub {' '.join(letters)} by {move_glyph(origin, target)};")
    lines.append("} read_moves;")

    held_space_rounds = [f"absorb_held_space_{n}" for n in range(8)]
    for name in held_space_rounds:
        lines.append(f"lookup {name} {{")
        for run in range(64, 0, -1):
            lines.append(f"  sub numbersign {' '.join(['space'] * run)} by numbersign;")
        lines.append(f"}} {name};")

    # shortcut: only one ? in three of a long run gets a reply, or every second when spaced, because shapers allow
    # too little work per typed character for more
    lines.append("lookup skip_question { sub question by skipped; } skip_question;")
    lines.append("lookup thin_out_questions {")
    lines.append("  ignore sub skipped skipped question', skipped @SEPARATORS question';")
    lines.append("  sub skipped question' lookup skip_question;")
    lines.append(f"  sub {'[question skipped] ' * (FULL_SPEED_RUN - 1)} question question' lookup skip_question;")
    lines.append(f"  sub {'[question skipped] @SEPARATORS ' * (FULL_SPEED_SPACED_RUN - 1)} question @SEPARATORS question' lookup skip_question;")
    lines.append("} thin_out_questions;")
    lines.append("lookup drop_skipped { sub skipped by NULL; } drop_skipped;")

    for round_number in (1, 2):
        lines.append(f"lookup absorb_separators_{round_number} useExtension {{")
        for number, glyph in enumerate(["numbersign", "question"] + [move_glyph(o, t) for o, t in moves]):
            if number and number % MOVES_PER_SUBTABLE == 0:
                lines.append("  subtable;")
            lines.append(f"  sub {glyph} @SEPARATORS by {glyph};")
        lines.append(f"}} absorb_separators_{round_number};")

    lines.append("lookup select_square {")
    for square in SQUARES:
        lines.append(f"  sub {char_glyph(square[0])} {char_glyph(square[1])} by sel.{square};")
    lines.append("} select_square;")

    for number, move in enumerate(BOOK):
        lines.append(f"lookup BOOK_{number} {{ sub question by {move_glyph(move[:2], move[2:])}; }} BOOK_{number};")
    lines.append("lookup open_by_book {")
    for number in range(1, len(BOOK)):
        played = " ".join([move_glyph(move[:2], move[2:]) for move in BOOK[1:number]] + ["question' lookup"])
        lines.append(f"  sub black numbersign {played} BOOK_{number};")
    for number in range(len(BOOK)):
        played = " ".join(["numbersign"] + [move_glyph(move[:2], move[2:]) for move in BOOK[:number]])
        lines.append(f"  sub {played} question' lookup BOOK_{number};")
    lines.append("} open_by_book;")

    lines.append("lookup open_frames useExtension {")
    for origin, target in moves:
        lines.append(f"  sub {move_glyph(origin, target)} by {move_glyph(origin, target)} frame;")
    lines.append("  sub question by think;")
    lines.append("} open_frames;")

    lines.append(f"lookup LAY_START {{ sub numbersign by {' '.join(start_glyphs())} turn.start; }} LAY_START;")
    for shown in ("hide", "show"):
        lines.append(f"lookup LAY_OPENED_{shown} {{ sub numbersign by {' '.join(opened_glyphs())} turn.b.{shown}; }} LAY_OPENED_{shown};")
    lines.append("lookup lay_start {")
    lines.append("  sub black numbersign' lookup LAY_OPENED_hide [@MOVES think];")
    lines.append("  sub black numbersign' lookup LAY_OPENED_show;")
    lines.append("  sub numbersign' lookup LAY_START;")
    lines.append("} lay_start;")
    lines.append(f"lookup lay_frame {{ sub frame by hand geo own gate {' '.join(f'slot.{square}' for square in SQUARES)} turn; }} lay_frame;")

    rules = hand_promotion_rules(FRAME_HAND, FRAME_HAND - FRAME_MOVE, back_to_previous_board, backtrack)
    for index, square in enumerate(SQUARES):
        for content in CONTENTS:
            context = backtrack(FRAME_HAND, {1: f"@FROM_{square}", back_to_previous_board(FRAME_HAND, index): f"@HOLDING_{content}"})
            rules.append(f"  sub {context} hand' lookup HOLD_{content};")

    rules += geometry_rules(FRAME_GEO, FRAME_GEO - FRAME_MOVE, FRAME_GEO - FRAME_HAND, back_to_previous_board, backtrack, moves)
    rules += ownership_rules(
        FRAME_OWN, FRAME_OWN - FRAME_MOVE, FRAME_OWN - FRAME_HAND, FRAME_OWN + 1, back_to_previous_board, backtrack
    )
    verdicts = {FRAME_GATE - FRAME_GEO: "geo.ok", FRAME_GATE - FRAME_OWN: "own.ok"}
    rules.append(f"  sub {backtrack(FRAME_GATE, verdicts)} gate' lookup GATE_ok;")
    rules.append("  sub gate' lookup GATE_illegal;")
    rules += castling_slot_rules(FRAME_FIRST_SLOT, FRAME_MOVE, FRAME_HAND, FRAME_GATE, backtrack)
    rules += passant_slot_rules(FRAME_FIRST_SLOT, FRAME_MOVE, FRAME_HAND, FRAME_GATE, back_to_previous_board, backtrack)

    for index, square in enumerate(SQUARES):
        offset = FRAME_FIRST_SLOT + index
        gate = offset - FRAME_GATE
        hand = offset - FRAME_HAND
        move = offset - FRAME_MOVE
        context = backtrack(offset, {move: f"@FROM_{square}", gate: "gate.ok"})
        rules.append(f"  sub {context} slot.{square}' lookup MARK_empty;")
        for content in CONTENTS:
            context = backtrack(offset, {move: f"@TO_{square}", hand: f"hand.{content}", gate: "gate.ok"})
            rules.append(f"  sub {context} slot.{square}' lookup MARK_{content};")
    for square, (content, name) in REMEMBERED.items():
        offset = FRAME_FIRST_SLOT + SQUARES.index(square)
        known = {FRAME_LENGTH: name}
        if content == "empty":
            known[offset - FRAME_GATE] = "gate.illegal"
        rules.append(f"  sub {backtrack(offset, known)} slot.{square}' lookup REMEMBER;")
    for content in CONTENTS:
        context = " ".join([f"@HOLDING_{content}"] + ["@ANY"] * (FRAME_LENGTH - 1))
        rules.append(f"  sub {context} @SLOTS' lookup SET_{content};")

    rules.append("  sub turn.start' lookup SET_turn_w_hide [@MOVES think];")
    rules.append("  sub turn.start' lookup SET_turn_w_show;")
    gate = FRAME_TURN - FRAME_GATE
    for side, other in (("w", "b"), ("b", "w")):
        for verdict, then_side, shown in (("illegal", side, "illegal"), ("ok", other, "show")):
            context = backtrack(FRAME_TURN, {FRAME_LENGTH: f"@{side.upper()}_TO_MOVE", gate: f"gate.{verdict}"})
            rules.append(f"  sub {context} turn' lookup SET_turn_{then_side}_hide [@MOVES think];")
            rules.append(f"  sub {context} turn' lookup SET_turn_{then_side}_{shown};")

    lines.append("lookup play_moves useExtension {")
    for start in range(0, len(rules), RULES_PER_SUBTABLE):
        lines.extend(rules[start : start + RULES_PER_SUBTABLE])
        lines.append("  subtable;")
    lines.append("} play_moves;")

    lines += engine_lookups(squares_by_content, highlighted_by_content)
    lines += turn_board_lookups(holding)

    lines.append(
        "feature liga { lookup play_black; lookup chain_typing; lookup reveal; lookup hide_earlier_reveals; lookup read_moves; "
        + "".join(f"lookup {name}; " for name in held_space_rounds)
        + "lookup thin_out_questions; lookup drop_skipped; lookup absorb_separators_1; lookup absorb_separators_2; lookup open_by_book; "
        "lookup select_square; lookup open_frames; lookup lay_start; " + "".join(f"lookup {name}; " for name in ROUND + LAST_STEPS) + "} liga;"
    )
    lines.append(f"feature kern {{ pos @HANDS -{BOARD_ADVANCE}; }} kern;")
    return "\n".join(lines) + "\n"


def build(path=OUTPUT):
    lettering = Lettering(LABEL_FONT)
    glyphs = {".notdef": empty_glyph(), "space": empty_glyph(), "numbersign": empty_glyph(), "blank": empty_glyph(), "at": empty_glyph(), "black": empty_glyph()}
    advances = {".notdef": 500}
    cmap = {0x20: "space", 0x23: "numbersign", 0x3F: "question", 0x40: "at"}
    for char in FILES + "12345678":
        name = char_glyph(char)
        glyphs[name] = empty_glyph()
        cmap[ord(char)] = name
        cmap[ord(char.upper())] = name
    for char, name in SEPARATORS.items():
        glyphs.setdefault(name, empty_glyph())
        cmap[ord(char)] = name
        cmap[ord(char.upper())] = name

    for content in CONTENTS[1:]:
        for layer, (_, d) in enumerate(piece_shapes(content)):
            glyphs[f"{content}.layer{layer}"] = draw_svg_path(d)

    squares_by_content = {content: [] for content in CONTENTS}
    highlighted_by_content = {content: [] for content in CONTENTS}
    for by_content, suffix in ((squares_by_content, ""), (highlighted_by_content, ".hl")):
        for content in CONTENTS:
            for square in SQUARES:
                name = f"{square}.{content}{suffix}"
                glyphs[name] = empty_glyph()
                by_content[content].append(name)
                if square == "h1":
                    advances[name] = BOARD_ADVANCE
    for square, (_, name) in REMEMBERED.items():
        glyphs[name] = empty_glyph()
    advances[REMEMBERED["h1"][1]] = BOARD_ADVANCE
    # in a block of their own: shapers reject the font when the normal squares are not consecutive glyphs
    for name in [name for by_content in (squares_by_content, highlighted_by_content) for names in by_content.values() for name in names]:
        glyphs[seen_by_black(name)] = empty_glyph()
        if name in advances:
            advances[seen_by_black(name)] = BOARD_ADVANCE
    verdict_glyphs = ["geo.ok", "geo.no", "own.ok", "own.no", "gate.ok", "gate.illegal"]
    for name in [f"hand.{content}" for content in CONTENTS] + verdict_glyphs:
        glyphs[name] = empty_glyph()
    color_layers = turn_glyphs(glyphs, lettering)
    color_layers.update(square_highlights(glyphs))
    moves = [(origin, target) for origin in SQUARES for target in SQUARES if origin != target]
    for origin, target in moves:
        glyphs[move_glyph(origin, target)] = empty_glyph()
    for name in ["frame", "hand", "geo", "own", "gate", "turn", "turn.start", "skipped"] + [f"slot.{square}" for square in SQUARES]:
        glyphs[name] = empty_glyph()

    for name in engine_glyphs():
        glyphs[name] = empty_glyph()

    coordinates, coordinate_layers = coordinate_glyphs(lettering)
    black_coordinates, black_coordinate_layers = coordinate_glyphs(lettering, "coord.black", SQUARES[::-1])
    glyphs.update({**coordinates, **black_coordinates})
    for content in CONTENTS:
        for index, square in enumerate(SQUARES):
            dx, dy = square_offset(index)
            background = f"{square}.bg"
            if background not in glyphs:
                glyphs[background] = draw_rect(dx, dy, SQUARE)
            name = f"{square}.{content}"
            tint = f"{square}.tint"
            if tint not in glyphs:
                glyphs[tint] = draw_rect(dx, dy, SQUARE)
            under = [(background, DARK_SQUARE if is_dark(index) else LIGHT_SQUARE)]
            over = []
            if content != "empty":
                for layer, (colour, _) in enumerate(piece_shapes(content)):
                    placed = f"{name}.{layer}"
                    glyphs[placed] = shifted_copy(glyphs, f"{content}.layer{layer}", dx, dy)
                    over.append((placed, colour))
            for shown, labels in ((name, coordinate_layers), (f"{SQUARES[63 - index]}.{content}.black", black_coordinate_layers)):
                label = [labels[shown[:2]]] if shown[:2] in labels else []
                color_layers[shown] = under + label + over
                color_layers[f"{shown}.hl"] = under + [(tint, LAST_MOVE)] + label + over
    color_layers.update({name: color_layers[f"{square}.{content}"] for square, (content, name) in REMEMBERED.items()})
    color_layers.update(reveal_glyphs(glyphs, coordinate_layers))
    for step in range(REVEAL_STEPS):
        advances[f"reveal.{step}"] = BOARD_ADVANCE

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
    fb.setupHorizontalHeader(ascent=ASCENT, descent=DESCENT)
    fb.setupNameTable(
        {
            "familyName": "ChessFont",
            "styleName": "Regular",
            "uniqueFontIdentifier": "ChessFont-Regular-1.0",
            "fullName": "ChessFont Regular",
            "psName": "ChessFont-Regular",
            "version": "Version 1.000",
        }
    )
    fb.setupOS2(
        sTypoAscender=ASCENT,
        sTypoDescender=DESCENT,
        sTypoLineGap=0,
        usWinAscent=ASCENT,
        usWinDescent=-DESCENT,
        fsSelection=0x40 | 0x80,
        version=4,
    )
    fb.setupPost()
    fb.setupCOLR(color_layers, version=0)
    fb.setupCPAL([reveal_palette()])
    fb.addOpenTypeFeatures(features(squares_by_content, highlighted_by_content, moves))
    unrolled = DefaultTable("GSUB")
    unrolled.data = repeat_round(fb.font["GSUB"].compile(fb.font))
    fb.font["GSUB"] = unrolled
    fb.save(path)
    return path


if __name__ == "__main__":
    print(f"wrote {build()}")
