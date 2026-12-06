# PyBot (huggingface/pybot) loads bot/modules/* and the knowledge domains with
# pkgutil.iter_modules(), which only sees files on disk. Collect every
# submodule and ship the .py sources next to the bytecode ("pyz+py").
from PyInstaller.utils.hooks import collect_submodules

hiddenimports = collect_submodules("bot")
module_collection_mode = "pyz+py"
