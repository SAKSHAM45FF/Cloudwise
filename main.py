import math
import os
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI(title="CloudWise API", version="1.0.0")

raw_origins = os.getenv("CORS_ORIGINS", "*")
is_wildcard = raw_origins.strip() == "*"
origins = ["*"] if is_wildcard else [x.strip() for x in raw_origins.split(",") if x.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=not is_wildcard,
    allow_methods=["*"],
    allow_headers=["*"],
)

RATE_CARD = {
    "provider": "ABES Cloud (Simulated)",
    "currency": "INR",
    "compute": {
        "IaaS": {"sku": "ABES-VM-S", "per_hour": 12.0, "capacity_rps": 120},
        "PaaS": {"sku": "ABES-APP-P", "per_hour": 18.0, "capacity_rps": 220},
        "SaaS": {"sku": "ABES-SUITE-S", "per_user_month": 450.0, "capacity_rps": 999999},
    },
    "storage_per_100gb_month": 350.0,
    "egress_per_gb": 4.0,
}

DEMO_EVALUATOR = {
    "email": os.getenv("DEMO_EVAL_EMAIL", "evaluator@abescloud.demo"),
    "password": os.getenv("DEMO_EVAL_PASSWORD", "CloudWise#2026"),
    "role": "evaluator",
    "token": "demo-eval-token-cloudwise",
}


class LoginRequest(BaseModel):
    email: str
    password: str


class AdvisorRequest(BaseModel):
    ops_tolerance: int
    compliance_strict: int
    monthly_users: int
    peak_rps: int
    storage_gb: float = 200.0
    egress_gb_month: float = 500.0
    min_instances: int = 1
    max_instances: int = 8
    cooldown_hours: int = 1


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "cloudwise-api",
        "rate_card": RATE_CARD["provider"],
        "roll_no": os.getenv("ROLL_NO", "YOUR_ROLL_NO"),
        "problem": "CloudWise",
        "commit": os.getenv("GIT_COMMIT", os.getenv("RENDER_GIT_COMMIT", "YOUR_COMMIT_SHA")),
    }


@app.post("/api/auth/login")
def login(req: LoginRequest):
    if req.email == DEMO_EVALUATOR["email"] and req.password == DEMO_EVALUATOR["password"]:
        return {
            "authenticated": True,
            "role": DEMO_EVALUATOR["role"],
            "token": DEMO_EVALUATOR["token"],
        }
    raise HTTPException(status_code=401, detail="Invalid evaluator credentials")


@app.post("/api/evaluate")
def evaluate(req: AdvisorRequest):
    if req.ops_tolerance <= 2 and req.monthly_users <= 2000:
        service_model = "SaaS"
        reason_sm = "Low operational overhead and predictable per-user pricing fit small-to-mid teams."
    elif req.ops_tolerance >= 4:
        service_model = "IaaS"
        reason_sm = "High OS/network control requirement favors dedicated virtual machines."
    else:
        service_model = "PaaS"
        reason_sm = "Balances managed runtime, auto-scaling hooks, and moderate control."

    if req.compliance_strict >= 4 and req.ops_tolerance >= 4:
        deployment_model = "Private Cloud"
    elif req.compliance_strict >= 4:
        deployment_model = "Hybrid Cloud"
    else:
        deployment_model = "Public Cloud"

    hourly_curve = [
        0.25, 0.22, 0.20, 0.20, 0.25, 0.35, 0.55, 0.75,
        0.90, 1.00, 0.95, 0.88, 0.82, 0.92, 0.98, 0.86,
        0.74, 0.80, 0.94, 0.85, 0.65, 0.50, 0.38, 0.30,
    ]

    storage_monthly = (req.storage_gb / 100.0) * RATE_CARD["storage_per_100gb_month"]
    egress_monthly = req.egress_gb_month * RATE_CARD["egress_per_gb"]

    simulations = {}
    for model in ["IaaS", "PaaS"]:
        meta = RATE_CARD["compute"][model]
        cap = meta["capacity_rps"]
        rate = meta["per_hour"]

        instances = []
        active = req.min_instances
        cooldown_left = 0
        compute_monthly = 0.0

        for factor in hourly_curve:
            demand_rps = req.peak_rps * factor
            desired = math.ceil(demand_rps / cap)
            desired = max(req.min_instances, min(req.max_instances, desired))

            if cooldown_left > 0:
                cooldown_left -= 1
            elif desired != active:
                active = desired
                cooldown_left = req.cooldown_hours

            instances.append({"rps": round(demand_rps, 1), "instances": active})
            compute_monthly += active * rate * 30.0

        simulations[model] = {
            "sku": meta["sku"],
            "hourly": instances,
            "compute_monthly": round(compute_monthly, 2),
            "total_monthly": round(compute_monthly + storage_monthly + egress_monthly, 2),
        }

    saas_total = round(
        req.monthly_users * RATE_CARD["compute"]["SaaS"]["per_user_month"]
        + (storage_monthly * 0.25),
        2,
    )

    return {
        "recommended_service_model": service_model,
        "recommended_deployment_model": deployment_model,
        "justification": reason_sm,
        "breakdown": {
            "storage_monthly": round(storage_monthly, 2),
            "egress_monthly": round(egress_monthly, 2),
            "saas_monthly": saas_total,
            "simulations": simulations,
        },
    }
