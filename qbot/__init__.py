"""QBot: a local, CPU-only AI helper for the Q512 network.

A GGUF model runs through llama.cpp on your own computer. If no model can
run, the rule-based PyBot (huggingface/pybot) answers instead. The model
can read a local q512d node and wallet through a small, read-only tool
layer (see ``qbot.tools``).
"""

__version__ = "0.1.2"
APP_NAME = "QBot"
