FILES = "abcdefgh"
SQUARES = [f"{FILES[index % 8]}{8 - index // 8}" for index in range(64)]
CASTLES = {
    "e1g1": ("w", "h1", "f1", ["f1", "g1"]),
    "e1c1": ("w", "a1", "d1", ["b1", "c1", "d1"]),
    "e8g8": ("b", "h8", "f8", ["f8", "g8"]),
    "e8c8": ("b", "a8", "d8", ["b8", "c8", "d8"]),
}
FRESH = {"e1": "wK", "a1": "wR", "h1": "wR", "e8": "bK", "a8": "bR", "h8": "bR"}
# what a square remembers besides its content: a king or rook that has not moved, or a pawn that just passed over it
REMEMBERED = {
    **{square: (content, f"{square}.{content}.fresh") for square, content in FRESH.items()},
    **{f"{file}{rank}": ("empty", f"{file}{rank}.empty.passant") for rank in (6, 3) for file in FILES},
}
PASSANT = {square: name for square, (content, name) in REMEMBERED.items() if content == "empty"}
PAWN_DIRECTION = {"w": 1, "b": -1}
PAWN_START_RANK = {"w": 2, "b": 7}
PROMOTION_RANK = {"w": 8, "b": 1}
ENEMY = {"w": "b", "b": "w"}


def coords(square):
    return FILES.index(square[0]), int(square[1])


def square_at(file, rank):
    return f"{FILES[file]}{rank}"


def path_between(origin, target):
    (f0, r0), (f1, r1) = coords(origin), coords(target)
    df, dr = f1 - f0, r1 - r0
    steps = max(abs(df), abs(dr))
    sf, sr = (df > 0) - (df < 0), (dr > 0) - (dr < 0)
    return [square_at(f0 + sf * k, r0 + sr * k) for k in range(1, steps)]


def is_knight_move(origin, target):
    (f0, r0), (f1, r1) = coords(origin), coords(target)
    return sorted((abs(f1 - f0), abs(r1 - r0))) == [1, 2]


def is_king_step(origin, target):
    (f0, r0), (f1, r1) = coords(origin), coords(target)
    return max(abs(f1 - f0), abs(r1 - r0)) == 1


def is_straight(origin, target):
    (f0, r0), (f1, r1) = coords(origin), coords(target)
    return f0 == f1 or r0 == r1


def is_diagonal(origin, target):
    (f0, r0), (f1, r1) = coords(origin), coords(target)
    return abs(f1 - f0) == abs(r1 - r0)


def move_glyph(origin, target):
    return f"mv.{origin}{target}"


def glyph_class(names):
    return "[" + " ".join(names) + "]"


def legality_classes(squares_by_content, moves):
    pieces = {colour: [name for content, names in squares_by_content.items() if content[0] == colour for name in names] for colour in "wb"}
    empty = squares_by_content["empty"]
    lines = [
        f"@KNIGHT_MOVES = {glyph_class(move_glyph(o, t) for o, t in moves if is_knight_move(o, t))};",
        f"@KING_STEPS = {glyph_class(move_glyph(o, t) for o, t in moves if is_king_step(o, t))};",
        f"@EMPTY = {glyph_class(empty)};",
    ]
    for colour in "wb":
        lines.append(f"@{colour.upper()}_PIECES = {glyph_class(pieces[colour])};")
        lines.append(f"@NOT_{colour.upper()} = {glyph_class(empty + pieces[ENEMY[colour]])};")
        lines.append(f"@{colour.upper()}_HANDS = {glyph_class(f'hand.{colour}{p}' for p in 'PNBRQK')};")
    return lines


def pawn_moves(colour):
    direction = PAWN_DIRECTION[colour]
    for origin in SQUARES:
        file, rank = coords(origin)
        if rank in (1, 8):
            continue
        ahead = rank + direction
        if not 1 <= ahead <= 8:
            continue
        yield "push", origin, square_at(file, ahead), []
        if rank == PAWN_START_RANK[colour]:
            yield "push", origin, square_at(file, ahead + direction), [square_at(file, ahead)]
        for side in (-1, 1):
            if 0 <= file + side < 8:
                yield "capture", origin, square_at(file + side, ahead), []


def hand_promotion_rules(hand_offset, move_distance, back_to_previous_board, backtrack):
    rules = []
    for colour in "wb":
        for _, origin, target, _ in pawn_moves(colour):
            if coords(target)[1] != PROMOTION_RANK[colour]:
                continue
            index = SQUARES.index(origin)
            context = backtrack(hand_offset, {move_distance: move_glyph(origin, target), back_to_previous_board(hand_offset, index): f"{origin}.{colour}P"})
            rules.append(f"  sub {context} hand' lookup HOLD_{colour}Q;")
    return rules


