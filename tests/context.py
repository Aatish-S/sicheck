"""Make ../src importable when running `python -m unittest discover -s tests`."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
