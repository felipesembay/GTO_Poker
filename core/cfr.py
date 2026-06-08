"""
core/cfr.py
─────────────────────────────────────────────────────────────
Implementação do algoritmo CFR (Counterfactual Regret Minimization)
com variante CFR+ para convergência mais rápida.

Referência: Zinkevich et al. 2007 — "Regret Minimization in Games
with Incomplete Information"
"""

from __future__ import annotations

import math
import pickle
import random
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from .poker import Action, Street


# ─── Estruturas de dados ───────────────────────────────────────────────────────

@dataclass
class InfoNode:
    """Nó de informação — armazena regrets e estratégias para um info set."""
    n_actions:      int
    regret_sum:     np.ndarray = field(init=False)
    strategy_sum:   np.ndarray = field(init=False)
    visits:         int        = 0

    def __post_init__(self):
        self.regret_sum   = np.zeros(self.n_actions, dtype=np.float64)
        self.strategy_sum = np.zeros(self.n_actions, dtype=np.float64)

    def get_strategy(self, reach_prob: float) -> np.ndarray:
        """Regret Matching — converte regrets em probabilidades de ação."""
        pos   = np.maximum(self.regret_sum, 0)
        total = pos.sum()

        if total > 0:
            strategy = pos / total
        else:
            strategy = np.ones(self.n_actions) / self.n_actions

        self.strategy_sum += reach_prob * strategy
        self.visits       += 1
        return strategy

    def get_average_strategy(self) -> np.ndarray:
        """Estratégia média — converge para equilíbrio de Nash."""
        total = self.strategy_sum.sum()
        if total > 0:
            return self.strategy_sum / total
        return np.ones(self.n_actions) / self.n_actions

    def update_regret_cfr_plus(self, action_utils: np.ndarray, node_util: float,
                                 reach_opp: float):
        """CFR+ — regrets negativos são zerados (convergência mais rápida)."""
        for i in range(self.n_actions):
            self.regret_sum[i] += reach_opp * (action_utils[i] - node_util)
        # CFR+: zera regrets negativos
        self.regret_sum = np.maximum(self.regret_sum, 0)


@dataclass
class SolverResult:
    """Resultado de uma rodada de CFR para uma mão específica."""
    info_set_key:  str
    strategy:      dict[str, float]    # ação → frequência (0-1)
    ev:            float
    iterations:    int
    elapsed_sec:   float

    @property
    def best_action(self) -> str:
        return max(self.strategy, key=self.strategy.get)

    @property
    def fold_freq(self)  -> float: return self.strategy.get("Fold",   0.0)
    @property
    def call_freq(self)  -> float: return self.strategy.get("Call",   0.0)
    @property
    def check_freq(self) -> float: return self.strategy.get("Check",  0.0)
    @property
    def raise_freq(self) -> float: return self.strategy.get("Raise",  0.0)
    @property
    def allin_freq(self) -> float: return self.strategy.get("All-In", 0.0)

    def recommendation(self) -> str:
        best = self.best_action
        freq = self.strategy[best]
        return f"{best} ({freq*100:.0f}%)"


# ─── Jogo simplificado para CFR ───────────────────────────────────────────────

