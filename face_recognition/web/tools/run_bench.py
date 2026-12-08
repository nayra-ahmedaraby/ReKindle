"""Run web/bench.html in headless Chrome at several CPU-throttling rates (a phone proxy).

    python web/tools/run_bench.py                  # rates 1, 4, 6; 4 threads and 1 thread
A real phone is better: `python web/serve.py --https --host 0.0.0.0`, then open
https://<this-computer's-LAN-IP>:8000/bench.html on the phone (accept the self-signed certificate).
"""
import argparse
import json
import os
import sys
import threading
import time

WEB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, WEB)
from serve import make_server  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rates", nargs="*", type=float, default=[1, 4, 6])
    ap.add_argument("--threads", nargs="*", type=int, default=[4, 1])
    ap.add_argument("--n", type=int, default=30)
    a = ap.parse_args()
    from playwright.sync_api import sync_playwright

    srv = make_server("127.0.0.1", 8799)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    rows = []
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        for threads in a.threads:
            for rate in a.rates:
                page = b.new_page()
                cdp = page.context.new_cdp_session(page)
                cdp.send("Emulation.setCPUThrottlingRate", {"rate": rate})
                page.goto(f"http://127.0.0.1:8799/bench.html?threads={threads}&n={a.n}")
                t0 = time.time()
                while not page.evaluate("!!(window.__bench && window.__bench.done)"):
                    if time.time() - t0 > 1200:
                        raise SystemExit("timeout")
                    time.sleep(1)
                r = page.evaluate("window.__bench")
                page.close()
                if "error" in r:
                    raise SystemExit(r["error"])
                for clip, st in r["summary"]["runs"].items():
                    rows.append(dict(threads=threads, cpu_slowdown=rate, frames=clip,
                                     load_ms=r["summary"]["model_load_ms"],
                                     **{f"{k}_p50": v["p50"] for k, v in st.items()},
                                     total_p95=st["total"]["p95"]))
                print(json.dumps(rows[-2:]), flush=True)
        b.close()
    srv.shutdown()
    import pandas as pd
    df = pd.DataFrame(rows)
    pd.set_option("display.width", 200)
    print(df[["threads", "cpu_slowdown", "frames", "load_ms", "detect_p50", "embed_p50", "total_p50", "total_p95"]]
          .to_string(index=False))
    print("\nTime to a name ~ 3 frames at the processing rate (3-of-5 vote) + one frame of latency.")


if __name__ == "__main__":
    main()
