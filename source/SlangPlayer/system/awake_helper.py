#!/usr/bin/env python3
"""Carries a program name that older muOS versions stay awake for."""

import ctypes
import os
import sys
import time

owner = int(sys.argv[1])
ctypes.CDLL(None).prctl(15, b"muxmessage", 0, 0, 0)     # PR_SET_NAME
while True:
    try:
        os.kill(owner, 0)
    except OSError:
        break           # the browser's launcher has gone
    time.sleep(3)
