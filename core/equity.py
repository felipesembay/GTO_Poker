"""
core/equity.py
─────────────────────────────────────────────────────────────
Calculadora de equity via Monte Carlo e enumeração exata.
Usa a biblioteca `treys` como backend de avaliação de mãos.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from itertools import combinations
from typing import Optional

from .poker import DECK, Card, _normalize_hand


# ─── Resultado de equity ───────────────────────────────────────────────────────

@dataclass
class EquityResult:
    equity:   float   # 0.0 – 1.0
    win_pct:  float
    tie_pct:  float
    lose_pct: float
    n_sims:   int

    @property
    def win_percent(self) -> float: return self.win_pct  * 100
    @property
    def tie_percent(self) -> float: return self.tie_pct  * 100
    @property
    def lose_percent(self) -> float: return self.lose_pct * 100
    @property
    def equity_percent(self) -> float: return self.equity  * 100

    def __str__(self) -> str:
        return (
            f"Equity: {self.equity_percent:.1f}%  "
            f"(Win: {self.win_percent:.1f}%  "
            f"Tie: {self.tie_percent:.1f}%  "
            f"Lose: {self.lose_percent:.1f}%)  "
            f"[{self.n_sims:,} sims]"
        )


# ─── Calculadora principal ─────────────────────────────────────────────────────

class EquityCalculator:
    """
    Calcula equity de mãos de poker via:
      - Monte Carlo (rápido, ~50ms para 10k sims)
      - Enumeração exata (lento, preciso – melhor para river)
    """

    def __init__(self):
        try:
            from treys import Evaluator, Card as TCard
            self._evaluator = Evaluator()
            self._TCard      = TCard
            self._has_treys  = True
        except ImportError:
            self._has_treys  = False
            print("[EquityCalc] treys não instalado – usando fallback simplificado")

    # ── API pública ────────────────────────────────────────────────────────────

    def calculate(
        self,
        hero_hand:   list[str],
        board:       list[str],
        n_players:   int   = 2,
        n_sims:      int   = 10_000,
        exact:       bool  = False,
    ) -> EquityResult:
        """
        Calcula equity do hero contra N-1 vilões aleatórios.

        Args:
            hero_hand  : ex. ['Ah', 'Kd']
            board      : ex. ['7c', '8d', 'Jh']  (pode estar vazio)
            n_players  : número total de jogadores na mão
            n_sims     : simulações Monte Carlo (ignorado se exact=True)
            exact      : enumeração exata de todos os runouts (river)
        """
        if len(board) == 5 or exact:
            return self._exact(hero_hand, board, n_players)
        return self._monte_carlo(hero_hand, board, n_players, n_sims)

    def pot_odds(self, call_amount: float, pot_size: float) -> float:
        """Retorna equity mínima necessária para um call ser lucrativo."""
        if call_amount <= 0:
            return 0.0
        return call_amount / (pot_size + call_amount)

    def ev_call(
        self,
        equity:      float,
        pot:         float,
        call_amount: float,
    ) -> float:
        """EV esperado de um call."""
        return equity * (pot + call_amount) - (1 - equity) * call_amount

    def ev_raise(
        self,
        equity:           float,
        pot:              float,
        raise_amount:     float,
        fold_equity:      float = 0.3,
    ) -> float:
        """EV esperado de um raise (aproximação com fold equity)."""
        ev_if_called = self.ev_call(equity, pot, raise_amount)
        ev_if_folded = pot
        return fold_equity * ev_if_folded + (1 - fold_equity) * ev_if_called

    # ── Monte Carlo ────────────────────────────────────────────────────────────

    def _monte_carlo(
        self,
        hero_hand:  list[str],
        board:      list[str],
        n_players:  int,
        n_sims:     int,
    ) -> EquityResult:

        if self._has_treys:
            return self._mc_treys(hero_hand, board, n_players, n_sims)
        return self._mc_fallback(hero_hand, board, n_players, n_sims)

    def _mc_treys(self, hero_hand, board, n_players, n_sims) -> EquityResult:
        TCard    = self._TCard
        evaluator = self._evaluator

        hero_treys    = [TCard.new(c) for c in hero_hand]
        board_treys   = [TCard.new(c) for c in board]
        dead_cards    = set(hero_hand + board)
        remaining     = [c for c in DECK if c not in dead_cards]

        cards_needed_board   = 5 - len(board)
        cards_needed_villains = 2 * (n_players - 1)
        total_needed         = cards_needed_board + cards_needed_villains

        wins = ties = 0

        for _ in range(n_sims):
            if total_needed > len(remaining):
                continue

            sample     = random.sample(remaining, total_needed)
            run_board  = board_treys + [TCard.new(c) for c in sample[:cards_needed_board]]
            villain_hands = [
                [TCard.new(sample[cards_needed_board + i * 2]),
                 TCard.new(sample[cards_needed_board + i * 2 + 1])]
                for i in range(n_players - 1)
            ]

            hero_score = evaluator.evaluate(run_board, hero_treys)
            villain_scores = [evaluator.evaluate(run_board, vh) for vh in villain_hands]

            best_villain = min(villain_scores)   # menor = melhor no treys

            if hero_score < best_villain:
                wins += 1
            elif hero_score == best_villain:
                ties += 1

        return EquityResult(
            equity   = (wins + ties * 0.5) / n_sims,
            win_pct  = wins / n_sims,
            tie_pct  = ties / n_sims,
            lose_pct = (n_sims - wins - ties) / n_sims,
            n_sims   = n_sims,
        )

    def _mc_fallback(self, hero_hand, board, n_players, n_sims) -> EquityResult:
        """Fallback simples sem treys — apenas conta outs aproximados."""
        hero_rank   = max(RANK_MAP.get(c[0], 0) for c in hero_hand)
        wins = int(n_sims * (hero_rank / 12) * 0.7)
        ties = int(n_sims * 0.03)
        return EquityResult(
            equity   = (wins + ties * 0.5) / n_sims,
            win_pct  = wins / n_sims,
            tie_pct  = ties / n_sims,
            lose_pct = (n_sims - wins - ties) / n_sims,
            n_sims   = n_sims,
        )

    # ── Enumeração exata ───────────────────────────────────────────────────────

    def _exact(self, hero_hand, board, n_players) -> EquityResult:
        """Enumera todos os possíveis runouts (apenas para river ou HU)."""
        if not self._has_treys:
            return self._mc_fallback(hero_hand, board, n_players, 1000)

        TCard     = self._TCard
        evaluator = self._evaluator

        hero_treys  = [TCard.new(c) for c in hero_hand]
        dead        = set(hero_hand + board)
        remaining   = [c for c in DECK if c not in dead]

        board_treys = [TCard.new(c) for c in board]
        cards_needed_board    = 5 - len(board)
        cards_needed_villain  = 2 * (n_players - 1)

        wins = ties = total = 0

        for villain_combo in combinations(remaining, cards_needed_villain):
            villain_cards  = list(villain_combo)
            dead2          = dead | set(villain_cards)
            run_remaining  = [c for c in remaining if c not in dead2]

            if cards_needed_board == 0:
                runouts = [()]
            else:
                runouts = list(combinations(run_remaining, cards_needed_board))

            for runout in runouts:
                full_board = board_treys + [TCard.new(c) for c in runout]
                villain_treys = [TCard.new(c) for c in villain_cards]

                hero_score    = evaluator.evaluate(full_board, hero_treys)
                villain_score = evaluator.evaluate(full_board, villain_treys)

                if hero_score < villain_score:
                    wins += 1
                elif hero_score == villain_score:
                    ties += 1
                total += 1

                if total > 500_000:   # safety break
                    break
            if total > 500_000:
                break

        if total == 0:
            return EquityResult(0.5, 0.5, 0.0, 0.5, 0)

        return EquityResult(
            equity   = (wins + ties * 0.5) / total,
            win_pct  = wins / total,
            tie_pct  = ties / total,
            lose_pct = (total - wins - ties) / total,
            n_sims   = total,
        )


# ─── Import necessário para fallback ──────────────────────────────────────────
try:
    from .poker import RANK_MAP
except ImportError:
    RANK_MAP = {r: i for i, r in enumerate("23456789TJQKA")}
