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
        return [name.removesuffix(".hl") for name in glyphs[-65:-1]], glyphs[-1]

    def highlighted(self, text):
        return [name.split(".")[0] for name in self.glyphs(text)[-65:-1] if name.endswith(".hl")]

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
            if not board.is_en_passant(move) and move.promotion in (None, chess.QUEEN)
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


def check(font):
    start = chess.Board()

    assert font.glyphs("#") == board_glyphs(start) + ["turn.w.show"]
    assert "turn.b.show" not in font.glyphs("#e2e4e7e5")

    rng = random.Random(0)
    for _ in range(6):
        moves, board = random_legal_game(rng, 80)
        assert font.position(moves) == (board_glyphs(board), side_label(board)), moves

    castled = ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5", "e1g1"]
    assert font.position(castled) == (board_glyphs(played(castled)), "turn.b.show")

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
        check(Font(build(Path(tmp) / "chess.ttf")))


if __name__ == "__main__":
    if "--built" in sys.argv:
        check(Font(OUTPUT))
    else:
        test_font()
    print("ok: legal games match python-chess, castling and promotion work, illegal moves are refused")
