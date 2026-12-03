"""Plain TCP forwarder for the login node (Experiment 11 app runs), standard library only.

    nohup python3 tcpfwd.py 18431=<node>:<nodeport1> 18432=<node>:<nodeport2> > fwd.log 2>&1 &

Listens on 127.0.0.1 only, so the Mac's existing SSH tunnel (Mac :18431/:18432 -> login node localhost) keeps
working unchanged. Unlike `kubectl port-forward`, which exits on the first broken connection under load
(Experiment 10), one failed connection here only ends that connection.
"""

import asyncio
import sys


async def pipe(r, w):
    try:
        while data := await r.read(65536):
            w.write(data)
            await w.drain()
    except (ConnectionError, asyncio.IncompleteReadError):
        pass
    finally:
        w.close()


def handler(host, port):
    async def h(cr, cw):
        try:
            ur, uw = await asyncio.open_connection(host, port)
        except OSError as e:
            print(f"connect {host}:{port} failed: {e}", flush=True)
            cw.close()
            return
        await asyncio.gather(pipe(cr, uw), pipe(ur, cw))

    return h


async def main():
    servers = []
    for spec in sys.argv[1:]:
        local, target = spec.split("=")
        host, port = target.rsplit(":", 1)
        servers.append(await asyncio.start_server(handler(host, int(port)), "127.0.0.1", int(local), backlog=1024))
        print(f"127.0.0.1:{local} -> {host}:{port}", flush=True)
    await asyncio.gather(*(s.serve_forever() for s in servers))


asyncio.run(main())
