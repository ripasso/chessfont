"""The font's own player: typing ? makes the side to move choose a move.

Each reply is worked out by turning the current board into scratch glyphs, seen from the side to move,
and turning it back with the reply played on it. Values are in eighths of a pawn.

Shapers give a line of text a budget per typed character and charge every contextual match for the
distance it spans, so steps read neighbours wherever possible and delete what is no longer needed.
"""

import struct

from legality import FILES, REMEMBERED, SQUARES, coords, glyph_class, is_diagonal, is_king_step, is_knight_move, is_straight, path_between

# shortcut: a font cannot loop, so replies per game are capped here; raise it if longer games matter
MAX_REPLIES = 120

# F is a rook and G a king that has not moved, and x an empty square that a pawn just passed over
VALUES = {"_": 0, "P": 1, "N": 3, "B": 3, "R": 5, "Q": 9, "K": 30, "x": 1, "F": 5, "G": 30}
CASTLING_BONUS = 6
ATTACKER_VALUES = [0, 1, 3, 5, 9, 0]
UNDO, CHECK, MATE = -14, 1, 101
SCORE_LOW, SCORE_HIGH = -90, 490
SCORE_BUCKET = 24

# pawns are P when they head the way their side does for white, and D (own, down) or U (enemy, up) for black
EMPTY, PASSED, OWN, ENEMY = "_", "x", ["oP", "oD", "oN", "oB", "oR", "oF", "oQ", "oK", "oG"], ["eP", "eU", "eN", "eB", "eR", "eF", "eQ", "eK", "eG"]
OPEN = [EMPTY, PASSED]
FREE = 0
LINE, UNDOES, EMPTY_BARRED, PAWNS_ONLY = 1, 2, 3, 4
CHECKER, ENEMY_BARRED = 1, 2
CORNERED = 1
MARKS = {EMPTY: 4, PASSED: 5, **{piece: 5 for piece in OWN}, **{piece: 3 for piece in ENEMY}}

STRIDE = 10
WALLS_ABOVE, WALLS_BELOW = 11, 9
STRAIGHT = {1: 1, -1: 1, STRIDE: 2, -STRIDE: 2}
DIAGONAL = {STRIDE + 1: 3, -STRIDE - 1: 3, STRIDE - 1: 4, -STRIDE + 1: 4}
KNIGHT = [8, 12, 19, 21, -8, -12, -19, -21]
COLOURS = [colour + piece for colour in "wb" for piece in "PNBRQK"]
WOKEN = {side: [f"{side}.{content}" for content in ["empty", "left", "passant", *COLOURS, "wF", "wG", "bF", "bG"]] for side in "wb"}
WALLS = ["wall.w", "wall.b"]
FRONT = ["side.w", "side.b", "chk", "chk.one", "chk.two"]


def cell(content, mark=0, attacker=0, support=0, check=0):
    return f"g{content}{mark}{attacker}{support}{check}"


def is_own(content):
    return content[0] == "o"


STATES = [
    (content, mark, attacker, support, check)
    for content in OPEN + OWN + ENEMY
    for mark in range(MARKS[content])
    for attacker in range(6)
    for support in range(3 if attacker else 1)
    for check in range(1 if is_own(content) else 4)
]


def cells(test):
    return [cell(*state) for state in STATES if test(*state)]


def piece_of(content):
    return {"D": "P", "U": "P", "F": "R", "G": "K"}.get(content[-1], content[-1])


def target_code(content, mark, attacker, support, check=0):
    piece = content[-1] if content[-1] in "FG" else piece_of(content)
    if is_own(content):
        return "o" + piece
    if content == PASSED and mark == PAWNS_ONLY:
        return f"{piece}{attacker}{support}p"
    if content == PASSED and mark == EMPTY_BARRED:
        return f"_{min(attacker, 1)}n"
    if content == EMPTY and mark == EMPTY_BARRED or content in ENEMY and mark == ENEMY_BARRED:
        return f"{piece}{min(attacker, 1)}n"
    return f"{piece}{attacker}{support}{'u' if content == EMPTY and mark == UNDOES else 'f'}"


TARGETS = sorted({target_code(*state) for state in STATES})
EMPTY_TARGETS = [code for code in TARGETS if code[0] in OPEN]


def at_risk(piece, attacker, defenders):
    if piece == "K" or not attacker:
        return 0
    if defenders <= 0:
        return VALUES[piece]
    return 0 if attacker == 5 else max(0, VALUES[piece] - ATTACKER_VALUES[attacker])


def placement(piece, square):
    file, rank = coords(square)
    rank -= 1
    centre = min(file, 7 - file) + min(rank, 7 - rank)
    if piece == "P":
        advance = [0, 0, 1, 3, 5, 9, 14, 14][rank]
        return advance + 3 * (file in (3, 4) and rank == 3) + (2 <= file <= 5) - 3 * (file in (0, 7) and rank < 4)
    if piece == "N":
        return 2 * centre
    if piece == "B":
        return centre + 2 * (rank > 0)
    if piece == "R":
        return 4 * (rank == 6) + 2 * (file in (3, 4))
    if piece == "Q":
        return centre // 2
    return -3 * min(rank, 3) + 2 * (file in (1, 2, 6) and rank == 0)


def placement_gain(piece, origin, target):
    if piece == "C":
        return CASTLING_BONUS
    return max(0, min(15, 5 + placement(piece, target) - placement(piece, origin))) // 2


def pawn_targets(origin):
    file, rank = coords(origin)
    if rank in (1, 8):
        return []
    targets = [f"{FILES[f]}{rank + 1}" for f in (file - 1, file, file + 1) if 0 <= f < 8]
    return targets + ([f"{FILES[file]}4"] if rank == 2 else [])


