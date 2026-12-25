"""Estimate the font's playing strength by playing it against Stockfish held to a known rating.

    python benchmark.py [games per opponent] [rating:share of random moves ...]

Every move the font plays is read out of the shaped text. Stockfish's weakest rated setting is 1320, so to get
closer games some opponents also play a share of random moves; those are only useful compared with each other.
"""

import math
import os
import random
import shutil
import sys
from multiprocessing import Pool

import chess
import chess.engine

from build import OUTPUT
from test_build import Font, find_move

STOCKFISH = os.environ.get("STOCKFISH") or shutil.which("stockfish") or "/usr/games/stockfish"
SECONDS_PER_MOVE = 0.05


def play(job):
    rating, random_share, seed = job
    font, rng = Font(OUTPUT), random.Random(f"{rating} {random_share} {seed}")
    board, text = chess.Board(), "#"
    font_side = seed % 2 == 0
    with chess.engine.SimpleEngine.popen_uci(STOCKFISH) as stockfish:
        stockfish.configure({"UCI_LimitStrength": True, "UCI_Elo": rating, "Threads": 1, "Hash": 16})
        while not board.is_game_over(claim_draw=True):
            # the font has no en passant and always promotes to a queen, so nobody plays anything else
            choices = [m for m in board.legal_moves if m.promotion in (None, chess.QUEEN)]
            if not choices:
                return "stuck", 0.5
            opening = board.ply() < 2
            if board.turn == font_side and not opening:
                text += "?"
                try:
                    move = find_move(board, font.reply(text))
                except (AssertionError, MemoryError):
                    move = None
                if move is None:
                    print(f"  no reply after {text.count('?') - 1} replies: {text}", flush=True)
                    return "no reply", 0
            else:
                if opening or rng.random() < random_share:
                    move = rng.choice(choices)
                else:
                    move = stockfish.play(board, chess.engine.Limit(time=SECONDS_PER_MOVE), root_moves=choices).move
                text += move.uci()[:4]
            board.push(move)
    outcome = board.outcome(claim_draw=True)
    score = 0.5 if outcome.winner is None else float(outcome.winner == font_side)
    return outcome.termination.name.lower(), score


def rating_gap(score):
    score = min(max(score, 0.001), 0.999)
    return 400 * math.log10(score / (1 - score))


if __name__ == "__main__":
    games = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    opponents = [spec.split(":") for spec in sys.argv[2:] or ["1320:0"]]
    with Pool(max(1, (os.cpu_count() or 2) - 1)) as pool:
        for rating, share in opponents:
            results = pool.map(play, [(int(rating), float(share), seed) for seed in range(games)], chunksize=1)
            scores = [score for _, score in results]
            mean = sum(scores) / games
            error = 1.96 * math.sqrt(sum((score - mean) ** 2 for score in scores) / games / games)
            low, middle, high = (round(int(rating) + rating_gap(s)) for s in (mean - error, mean, mean + error))
            print(f"vs {rating} with {float(share):.0%} random moves: +{scores.count(1)} ={scores.count(0.5)} -{scores.count(0)}, score {mean:.1%}")
            print(f"  {middle} (95% interval {low} to {high})" + ("" if float(share) == 0 else ", if random moves cost nothing"))
            endings = [ending for ending, _ in results]
            print("  " + ", ".join(f"{ending} {endings.count(ending)}" for ending in sorted(set(endings))), flush=True)
