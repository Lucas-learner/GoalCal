"""Connect cloudflared's HTTP/2 edge sockets through a local CONNECT proxy."""
from contextlib import ExitStack, contextmanager
from http.client import HTTPResponse
import logging
from select import select
import socket
from socketserver import BaseRequestHandler, ThreadingTCPServer
import threading


EDGE_HOSTS = ('region1.v2.argotunnel.com', 'region2.v2.argotunnel.com') * 2
LOCALHOST = '127.0.0.1'


class EdgeRelay(ThreadingTCPServer):
    daemon_threads = True

    def __init__(self, proxy_port, edge_host):
        self.proxy_port = proxy_port
        self.edge = f'{edge_host}:7844'
        super().__init__((LOCALHOST, 0), EdgeConnection)


class EdgeConnection(BaseRequestHandler):
    def handle(self):
        try:
            with socket.create_connection((LOCALHOST, self.server.proxy_port), timeout=10) as upstream:
                edge = self.server.edge
                upstream.sendall(f'CONNECT {edge} HTTP/1.1\r\nHost: {edge}\r\n\r\n'.encode('ascii'))
                with HTTPResponse(upstream, method='CONNECT') as response:
                    response.begin()
                    if response.status != 200:
                        logging.getLogger('goalcal.maintenance').warning(
                            'tunnel_edge_proxy_connect_failed status=%s', response.status)
                        return
                self.request.settimeout(10)
                peers = {self.request: upstream, upstream: self.request}
                while peers:
                    readable, _, _ = select(list(peers), [], [])
                    for source in readable:
                        data = source.recv(65536)
                        if data:
                            peers[source].sendall(data)
                        else:
                            peers.pop(source).shutdown(socket.SHUT_WR)
        except (OSError, EOFError):
            # cloudflared retries the connection when either socket closes.
            return


@contextmanager
def edge_proxy_arguments(proxy_port):
    with ExitStack() as stack:
        arguments = ['--protocol', 'http2']
        for host in EDGE_HOSTS:
            relay = stack.enter_context(EdgeRelay(proxy_port, host))
            thread = threading.Thread(target=relay.serve_forever, daemon=True)
            thread.start()
            stack.callback(relay.shutdown)
            _, port = relay.server_address
            arguments.extend(['--edge', f'{LOCALHOST}:{port}'])
        yield arguments
