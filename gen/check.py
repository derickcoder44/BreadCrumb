"""Check a generated sheet (or the whole project) against gen/reference.json.

    python3 gen/check.py power      # one sub-sheet, standalone
    python3 gen/check.py all        # the merged single-sheet schematic

Passes only if every part that belongs on the sheet is present with the right
value and footprint, and every pin is connected to exactly the same pins as in
the reference. A net that continues on another sheet must carry the reference
net name (global label or power symbol). Renders gen/out/<name>.png for review.
"""
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(HERE)
CLI = "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"
OUT = os.path.join(HERE, "out")
FILES = {"power": "power.kicad_sch", "mcu": "mcu.kicad_sch", "gnss": "gnss.kicad_sch",
         "sensors": "sensors.kicad_sch", "all": "GPS-Clicker.kicad_sch"}


def norm(name):
    if name.startswith("unconnected") or name.startswith("Net-("):
        return name
    return name.split("/")[-1]


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    os.makedirs(OUT, exist_ok=True)
    sch = (os.path.join(PROJECT_DIR, FILES[which]) if which == "all"
           else os.path.join(OUT, "parts", FILES[which]))
    netfile = os.path.join(OUT, which + ".xml")
    if os.path.exists(netfile):
        os.remove(netfile)
    r = subprocess.run([CLI, "sch", "export", "netlist", "--format", "kicadxml", "-o", netfile, sch],
                       capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(netfile):
        print("FAIL: kicad-cli could not load the schematic:\n" + r.stdout + r.stderr)
        return 1
    ref = json.load(open(os.path.join(HERE, "reference.json")))
    refs = set(ref["comps"]) if which == "all" else set(ref["sheets"][which])
    root = ET.parse(netfile).getroot()
    comps = {c.get("ref"): ((c.findtext("value") or ""), (c.findtext("footprint") or ""))
             for c in root.find("components").findall("comp")}
    problems = []

    for x in sorted(refs - set(comps)):
        problems.append("missing part %s (%s)" % (x, ref["comps"][x]["value"]))
    for x in sorted(set(comps) - refs):
        problems.append("unexpected part %s (it belongs on another sheet or is not in the design)" % x)
    for x in sorted(refs & set(comps)):
        want = (ref["comps"][x]["value"], ref["comps"][x]["footprint"])
        if comps[x] != want:
            problems.append("%s value/footprint is %s, expected %s" % (x, comps[x], want))

    def local(nodes):
        return frozenset(n for n in nodes if n.split(".")[0] in refs)

    want = {}                      # local node set -> (name, continues elsewhere)
    for name, nodes in ref["nets"].items():
        loc = local(nodes)
        if loc:
            want[loc] = (name, len(loc) < len(nodes))
    wanted_nodes = set().union(*want) if want else set()
    got = {}
    for n in root.find("nets").findall("net"):
        loc = local("%s.%s" % (x.get("ref"), x.get("pin")) for x in n.findall("node"))
        if loc:
            got[loc] = norm(n.get("name"))
    for nodes, (name, crosses) in sorted(want.items(), key=lambda kv: kv[1][0]):
        if nodes not in got:
            hit = ["%s={%s}" % (gn, " ".join(sorted(g))) for g, gn in got.items() if g & nodes]
            problems.append("net %s should join exactly {%s}; found %s"
                            % (name, " ".join(sorted(nodes)), "; ".join(hit) or "those pins unconnected"))
        elif crosses and which != "all" and got[nodes] != name:
            problems.append("the net on {%s} continues on another sheet, so it must be named %s "
                            "(global label or power symbol); it is named %s"
                            % (" ".join(sorted(nodes)), name, got[nodes]))
    for nodes, gname in got.items():
        stray = nodes - wanted_nodes
        if stray and len(nodes) > 1:
            problems.append("pins {%s} should be unconnected but are on net %s with {%s}"
                            % (" ".join(sorted(stray)), gname, " ".join(sorted(nodes - stray))))

    svgdir = os.path.join(OUT, which + "_svg")
    subprocess.run([CLI, "sch", "export", "svg", "-o", svgdir, sch], capture_output=True, text=True)
    pngs = []
    if os.path.isdir(svgdir):
        for f in sorted(os.listdir(svgdir)):
            if f.endswith(".svg"):
                png = os.path.join(OUT, f[:-4] + ".png")
                subprocess.run(["rsvg-convert", "-w", "3000", "-b", "white", "-o", png,
                                os.path.join(svgdir, f)], capture_output=True)
                pngs.append(png)

    erc = os.path.join(OUT, which + "_erc.rpt")
    subprocess.run([CLI, "sch", "erc", "--severity-all", "-o", erc, sch], capture_output=True, text=True)
    kinds = {}
    if os.path.exists(erc):
        for line in open(erc):
            if line.startswith("["):
                k = line[1:line.index("]")]
                kinds[k] = kinds.get(k, 0) + 1
    # On a lone sub-sheet these are expected: rails are driven and labels paired on other sheets.
    expected = {"power_pin_not_driven", "global_label_dangling", "pin_not_driven", "lib_symbol_issues", "footprint_link_issues",
                "lib_symbol_mismatch"} if which != "all" else set()
    for k, n in sorted(kinds.items()):
        if k in expected:
            print("ERC (expected on a lone sheet): %d x %s" % (n, k))
        else:
            problems.append("ERC: %d x %s (see %s)" % (n, k, erc))

    print("%s: %d parts, %d nets checked" % (which, len(refs & set(comps)), len(want)))
    for p in pngs:
        print("rendered " + p)
    if problems:
        print("FAIL (%d problems):" % len(problems))
        for p in problems:
            print("  - " + p)
        return 1
    print("PASS: parts and connections match the reference")
    return 0


if __name__ == "__main__":
    sys.exit(main())
