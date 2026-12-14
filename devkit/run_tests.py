"""Test koşucusu: devkit/tests/test_*.py içindeki test_* fonksiyonlarını çalıştırır.

Kullanım (Blender'ın Python'u ile; numpy orada var):
    python -I devkit/run_tests.py
"""

import importlib.util
import pathlib
import sys
import traceback

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main():
    files = sorted((ROOT / "devkit" / "tests").glob("test_*.py"))
    passed = failed = 0
    for f in files:
        spec = importlib.util.spec_from_file_location(f.stem, f)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        for name in sorted(n for n in dir(mod) if n.startswith("test_")):
            try:
                getattr(mod, name)()
                passed += 1
            except Exception:
                failed += 1
                print(f"HATA {f.name}::{name}")
                traceback.print_exc()
    print(f"{passed} geçti, {failed} kaldı")
    print("SONUÇ: tamam" if failed == 0 else "SONUÇ: HATA")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