def piece_reaches(piece, origin, target):
    if origin == target:
        return False
    if piece == "P":
        return target in pawn_targets(origin)
    if piece == "N":
        return is_knight_move(origin, target)
    if piece == "K":
        return is_king_step(origin, target)
    return piece in "RQ" and is_straight(origin, target) or piece in "BQ" and is_diagonal(origin, target)


# castles by the mark of a king that may play them: where the king goes, where the rook comes from and goes
CASTLES = {1: [("g1", "h1", "f1")], 2: [("c1", "a1", "d1")], 3: [("g1", "h1", "f1"), ("c1", "a1", "d1")]}
CANDIDATES = [(p, o, t) for p in "PNBRQK" for o in SQUARES for t in SQUARES if piece_reaches(p, o, t)] + [("C", "e1", t) for t, _, _ in CASTLES[3]]


def candidate(piece, origin, target, kind="c"):
    return f"{kind}{piece}{origin}{target}"


def score(value, safe):
    return f"v{value - SCORE_LOW}{'s' if safe else 'l'}"


def scores(low=SCORE_LOW, high=SCORE_HIGH, flags=(False, True)):
    return [score(value, safe) for value in range(low, high) for safe in flags]


def check_glyphs(square):
    return [f"z{square}{check}{cornered}" for cornered in ("", "m") for check in (1, 2, 3)]


LEFT = "left"
RESTORED = [EMPTY, LEFT, PASSED, "step"] + [side + piece for side in "oe" for piece in "PNBRFQKG"] + ["moved" + piece for piece in "NBRQKP"]


def scratch_glyphs():
    return (
        FRONT
        + WOKEN["w"]
        + WOKEN["b"]
        + [cell(*state) for state in STATES]
        + WALLS
        + ["j", "i"]
        + [f"{slot}{square}" for slot in ("j", "jb", "i") for square in SQUARES]
        + [f"r{square}{content}" for square in SQUARES for content in RESTORED]
        + [f"q{square}{code}" for square in SQUARES for code in TARGETS]
        + [name for square in SQUARES for name in check_glyphs(square)]
        + [candidate(*c, kind) for kind in "ck" for c in CANDIDATES]
        + scores()
    )


def engine_glyphs():
    return ["question", "think", "replied", "stuck"] + scratch_glyphs()


def around(target, known, lookups):
    """A rule for the cell `target`, given classes at fixed distances before (-) and after (+) it."""
    low, high = min([0, *known]), max([0, *known])
    before = [known.get(d, "@CELL") for d in range(low, 0)]
    after = [known.get(d, "@CELL") for d in range(1, high + 1)]
    return f"  sub {' '.join(before)} {target}' lookup {lookups} {' '.join(after)};"


def ray(step, length, end, path="@OPEN"):
    return {**{step * k: path for k in range(1, length)}, step * length: end}


def lookup(name, rules, seen=None):
    flag = [f"  lookupflag UseMarkFilteringSet {glyph_class(seen)};"] if seen else []
    return [f"lookup {name} useExtension {{", *flag, *rules, f"}} {name};"]


def indirect(name, glyphs, rules, seen=None):
    """A step with heavy rules. Shapers allow a table 16384 subtables, counting a repeat again but not what it calls."""
    return lookup(f"{name}_rules", rules, seen) + lookup(name, [f"  sub {glyphs}' lookup {name}_rules;"])


def swap(name, pairs):
    return lookup(name, [f"  sub {glyph_class(a for a, _ in pairs)} by {glyph_class(b for _, b in pairs)};"])


def restate(name, test, change):
    return swap(name, [(cell(*s), cell(*change(*s))) for s in STATES if test(*s)])


def wake_board(squares_by_content, highlighted_by_content):
    """Turn the board before `think` into cells, each square learning whose move it is from its neighbour."""
    def names(square, by_content):
        return {content: next(n for n in by_content[content] if n.startswith(square)) for content in by_content}

    lines, rules = [], []
    everything = {square: list(names(square, squares_by_content).items()) + list(names(square, highlighted_by_content).items()) for square in SQUARES}
    for square, (content, glyph) in REMEMBERED.items():
        everything[square].append(("passant" if content == "empty" else content[0] + {"R": "F", "K": "G"}[content[1]], glyph))
    for side in "wb":
        wall = f"wall.{side}"
        front = f"side.{side} chk {' '.join([wall] * WALLS_ABOVE)} "
        for purpose, content_of in (("wake", lambda content: content), ("left", lambda content: "left")):
            expansions = []
            for square in SQUARES:
                before = front if square == "a8" else ""
                after = f" {' '.join([wall] * (2 + WALLS_BELOW * (square == 'h1')))}" if square[0] == "h" else ""
                expansions += [f"  sub {glyph} by {before}{side}.{content_of(content)}{after};" for content, glyph in everything[square]]
            lines += lookup(f"{purpose}_{side}", expansions)
    empties = {row: glyph_class(g for square in SQUARES[8 * row : 8 * row + 8] for c, g in everything[square] if c == "empty") for row in range(8)}
    empties_a8 = glyph_class(g for c, g in everything["a8"] if c == "empty")
    left = {row: glyph_class(g for g in highlighted_by_content["empty"] if g[:2] in SQUARES[8 * row : 8 * row + 8]) for row in range(8)}
    for side in "wb":
        turn_ahead = f"{'@SQUARES ' * 63} @{side.upper()}_TO_MOVE think"
        a8 = glyph_class(glyph for _, glyph in everything["a8"])
        lines += lookup(f"wake_first_{side}", [f"  sub a8.empty.hl {'@WILD ' * 69} {empties_a8}' lookup left_{side};", f"  sub {a8}' lookup wake_{side};"])
        rest = [f"  sub {left[row]} {'@WILD ' * (71 + WALLS_ABOVE + 2 * row)} {empties[row]}' lookup left_{side};" for row in range(8)]
        lines += lookup(f"wake_next_{side}", rest + [f"  sub @SQUARES' lookup wake_{side};"])
        rules.append(f"  sub {a8}' lookup wake_first_{side} {turn_ahead};")
        rules.append(f"  sub {glyph_class(WOKEN[side] + [f'wall.{side}'])} @SQUARES' lookup wake_next_{side};")
    lines += lookup("wake", rules)

    sides = []
    for side in "wb":
        for glyph in WOKEN[side]:
            content = glyph[2:]
            if content in ("empty", "left"):
                sides.append((glyph, cell(EMPTY, UNDOES if content == "left" else FREE)))
            elif content == "passant":
                sides.append((glyph, cell(PASSED)))
            else:
                pawn = {"w": "PP", "b": "DU"}[side]
                piece = pawn[content[0] != side] if content[1] == "P" else content[1]
                sides.append((glyph, cell(("o" if content[0] == side else "e") + piece)))
    return lines + swap("take_sides", sides)


