# ♠ GTO Solver — Texas Hold'em

Solver GTO para Texas Hold'em com interface gráfica completa.
Calcula equilíbrios de Nash via algoritmo CFR+, calcula equity via Monte Carlo
e exporta Hand Histories compatíveis com HM2 e PT4.

---

## Estrutura do Projeto

```
gto_solver/
├── main.py                    ← Entry point principal
├── setup.py                   ← Instalação e verificação
├── requirements.txt           ← Dependências Python
│
├── core/                      ← Lógica de negócio
│   ├── poker.py               ← Cartas, estado de jogo, abstrações
│   ├── equity.py              ← Cálculo de equity (Monte Carlo + exato)
│   ├── cfr.py                 ← Algoritmo CFR+ (GTO engine)
│   └── hand_history.py        ← Parser e Writer de Hand History
│
├── ui/                        ← Interface gráfica (PyQt6)
│   ├── main_window.py         ← Janela principal + stylesheet
│   ├── tab_analyzer.py        ← Aba: análise de mão individual
│   ├── tab_session.py         ← Aba: sessão ao vivo
│   ├── tab_history.py         ← Aba: histórico e importação HH
│   └── tab_trainer.py         ← Aba: treinamento CFR
│
└── data/
    ├── hand_histories/        ← HH exportados (lidos pelo HM2)
    ├── solutions/             ← Soluções GTO pré-computadas
    └── models/                ← Modelos CFR salvos (.pkl)
```

---

## Instalação

### 1. Pré-requisitos

- **Python >= 3.10**
- **Tesseract OCR** (para funcionalidade de visão computacional futura)
  - Windows: https://github.com/UB-Mannheim/tesseract/wiki
  - Linux: `sudo apt install tesseract-ocr`
  - macOS: `brew install tesseract`

### 2. Instalar dependências

```bash
# Opção 1 — script automático
python setup.py

# Opção 2 — manual
pip install -r requirements.txt
```

### 3. Executar

```bash
python main.py
```

---

## Uso

### Interface Gráfica

```bash
python main.py
```

A interface tem 4 abas:

| Aba | Função |
|-----|--------|
| **Analisador** | Insere mão manualmente, calcula equity e estratégia GTO |
| **Sessão** | Registra ações de uma sessão ao vivo, exporta HH |
| **Histórico** | Importa e navega Hand Histories (.txt) |
| **Treinamento CFR** | Treina o modelo GTO e salva para uso offline |

### CLI

```bash
# Analisar uma mão
python main.py --analyze Ah Kd --board 7c 8d Jh

# Treinar o solver
python main.py --train 100000 --output data/models/gto_100k.pkl
```

---

## Fluxo de Uso Típico

```
1. Jogar uma sessão de poker
   ↓
2. Na aba Sessão: registrar as ações de cada mão
   ↓
3. HH é exportado automaticamente para data/hand_histories/
   ↓
4. HoldemManager 2 lê a pasta e importa as mãos
   ↓
5. Na aba Histórico: importar o mesmo arquivo e analisar desvio GTO
   ↓
6. Na aba Analisador: estudar spots específicos
```

---

## Algoritmo CFR+

O motor GTO usa **CFR+ (Counterfactual Regret Minimization Plus)**:

- Convergência mais rápida que CFR vanilla
- Zera regrets negativos em cada iteração
- A estratégia **média** converge para o equilíbrio de Nash
- Abstração de cartas em 10 buckets (reduz espaço de estados)
- Abstração de board texture (5 categorias)

**Limitações atuais:**
- Modelo simplificado — não substitui PioSOLVER para estudo profundo
- Spots multi-way têm menor cobertura
- Soluções pré-computadas para spots comuns recomendadas

---

## Exportação para HM2/PT4

As Hand Histories são escritas no formato PokerStars:

```
PokerStars Hand #1234567890: Hold'em No Limit ($0.50/$1.00 USD) - 2025/01/15 22:30:00
Table 'GTO Table 1' 6-max Seat #1 is the button
Seat 1: Hero ($100.00 in chips)
...
*** HOLE CARDS ***
Dealt to Hero [Ah Kd]
Hero: raises $3.00 to $4.00
...
```

**Configuração no HM2:**
1. Abrir HM2 → Configurações → Hand History
2. Adicionar pasta: `./data/hand_histories/`
3. HM2 detecta novos arquivos automaticamente

---

## Dependências Principais

| Lib | Uso |
|-----|-----|
| `PyQt6` | Interface gráfica |
| `treys` | Avaliador de mãos (backend C) |
| `numpy` | Álgebra linear para CFR |
| `opencv-python` | Visão computacional (futuro) |
| `mss` | Captura de tela (futuro) |
| `pytesseract` | OCR (futuro) |

---

## Roadmap

- [x] CFR+ engine básico
- [x] Cálculo de equity Monte Carlo
- [x] Hand History Writer (formato PokerStars)
- [x] Hand History Parser
- [x] Interface gráfica completa
- [ ] Captura de tela automática (OpenCV)
- [ ] OCR de fichas e cartas (Tesseract/EasyOCR)
- [ ] State machine em tempo real
- [ ] Overlay ao vivo
- [ ] Banco de soluções pré-computadas (LMDB)
- [ ] Abstração de ranges
