#!/usr/bin/env python3
"""Scan files for the game's string-page ids and dump nearby text.

Usage:
    python3 textscan.py FILE [FILE...]

Two modes by file shape:
  * a plain export (lines like "0x011601CD\\tsentence") is joined
    against output/text_watchlist.tsv directly;
  * a binary (CPK extracted member, .bin, ...) is searched for each
    watchlist id as a little-endian dword; every hit prints the file,
    offset, and the surrounding bytes as ascii so the page format can
    be reversed from real data.
"""
import sys, os, struct, lzma

HERE = os.path.dirname(os.path.abspath(__file__))
EXE = os.path.join(HERE, '..', 'exe')
WATCH = os.path.join(HERE, '..', 'output', 'text_watchlist.tsv')


def load_watch():
    ids = {}
    with open(WATCH, encoding='utf-8') as f:
        for line in f:
            if line.startswith('#') or not line.strip():
                continue
            p = line.rstrip('\n').split('\t')
            try:
                ids[int(p[0], 16)] = p[1:]
            except (ValueError, IndexError):
                pass
    return ids


def as_text_export(path):
    """id<TAB>text lines? return dict or None."""
    out = {}
    try:
        with open(path, encoding='utf-8', errors='strict') as f:
            for i, line in enumerate(f):
                if i > 500000:
                    break
                p = line.rstrip('\n').split('\t')
                if len(p) >= 2:
                    try:
                        out[int(p[0], 16)] = p[1]
                    except ValueError:
                        return None
        return out or None
    except (UnicodeDecodeError, OSError):
        return None


def context_ascii(data, off, before=64, after=160):
    lo = max(0, off - before)
    hi = min(len(data), off + after)
    return ''.join(chr(c) if 32 <= c < 127 else '.' for c in data[lo:hi])


def scan_binary(path, watch, limit=8):
    data = open(path, 'rb').read()
    hits = 0
    for tid in sorted(watch):
        pat = struct.pack('<I', tid)
        st = 0
        found = 0
        while found < limit:
            k = data.find(pat, st)
            if k < 0:
                break
            st = k + 1
            found += 1
            hits += 1
            print('0x%08X  %s +0x%x' % (tid, os.path.basename(path), k))
            print('    %s' % context_ascii(data, k))
    if not hits:
        print('-- no watchlist ids in %s (%d bytes)' %
              (os.path.basename(path), len(data)))
    return hits


def main(args):
    watch = load_watch()
    print('watchlist: %d ids' % len(watch))
    total = 0
    for path in args:
        export = as_text_export(path)
        if export:
            print('== %s looks like an id/text export (%d lines)' %
                  (path, len(export)))
            for tid, (kind, ctx, why) in sorted(watch.items()):
                if tid in export:
                    print('0x%08X [%s %s]: %s' %
                          (tid, kind, ctx, export[tid]))
                    total += 1
        else:
            total += scan_binary(path, watch)
    print('total hits: %d' % total)


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
