"""Local-only WSGI server for a single user's desktop."""
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, make_server


class LocalServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(60)
        return connection, address


def create_server(application, port=5050):
    return make_server("127.0.0.1", port, application, server_class=LocalServer)


def run(application):
    try:
        server = create_server(application)
    except OSError as exc:
        raise SystemExit(f"Cannot open port 5050. Close any other VoltPlan session and retry. {exc}")
    with server:
        print("Open http://127.0.0.1:5050 in your browser. Press Ctrl+C to stop.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("VoltPlan stopped.")
