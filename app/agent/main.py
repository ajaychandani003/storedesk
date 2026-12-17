from app.runtime import app

if __name__ == "__main__":
    print("[StoreDesk] Starting AgentCore Runtime...", flush=True)
    try:
        app.run(
            host="0.0.0.0",
            port=8080,
            log_level="info",
            access_log=True,
        )
    except Exception as exc:
        print(f"[ERROR] AgentCore Runtime failed: {exc}", flush=True)
        raise
