#!/usr/bin/env python3
"""
setup.py — Script de instalação e verificação do ambiente.
Execute: python setup.py
"""

import subprocess
import sys
import os


def run(cmd):
    print(f"  $ {cmd}")
    result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"    ✗ ERRO: {result.stderr.strip()}")
        return False
    print(f"    ✓ OK")
    return True


def check_python():
    version = sys.version_info
    if version < (3, 10):
        print(f"✗ Python {version.major}.{version.minor} encontrado.")
        print("  Requerido: Python >= 3.10")
        sys.exit(1)
    print(f"✓ Python {version.major}.{version.minor}.{version.micro}")


def check_tesseract():
    """Verifica se o Tesseract OCR está instalado."""
    result = subprocess.run("tesseract --version", shell=True,
                            capture_output=True, text=True)
    if result.returncode == 0:
        version = result.stdout.split("\n")[0]
        print(f"✓ Tesseract: {version}")
    else:
        print("⚠ Tesseract não encontrado.")
        print("  Para OCR funcionar, instale:")
        print("  - Windows: https://github.com/UB-Mannheim/tesseract/wiki")
        print("  - Linux: sudo apt install tesseract-ocr")
        print("  - macOS: brew install tesseract")


def install_requirements():
    print("\n─── Instalando dependências Python ─────────────────────")
    pip_cmd = f"{sys.executable} -m pip install -r requirements.txt"
    run(pip_cmd)


def verify_imports():
    print("\n─── Verificando imports críticos ────────────────────────")
    modules = [
        ("PyQt6",          "PyQt6.QtWidgets"),
        ("numpy",          "numpy"),
        ("treys",          "treys"),
        ("opencv",         "cv2"),
        ("mss",            "mss"),
        ("loguru",         "loguru"),
        ("pydantic",       "pydantic"),
        ("sqlalchemy",     "sqlalchemy"),
    ]
    all_ok = True
    for name, mod in modules:
        try:
            __import__(mod)
            print(f"  ✓ {name}")
        except ImportError:
            print(f"  ✗ {name} — não instalado")
            all_ok = False
    return all_ok


def create_dirs():
    print("\n─── Criando diretórios ───────────────────────────────────")
    dirs = [
        "data/hand_histories",
        "data/solutions",
        "data/models",
        "logs",
    ]
    for d in dirs:
        os.makedirs(d, exist_ok=True)
        print(f"  ✓ {d}/")


def main():
    print("╔══════════════════════════════════════════╗")
    print("║        GTO Solver — Setup                ║")
    print("╚══════════════════════════════════════════╝\n")

    print("─── Verificando Python ──────────────────────────────────")
    check_python()

    print("\n─── Verificando Tesseract ───────────────────────────────")
    check_tesseract()

    install_requirements()
    create_dirs()
    ok = verify_imports()

    print("\n" + "═" * 50)
    if ok:
        print("✓ Setup concluído! Execute: python main.py")
    else:
        print("⚠ Alguns módulos não foram instalados.")
        print("  Tente: pip install -r requirements.txt")
    print("═" * 50)


if __name__ == "__main__":
    main()
