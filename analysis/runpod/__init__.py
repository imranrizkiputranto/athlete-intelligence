"""runpod: analysis code for the Load-Aware Run Coach foot pods.

Usage:  from runpod.decode import decode, read_header, summarise   (Firmware thread)
        from runpod.pipeline import analyse_run                  (Pipeline thread)
        python -m runpod run <run folder>                        (from analysis/)

Written by Claude Code (AI), 2026-11-08 (decode) and 2026-11-13 (pipeline). See docs/ai-use.md.
"""

__version__ = "0.2.1"
