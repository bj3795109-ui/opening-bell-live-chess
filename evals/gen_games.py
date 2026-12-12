"""Generate a reproducible corpus of imperfect, tactical games: skill-limited Stockfish self-play with seeded
random choice among the top-3 lines (so mistakes and tactics occur like in human games).
Output: data/pgn/selfplay.pgn   Usage: python evals/gen_games.py [n_games] [seed]"""
import random
import sys
from pathlib import Path

import chess
import chess.engine
import chess.pgn

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from services.engine import find_engine  # noqa: E402


def main(n_games: int = 24, seed: int = 7) -> None:
    rng = random.Random(seed)
    path = find_engine()
    if not path:
        raise SystemExit("Stockfish not found")
    out = Path(__file__).resolve().parent.parent / "data" / "pgn" / "selfplay.pgn"
    eng = chess.engine.SimpleEngine.popen_uci(path)
    eng.configure({"Skill Level": 6})
    with out.open("w") as fh:
        for g in range(n_games):
            board = chess.Board()
            game = chess.pgn.Game()
            game.headers.update({"Event": "selfplay", "Round": str(g + 1), "White": "SF-A", "Black": "SF-B"})
            node = game
            # random opening noise so games diverge
            for _ in range(rng.choice([2, 4, 6])):
                m = rng.choice(list(board.legal_moves)); board.push(m); node = node.add_variation(m)
            while not board.is_game_over() and board.ply() < 110:
                infos = eng.analyse(board, chess.engine.Limit(time=0.02), multipv=3)
                moves = [i["pv"][0] for i in infos if i.get("pv")]
                weights = [0.6, 0.28, 0.12][: len(moves)]
                m = rng.choices(moves, weights)[0]
                board.push(m); node = node.add_variation(m)
            game.headers["Result"] = board.result(claim_draw=True)
            print(game, file=fh, end="\n\n")
    eng.quit()
    print("wrote", out)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 24, int(sys.argv[2]) if len(sys.argv) > 2 else 7)