class KuhnPokerCFR:
    """
    CFR implementado em Kuhn Poker (3 cartas, 2 jogadores).
    Usado para validação do algoritmo antes de aplicar no Hold'em.
    """
    ACTIONS = ["p", "b"]   # pass, bet

    def __init__(self):
        self.nodes: dict[str, InfoNode] = {}

    def get_node(self, info_set: str) -> InfoNode:
        if info_set not in self.nodes:
            self.nodes[info_set] = InfoNode(n_actions=2)
        return self.nodes[info_set]

    def cfr(self, cards: tuple, history: str, reach: tuple) -> float:
        n  = len(history)
        player = n % 2

        if n >= 2:
            terminal_pass = history[-1] == "p"
            double_bet    = history[-2:] == "bb"
            is_player1    = player == 1

            if terminal_pass:
                if history == "pp":
                    return 1 if cards[0] > cards[1] else -1
                elif is_player1:
                    return 1
                else:
                    return -1
            if double_bet:
                return 2 if cards[0] > cards[1] else -2

        info_set = f"{cards[player]}{history}"
        node     = self.get_node(info_set)
        strategy = node.get_strategy(reach[player])

        util        = np.zeros(2)
        node_util   = 0.0

        for i, action in enumerate(self.ACTIONS):
            new_reach = (
                (reach[0] * strategy[i], reach[1]) if player == 0
                else (reach[0], reach[1] * strategy[i])
            )
            util[i] = -self.cfr(cards, history + action, new_reach)
            node_util += strategy[i] * util[i]

        opp_reach = reach[1] if player == 0 else reach[0]
        node.update_regret_cfr_plus(util, node_util, opp_reach)
        return node_util

    def train(self, n_iterations: int = 100_000) -> dict:
        util = 0.0
        deck = [1, 2, 3]
        for _ in range(n_iterations):
            random.shuffle(deck)
            util += self.cfr(tuple(deck[:2]), "", (1.0, 1.0))
        return {k: v.get_average_strategy() for k, v in self.nodes.items()}


# ─── Hold'em CFR simplificado ─────────────────────────────────────────────────