def attack_maps():
    lines = []
    for a in range(1, 6):
        lines += restate(f"attacked_{a}", lambda c, m, at, s, z: at == 0, lambda c, m, at, s, z, a=a: (c, m, a, s, z))
    lines += restate("supported", lambda c, m, a, s, z: a and s < 2, lambda c, m, a, s, z: (c, m, a, s + 1, z))
    for z in (1, 2, 3):
        lines += restate(f"checks_{z}", lambda c, *_: not is_own(c), lambda c, m, a, s, _, z=z: (c, m, a, s, z))
    for axis in (1, 2, 3, 4):
        lines += restate(f"pinned_{axis}", lambda c, *_: is_own(c), lambda c, m, a, s, z, axis=axis: (c, axis, a, s, z))
    lines += restate("on_line", lambda c, *_: not is_own(c), lambda c, m, a, s, z: (c, 1, a, s, z))

    def attackers(number, offsets, piece):
        return [around("@SQUARE", {d: f"@{piece}"}, f"attacked_{number}") for d in offsets]

    def slides(number, steps, piece):
        return [around("@SQUARE", ray(d, k, f"@{piece}", "@OPEN_TO_ENEMY"), f"attacked_{number}") for k in range(1, 8) for d in steps]

    up, down = (-STRIDE - 1, -STRIDE + 1), (STRIDE - 1, STRIDE + 1)
    rules = attackers(1, up, "eP") + attackers(1, down, "eU") + attackers(2, KNIGHT, "eN") + slides(2, DIAGONAL, "eB")
    rules += slides(3, STRAIGHT, "eR") + slides(4, [*STRAIGHT, *DIAGONAL], "eQ") + attackers(5, [*STRAIGHT, *DIAGONAL], "eK")
    lines += indirect("find_attacker", "@SQUARE", rules)

    # support, pins and lines of check only matter where the enemy attacks
    supporters = []
    for d in [*STRAIGHT, *DIAGONAL]:
        slider = "@oR @oQ" if d in STRAIGHT else "@oB @oQ"
        near = f"[{slider} @oK{' @oP' if d in down else ' @oD' if d in up else ''}]"
        supporters.append([around("@ATTACKED", ray(d, k, near if k == 1 else f"[{slider}]"), "supported") for k in range(1, 8)])
    for number, rules in enumerate(supporters):
        lines += lookup(f"support_{number}", rules)
    lines += lookup("support_slides", [f"  sub @ATTACKED' {' '.join(f'lookup support_{n}' for n in range(len(supporters)))};"])
    for number, d in enumerate(KNIGHT):
        lines += lookup(f"support_knight_{number}", [around("@ATTACKED", {d: "@oN"}, "supported")])

    rules = []
    for steps, sliders in ((STRAIGHT, "[@eR @eQ]"), (DIAGONAL, "[@eB @eQ]")):
        for d, axis in steps.items():
            for k in range(1, 8):
                rules.append(around(sliders, ray(d, k, "@oK"), "on_line"))
                for j in range(1, 8 - k):
                    known = {**ray(d, k, "@oK"), **ray(-d, j, sliders)}
                    rules.append(around("@OPEN_ATTACKED", known, "on_line"))
                    rules.append(around("@PINNABLE_ATTACKED", known, f"pinned_{axis}"))
    rules += [around("@eN", {d: "@oK"}, "on_line") for d in KNIGHT]
    rules += [around("@eP", {d: "@oK"}, "on_line") for d in down] + [around("@eU", {d: "@oK"}, "on_line") for d in up]
    lines += indirect("find_king_lines", "@SQUARE", rules)

    rules = []
    for steps, z in ((STRAIGHT, 1), (DIAGONAL, 2)):
        rules += [around("@NOT_OWN", ray(d, k, "@eK"), f"checks_{z}") for k in range(1, 8) for d in steps]
    rules += [around("@NOT_OWN", {d: "@eK"}, "checks_3") for d in KNIGHT]
    lines += indirect("find_checks", "@NOT_OWN", rules)
    # in check, only squares that block or capture the single checker stay available
    lines += ["lookup one_checker useExtension { sub chk by chk.one; } one_checker;", "lookup two_checkers useExtension { sub chk by chk.two; } two_checkers;"]
    checkers = cells(lambda c, m, *_: c in ENEMY and piece_of(c) != "K" and m == CHECKER)
    lines.append(f"@CHECKERS = {glyph_class(checkers)};")
    lines += lookup("count_checkers", ["  sub chk' lookup two_checkers @CHECKERS @CHECKERS;", "  sub chk' lookup one_checker @CHECKERS;"], ["chk", "@CHECKERS"])
    around_king = {d: "@NO_FLIGHT" for d in [*STRAIGHT, *DIAGONAL]}
    lines += lookup("corner_king", [around("@eK", around_king, "on_line")])

    def barrable(c, *_):
        return not is_own(c) and piece_of(c) != "K"

    lines += restate("bar", barrable, lambda c, m, a, s, z: (c, EMPTY_BARRED if c in OPEN else ENEMY_BARRED, a, s, z))
    everything = glyph_class(cells(barrable))
    off_line = glyph_class(cells(lambda c, m, *_: barrable(c) and m != 1))
    lines += lookup("bar_if_checked", [f"  sub chk.two {everything}' lookup bar;", f"  sub chk.one {off_line}' lookup bar;"], ["chk.one", "chk.two"])
    lines += lookup("bar_squares", ["  sub @NOT_OWN' lookup bar_if_checked;"])

    # taking in passing empties two squares of a rank at once, and may take the pawn that gives check
    lines += restate("forget_passed", lambda c, *_: c == PASSED, lambda c, m, a, s, z: (EMPTY, m if m < 4 else 0, a, s, z))
    lines += restate("pawns_only", lambda c, *_: c == PASSED, lambda c, m, a, s, z: (c, PAWNS_ONLY, a, s, z))
    rules = []
    for below, own, enemy in ((STRIDE, "@oP", "@eP"), (-STRIDE, "@oD", "@eU")):
        for side in (1, -1):
            low, high = sorted((below, below + side))
            for left in range(1, 6):
                for right in range(1, 7 - left):
                    empties = {d: "@OPEN" for d in [*range(low - left + 1, low), *range(high + 1, high + right)]}
                    for ends in (("@oK", "[@eR @eQ]"), ("[@eR @eQ]", "@oK")):
                        known = {**empties, below: enemy, below + side: own, low - left: ends[0], high + right: ends[1]}
                        rules.append(around("@PASSED", known, "forget_passed"))
        rules.append(around("@PASSED", {below: "@CHECKING_PAWN"}, "pawns_only"))
    lines += indirect("check_passant", "@PASSED", rules)

    for mark in CASTLES:
        lines += restate(f"castles_{mark}", lambda c, *_: c == "oG", lambda c, m, a, s, z, mark=mark: (c, mark, a, s, z))
    kingside = {1: "@SAFE", 2: "@SAFE", 3: "@UNMOVED_ROOK"}
    queenside = {-1: "@SAFE", -2: "@SAFE", -3: "@OPEN", -4: "@UNMOVED_ROOK"}
    rules = [around("@UNMOVED_KING", known, f"castles_{mark}") for mark, known in ((3, {**kingside, **queenside}), (1, kingside), (2, queenside))]
    return lines + lookup("find_castles", rules)


