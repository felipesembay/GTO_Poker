#!/usr/bin/env python3
"""
main.py
─────────────────────────────────────────────────────────────
Entry point principal do GTO Solver.

Uso:
    python main.py                  # abre a GUI
    python main.py --train 50000    # treina CFR e salva
    python main.py --analyze Ah Kd  # análise rápida no terminal
"""

import argparse
import sys
import os

# Adiciona o diretório raiz ao path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Carrega variáveis de ambiente e configura Tesseract
from dotenv import load_dotenv
load_dotenv()
_tesseract_path = os.getenv("TESSERACT_PATH")
if _tesseract_path:
    import pytesseract
    pytesseract.pytesseract.tesseract_cmd = _tesseract_path


def run_gui():
    """Inicia a interface gráfica completa."""
    from ui.main_window import run_app
    run_app()


def run_train(n_iter: int, output: str):
    """Treina o solver CFR e salva o modelo."""
    from core.cfr import HoldemCFR

    print(f"[CFR] Iniciando treinamento — {n_iter:,} iterações")
    solver = HoldemCFR()

    def progress(current, total):
        pct = current / total * 100
        bar = "█" * int(pct / 2) + "░" * (50 - int(pct / 2))
        print(f"\r  [{bar}] {pct:.0f}%  {current:,}/{total:,}", end="", flush=True)

    solver.train(n_iter, progress_callback=progress)
    print()

    solver.save(output)
    print(f"[CFR] Modelo salvo: {output}")
    print(f"[CFR] {len(solver.nodes):,} info sets aprendidos")


def run_analyze(card1: str, card2: str, board: list[str] = None):
    """Análise rápida de uma mão no terminal."""
    from core.equity import EquityCalculator
    from core.cfr import HoldemCFR

    board = board or []
    print(f"\n[Análise] Mão: {card1} {card2}  Board: {' '.join(board) or '(vazio)'}")
    print("─" * 50)

    # Equity
    calc   = EquityCalculator()
    result = calc.calculate([card1, card2], board, n_sims=10_000)
    print(f"Equity: {result}")

    # GTO
    solver   = HoldemCFR()
    hand_str = f"{card1[0]}{card2[0]}{'s' if card1[1] == card2[1] else 'o'}"
    street   = "flop" if len(board) >= 3 else "preflop"
    gto      = solver.get_strategy_for_spot(hand_str, board, "BTN", street)

    print(f"\nEstratégia GTO ({hand_str}, {street}):")
    for action, freq in sorted(gto.strategy.items(), key=lambda x: -x[1]):
        bar = "█" * int(freq * 20)
        print(f"  {action:<8} {bar:<20} {freq*100:.1f}%")
    print(f"\nRecomendação: {gto.recommendation()}")
    print(f"EV estimado:  {gto.ev:+.3f}bb\n")


# ─── Main ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="GTO Solver — Texas Hold'em")
    parser.add_argument("--train",   type=int,   metavar="N",    help="Treina CFR por N iterações")
    parser.add_argument("--output",  type=str,   default="gto_model.pkl", help="Arquivo de saída do modelo")
    parser.add_argument("--analyze", nargs=2,    metavar=("C1", "C2"),    help="Analisa uma mão (ex: Ah Kd)")
    parser.add_argument("--board",   nargs="*",  metavar="CARD",          help="Board cards (ex: 7c 8d Jh)")
    args = parser.parse_args()

    if args.train:
        run_train(args.train, args.output)
    elif args.analyze:
        run_analyze(args.analyze[0], args.analyze[1], args.board or [])
    else:
        run_gui()
