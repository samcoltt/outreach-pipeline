"""python -m app: start the dashboard server and open it in a desktop window (browser as fallback)."""
import sys
import threading
import time
import webbrowser

import uvicorn

from app.web import app

HOST, PORT = "127.0.0.1", 8765
URL = f"http://{HOST}:{PORT}"


def main():
    server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=PORT, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        if not thread.is_alive():
            sys.exit(f"Couldn't start on port {PORT}. Is the app already open?")
        time.sleep(0.05)

    try:
        import webview
        webview.create_window("Outreach", URL, width=1440, height=900, background_color="#131722")
        webview.start()
    except Exception as e:
        print(f"Desktop window failed ({e}). Opening {URL} in your browser. Press Ctrl+C to quit.")
        webbrowser.open(URL)
        while thread.is_alive():
            thread.join(0.5)


if __name__ == "__main__":
    main()
