# Samples CPU use of this experiment's own processes only (descendants of the run.sh PID), every 5 s.
import os, sys, time
root, out = int(sys.argv[1]), sys.argv[2]
tick = os.sysconf("SC_CLK_TCK")
def procs():
    par, info = {}, {}
    for p in os.listdir("/proc"):
        if not p.isdigit(): continue
        try:
            st = open(f"/proc/{p}/stat").read()
            comm = st[st.index("(") + 1:st.rindex(")")]
            f = st[st.rindex(")") + 2:].split()
            cmd = open(f"/proc/{p}/cmdline", "rb").read().replace(b"\0", b" ").decode(errors="ignore")
        except OSError:
            continue
        par[int(p)] = int(f[1]); info[int(p)] = (comm, cmd, int(f[11]) + int(f[12]))
    return par, info
def group(pid, par, info):
    s = {}
    for k in (1, 2):
        try: s[int(open(f"/data/nawat/exp3/s{k}.pid").read())] = k
        except (OSError, ValueError): pass
    p, chain = pid, []
    while p > 1:
        chain.append(p)
        if p == root: break
        p = par.get(p, 0)
    else:
        return None
    if "client4.py" in info[pid][1]: return "client"
    for q in chain:
        if q in s: return f"s{s[q]}_" + ("api" if q == pid else info[pid][0])
    return None
prev = {}
with open(out, "w") as fh:
    fh.write("time,group,pid,cpu_pct\n")
    while True:
        par, info = procs(); now = time.time(); cur = {}
        for pid in info:
            g = group(pid, par, info)
            if g is None: continue
            cur[pid] = (now, info[pid][2])
            if pid in prev:
                dt = now - prev[pid][0]
                if dt > 0: fh.write(f"{now:.0f},{g},{pid},{100 * (info[pid][2] - prev[pid][1]) / tick / dt:.0f}\n")
        prev = cur; fh.flush(); time.sleep(5)
