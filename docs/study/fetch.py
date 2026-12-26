# Downloads the KiCad files of the boards in second_set.txt, each at its commit.   fetch.py <pivot folder> [list file]    (files go to <pivot>/demos/<name>/)
import hashlib, json, os, posixpath, subprocess, sys, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
P = sys.argv[1]
LIST = os.path.join(os.path.dirname(os.path.abspath(__file__)), (sys.argv[2:] or ["second_set.txt"])[0])


def tree(repo, ref):
    r = subprocess.run(["gh", "api", f"repos/{repo}/git/trees/{ref}?recursive=1"], capture_output=True, text=True, encoding="utf-8", check=True)
    return [x["path"] for x in json.loads(r.stdout)["tree"] if x["type"] == "blob"]


def fetch(line):
    name, repo, commit, project = line.split(None, 3)[:4]
    project = project.split(" # ")[0].strip()
    top = posixpath.dirname(project)
    want = [p for p in tree(repo, commit) if posixpath.dirname(p) == top and posixpath.splitext(p)[0] == project and p.endswith((".kicad_pro", ".kicad_pcb", ".kicad_dru"))
            or p.endswith(".kicad_sch") and (not top or p.startswith(top + "/"))]
    for p in want:
        out = os.path.join(P, "demos", name, os.path.relpath(p, top or "."))
        if ".." in os.path.relpath(p, top or ".").replace("\\", "/").split("/"):
            continue
        os.makedirs(os.path.dirname(out), exist_ok=True)
        if not os.path.exists(out):
            with urllib.request.urlopen(f"https://raw.githubusercontent.com/{repo}/{commit}/{urllib.parse.quote(p)}", timeout=60) as r:
                data = r.read()
            with open(out, "wb") as f:
                f.write(data)
    return name, len(want)


lines = [l for l in open(LIST, encoding="utf-8").read().splitlines() if l.strip() and not l.startswith("#")]
with ThreadPoolExecutor(6) as ex:
    for n, k in ex.map(fetch, lines):
        print(n, k, "files")
