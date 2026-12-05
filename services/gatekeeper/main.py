from fastapi import FastAPI

from .models import EvaluationRequest, EvaluationResult
from .policy import evaluate_purchase
from .settings import settings

app = FastAPI(
    title="GAIA VeriGuard",
    description="Starter policy evaluator. It does not authorize or submit payments.",
    version="0.1.0",
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "gatekeeper"}


@app.get("/v1/profile")
def profile() -> dict[str, str]:
    return {
        "mandate_backend": settings.mandate_backend,
        "payment_provider": settings.payment_provider,
        "app_env": settings.app_env,
    }


@app.post("/v1/evaluations", response_model=EvaluationResult)
def evaluate(request: EvaluationRequest) -> EvaluationResult:
    return evaluate_purchase(request)
