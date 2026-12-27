"""Where the files of the bot are, when it runs from source and as the packaged .exe."""
import os
import sys

FROZEN = getattr(sys, "frozen", False)            # True in the .exe

# The files that come with the bot (pictures, names). The .exe unpacks them in a temporary folder.
RESOURCES = os.path.dirname(os.path.abspath(__file__))
# The files the bot writes (settings, finished accounts, lock): next to the .exe or the source.
DATA = os.path.dirname(os.path.abspath(sys.executable)) if FROZEN else RESOURCES
