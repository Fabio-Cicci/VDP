# Punto d'ingresso per PyInstaller (non può importare moduli relativi direttamente)
import sys

from app.desktop import main, selftest

if __name__ == "__main__":
    selftest() if "--selftest" in sys.argv else main()