def list_candidates():
    lines = lookup("add_slots", [f"  sub {name} by {name} j i;" for name in cells(lambda *_: True)] + [f"  sub {wall} by NULL;" for wall in WALLS])
    lines.append(f"@Q = {glyph_class(f'@Q_{square}' for square in SQUARES)};")
    for square in SQUARES:
        lines += [f"lookup {slot}_{square} useExtension {{ sub {slot[0]} by {slot}{square}; }} {slot}_{square};" for slot in ("j", "jb", "i")]
    rules = []
    for slot, side in (("j", "w"), ("jb", "b")):
        order = SEEN_ORDER[side]
        rules.append(f"  sub side.{side} j' lookup {slot}_{order[0]};")
        rules += [f"  sub {slot}{before} j' lookup {slot}_{after};" for before, after in zip(order, order[1:])]
    lines += lookup("number_square", rules, ["side.w", "side.b", "@J", "j"])
    flipped = {3: 4, 4: 3}
    lines += restate("flip_pin", lambda c, m, *_: is_own(c) and c != "oG" and m in flipped, lambda c, m, *rest: (c, flipped[m], *rest))
    lines += lookup("flip_pins", ["  sub @PINNED' lookup flip_pin @JB;"])
    lines += lookup("copy_number", [f"  sub @Q_{square} i' lookup i_{square};" for square in SQUARES])

    rules = []
    for code in TARGETS:
        lines += swap(f"target_{code}", [(f"{slot}{square}", f"q{square}{code}") for slot in ("j", "jb") for square in SQUARES])
        rules.append(f"  sub {glyph_class(cell(*s) for s in STATES if target_code(*s) == code)} @J' lookup target_{code};")
    lines += lookup("describe_target", rules)

    rules = []
    for piece in "PNBRQK":
        for pin in range(5):
            expansions = []
            for origin in SQUARES:
                targets = [t for t in SQUARES if (piece, origin, t) in CANDIDATE_SET and (not pin or pin_axis(origin, t) == pin)]
                if targets:
                    expansion = " ".join(f"{candidate(piece, origin, t)} {candidate(piece, origin, t, 'k')}" for t in targets)
                    expansions.append(f"  sub i{origin} by {expansion};")
            if expansions:
                lines += lookup(f"moves_{piece}{pin}", expansions)
                rules.append(f"  sub {glyph_class(cells(lambda c, m, *_: c in OWN and c != 'oG' and piece_of(c) == piece and m == pin))} @Q @I' lookup moves_{piece}{pin};")
    steps = [("K", "e1", t) for t in SQUARES if is_king_step("e1", t)]
    for mark in range(5):
        moves = steps + [("C", "e1", king_to) for king_to, _, _ in CASTLES.get(mark, [])]
        lines += lookup(f"moves_G{mark}", [f"  sub ie1 by {' '.join(f'{candidate(*c)} {candidate(*c, kind='k')}' for c in moves)};"])
        rules.append(f"  sub {glyph_class(cells(lambda c, m, *_: c == 'oG' and m == mark))} @Q @I' lookup moves_G{mark};")
    for z in (1, 2, 3):
        lines += swap(f"check_square_{z}", [(f"i{square}", f"z{square}{z}") for square in SQUARES])
        rules.append(f"  sub {glyph_class(cells(lambda c, m, a, s, check: check == z))} @Q @I' lookup check_square_{z};")
    lines.append("lookup erase_slot useExtension { sub @I by NULL; } erase_slot;")
    lines += indirect("expand", "@I", rules + ["  sub @I' lookup erase_slot;"])

    plain = [f"z{square}{z}" for square in SQUARES for z in (1, 2, 3)]
    lines.append(f"@CORNERED = {glyph_class(cells(lambda c, m, *_: c in ('eK', 'eG') and m == CORNERED))};")
    lines += swap("cornered_check", [(name, name + "m") for name in plain])
    plain = glyph_class(plain)
    lines += lookup(
        "check_if_cornered", [f"  sub @CORNERED {plain}' lookup cornered_check;", f"  sub {plain}' lookup cornered_check @CORNERED;"], ["@CORNERED"]
    )
    lines += lookup("note_cornered", [f"  sub {plain}' lookup check_if_cornered;"])
    return lines + lookup("trim", ["  sub @NOT_OWN by NULL;"])


