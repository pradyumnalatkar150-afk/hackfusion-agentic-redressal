from fastapi import FastAPI

app = FastAPI(
    title="Hackfusion Agentic Redressal API",
    version="0.1.0",
    description="Backend API for agentic grievance redressal.",
)


@app.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    return {"status": "ok"}
