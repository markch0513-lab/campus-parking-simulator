"""校園機車停車場智慧查詢網站應用程式入口。"""

from backend.main import create_app

app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True, use_reloader=False)
