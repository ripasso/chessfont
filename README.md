# ChessFont

![Holding space sets up the board, then a game is typed move by move](media/demo.gif)

A font that plays chess. Hold the space bar and the font sets up the board: each space is one frame of an intro, squares washing in from the corner and pieces dropping onto their files, and the twentieth becomes the starting position. Typing `#` skips straight to it. Then type moves as from-square and to-square, like `e2e4`, `e2-e4`, `e2 e4` or `e4xd5`, with spaces or commas between moves if you like, in upper or lower case. Typing a square outlines it, and the last move's squares stay tinted. Coordinates run along the edges, and the line under the board says whose turn it is. There is no JavaScript involved: it is all OpenType substitution rules (GSUB), with a colour table (COLR/CPAL) painting the squares and pieces.

Illegal moves are refused: the board stays as it was, the turn does not pass, and the line under the board turns red. Castling (type the king's move, like `e1g1`) and promotion (pawns become queens) work.

Not handled yet: the font does not stop you leaving your own king in check, castling only checks that the king, rook and path are in place (not whether they moved earlier), and en passant is not supported. After that, the next step is having the font pick its own reply move.

| Holding space | A game in progress | An illegal move |
| --- | --- | --- |
| ![](media/reveal.png) | ![](media/game.png) | ![](media/illegal.png) |

A longer demo is in [`media/demo.mp4`](media/demo.mp4).

## Use the font

Download [`chess.ttf`](chess.ttf) and install it. It plays in any app whose text engine supports OpenType colour (COLR) fonts: Chrome, Safari and Firefox, and on a Mac, Keynote and TextEdit. Type `#`, or hold space, then type moves. ![ChessFont in a Keynote text box](media/keynote.png)

Microsoft Word for Mac loads the font but draws a blank page, because it doesn't paint COLR colour layers.

## How moves work

1. A ligature turns the four characters `e 2 e 4` into one move glyph.
2. Each move glyph expands into a blank board: a "hand" glyph, three verdict glyphs, 64 empty slots and a turn glyph.
3. One left-to-right pass fills each blank board from the one before it. First a gate decides whether the move is legal: the piece has to belong to the side to move, the move has to fit the piece's shape with a clear path, and the target cannot hold one of your own pieces. Every one of those checks is a pattern at a fixed distance, because the board always sits at the same place in the text. Then the hand picks up the piece on the from-square, the from-square becomes empty, the to-square takes what the hand holds, and every other square copies the same square on the previous board, which is always exactly 70 glyphs back. An illegal move copies the whole previous board.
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

Open http://localhost:8765 and hold space. The page itself has no JavaScript.

## Credits


Chess piece artwork by Uray M. János, from [greenchess.net](https://greenchess.net), based on the Wikipedia chess pieces by Cburnett. It is licensed under Creative Commons Attribution-ShareAlike. The original SVGs are in `pieces-svg/`. `build.py` converts them into the font's glyphs, so the piece outlines inside `chess.ttf` are covered by the same licence.

Coordinate and turn lettering is drawn from DejaVu Sans Bold (Bitstream Vera licence with DejaVu changes in the public domain). The font file and its licence are in `fonts/`.
