"""python -m translator  -> starts the web UI on http://127.0.0.1:8765"""
import uvicorn

if __name__ == "__main__":
    print("Persian Book Translator: http://127.0.0.1:8765")
    uvicorn.run("translator.web.app:app", host="127.0.0.1", port=8765, log_level="warning")
