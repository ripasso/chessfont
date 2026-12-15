import random
import tempfile
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont

from build import build

START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR"
SQUARES = [f"{'abcdefgh'[index % 8]}{8 - index // 8}" for index in range(64)]


def start_board():
    board = []
    for char in START_FEN.replace("/", ""):
        if char.isdigit():
            board += ["empty"] * int(char)
        else:
            board.append(("w" if char.isupper() else "b") + char.upper())
    return board


def replay(moves):
    board = start_board()
    for move in moves:
        origin, target = SQUARES.index(move[:2]), SQUARES.index(move[2:])
        board[target], board[origin] = board[origin], "empty"
    return [f"{square}.{content}" for square, content in zip(SQUARES, board)]


def shaped_buffer(font_path, text):
    font = hb.Font(hb.Face(hb.Blob.from_file_path(str(font_path))))
    buffer = hb.Buffer()
    buffer.add_str(text)
    buffer.guess_segment_properties()
    hb.shape(font, buffer)
    return buffer


def shape(font_path, text):
    order = TTFont(font_path).getGlyphOrder()
    return [order[info.codepoint] for info in shaped_buffer(font_path, text).glyph_infos]


def browsers_must_reshape_typed_characters(font_path):
    typed_after_hash = [info for info in shaped_buffer(font_path, "#e2e4e7e").glyph_infos if info.cluster > 0]
    return all(info.flags & hb.GlyphFlags.UNSAFE_TO_BREAK for info in typed_after_hash)


def final_board(font_path, moves):
    return shape(font_path, "#" + "".join(moves))[-65:-1]


def turn_shown(font_path, moves):
    return shape(font_path, "#" + "".join(moves))[-1]


def test_font():
    with tempfile.TemporaryDirectory() as tmp:
        path = build(Path(tmp) / "chess.ttf")
        assert shape(path, "#") == replay([]) + ["turn.w.show"]
        assert turn_shown(path, ["e2e4"]) == "turn.b.show"
        assert turn_shown(path, ["e2e4", "e7e5"]) == "turn.w.show"
        assert "turn.b.show" not in shape(path, "#e2e4e7e5")

        italian = ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4"]
        assert final_board(path, italian) == replay(italian)

        capture = ["e2e4", "d7d5", "e4d5"]
        assert final_board(path, capture) == replay(capture)

        rng = random.Random(0)
        long_game = []
        for _ in range(60):
            origin, target = rng.sample(SQUARES, 2)
            long_game.append(origin + target)
        assert final_board(path, long_game) == replay(long_game)

        assert browsers_must_reshape_typed_characters(path)


if __name__ == "__main__":
    test_font()
    print("ok: # spawns the board, typed moves update it (captures, 60-move game), typing stays unsafe to split")
