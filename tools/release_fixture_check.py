#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""A built APK people install holds none of the device suite's stand-in for an online dictionary's site.

The stand-in (app/src/debug/.../SiteFixture.java) is a debug build's alone. This reads every classes*.dex of the APK
and fails if any names the stand-in's canary path or its file. Run by tools/release-check.sh on the unsigned release.
"""
import sys
import zipfile

MARKS = ("/__parseh_site_fixture", "site-fixture.json")


def found(apk):
    """[(dex, mark)] for every mark of the stand-in in the APK's code."""
    hits = []
    with zipfile.ZipFile(apk) as z:
        for name in sorted(n for n in z.namelist() if n.startswith("classes") and n.endswith(".dex")):
            data = z.read(name)
            hits += [(name, mark) for mark in MARKS if mark.encode("utf-8") in data]
    return hits


def main(argv):
    if len(argv) != 1:
        print("usage: release_fixture_check.py <apk>", file=sys.stderr)
        return 2
    with zipfile.ZipFile(argv[0]) as z:
        if not any(n.startswith("classes") and n.endswith(".dex") for n in z.namelist()):
            print("no classes*.dex in " + argv[0], file=sys.stderr)
            return 1
    hits = found(argv[0])
    for dex, mark in hits:
        print("the site's stand-in is in %s: %s" % (dex, mark), file=sys.stderr)
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
