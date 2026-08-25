import os
import requests
from fastapi import FastAPI, HTTPException

app = FastAPI(title="Tushare Gateway")

BASE_URL = os.environ.get("TUSHARE_BASE_URL")
API_KEY = os.environ.get("TUSHARE_API_KEY")


@app.get("/")
def home():
    return {
        "status": "ok",
        "service": "tushare-gateway"
    }


@app.get("/daily")
def get_daily(
    ts_code: str,
    start_date: str = None,
    end_date: str = None
):
    if not BASE_URL or not API_KEY:
        raise HTTPException(
            status_code=500,
            detail="API configuration is missing"
        )

    params = {
        "ts_code": ts_code,
        "start_date": start_date,
        "end_date": end_date,
    }

    params = {
        k: v for k, v in params.items()
        if v is not None
    }

    try:
        response = requests.get(
            f"{BASE_URL}/daily",
            params=params,
            headers={"X-API-Key": API_KEY},
            timeout=30,
            verify=False
        )

        response.raise_for_status()
        return response.json()

    except Exception as e:
        raise HTTPException(
            status_code=502,
            detail=str(e)
        )
