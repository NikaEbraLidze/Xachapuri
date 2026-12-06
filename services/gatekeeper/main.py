import logging
from datetime import timedelta

from fastapi import FastAPI, HTTPException, Query

from .models import (
    AuditEvent,
    CheckoutResult,
    Decision,
    EvaluationRequest,
    EvaluationResult,
    MandateGrant,
    MandateRecord,
    PurchaseIntent,
    ReviewRequest,
    RevokeRequest,
    ScreeningRequest,
    ScreeningResult,
)
from .payment_client import HttpPaymentClient
from .policy import evaluate_purchase
from .screen import InjectionScreen
from .service import (
    Conflict,
    NotConfigured,
    NotFound,
    PaymentFailed,
    Refused,
    VeriGuard,
)
from .settings import Settings, settings
from .store import Store

logger = logging.getLogger("gatekeeper")


def load_screen(config: Settings) -> InjectionScreen | None:
    """Set up the injection screen. Without a key, screening returns 503 (fail closed)."""
    key = config.gemini_api_key.get_secret_value() if config.gemini_api_key else ""
    if not key:
        logger.warning("GEMINI_API_KEY is not set; /v1/screenings is disabled")
        return None
    return InjectionScreen(
        key,
        model=config.screen_model,
        threshold=config.screen_threshold,
        timeout=config.screen_timeout_seconds,
    )


def build_service(config: Settings) -> VeriGuard:
    secret = config.gaia_authorization_secret
    return VeriGuard(
        Store(config.gaia_database_path),
        payment_provider=config.payment_provider,
        enabled_payment_routes=config.enabled_payment_routes,
        payment_client=HttpPaymentClient(config.payment_service_url),
        payment_clients={
            "flitt": HttpPaymentClient(config.payment_service_url),
            "stripe": HttpPaymentClient(config.payment_service_url),
            "solana_devnet": HttpPaymentClient(config.solana_adapter_url, timeout=90),
        },
        authorization_secret=secret.get_secret_value() if secret else None,
        authorization_ttl=timedelta(seconds=config.authorization_ttl_seconds),
        screen=load_screen(config),
    )


def create_app(service: VeriGuard, config: Settings) -> FastAPI:
    app = FastAPI(
        title="GAIA VeriGuard",
        description=(
            "Bank-managed mandates, deterministic purchase decisions, atomic budget "
            "reservations, human review, and single-use payment authorization."
        ),
        version="0.2.0",
    )

    def call(fn, *args):
        try:
            return fn(*args)
        except NotFound as exc:
            raise HTTPException(404, str(exc)) from exc
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except Refused as exc:
            raise HTTPException(403, {"message": str(exc), "reasons": exc.reasons}) from exc
        except NotConfigured as exc:
            raise HTTPException(503, str(exc)) from exc
        except PaymentFailed as exc:
            status = 502 if exc.uncertain else 402
            raise HTTPException(status, str(exc)) from exc

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "gatekeeper"}

    @app.get("/v1/profile")
    def profile() -> dict[str, object]:
        return {
            "mandate_backend": config.mandate_backend,
            "payment_provider": config.payment_provider,
            "enabled_payment_providers": list(config.enabled_payment_routes),
            "app_env": config.app_env,
            "screen_model": service.screen.model_id if service.screen else "unavailable",
        }

    @app.post("/v1/evaluations", response_model=EvaluationResult)
    def evaluate(request: EvaluationRequest) -> EvaluationResult:
        """Stateless dry run against a supplied mandate. Issues no authority."""
        return evaluate_purchase(request)

    @app.post("/v1/screenings", response_model=ScreeningResult)
    def screen_offers(request: ScreeningRequest) -> ScreeningResult:
        """Screen untrusted merchant text before it reaches the shopping model."""
        return call(service.screen_offers, request)

    @app.post("/v1/mandates", response_model=MandateRecord, status_code=201)
    def put_mandate(grant: MandateGrant) -> MandateRecord:
        return call(service.put_mandate, grant)

    @app.get("/v1/mandates/{mandate_id}", response_model=MandateRecord)
    def get_mandate(mandate_id: str) -> MandateRecord:
        return call(service.get_mandate, mandate_id)

    @app.post("/v1/mandates/{mandate_id}/revoke", response_model=MandateRecord)
    def revoke_mandate(mandate_id: str, request: RevokeRequest | None = None) -> MandateRecord:
        return call(service.revoke_mandate, mandate_id, (request or RevokeRequest()).reason)

    @app.post("/v1/decisions", response_model=Decision)
    def decide(intent: PurchaseIntent) -> Decision:
        return call(service.decide, intent)

    @app.get("/v1/orders/{order_id}", response_model=Decision)
    def get_order(order_id: str) -> Decision:
        return call(service.get_order, order_id)

    @app.post("/v1/orders/{order_id}/review", response_model=Decision)
    def review(order_id: str, request: ReviewRequest) -> Decision:
        return call(service.review, order_id, request)

    @app.post("/v1/orders/{order_id}/checkout", response_model=CheckoutResult)
    def checkout(order_id: str) -> CheckoutResult:
        return call(service.checkout, order_id)

    @app.post("/v1/orders/{order_id}/reconcile", response_model=Decision)
    def reconcile(order_id: str) -> Decision:
        return call(service.reconcile, order_id)

    @app.get("/v1/audit-events", response_model=list[AuditEvent])
    def audit_events(
        order_id: str | None = None,
        mandate_id: str | None = None,
        limit: int = Query(default=200, ge=1, le=1000),
    ) -> list[AuditEvent]:
        return service.audit_events(order_id=order_id, mandate_id=mandate_id, limit=limit)

    return app


app = create_app(build_service(settings), settings)