def geometry_rules(offset, move_distance, hand_distance, back_to_previous_board, backtrack, moves):
    def board(square):
        return back_to_previous_board(offset, SQUARES.index(square))

    rules = [
        f"  sub {backtrack(offset, {move_distance: '@KNIGHT_MOVES', hand_distance: '[hand.wN hand.bN]'})} geo' lookup GEO_ok;",
        f"  sub {backtrack(offset, {move_distance: '@KING_STEPS', hand_distance: '[hand.wK hand.bK]'})} geo' lookup GEO_ok;",
    ]
    for origin, target in moves:
        if is_straight(origin, target):
            sliders = "[hand.wR hand.wQ hand.bR hand.bQ]"
        elif is_diagonal(origin, target):
            sliders = "[hand.wB hand.wQ hand.bB hand.bQ]"
        else:
            continue
        known = {move_distance: move_glyph(origin, target), hand_distance: sliders}
        known.update({board(square): "@EMPTY" for square in path_between(origin, target)})
        rules.append(f"  sub {backtrack(offset, known)} geo' lookup GEO_ok;")
    for colour in "wb":
        for kind, origin, target, between in pawn_moves(colour):
            promotes = coords(target)[1] == PROMOTION_RANK[colour]
            hands = f"[hand.{colour}P hand.{colour}Q]" if promotes else f"hand.{colour}P"
            known = {move_distance: move_glyph(origin, target), hand_distance: hands}
            if kind == "push":
                known.update({board(square): "@EMPTY" for square in between + [target]})
            else:
                known[board(target)] = f"@{ENEMY[colour].upper()}_PIECES"
                if target in PASSANT:
                    passant = {**known, board(target): PASSANT[target]}
                    rules.append(f"  sub {backtrack(offset, passant)} geo' lookup GEO_ok;")
            rules.append(f"  sub {backtrack(offset, known)} geo' lookup GEO_ok;")
    for castle, (colour, rook_from, _, between) in CASTLES.items():
        known = {move_distance: move_glyph(castle[:2], castle[2:]), hand_distance: f"hand.{colour}K", board(rook_from): REMEMBERED[rook_from][1]}
        known[board(castle[:2])] = REMEMBERED[castle[:2]][1]
        known.update({board(square): "@EMPTY" for square in between})
        rules.append(f"  sub {backtrack(offset, known)} geo' lookup GEO_ok;")
    rules.append("  sub geo' lookup GEO_no;")
    return rules


def ownership_rules(offset, move_distance, hand_distance, turn_distance, back_to_previous_board, backtrack):
    rules = []
    for index, square in enumerate(SQUARES):
        for colour in "wb":
            known = {
                turn_distance: f"@{colour.upper()}_TO_MOVE",
                move_distance: f"@TO_{square}",
                hand_distance: f"@{colour.upper()}_HANDS",
                back_to_previous_board(offset, index): f"@NOT_{colour.upper()}",
            }
            rules.append(f"  sub {backtrack(offset, known)} own' lookup OWN_ok;")
    rules.append("  sub own' lookup OWN_no;")
    return rules


def castling_slot_rules(first_slot, move_offset, hand_offset, gate_offset, backtrack):
    rules = []
    for castle, (colour, rook_from, rook_to, _) in CASTLES.items():
        for square, content in ((rook_from, "empty"), (rook_to, f"{colour}R")):
            offset = first_slot + SQUARES.index(square)
            known = {offset - move_offset: move_glyph(castle[:2], castle[2:]), offset - hand_offset: f"hand.{colour}K", offset - gate_offset: "gate.ok"}
            rules.append(f"  sub {backtrack(offset, known)} slot.{square}' lookup SET_{content};")
    return rules


def passant_slot_rules(first_slot, move_offset, hand_offset, gate_offset, back_to_previous_board, backtrack):
    """A double step leaves its mark on the square passed over; capturing there also empties the passed pawn's square."""
    rules = []
    for colour in "wb":
        for kind, origin, target, between in pawn_moves(colour):
            taken = f"{target[0]}{origin[1]}"
            for changed, change in [(square, "REMEMBER") for square in between] + [(taken, "SET_empty")] * (kind == "capture" and target in PASSANT):
                offset = first_slot + SQUARES.index(changed)
                known = {offset - move_offset: move_glyph(origin, target), offset - hand_offset: f"hand.{colour}P", offset - gate_offset: "gate.ok"}
                if changed == taken:
                    known[back_to_previous_board(offset, SQUARES.index(target))] = PASSANT[target]
                rules.append(f"  sub {backtrack(offset, known)} slot.{changed}' lookup {change};")
    return rules
