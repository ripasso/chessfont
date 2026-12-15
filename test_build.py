import tempfile
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont

from build import build

START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR"
NAMES = {"p": "P", "n": "N", "b": "B", "r": "R", "q": "Q", "k": "K"}


def expected_board():
    glyphs = []
    for rank_from_top, row in enumerate(START_FEN.split("/")):
        file = 0
        for char in row:
            if char.isdigit():
                for _ in range(int(char)):
                    glyphs.append(f"{'abcdefgh'[file]}{8 - rank_from_top}.empty")
                    file += 1
            else:
                colour = "w" if char.isupper() else "b"
                glyphs.append(f"{'abcdefgh'[file]}{8 - rank_from_top}.{colour}{NAMES[char.lower()]}")
                file += 1
    return glyphs


def shape(font_path, text):
    blob = hb.Blob.from_file_path(str(font_path))
    font = hb.Font(hb.Face(blob))
    buffer = hb.Buffer()
    buffer.add_str(text)
    buffer.guess_segment_properties()
    hb.shape(font, buffer)
    order = TTFont(font_path).getGlyphOrder()
    return [order[info.codepoint] for info in buffer.glyph_infos]


def test_hash_spawns_starting_board():
    with tempfile.TemporaryDirectory() as tmp:
        path = build(Path(tmp) / "chess.ttf")
        assert shape(path, "#") == expected_board()
        assert shape(path, "# #") == expected_board() + ["space"] + expected_board()


if __name__ == "__main__":
    test_hash_spawns_starting_board()
    print("ok: # spawns the starting position (64 glyphs, FEN order)")