def pin_axis(origin, target):
    (f0, r0), (f1, r1) = coords(origin), coords(target)
    if r0 == r1:
        return 1
    if f0 == f1:
        return 2
    if abs(f1 - f0) != abs(r1 - r0):
        return None
    return 3 if (f1 - f0) * (r1 - r0) < 0 else 4


CANDIDATE_SET = set(CANDIDATES)
# squares are named from the mover's side, so black's come in the order a1 to h1, then a2
SEEN_ORDER = {"w": SQUARES, "b": sorted(SQUARES, key=lambda square: (square[1], square[0]))}


def move_kind(piece, origin, target):
    if piece != "P":
        return {"B": "N", "C": "K"}.get(piece, piece)
    kind = "push" if origin[0] == target[0] else "take"
    return kind + ("Q" if target[1] == "8" else "")


def landing(kind, code):
    """Score and safety of a kind of move onto a square with this target code, or None if it can't go there."""
    if code[0] == "o":
        return None
    victim, attacker, last = code[0], int(code[1]), code[-1]
    support = int(code[2]) if last != "n" else 0
    if kind == "K":
        if attacker:
            return None
    elif last == "n" or last == "p" and kind != "take" or kind.startswith("push") and victim not in OPEN or kind.startswith("take") and victim == "_":
        return None
    if victim == PASSED and kind != "take":
        victim = EMPTY
    promotes = kind in ("pushQ", "takeQ")
    piece = "Q" if promotes else "P" if len(kind) > 1 else kind
    risk = at_risk(piece, attacker, support - (0 if kind.startswith("push") else 1))
    value = 8 * (VALUES[victim] + 8 * promotes - risk) + (UNDO if last == "u" else 0)
    return value, risk == 0


def line_of(origin, target):
    (file, rank), axis = coords(origin), pin_axis(origin, target)
    return axis, {1: rank, 2: file, 3: file + rank, 4: file - rank}[axis]


