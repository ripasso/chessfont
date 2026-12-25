import random
import sys
import tempfile
from pathlib import Path

import chess
import uharfbuzz as hb
from fontTools.ttLib import TTFont

from build import OUTPUT, REVEAL_STEPS, build

SQUARES = [f"{'abcdefgh'[index % 8]}{8 - index // 8}" for index in range(64)]


def board_glyphs(board):
    names = []
    for square in SQUARES:
        piece = board.piece_at(chess.parse_square(square))
        content = "empty" if piece is None else ("w" if piece.color else "b") + piece.symbol().upper()
        names.append(f"{square}.{content}")
    return names


def contents(glyphs):
    """The newest board without tints and what its squares remember."""
    return [".".join(name.split(".")[:2]) for name in glyphs[-65:-1]]


class Font:
    def __init__(self, path):
        self.font = hb.Font(hb.Face(hb.Blob.from_file_path(str(path))))
        self.order = TTFont(path).getGlyphOrder()

    def buffer(self, text):
        buffer = hb.Buffer()
        buffer.add_str(text)
        buffer.guess_segment_properties()
        hb.shape(self.font, buffer)
        return buffer

    def glyphs(self, text):
        return [self.order[info.codepoint] for info in self.buffer(text).glyph_infos]

    def position(self, moves, separator=""):
        glyphs = self.glyphs("#" + separator.join(moves))
        return contents(glyphs), glyphs[-1]

    def highlighted(self, text):
        return [name.split(".")[0] for name in self.glyphs(text)[-65:-1] if name.endswith(".hl")]

    def reply(self, text):
        """The move the font answers a ? with, read off the tinted squares, or None when it has no move."""
        glyphs = self.glyphs(text)
        if glyphs[-1].endswith(".over"):
            return None
        left = [name[:2] for name in glyphs[-65:-1] if name.endswith(".hl") and ".empty" in name]
        reached = [name[:2] for name in glyphs[-65:-1] if name.endswith(".hl") and ".empty" not in name]
        assert len(left) == len(reached) == 1, (text, glyphs[-65:])
        return left[0] + reached[0]

    def typing_is_unsafe_to_split(self, text):
        typed = [info for info in self.buffer(text).glyph_infos if info.cluster > 0]
        return all(info.flags & hb.GlyphFlags.UNSAFE_TO_BREAK for info in typed)


def random_legal_game(rng, plies):
    board = chess.Board()
    moves = []
    for _ in range(plies):
        choices = [
            move
            for move in board.legal_moves
            if move.promotion in (None, chess.QUEEN)
        ]
        if not choices:
            break
        move = rng.choice(choices)
        moves.append(move.uci()[:4])
        board.push(move)
    return moves, board


def side_label(board, state="show"):
    return f"turn.{'w' if board.turn else 'b'}.{state}"


def played(moves, promote_last=False):
    board = chess.Board()
    for index, move in enumerate(moves):
        board.push_uci(move + ("q" if promote_last and index == len(moves) - 1 else ""))
    return board


def find_move(board, squares):
    return next((m for m in board.legal_moves if m.uci()[:4] == squares and m.promotion in (None, chess.QUEEN)), None)


