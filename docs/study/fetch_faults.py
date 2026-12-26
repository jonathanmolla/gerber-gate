# Downloads the boards of real_faults.txt before and after the maker's fix.   fetch_faults.py <folder outside the repository> [real_faults2.txt]    (files go to <folder>/demos/<name>-before and -after)
import json, os, posixpath, subprocess, sys, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
P = os.path.abspath(sys.argv[1])
HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.commonpath([P, os.path.dirname(os.path.dirname(HERE))]) == os.path.dirname(os.path.dirname(HERE)):
    sys.exit("choose a folder outside the repository")


def api(path):
    return json.loads(subprocess.run(["gh", "api", path], capture_output=True, text=True, encoding="utf-8", check=True).stdout)


def fetch(line):
    name, repo, fix, project, _ = [x.strip() for x in line.split("|", 4)]
    commit, top, says = api(f"repos/{repo}/commits/{fix}"), posixpath.dirname(project), []
    for tag, sha in (("before", commit["parents"][0]["sha"]), ("after", commit["sha"])):
        got = 0
        for x in api(f"repos/{repo}/git/trees/{sha}?recursive=1")["tree"]:
            p = x["path"]
            if (x["type"] == "blob" and (posixpath.dirname(p) == top or project.endswith("**") and (not top or p.startswith(top + "/"))) and x.get("size", 0) < 20e6 and ".." not in p.split("/")
                    and (p.endswith(".kicad_sch") or p.endswith((".kicad_pcb", ".kicad_pro", ".kicad_dru")) and (project.endswith("*") or posixpath.splitext(p)[0] == project))):
                got += 1
                out = os.path.join(P, "demos", f"{name}-{tag}", *posixpath.relpath(p, top or ".").split("/"))
                os.makedirs(os.path.dirname(out), exist_ok=True)
                if not os.path.exists(out):
                    with urllib.request.urlopen(f"https://raw.githubusercontent.com/{repo}/{sha}/{urllib.parse.quote(p)}", timeout=40) as r:
                        data = r.read()
                    with open(out, "wb") as f:
                        f.write(data)
        says.append(f"{name}-{tag} {got} files")
    return says


lines = [l for l in open(os.path.join(HERE, (sys.argv[2:] or ["real_faults.txt"])[0]), encoding="utf-8") if l.strip() and not l.startswith("#")]
with ThreadPoolExecutor(4) as ex:
    for says in ex.map(fetch, lines):
        print(*says, sep="\n", flush=True)
