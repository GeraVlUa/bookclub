from fastapi import FastAPI

app = FastAPI(title="bookclub")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