def score_candidates():
    lines = [f"lookup drop useExtension {{ sub {glyph_class([candidate(*c) for c in CANDIDATES] + scores())} by NULL; }} drop;"]

    by_line = {}
    for c in CANDIDATES:
        if path_between(c[1], c[2]) and c[0] in "PBRQ":
            by_line.setdefault(line_of(c[1], c[2]), []).append(c)
    path_lookup = {}
    for number, (line, members) in enumerate(by_line.items()):
        path_lookup[line] = f"path_{number}"
        # disjoint classes, and each drop beside its ignore, so a line compiles to one class-based subtable
        rules, moves = [], sorted({(o, t) for _, o, t in members})
        for origin, target in moves:
            glyph = glyph_class(candidate(*c) for c in members if c[1:] == (origin, target))
            between = [f"@CLEAR_{square}" for square in path_between(origin, target)]
            directions = {order.index(target) > order.index(origin) for order in SEEN_ORDER.values()}
            if True in directions:
                rules.append(f"  ignore sub {glyph}' {' '.join(between)};")
            if False in directions:
                rules.append(f"  ignore sub {' '.join(between[::-1])} @OWN_{origin} {glyph}';")
            rules.append(f"  sub {glyph}' lookup drop;")
        on_line = sorted({s for o, t in moves for s in (o, t, *path_between(o, t))}, key=SQUARES.index)
        lines += lookup(path_lookup[line], rules, [f"@Q_{square}" for square in on_line])

    by_kind = {}
    for c in CANDIDATES:
        by_kind.setdefault(move_kind(*c), []).append(c)
    for kind, members in by_kind.items():
        codes = {}
        for code in TARGETS:
            codes.setdefault(landing(kind, code), []).append(code)
        codes.pop(None)
        for number, (value, safe) in enumerate(codes):
            lines.append(f"lookup land_{kind}_{number} useExtension {{ sub {glyph_class(candidate(*c) for c in members)} by {score(value, safe)}; }} land_{kind}_{number};")
        for target in sorted({c[2] for c in members}):
            glyph = glyph_class(candidate(*c) for c in members if c[2] == target)
            rules = []
            for number, group in enumerate(codes.values()):
                there = glyph_class(f"q{target}{code}" for code in group)
                rules += [f"  sub {there} {glyph}' lookup land_{kind}_{number};", f"  sub {glyph}' lookup land_{kind}_{number} {there};"]
            lines += lookup(f"gain_{kind}_{target}", rules + [f"  sub {glyph}' lookup drop;"], [f"@Q_{target}"])

    increments = {CHECK, MATE, *range(1, 8), *(8 * at_risk(p, a, s) for p in "PNBRQ" for a in range(6) for s in range(3))} - {0}
    for n in sorted(increments):
        lines += swap(f"add_{n}", list(zip(scores(high=SCORE_HIGH - n), scores(low=SCORE_LOW + n))))
    safe_scores = glyph_class(scores(flags=(True,)))
    for piece, checks in {"N": (3,), "B": (2,), "R": (1,), "Q": (1, 2)}.items():
        for square in SQUARES:
            rules = []
            for suffix, bonus in (("", CHECK), ("m", MATE)):
                there = glyph_class(f"z{square}{z}{suffix}" for z in checks)
                rules += [f"  sub {there} {safe_scores}' lookup add_{bonus};", f"  sub {safe_scores}' lookup add_{bonus} {there};"]
            lines += lookup(f"check_{piece}_{square}", rules, check_glyphs(square))

    own = cells(lambda c, *_: is_own(c))
    rescued = {}
    for state in STATES:
        content, _, attacker, support, _ = state
        if is_own(content) and at_risk(piece_of(content), attacker, support):
            rescued.setdefault(8 * at_risk(piece_of(content), attacker, support), []).append(cell(*state))
    lines += lookup("rescue_from", [f"  sub {glyph_class(group)} @SCORE' lookup add_{n};" for n, group in rescued.items()], own)
    lines += lookup("rescue", ["  sub @SCORE' lookup rescue_from;"])
    better = {}
    for c in CANDIDATES:
        better.setdefault(placement_gain(*c), []).append(candidate(*c, "k"))
    lines += lookup("improve", [f"  sub @SCORE' lookup add_{n} {glyph_class(group)};" for n, group in better.items() if n])
    # neighbours first: the full comparison pays to skip every move dropped since the best one
    for name, between, seen in (("beat_neighbour", "@K ", None), ("beat_best", "", ["@SCORE"])):
        rules = []
        for low in range(SCORE_LOW, SCORE_HIGH, SCORE_BUCKET):
            high = min(low + SCORE_BUCKET, SCORE_HIGH)
            if high < SCORE_HIGH:
                rules += [f"  sub {glyph_class(scores(low=high))} {between}{glyph_class(scores(low, high))}' lookup drop;", "  subtable;"]
            rules += [f"  sub {glyph_class(scores(m, m + 1))} {between}{glyph_class(scores(n, n + 1))}' lookup drop;" for n in range(low, high) for m in reversed(range(n, high))]
            rules.append("  subtable;")
        lines += indirect(name, "@SCORE", rules, seen)

    groups, checking = {}, {}
    for c in CANDIDATES:
        piece, origin, target = c
        if piece in "NBRQ":
            checking.setdefault((piece, target), []).append(candidate(*c, "k"))
        groups.setdefault(f"lookup gain_{move_kind(*c)}_{target}", []).append(candidate(*c))
    blockable = [(path_lookup[line], glyph_class(candidate(*c) for c in members)) for line, members in by_line.items()]
    lines += indirect("clear_paths", "@C", [f"  sub {glyphs}' lookup {path};" for path, glyphs in blockable])
    lines.append("lookup erase_key useExtension { sub @K by NULL; } erase_key;")
    for step in ("tidy_paths", "tidy_moves", "tidy_neighbours", "tidy_scores"):
        lines += lookup(step, ["  ignore sub [@C @SCORE] @K';", "  sub @K' lookup erase_key;"])
    lines += lookup("land_moves", [f"  sub {glyph_class(group)}' {steps};" for steps, group in groups.items()])
    return lines + lookup("add_checks", [f"  sub {safe_scores}' lookup check_{p}_{t} {glyph_class(group)};" for (p, t), group in checking.items()])


