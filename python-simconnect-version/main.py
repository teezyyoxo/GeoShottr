"""Compatibility launcher for 1.x startup commands."""
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from geoshottr.app import main

if __name__=="__main__":raise SystemExit(main())
