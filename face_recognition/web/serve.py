"""Static server for the Rekindle web app with the headers the app relies on.

    python web/serve.py                 # http://localhost:8000  (camera works on localhost)
    python web/serve.py --https --host 0.0.0.0   # for a phone on the same Wi-Fi (self-signed cert)

Headers:
  * COOP/COEP: cross-origin isolation, so onnxruntime-web can use WASM threads;
  * Content-Security-Policy: the page may load and connect ONLY to its own origin (no CDN,
    no analytics, no upload endpoint can exist). The privacy test checks this from the outside.
"""
import argparse
import functools
import http.server
import os
import ssl
import subprocess

WEB = os.path.dirname(os.path.abspath(__file__))
CSP = ("default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'; "
       "img-src 'self' blob: data:; media-src 'self' blob: mediastream:; worker-src 'self' blob:; "
       "style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; form-action 'none'; "
       "frame-ancestors 'none'")


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                      ".mjs": "text/javascript", ".js": "text/javascript", ".wasm": "application/wasm",
                      ".onnx": "application/octet-stream", ".tflite": "application/octet-stream"}

    def end_headers(self):
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Permissions-Policy", "camera=(self), microphone=(), geolocation=()")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, fmt, *args):
        if os.environ.get("REKINDLE_SERVER_LOG"):
            super().log_message(fmt, *args)


def self_signed(cert_dir):
    crt, key = os.path.join(cert_dir, "dev.crt"), os.path.join(cert_dir, "dev.key")
    if not os.path.exists(crt):
        os.makedirs(cert_dir, exist_ok=True)
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "30",
                        "-subj", "/CN=rekindle-dev", "-keyout", key, "-out", crt], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return crt, key


def make_server(host="127.0.0.1", port=8000, https=False):
    srv = http.server.ThreadingHTTPServer((host, port), functools.partial(Handler, directory=WEB))
    if https:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(*self_signed(os.path.join(WEB, ".cert")))
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    return srv


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--https", action="store_true")
    a = ap.parse_args()
    srv = make_server(a.host, a.port, a.https)
    print(f"serving {WEB} on {'https' if a.https else 'http'}://{a.host}:{a.port}/")
    srv.serve_forever()


if __name__ == "__main__":
    main()