class HoldemCFR:
    """
    CFR para Texas Hold'em com abstração de cartas.
    Usa bucket abstraction para reduzir o espaço de estados.
    """

    ACTIONS_PREFLOP = ["Fold", "Call", "Raise", "All-In"]
    ACTIONS_POSTFLOP = ["Fold", "Check", "Call", "Raise", "All-In"]

    def __init__(self, small_blind: float = 0.5, big_blind: float = 1.0):
        self.sb    = small_blind
        self.bb    = big_blind
        self.nodes: dict[str, InfoNode] = {}
        self._equity_cache: dict[str, float] = {}

    # ── Abstração de cartas ────────────────────────────────────────────────────

    def _hand_strength(self, hand_str: str) -> float:
        """Retorna força 0-1 baseada na fórmula de Chen (poker hand ranking)."""
        # Valor Chen do rank mais alto: 2=1 ... T=5, J=6, Q=7, K=8, A=10
        CHEN = [1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0, 6.0, 7.0, 8.0, 10.0]
        r1 = "23456789TJQKA".index(hand_str[0])
        r2 = "23456789TJQKA".index(hand_str[1])
        is_pair = r1 == r2
        suited  = not is_pair and len(hand_str) > 2 and hand_str[2] == "s"
        hi, lo  = max(r1, r2), min(r1, r2)

        score = CHEN[hi]
        if is_pair:
            score = score * 2          # pares duplicam; AA=20, 22=2
        else:
            if suited: score += 2
            gap = hi - lo - 1
            if   gap == 1: score -= 1
            elif gap == 2: score -= 2
            elif gap == 3: score -= 4
            elif gap >= 4: score -= 5
        # Máximo teórico: AA=20; normaliza para 0-1
        return max(0.0, min(1.0, score / 20.0))

    def _hand_bucket(self, hand_str: str, board: list[str]) -> int:
        """
        Mapeia uma mão para um bucket (0-9) baseado em força estimada.
        Permite reduzir drasticamente o espaço de estados.
        """
        r1 = "23456789TJQKA".index(hand_str[0])
        r2 = "23456789TJQKA".index(hand_str[1])
        is_pair = r1 == r2
        suited  = not is_pair and len(hand_str) > 2 and hand_str[2] == "s"

        # Score de força simplificado
        score = (r1 + r2) / 2.0                       # 0-12
        if is_pair:     score += 3.0                  # par
        if suited:      score += 0.5                  # suited bonus
        if r1 >= 10:    score += 1.0                  # high cards
        if r1 == 12:    score += 1.5                  # ás

        # Normaliza para 0-9
        bucket = min(9, int(score / 2.0))
        return bucket

    def _get_actions(self, street: str) -> list[str]:
        if street == "preflop":
            return self.ACTIONS_PREFLOP
        return self.ACTIONS_POSTFLOP

    def get_node(self, info_set: str, n_actions: int) -> InfoNode:
        if info_set not in self.nodes:
            self.nodes[info_set] = InfoNode(n_actions=n_actions)
        return self.nodes[info_set]

    # ── CFR recursivo ─────────────────────────────────────────────────────────

    def cfr_iteration(
        self,
        hand_bucket:   int,
        board_texture: int,
        history:       str,
        reach_probs:   np.ndarray,
        street:        str = "preflop",
        depth:         int = 0,
    ) -> np.ndarray:
        """
        Recursão CFR principal.
        Retorna: [utility_p0, utility_p1]
        """
        player  = depth % 2
        actions = self._get_actions(street)
        info_set = f"b{hand_bucket}|t{board_texture}|{street}|{history}"

        if self._is_terminal(history, depth):
            return self._terminal_utility(history, hand_bucket)

        node     = self.get_node(info_set, len(actions))
        strategy = node.get_strategy(reach_probs[player])

        action_utils = np.zeros((len(actions), 2))

        for i, action in enumerate(actions):
            new_reach = reach_probs.copy()
            new_reach[player] *= strategy[i]

            new_street = self._next_street(action, street)
            action_utils[i] = self.cfr_iteration(
                hand_bucket, board_texture,
                history + action[0],
                new_reach,
                new_street, depth + 1
            )

        node_util = (strategy * action_utils[:, player]).sum()

        opp = 1 - player
        node.update_regret_cfr_plus(
            action_utils[:, player],
            node_util,
            reach_probs[opp]
        )

        result = np.array([0.0, 0.0])
        result[player]  = node_util
        result[opp]     = -node_util
        return result

    def _is_terminal(self, history: str, depth: int) -> bool:
        if not history:
            return False
        if history.endswith("F"):     # fold
            return True
        if depth > 12:                 # limite de profundidade
            return True
        return False

    def _terminal_utility(self, history: str, hand_bucket: int) -> np.ndarray:
        """Utilidade terminal simplificada baseada na força da mão."""
        strength = hand_bucket / 9.0

        if history.endswith("F"):
            # Quem foldou perde o que colocou no pot
            return np.array([-1.0, 1.0]) if len(history) % 2 == 1 else np.array([1.0, -1.0])

        # Showdown — força da mão determina o winner
        if strength > 0.6:
            return np.array([1.5, -1.5])
        elif strength < 0.4:
            return np.array([-1.5, 1.5])
        else:
            return np.array([0.0, 0.0])

    def _next_street(self, action: str, current: str) -> str:
        transitions = {
            "preflop": "flop",
            "flop":    "turn",
            "turn":    "river",
            "river":   "river",
        }
        if action in ("Check", "Call"):
            return transitions.get(current, current)
        return current

    # ── Treinamento ───────────────────────────────────────────────────────────

    def train(
        self,
        n_iterations: int = 50_000,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> dict[str, np.ndarray]:
        """
        Treina o solver por N iterações.
        progress_callback(current, total) — chamado a cada 1000 iters.
        """
        for i in range(n_iterations):
            # Amostra aleatória de hand bucket e board texture
            hand_bucket    = random.randint(0, 9)
            board_texture  = random.randint(0, 4)   # dry, semi-wet, wet, paired, monotone

            self.cfr_iteration(
                hand_bucket, board_texture,
                history    = "",
                reach_probs = np.array([1.0, 1.0]),
                street      = "preflop",
            )

            if progress_callback and (i + 1) % 1000 == 0:
                progress_callback(i + 1, n_iterations)

        return {k: v.get_average_strategy() for k, v in self.nodes.items()}

    def get_strategy_for_spot(
        self,
        hand_str:     str,      # ex: 'AKs'
        board:        list[str],
        position:     str,
        street:       str,
        history:      str = "",
    ) -> SolverResult:
        """Retorna a estratégia GTO para um spot específico."""
        t0 = time.time()

        hand_bucket    = self._hand_bucket(hand_str, board)
        board_texture  = self._board_texture(board)
        actions        = self._get_actions(street)

        info_set = f"b{hand_bucket}|t{board_texture}|{street}|{history}"
        node     = self.nodes.get(info_set)

        if node is None:
            # Nó não treinado — retorna estratégia default baseada em equity
            strategy = self._default_strategy(hand_str, board, actions)
        else:
            avg = node.get_average_strategy()
            strategy = {a: float(avg[i]) for i, a in enumerate(actions)}

        ev = self._estimate_ev(hand_str, board, strategy)

        return SolverResult(
            info_set_key = f"{hand_str}|{','.join(board)}|{position}|{street}",
            strategy     = strategy,
            ev           = ev,
            iterations   = sum(n.visits for n in self.nodes.values()),
            elapsed_sec  = time.time() - t0,
        )

    def _board_texture(self, board: list[str]) -> int:
        """Classifica a textura do board (0=dry, 4=monotone)."""
        if not board:
            return 0
        suits = [c[1] for c in board]
        ranks = [c[0] for c in board]

        n_unique_suits = len(set(suits))
        if n_unique_suits == 1:  return 4   # monotone
        if n_unique_suits == 2:  return 3   # two-tone
        if len(set(ranks)) < len(ranks): return 2   # paired
        return 1  # rainbow

    def _default_strategy(self, hand_str: str, board: list[str],
                           actions: list[str]) -> dict[str, float]:
        """Estratégia padrão baseada em heurísticas quando CFR não tem dados."""
        strength = self._hand_strength(hand_str)  # contínua 0–1

        strategy = {}
        if "Fold" in actions:
            strategy["Fold"]   = max(0.0, 0.65 - strength * 0.65)
        if "Check" in actions:
            strategy["Check"]  = 0.25 * (1 - strength)
        if "Call" in actions:
            strategy["Call"]   = 0.28 + strength * 0.22
        if "Raise" in actions:
            strategy["Raise"]  = strength * 0.45
        if "All-In" in actions:
            strategy["All-In"] = max(0.0, strength - 0.75) * 0.6

        # Normaliza
        total = sum(strategy.values())
        if total > 0:
            strategy = {k: v / total for k, v in strategy.items()}
        return strategy

    def _estimate_ev(self, hand_str: str, board: list[str],
                     strategy: dict[str, float]) -> float:
        """EV estimado baseado na estratégia e força da mão."""
        bucket   = self._hand_bucket(hand_str, board)
        strength = bucket / 9.0

        fold_pct  = strategy.get("Fold",   0)
        call_pct  = strategy.get("Call",   0) + strategy.get("Check", 0)
        raise_pct = strategy.get("Raise",  0) + strategy.get("All-In", 0)

        ev = (call_pct * (strength * 2 - 1) +
              raise_pct * (strength * 3 - 1.5) +
              fold_pct * (-0.5))
        return round(ev, 3)

    # ── Persistência ──────────────────────────────────────────────────────────

    def save(self, path: str):
        """Salva o solver treinado em disco."""
        data = {k: (v.regret_sum.tolist(), v.strategy_sum.tolist(), v.visits)
                for k, v in self.nodes.items()}
        with open(path, "wb") as f:
            pickle.dump(data, f)

    def load(self, path: str):
        """Carrega solver salvo."""
        with open(path, "rb") as f:
            data = pickle.load(f)
        self.nodes = {}
        for k, (rs, ss, vis) in data.items():
            n = InfoNode(n_actions=len(rs))
            n.regret_sum   = np.array(rs)
            n.strategy_sum = np.array(ss)
            n.visits       = vis
            self.nodes[k]  = n
