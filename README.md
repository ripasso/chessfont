# ChessFont

A font that plays chess. Type `#` and the font draws the starting chessboard. Then type moves as from-square and to-square with no spaces, like `#e2e4e7e5g1f3`, and the board updates as you type. Coordinates run along the edges, and the line under the board says whose turn it is. There is no JavaScript involved: it is all OpenType substitution rules (GSUB), with a colour table (COLR/CPAL) painting the squares and pieces.

Moves are not checked for legality yet. The plan is to add that, then have the font pick its own reply move.

## How moves work

1. A ligature turns the four characters `e 2 e 4` into one move glyph.
2. Each move glyph expands into a blank board: a "hand" glyph plus 64 empty slots.
3. One left-to-right pass fills each blank board from the one before it. The hand picks up the piece on the from-square, the from-square becomes empty, the to-square takes what the hand holds, and every other square copies the same square on the previous board, which is always exactly 66 glyphs back.
4. A positioning rule draws every board in the same spot, so the newest board covers the older ones.

Browsers reshape only the end of a line when you type, so a rule links each typed character to the one before it. That marks the text as unsafe to split and makes the browser reshape the whole line, previous boards included.

## Run it

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python build.py
.venv/bin/python test_build.py
.venv/bin/python -m http.server 8765
```

Open http://localhost:8765 and type `#` in the box.

## Credits


Chess piece artwork by Uray M. János, from [greenchess.net](https://greenchess.net), based on the Wikipedia chess pieces by Cburnett. It is licensed under Creative Commons Attribution-ShareAlike. The original SVGs are in `pieces-svg/`. `build.py` converts them into the font's glyphs, so the piece outlines inside `chess.ttf` are covered by the same licence.

Coordinate and turn lettering is drawn from DejaVu Sans Bold (Bitstream Vera licence with DejaVu changes in the public domain). The font file and its licence are in `fonts/`.
