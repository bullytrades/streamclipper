# Double-click to start StreamClipper as an app (no console window).
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from clipper.app import main  # noqa: E402

main()