def play_reply(squares_by_content, highlighted_by_content):
    """The last key left is the reply: play it on the board, turn that back into squares and pass the turn."""
    lines = ["lookup reply useExtension { sub think by replied; } reply;", "lookup give_up useExtension { sub think by stuck; } give_up;"]
    lines += lookup("choose_last", ["  sub @K' lookup erase_key @K;", "  sub @K @TURNS think' lookup reply;", "  sub think' lookup give_up;"], ["@K"])
    lines += lookup("choose", ["  sub @K' lookup choose_last;", "  sub @TURNS think' lookup choose_last;"])

    simple = {code: code if code[0] == "o" else code[0] if code[0] in OPEN else "e" + code[0] for code in TARGETS}
    lines += swap("simplify", [(f"q{square}{code}", f"r{square}{simple[code]}") for square in SQUARES for code in TARGETS])

    def beside(key, square, change):
        return [f"  sub {key} {square}' lookup {change};", f"  sub {square}' lookup {change} {key};"]

    own, rest = ["o" + p for p in "PNBRFQKG"], OPEN + ["e" + p for p in "PNBRFQKG"]
    leaving, arriving = [], []
    lines += swap("leave", [(f"r{square}{content}", f"r{square}{LEFT}") for square in SQUARES for content in own])
    for piece in "PNBRQK":
        lines += swap(f"arrive_{piece}", [(f"r{square}{content}", f"r{square}moved{piece}") for square in SQUARES for content in rest])
    lines += swap("vanish", [(f"r{square}{content}", f"r{square}{EMPTY}") for square in SQUARES for content in ("oF", "eP")])
    lines += swap("rook_hops", [(f"r{square}{EMPTY}", f"r{square}oR") for square in SQUARES])
    lines += swap("step_over", [(f"r{square}{EMPTY}", f"r{square}step") for square in SQUARES])
    for king_to, rook_from, rook_to in CASTLES[3]:
        key = candidate("C", "e1", king_to, "k")
        leaving += beside(key, f"r{rook_from}oF", "vanish")
        arriving += beside(key, f"r{rook_to}{EMPTY}", "rook_hops")
    taking = []
    for file in FILES:
        arriving += beside(candidate("P", f"{file}2", f"{file}4", "k"), f"r{file}3{EMPTY}", "step_over")
        key = glyph_class(candidate(*c, "k") for c in CANDIDATES if c[0] == "P" and c[2] == f"{file}6" and c[1][0] != file)
        passed, taken = f"r{file}6{PASSED}", f"r{file}5eP"
        taking += [f"  sub {passed} {key} {taken}' lookup vanish;", f"  sub {passed} {taken}' lookup vanish {key};"]
        taking += [f"  sub {taken}' lookup vanish {key} {passed};", f"  sub {key} {taken}' lookup vanish {passed};"]
    lines += indirect("take_passed", glyph_class(f"r{file}5eP" for file in FILES), taking, ["@K", *(f"r{file}6{PASSED}" for file in FILES)])
    for square in SQUARES:
        leaving += beside(glyph_class(candidate(*c, "k") for c in CANDIDATES if c[1] == square), glyph_class(f"r{square}{c}" for c in own), "leave")
        for piece in "PNBRQK":
            keys = [candidate(*c, "k") for c in CANDIDATES if c[2] == square and piece == ("Q" if move_kind(*c).endswith("Q") else "K" if c[0] == "C" else c[0])]
            if keys:
                arriving += beside(glyph_class(keys), glyph_class(f"r{square}{c}" for c in rest), f"arrive_{piece}")
    lines += indirect("leave_square", glyph_class(f"r{square}{c}" for square in SQUARES for c in own), leaving, ["@K"])
    lines += indirect("reach_square", glyph_class(f"r{square}{c}" for square in SQUARES for c in rest), arriving, ["@K"])

    # the side is handed along from square to square
    for side, other in ("wb", "bw"):
        names = {EMPTY: "empty", **{f"o{p}": side + p for p in "PNBRQK"}, **{f"e{p}": other + p for p in "PNBRQK"}}
        plain = {(glyph[:2], content): glyph for content, glyphs in squares_by_content.items() for glyph in glyphs}
        highlighted = {(glyph[:2], content): glyph for content, glyphs in highlighted_by_content.items() for glyph in glyphs}
        rules = []
        for square in SQUARES:
            real = square if side == "w" else f"{square[0]}{9 - int(square[1])}"
            back = {content: plain[real, name] for content, name in names.items()}
            remembered, unmoved = REMEMBERED.get(real, ("", ""))
            back.update({PASSED: plain[real, "empty"], "step": unmoved if remembered == "empty" else plain[real, "empty"]})
            back.update({own + "FG"[king]: unmoved if remembered == who + "RK"[king] else plain[real, who + "RK"[king]] for own, who in (("o", side), ("e", other)) for king in (0, 1)})
            back.update({LEFT: highlighted[real, "empty"], **{"moved" + p: highlighted[real, side + p] for p in "PNBRQK"}})
            rules += [f"  sub r{square}{content} by {glyph} side.{side};" for content, glyph in back.items()]
        lines += lookup(f"restore_{side}", rules)
    kept = {"side.w", "side.b"}
    lines += lookup("forget", [f"  sub {glyph_class(g for g in scratch_glyphs() if g not in kept and g[0] not in 'qr')} by NULL;"])
    lines += lookup("restore", ["  sub side.w @RESTORED' lookup restore_w;", "  sub side.b @RESTORED' lookup restore_b;"])

    rules = []
    for side, other in ("wb", "bw"):
        turn = f"@{side.upper()}_TO_MOVE"
        for outcome, now, state in (("replied", other, "show"), ("stuck", side, "over")):
            for shown, following in (("hide", " [@MOVES think]"), (state, "")):
                name = f"{outcome}_{side}_{shown}"
                lines.append(f"lookup {name} useExtension {{ sub {turn} by turn.{now}.{shown}; }} {name};")
                rules.append(f"  sub {turn}' lookup {name} {outcome}{following};")
    lines += lookup("pass_turn", rules)
    return lines + lookup("finish", ["  sub [side.w side.b replied stuck] by NULL;"])


PLAY_STEPS = ["lay", "play"]
THINK_STEPS = [
    *["wake", "take_sides", "find_attacker", "support_slides", *(f"support_knight_{n}" for n in range(8)), "find_king_lines", "find_checks"],
    *["count_checkers", "corner_king", "bar_squares", "check_passant", "find_castles", "add_slots", "number_square", "flip_pins", "describe_target", "copy_number"],
    *["expand", "note_cornered", "trim", "clear_paths", "tidy_paths", "land_moves", "tidy_moves", "add_checks", "rescue"],
    *["improve", "beat_neighbour", "tidy_neighbours", "beat_best", "tidy_scores", "choose", "simplify", "take_passed", "leave_square", "reach_square", "forget", "restore", "pass_turn", "finish"],
]
ROUND = PLAY_STEPS + THINK_STEPS
LAST_STEPS = ["turn_board"]


