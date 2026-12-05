#!/usr/bin/env python3
"""Prints the TempleOS 8x8 font as a C header for lock.c.

Compiled into the binary, and not read at run time: the locker can't depend
on a file that might not open when it's time to draw the screen.
"""
import json, os

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
glyphs = json.load(open(os.path.join(root, 'data', 'font8x8.json')))
print('static const unsigned long long FONT[256] = {')
for i in range(0, 256, 4):
    print('  ' + ' '.join('0x%016xULL,' % g for g in glyphs[i:i + 4]))
print('};')