def check_engine(font):
    rng, wins = random.Random(3), 0
    for font_side in (chess.WHITE, chess.BLACK, chess.WHITE):
        board, text = chess.Board(), "#"
        while not board.is_game_over() and board.fullmove_number < 60:
            if board.turn == font_side:
                text += "?"
                move = find_move(board, font.reply(text))
                assert move, (board.fen(), text)
                board.push(move)
                assert (contents(font.glyphs(text)), font.glyphs(text)[-1]) == (board_glyphs(board), side_label(board)), text
            else:
                choices = [m for m in board.legal_moves if m.promotion in (None, chess.QUEEN)]
                move = rng.choice(choices)
                text += move.uci()[:4]
                board.push(move)
        wins += board.is_checkmate() and board.turn != font_side
        assert not (board.is_checkmate() and board.turn == font_side), text
    assert wins

    # takes a loose queen, gets out of check, mates a boxed-in king, and knows when it has been mated
    assert font.reply("#e2e4e7e5g1f3d8h4?") == "f3h4"
    checked = played(["e2e4", "f7f6", "d1h5"])
    assert find_move(checked, font.reply("#e2e4f7f6d1h5?"))
    assert font.reply("#e2e4e7e5f1c4g8e7d1f3a7a6?") == "f3f7"
    assert font.reply("#f2f3e7e5g2g4d8h4?") is None
    assert font.glyphs("#f2f3e7e5g2g4d8h4?")[-1] == "turn.w.over"

    # castles when nothing better is on offer, takes in passing, but not when that uncovers its king
    assert font.reply("#e2e4e7e5g1f3b8c6f1c4f8c5b1c3g8f6d2d3d7d6?") == "e1g1"
    assert font.reply("#e2e4b8c6e4e5f7f5?") == "e5f6"
    # sees along the shortest diagonals: a bishop on f1 takes on h3
    assert font.reply("#e2e4a7a6b1c3b7b6a2a3h7h5g2g3h5h4a3a4h4h3?") == "f1h3"
    uncovered = "#e2e4e7e5e1e2a7a6e2e3a6a5e3d3a5a4d3c4a4a3c4b5a8a5b5b4a5e5c2c3e5h5c3c4d7d6c4c5h5h4b4b5h4h5b5a5b7b5?"
    assert font.reply(uncovered) != "c5b6"

    # @ turns the board and opens for white; everything else stays as it is after #
    turned = font.glyphs("@e7e5?g8f6?")
    assert (contents(turned), turned[-1]) == (contents(font.glyphs("#e2e4e7e5?g8f6?")), "turn.b.show")
    assert all(".black" in name for name in turned if name[0] in "abcdefgh" and name[1] in "12345678")
    assert font.glyphs("@e7")[-1] == "sel.e7.black"
    assert len(font.glyphs("@")) == 66, "a lone @ must stay cheap: Apple's shaper gives one character little work"
    assert contents(font.glyphs("@")) == contents(font.glyphs("#e2e4"))
    assert contents(font.glyphs("@?")) == contents(font.glyphs("#e2e4?"))
    assert not any(".black" in name for name in font.glyphs("#e2e4?"))
    assert font.typing_is_unsafe_to_split("@e7e5?")

    # separators and moves typed after a reply, and a whole game against itself
    assert font.reply("# e2-e4 ? ") == font.reply("#e2e4?")
    after = font.glyphs("#e2e4?a2a3")
    assert after[-1] == "turn.b.show" and "a3.wP.hl" in after[-65:]
    assert font.typing_is_unsafe_to_split("#e2e4?")
    assert font.glyphs("#" + "? " * 40)[-1].startswith("turn.")
    for count in range(1, 60):
        assert font.glyphs("#" + "?" * count)[-1].startswith("turn."), count


