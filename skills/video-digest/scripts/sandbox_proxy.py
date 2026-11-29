#!/usr/bin/env python3
"""sandbox_proxy.py - the sandbox VM's only way out: a small HTTP proxy that lets the VM reach the internet and refuses
everything inside the home (the LAN, the other VMs, this PC, Tailscale).

    python sandbox_proxy.py --bind <host-only adapter address> --port 3128 --log <file.jsonl>

It resolves every name itself and refuses a request when any address the name resolves to is private, so a public name
pointing at a home address (DNS rebinding) is refused too. HTTPS goes through CONNECT; plain HTTP is forwarded with the
path made relative. Every request is one JSON line in the log: the network part of a test report.
"""
import argparse
import asyncio
import ipaddress
import json
import socket
import time
from pathlib import Path

BLOCKED = [ipaddress.ip_network(n) for n in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8", "169.254.0.0/16", "100.64.0.0/10", "0.0.0.0/8",
    "224.0.0.0/4", "::1/128", "fc00::/7", "fe80::/10", "::/128")]
HEAD_LIMIT = 64 * 1024
CONNECT_TIMEOUT = 20


def is_blocked(addr):
    """True for any address inside the home, this PC, Tailscale, or anything that is not a plain unicast address."""
    try:
        ip = ipaddress.ip_address(addr.split("%")[0])
    except ValueError:
        return True
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if ip.version == 6:
        return True  # a LAN device's (or this PC's) global IPv6 address is in no private range: refuse IPv6
    return not ip.is_global or any(ip in net for net in BLOCKED if net.version == 4)


async def resolve(host, port):
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, family=socket.AF_INET)
    return list(dict.fromkeys(info[4][0] for info in infos))


class Log:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, **entry):
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": round(time.time(), 3), **entry}) + "\n")


def split_host_port(text, default):
    if text.startswith("["):  # [v6]:port
        host, _, rest = text[1:].partition("]")
        return host, int(rest[1:]) if rest.startswith(":") else default
    host, sep, port = text.rpartition(":")
    return (host, int(port)) if sep and port.isdigit() else (text, default)


async def pipe(reader, writer, counter, key):
    try:
        while data := await reader.read(65536):
            counter[key] += len(data)
            writer.write(data)
            await writer.drain()
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        try:
            writer.close()
        except Exception:
            pass


async def refuse(writer, why):
    body = f"blocked by the sandbox proxy: {why}\n".encode()
    writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Type: text/plain\r\nConnection: close\r\n"
                 b"Content-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body)
    await writer.drain()
    writer.close()


async def handle(reader, writer, log):
    try:
        head = await reader.readuntil(b"\r\n\r\n")
    except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError):
        writer.close()
        return
    lines = head.decode("latin-1").split("\r\n")
    try:
        method, target, version = lines[0].split(" ", 2)
    except ValueError:
        await refuse(writer, "bad request")
        return
    if method.upper() == "CONNECT":
        host, port = split_host_port(target, 443)
        rest = b""
    else:
        if not target.lower().startswith("http://"):
            await refuse(writer, "only http:// URLs or CONNECT")
            return
        hostport, _, path = target[7:].partition("/")
        host, port = split_host_port(hostport, 80)
        kept = [ln for ln in lines[1:] if ln and not ln.lower().startswith(("proxy-connection:", "connection:"))]
        rest = "\r\n".join([f"{method} /{path} {version}", *kept, "Connection: close", "", ""]).encode("latin-1")
    try:
        addrs = await resolve(host, port)
    except OSError as exc:
        log.write(method=method, host=host, port=port, addrs=[], allowed=False, error=f"dns: {exc}")
        await refuse(writer, "name not found")
        return
    if not addrs or any(is_blocked(a) for a in addrs):
        log.write(method=method, host=host, port=port, addrs=addrs, allowed=False)
        await refuse(writer, "inside the home network")
        return
    try:
        up_reader, up_writer = await asyncio.wait_for(asyncio.open_connection(addrs[0], port), CONNECT_TIMEOUT)
    except (OSError, asyncio.TimeoutError) as exc:
        log.write(method=method, host=host, port=port, addrs=addrs, allowed=True, error=f"connect: {exc}")
        writer.write(b"HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\n\r\n")
        await writer.drain()
        writer.close()
        return
    counter = {"up": 0, "down": 0}
    if method.upper() == "CONNECT":
        writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
        await writer.drain()
    else:
        up_writer.write(rest)
        await up_writer.drain()
    await asyncio.gather(pipe(reader, up_writer, counter, "up"), pipe(up_reader, writer, counter, "down"))
    log.write(method=method, host=host, port=port, addrs=addrs, allowed=True, bytes_up=counter["up"],
              bytes_down=counter["down"])


async def serve(bind, port, log_path):
    log = Log(log_path)
    return await asyncio.start_server(lambda r, w: handle(r, w, log), bind, port, limit=HEAD_LIMIT)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bind", required=True, help="the host-only adapter's address; never 0.0.0.0")
    ap.add_argument("--port", type=int, default=3128)
    ap.add_argument("--log", required=True)
    a = ap.parse_args(argv)
    if a.bind in ("0.0.0.0", "::"):
        ap.error("bind to the host-only adapter only, not every interface")

    async def run():
        server = await serve(a.bind, a.port, a.log)
        async with server:
            await server.serve_forever()
    asyncio.run(run())


if __name__ == "__main__":
    main()