def repeat_round(gsub):
    """Run the round, listed once near the end of the feature, MAX_REPLIES times, then play the last reply and finish up.

    Every repeat is an entry in the lookup list that points at the same lookup, so it costs four bytes a step.
    """
    scripts, features, lookups = struct.unpack_from(">3H", gsub, 4)
    offsets = struct.unpack_from(f">{struct.unpack_from('>H', gsub, lookups)[0]}H", gsub, lookups + 2)
    [record_count] = struct.unpack_from(">H", gsub, features)
    assert record_count == 1, "only liga may use GSUB"
    tag, feature = struct.unpack_from(">4sH", gsub, features + 2)
    [index_count] = struct.unpack_from(">H", gsub, features + feature + 2)
    indices = struct.unpack_from(f">{index_count}H", gsub, features + feature + 4)
    before, steps, last = indices[: -len(ROUND + LAST_STEPS)], indices[-len(ROUND + LAST_STEPS) : -len(LAST_STEPS)], indices[-len(LAST_STEPS) :]
    repeated = steps * MAX_REPLIES + steps[: len(PLAY_STEPS)] + last
    indices = [*before, *range(len(offsets), len(offsets) + len(repeated))]
    feature_list = struct.pack(f">H4sHHH{len(indices)}H", 1, tag, 8, 0, len(indices), *indices)
    lookup_list_size = 2 + 2 * (len(offsets) + len(repeated))
    shift = len(feature_list) + lookup_list_size
    moved = [lookups + shift - 10 - len(feature_list) + offsets[i] for i in [*range(len(offsets)), *repeated]]
    lookup_list = struct.pack(f">H{len(moved)}H", len(moved), *moved)
    header = gsub[:4] + struct.pack(">3H", scripts + shift, 10, 10 + len(feature_list))
    return header + feature_list + lookup_list + gsub[10:]


def engine_classes():
    lines = [f"table GDEF {{ GlyphClassDef , , {glyph_class(scratch_glyphs())}, ; }} GDEF;"]
    lines.append(f"@SQUARE = {glyph_class(cells(lambda *_: True))};")
    lines.append("@CELL = [@SQUARE wall.w wall.b];")
    for piece in sorted({*OWN, *ENEMY} - {"oF", "oG", "eF", "eG"}):
        lines.append(f"@{piece} = {glyph_class(cells(lambda c, *_: c == piece or c[0] == piece[0] and c[-1] in 'FG' and piece_of(c) == piece[1]))};")
    lines.append(f"@OPEN = {glyph_class(cells(lambda c, *_: c in OPEN))};")
    lines.append(f"@SAFE = {glyph_class(cells(lambda c, m, a, *_: c in OPEN and not a))};")
    lines.append(f"@PASSED = {glyph_class(cells(lambda c, *_: c == PASSED))};")
    lines.append(f"@CHECKING_PAWN = {glyph_class(cells(lambda c, m, *_: c in ('eP', 'eU') and m == CHECKER))};")
    lines.append(f"@UNMOVED_ROOK = {glyph_class(cells(lambda c, *_: c == 'oF'))};")
    lines.append(f"@UNMOVED_KING = {glyph_class(cells(lambda c, m, a, *_: c == 'oG' and not a))};")
    lines.append("@OPEN_TO_ENEMY = [@OPEN @oK];")
    lines.append(f"@NOT_OWN = {glyph_class(cells(lambda c, *_: not is_own(c)))};")
    lines.append(f"@PINNED = {glyph_class(cells(lambda c, m, *_: is_own(c) and c != 'oG' and m > 2))};")
    lines.append(f"@ATTACKED = {glyph_class(cells(lambda c, m, a, *_: a))};")
    lines.append(f"@OPEN_ATTACKED = {glyph_class(cells(lambda c, m, a, *_: a and c in OPEN))};")
    lines.append(f"@PINNABLE_ATTACKED = {glyph_class(cells(lambda c, m, a, *_: a and is_own(c) and piece_of(c) != 'K'))};")
    lines.append(f"@NO_FLIGHT = {glyph_class(cells(lambda c, m, a, s, z: s or c in ENEMY) + WALLS)};")
    lines.append(f"@WILD = [@ANY turn.start {' '.join(FRONT + WALLS + WOKEN['w'] + WOKEN['b'])}];")
    for square in SQUARES:
        lines.append(f"@Q_{square} = {glyph_class(f'q{square}{code}' for code in TARGETS)};")
        lines.append(f"@OWN_{square} = {glyph_class(f'q{square}{code}' for code in TARGETS if code[0] == 'o')};")
        lines.append(f"@CLEAR_{square} = {glyph_class(f'q{square}{code}' for code in EMPTY_TARGETS)};")
    for name, slots in {"J": ("j", "jb"), "JB": ("jb",), "I": ("i",)}.items():
        lines.append(f"@{name} = {glyph_class(slot + square for slot in slots for square in SQUARES)};")
    for kind in "CK":
        lines.append(f"@{kind} = {glyph_class(candidate(*c, kind.lower()) for c in CANDIDATES)};")
    lines.append(f"@SCORE = {glyph_class(scores())};")
    lines.append(f"@RESTORED = {glyph_class(f'r{square}{content}' for square in SQUARES for content in RESTORED)};")
    return lines


def opening_lookups():
    """Boards are laid one run of moves at a time, because a move after ? has to wait for the reply."""
    return lookup("lay", ["  sub [@TURNS turn.start turn] @MOVES frame' lookup lay_frame;"]) + lookup(
        "play", ["  sub [hand geo own gate turn turn.start @SLOTS]' lookup play_moves;"]
    )


def engine_lookups(squares_by_content, highlighted_by_content):
    return (
        engine_classes()
        + opening_lookups()
        + wake_board(squares_by_content, highlighted_by_content)
        + attack_maps()
        + list_candidates()
        + score_candidates()
        + play_reply(squares_by_content, highlighted_by_content)
    )