def check(font):
    start = chess.Board()

    assert (contents(font.glyphs("#")), font.glyphs("#")[-1]) == (board_glyphs(start), "turn.w.show")
    assert "turn.b.show" not in font.glyphs("#e2e4e7e5")

    rng = random.Random(0)
    for _ in range(6):
        moves, board = random_legal_game(rng, 80)
        assert font.position(moves) == (board_glyphs(board), side_label(board)), moves

    castled = ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5", "e1g1"]
    assert font.position(castled) == (board_glyphs(played(castled)), "turn.b.show")

    king_has_moved = [*castled[:6], "e1e2", "a7a6", "e2e1", "a6a5"]
    assert font.position([*king_has_moved, "e1g1"]) == (board_glyphs(played(king_has_moved)), "turn.w.illegal")
    rook_has_moved = [*castled[:6], "h1g1", "a7a6", "g1h1", "a6a5"]
    assert font.position([*rook_has_moved, "e1g1"]) == (board_glyphs(played(rook_has_moved)), "turn.w.illegal")

    # en passant works at once, even after an illegal try, but not a move later
    for opening, capture in ((["e2e4", "a7a6", "e4e5", "d7d5"], "e5d6"), (["a2a3", "d7d5", "a3a4", "d5d4", "e2e4"], "d4e3")):
        taken = (board_glyphs(played([*opening, capture])), side_label(played([*opening, capture])))
        assert font.position([*opening, capture]) == taken
        assert font.position([*opening, "a1a8", capture]) == taken
    too_late = ["e2e4", "a7a6", "e4e5", "d7d5", "a2a3", "a6a5"]
    assert font.position([*too_late, "e5d6"]) == (board_glyphs(played(too_late)), "turn.w.illegal")

    queen_along_castling_squares = ["e2e4", "e7e5", "e1e2", "a7a6", "e2e3", "a6a5", "d1e1", "a5a4", "g1h3", "a4a3", "f1e2", "b7b6", "e1g1"]
    assert font.position(queen_along_castling_squares) == (board_glyphs(played(queen_along_castling_squares)), "turn.b.show")

    promotion = ["h2h4", "g7g5", "h4g5", "h7h6", "g5h6", "f8g7", "h6g7", "g8f6", "g7h8"]
    assert font.position(promotion) == (board_glyphs(played(promotion, promote_last=True)), "turn.b.show")

    for illegal in ["e2e5", "e7e5", "a1a3", "g1e2", "b1b3", "d1h5", "e1e2"]:
        assert font.position([illegal]) == (board_glyphs(start), "turn.w.illegal"), illegal

    assert font.position(["e2e5", "e2e4"]) == (board_glyphs(played(["e2e4"])), "turn.b.show")

    assert font.typing_is_unsafe_to_split("#e2e4e7e")
    assert font.typing_is_unsafe_to_split("# e2-e4, e7 e")

    opening = ["e2e4", "e7e5", "g1f3"]
    expected = (board_glyphs(played(opening)), "turn.b.show")
    for text in ["# e2-e4, e7-e5, g1-f3", "#e2 e4 e7 e5 g1 f3 ", "#E2E4 E7E5 G1F3", "#e2-e4  e7e5,g1f3"]:
        assert font.position([text[1:]]) == expected, text
    assert font.position(["e2e4", "d7d5", "e4xd5"]) == (board_glyphs(played(["e2e4", "d7d5", "e4d5"])), "turn.b.show")

    assert font.highlighted("#e2e4") == ["e4", "e2"]
    assert font.highlighted("#e2e4e7e5") == ["e7", "e5"]
    assert font.highlighted("#e2e5") == []
    assert font.glyphs("#e2")[-1] == "sel.e2"
    assert font.glyphs("#e2e4 g8")[-1] == "sel.g8"

    assert font.glyphs(" ") == ["reveal.0"]
    assert font.glyphs("   ") == ["blank", "blank", "reveal.2"]
    spaces = " " * (REVEAL_STEPS + 1)
    assert font.glyphs(spaces)[-65:] == font.glyphs("#")
    assert font.glyphs(spaces + " " * 400)[-65:] == font.glyphs("#")
    assert font.position([(spaces + " " * 400 + "e2e4")[1:]])[1] == "turn.b.show"
    assert font.position([(spaces + "e2e4 e7e5")[1:]]) == (board_glyphs(played(["e2e4", "e7e5"])), "turn.w.show")
    assert font.glyphs("#e2 ")[-1] != "reveal.0"


def test_font():
    with tempfile.TemporaryDirectory() as tmp:
        font = Font(build(Path(tmp) / "chess.ttf"))
        check(font)
        check_engine(font)


if __name__ == "__main__":
    if "--built" in sys.argv:
        check(Font(OUTPUT))
        check_engine(Font(OUTPUT))
    else:
        test_font()
    print("ok: legal games match python-chess, castling and promotion work, illegal moves are refused, and the font's own replies are legal")
