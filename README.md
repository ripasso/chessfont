# ChessFont

[![CI](https://github.com/ripasso/chessfont/actions/workflows/ci.yml/badge.svg)](https://github.com/ripasso/chessfont/actions/workflows/ci.yml)

![Typing moves in ChessFont: the engine inside the font answers each ?, first in a text box in a Mac app, then on the website](media/demo.gif)

**[Play it in your browser](https://ripasso.github.io/chessfont/)**, or [download the font](chess.ttf) and use it in your own apps.

A font that plays chess. Hold the space bar and the font sets up the board: each space is one frame of an intro, squares washing in from the corner and pieces dropping onto their files, and the twentieth becomes the starting position. Typing `#` skips straight to it. Then type moves as from-square and to-square, like `e2e4`, `e2-e4`, `e2 e4` or `e4xd5`, with spaces or commas between moves if you like, in upper or lower case. Typing a square outlines it, and the last move's squares stay tinted. Coordinates run along the edges, and the line under the board says whose turn it is. There is no JavaScript involved: it is all OpenType substitution rules (GSUB), with a colour table (COLR/CPAL) painting the squares and pieces.

**Pick your side** with the first character: `#` for white, or `@` for black. `@` turns the board round so your pieces are at the bottom, and the font opens the game. From there everything works the same: `@e7e5?g8f6?`.

Type `?` and the font plays the side to move itself: `#e2e4?` answers your king's pawn, and its reply is tinted on the board. Keep going with `e2e4? g1f3? f1c4?`, let it open with `#?`, or type `#? ? ?` to watch it play itself. When the side to move has no moves left, the line under the board says the game is over.

Illegal moves are refused: the board stays as it was, the turn does not pass, and the line under the board turns red. Castling (type the king's move, like `e1g1`), en passant and promotion (pawns become queens) work.

Castling works until the king or that rook has moved, and en passant works on the move right after the pawn's double step, for you and for the font.

Not handled yet: the font does not stop you leaving your own king in check, or castling out of or through check. Its own moves never do either, and it always promotes to a queen. It stops answering after 120 replies in one game. Text shapers limit how much work each typed character may cause, so in a run of `?` with nothing else between them only the first four marks get a reply each, then one in three; with spaces it is the first ten, then every second one.

| Holding space | The font answers a move | The font castles | An illegal move |
| --- | --- | --- | --- |
| ![](media/reveal.png) | ![](media/game.png) | ![](media/reply.png) | ![](media/illegal.png) |

The same demo in full quality, with sound, is in [`media/demo.mp4`](media/demo.mp4).

## Use the font

Download [`chess.ttf`](chess.ttf) and install it. It plays in any app whose text engine supports OpenType colour (COLR) fonts: Chrome, Safari and Firefox, word processors like TextEdit, and slide apps like Keynote. Type `#` to play white (or hold space) or `@` to play black, then type moves.

![ChessFont in an ordinary text box, after the font answered castling with a knight move](media/keynote.png)

Keynote shows the board while you edit, but leaves it out when it exports slides as pictures or PDF. Take a screenshot instead.

Microsoft Word for Mac loads the font but draws a blank page, because it doesn't paint COLR colour layers.

## How moves work

1. A ligature turns the four characters `e 2 e 4` into one move glyph.
2. Each move glyph expands into a blank board: a "hand" glyph, three verdict glyphs, 64 empty slots and a turn glyph.
3. A left-to-right pass fills each blank board from the one before it. First a gate decides whether the move is legal: the piece has to belong to the side to move, the move has to fit the piece's shape with a clear path, and the target cannot hold one of your own pieces. Every one of those checks is a pattern at a fixed distance, because the board always sits at the same place in the text. Then the hand picks up the piece on the from-square, the from-square becomes empty, the to-square takes what the hand holds, and every other square copies the same square on the previous board, which is always exactly 70 glyphs back. An illegal move copies the whole previous board. Kings and rooks that have not moved have their own glyphs, and so does the square a pawn has just stepped over, so the board itself remembers who may castle and what can be taken in passing.
4. A positioning rule draws every board in the same spot, so the newest board covers the older ones. After `@`, a last pass swaps every square for one drawn from black's side.

Browsers reshape only the end of a line when you type, so a rule links each typed character to the one before it. That marks the text as unsafe to split and makes the browser reshape the whole line, previous boards included.

## How the font picks a move

A `?` turns the newest board into scratch glyphs, works out a reply, and turns them back into a board with the reply played. Only the first four moves of a game that starts `#????` or `@???` come from a small opening book, because Apple's text engine gives such short texts too little room to think.

1. Every square becomes a cell that records what stands there, the cheapest enemy piece attacking it and how many of its own side defend it. The same patterns find pinned pieces, checks, and the squares from which a piece would give check.
2. Every piece expands into all the moves it could make on an empty board, and patterns delete the ones that are blocked, pinned or leave the king in check.
3. Each remaining move becomes a score glyph: what it captures, minus what it would lose on the new square, plus the piece it rescues, plus a little for a better square, for a check, and a lot for a checkmate it can recognise. It loses points for undoing the font's last move.
4. A move is deleted when one before it scores at least as much. The scores left only go up, so the last one is the best, and it is played.

It looks only one move ahead, so it grabs loose pieces and avoids simple losses but walks into anything deeper. A font cannot loop, so the steps for one reply are listed 120 times in the font, each repeat pointing at the same rules.

## How strong is it?

About 750, a beginner who knows the rules and takes what is left hanging. This is an estimate from games against Stockfish 16, not a FIDE rating: only rated games against people give one of those, and engine rating scales do not line up exactly with FIDE's.

`benchmark.py` played 200 games against each opponent, reading every move out of the shaped text of `chess.ttf`:

| Opponent | Its rating | Won | Drawn | Lost | Score | Font's rating |
| --- | --- | --- | --- | --- | --- | --- |
| Stockfish at its weakest rated setting | 1320 | 2 | 9 | 189 | 3.2% | 730 |
| The same, 15% of its moves random | about 834 | 68 | 38 | 94 | 43.5% | about 789 |
| The same, 30% of its moves random | about 543 | 129 | 31 | 40 | 72.2% | about 709 |

Stockfish has no rated setting below 1320, so the two weaker opponents were rated by 200 games each against the next stronger one in the table. Stockfish had 0.05 seconds a move, and neither side could underpromote. With Stockfish installed, run it with:

```
.venv/bin/python benchmark.py 200 1320:0 1320:0.15 1320:0.3
```

## Run it

Needs Python 3.12 or newer.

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
