"""Baja los archivos de noviembre de 2026 (datos públicos de la Superfinanciera) para ajustar el lector fondos_afp.py."""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from comun import get
os.makedirs("diagnostico/superfin", exist_ok=True)
B = "https://www.superfinanciera.gov.co/loader.php?lServicio=Tools2&lTipo=descargas&lFuncion=descargar&idFile="
for n, i in [("obl_mod", 1084047), ("obl_con", 1084048), ("obl_may", 1084049), ("ces_lp", 1084052), ("ces_cp", 1084053)]:
    b = get(B + str(i), timeout=(15, 120)).content
    open(f"diagnostico/superfin/{n}.xls", "wb").write(b)
    print(n, len(b))
