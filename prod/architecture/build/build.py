"""Build the submission PDF from the Claude Doc export + rendered diagrams.
usage: python build.py <export.txt> <out.pdf>"""
import base64, html, json, re, subprocess, sys, pathlib
import markdown

HERE = pathlib.Path(__file__).parent
SVG = HERE.parent / "diag" / "svg"
exp, out_pdf = sys.argv[1], sys.argv[2]


def find_b64(o):
    if isinstance(o, dict):
        for v in o.values():
            if isinstance(v, str) and len(v) > 10000:
                return v
            r = find_b64(v)
            if r:
                return r


md = base64.b64decode(find_b64(json.loads(open(exp).read()))).decode()
(HERE / "export.md").write_text(md)

# ---- strip working material ----
md = re.sub(r"^# .*\n", "", md, count=1)
md = re.sub(r"^.*· @Hind\s*\n", "", md, count=1, flags=re.M)
start = md.index("## A. ")
md = md[start:]

# ---- formula block ----
md = re.sub(r"```latex\n.*?```",
            '<p class="formula">Annual value = N × r × a × C × s − K</p>', md, flags=re.S)

# ---- diagrams ----
FIGS = {
    "A": [("A_context", "System context: users, external systems, boundary and protocols")],
    "B": [("B_component", "Component and container diagram, with interface IDs from Section C")],
    "C": [("C_sequence", "End-to-end sequence for one assessment, with both failure branches")],
    "D": [("D_pipeline", "AI execution pipeline: preprocessing, model steps, validation, outputs")],
    "E": [("E_placement", "Parallelism and placement: what runs on which device, and what crosses the network")],
    "F": [("F_harness", "Workflow controller (harness): steps, model calls, state, approvals"),
          ("F_states", "Assessment state machine")],
    "G": [("G_serving", "Serving topology: scheduling, admission control, routing and vLLM features")],
    "H": [("H_data", "Logical data model (main tables, keys and relationships)")],
    "H2": [("H_flow", "Data flow: raw, processed, serving, model artifacts, evaluation and lifecycle records")],
    "I": [("I_deploy", "Deployment topology: hosts, containers, networks, ports, volumes")],
    "J": [("J_lifecycle", "DevOps and MLOps lifecycle: build, gate, release, monitoring, rollback")],
}
fig_no = [0]
fig_index = []


def figure_html(key):
    parts = []
    for name, title in FIGS[key]:
        fig_no[0] += 1
        svg = (SVG / f"{name}.svg").read_text()
        svg = re.sub(r'style="max-width: [^"]*"', 'style="max-width:100%;height:auto"', svg, count=1)
        parts.append(f'<figure class="fig-{name}">{svg}<figcaption>Figure {fig_no[0]}. {title}.</figcaption></figure>')
        fig_index.append((fig_no[0], title))
    return "\n".join(parts), fig_no[0] - len(FIGS[key]) + 1


def repl(m):
    key, rest = m.group(1), m.group(2).strip()
    figs, first = figure_html(key)
    rest = rest.lstrip(":").strip()
    if rest.startswith("shows"):
        text = f"Figure {first} {rest}"
    else:
        text = f"Figure {first}: {rest}" if rest else ""
    return f"{text}\n\n{figs}\n"


md = re.sub(r"^(?:\*\*)?Diagram (\w+) \(to draw\):?(?:\*\*)?:?(.*)$", repl, md, flags=re.M)
assert "(to draw)" not in md, "unplaced diagram"

# ---- appendices: full experiment code ----
ARCH = pathlib.Path("/mnt/project-files/nawat/architecture")
APPX = [("Appendix A. Experiment 1 code (batching on the Mac)",
         "These are the files as they were run. exp1.py also imports improve.py and fair.py from the NLP project, for model loading, prompts and answer parsing; they are unchanged NLP code and not repeated here.",
         ARCH / "exp1_batching", ["run_all.sh", "exp1.py"]),
        ("Appendix B. Experiment 2 code (crash and stall recovery)",
         "These are the files as they were run. They need PostgreSQL 16 and Python 3.12 or later with psycopg 3.3 and psycopg_pool. Run ./run_all.sh.",
         ARCH / "exp2_recovery", ["run_all.sh", "schema.sql", "worker.py", "run_exp.py"])]
for title, note, folder, files in APPX:
    md += f"\n\n## {title}\n\n{note}\n"
    for f in files:
        lang = {"py": "python", "sh": "bash", "sql": "sql"}[f.rsplit(".", 1)[1]]
        md += f"\n### {f}\n\n```{lang}\n{(folder / f).read_text().rstrip()}\n```\n"

body = markdown.markdown(md, extensions=["tables", "fenced_code", "sane_lists"])

# ---- table of contents ----
toc, n = [], 0


def add_id(m):
    global n
    n += 1
    level, text = m.group(1), m.group(2)
    toc.append((level, text, n))
    return f'<h{level} id="s{n}">{text}</h{level}>'


body = re.sub(r"<h([23])>(.*?)</h\1>", add_id, body)
toc_html = "<ul class='toc'>" + "".join(
    f"<li class='l{l}'><a href='#s{i}'>{t}</a></li>" for l, t, i in toc) + "</ul>"

MANDATORY = [
    ("System context", "A_context"), ("Component/container", "B_component"),
    ("End-to-end sequence", "C_sequence"), ("AI execution pipeline", "D_pipeline"),
    ("Agent harness/workflow", "F_harness"), ("Parallelism/placement", "E_placement"),
    ("Deployment/serving", "I_deploy"), ("Data architecture", "H_data"), ("DevOps/MLOps lifecycle", "J_lifecycle")]
names = [n for k in FIGS for n, _ in FIGS[k]]
fig_of = {name: i + 1 for i, name in enumerate(names)}
extra = {"I_deploy": [fig_of["G_serving"]], "H_data": [fig_of["H_flow"]], "F_harness": [fig_of["F_states"]]}
covers = {}
for label, name in MANDATORY:
    for x in [fig_of[name]] + extra.get(name, []):
        covers[x] = label
rows = "".join(f"<tr><td>{i}</td><td>{t}</td><td>{covers.get(i, '')}</td></tr>" for i, t in fig_index)
diag_index = f"<table class='small'><thead><tr><th>No.</th><th>Title</th><th>Diagram type</th></tr></thead><tbody>{rows}</tbody></table>"

CSS = (HERE / "style.css").read_text()
page = f"""<!doctype html><html><head><meta charset="utf-8"><title>Nawat Exchange architecture</title>
<style>{CSS}</style></head><body>
<section class="cover">
<p class="course">AI in Production · Assignment 2: Technical architecture</p>
<h1>Nawat Exchange</h1>
<p class="subtitle">Implementation-ready architecture for an AI reuse-assessment service</p>
<p class="meta">Hind Almarzooqi · MBZUAI · October 2026</p>
<h2 class="nonum">Contents</h2>{toc_html}
<h2 class="nonum">List of Figures</h2>{diag_index}
</section>
{body}
</body></html>"""
(HERE / "doc.html").write_text(page)
subprocess.run(["node", str(HERE / "pdf.js"), str(HERE / "doc.html"), out_pdf], check=True)
print("figures:", fig_no[0])
