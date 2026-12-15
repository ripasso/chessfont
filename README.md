# ChessFont

A font that plays chess. Right now it does one thing: type `#` and the font itself draws the starting chessboard. There is no JavaScript involved. A single OpenType substitution rule (GSUB) turns `#` into 64 square glyphs, and a colour table (COLR/CPAL) paints the squares and pieces.

The plan is to grow this into a font that applies the moves you type and picks a reply move, using only font substitution rules.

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
