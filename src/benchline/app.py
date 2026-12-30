from fastapi import FastAPI

app = FastAPI(title="Benchline")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
