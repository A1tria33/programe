import os
import json
import time
import requests
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

app = FastAPI(title="Tushare Gateway")

# =========================
# Environment variables
# =========================

PROMAX_BASE_URL = os.environ.get(
    "TUSHARE_BASE_URL",
    "https://pcd.mobcvb.cn/tushare/pro"
).rstrip("/")

PROMAX_API_KEY = os.environ.get("TUSHARE_API_KEY", "")

RDS_STOCK_BASIC_URL = os.environ.get(
    "RDS_STOCK_BASIC_URL",
    "http://datahubco.com/app-api/openapi/v1/tushare/stock-basic"
)

RDS_API_KEY = os.environ.get("RDS_API_KEY", "")


# =========================
# Allowed ProMax APIs
# =========================

ALLOWED_APIS = {
    "daily",
    "daily_basic",
    "stock_basic",
    "moneyflow",
    "stk_auction_o",
    "stk_auction_c",
    "rt_min",
    "rt_min_daily",
    "limit_list_d",
    "limit_step",
    "top_list",
    "top_inst",
}


# =========================
# Helpers
# =========================

def clean_params(params: dict[str, Any]) -> dict[str, Any]:
    return {
        k: v
        for k, v in params.items()
        if v is not None and v != ""
    }


def call_promax(
    api_name: str,
    params: dict[str, Any],
    timeout: int = 20
):
    if api_name not in ALLOWED_APIS:
        raise HTTPException(
            status_code=403,
            detail=f"API '{api_name}' is not allowed"
        )

    if not PROMAX_API_KEY:
        raise HTTPException(
            status_code=500,
            detail="TUSHARE_API_KEY is missing"
        )

    params = clean_params(params)

    try:
        r = requests.get(
            f"{PROMAX_BASE_URL}/{api_name}",
            params=params,
            headers={
                "X-API-Key": PROMAX_API_KEY
            },
            timeout=timeout,
            verify=False,
        )

        r.raise_for_status()
        return r.json()

    except requests.RequestException as e:
        raise HTTPException(
            status_code=502,
            detail=f"Upstream error: {str(e)}"
        )


def inspect_promax(
    api_name: str,
    params: dict[str, Any],
    timeout: int = 12
):
    """
    Diagnostic version.
    Does not throw HTTPException.
    Returns status, elapsed time, count and error.
    """

    start = time.perf_counter()

    try:
        r = requests.get(
            f"{PROMAX_BASE_URL}/{api_name}",
            params=clean_params(params),
            headers={
                "X-API-Key": PROMAX_API_KEY
            },
            timeout=timeout,
            verify=False,
        )

        elapsed = round(time.perf_counter() - start, 3)

        result = {
            "source": "promax",
            "api": api_name,
            "http_status": r.status_code,
            "elapsed_seconds": elapsed,
        }

        try:
            payload = r.json()
        except Exception:
            result["status"] = "invalid_json"
            result["body_preview"] = r.text[:500]
            return result

        if r.status_code != 200:
            result["status"] = "http_error"
            result["body"] = payload
            return result

        code = payload.get("code")
        count = payload.get("count")

        result["code"] = code
        result["count"] = count
        result["api_name_returned"] = payload.get("api_name")

        if code == 0:
            if count == 0:
                result["status"] = "empty"
            else:
                result["status"] = "ok"
        else:
            result["status"] = "api_error"

        data = payload.get("data", {})

        if isinstance(data, dict):
            fields = data.get("fields", [])
            items = data.get("items", [])

            result["field_count"] = len(fields)
            result["fields"] = fields[:30]

            if items:
                result["first_item"] = items[0]

        return result

    except requests.Timeout:
        elapsed = round(time.perf_counter() - start, 3)

        return {
            "source": "promax",
            "api": api_name,
            "status": "timeout",
            "elapsed_seconds": elapsed,
        }

    except requests.RequestException as e:
        elapsed = round(time.perf_counter() - start, 3)

        return {
            "source": "promax",
            "api": api_name,
            "status": "request_error",
            "elapsed_seconds": elapsed,
            "error": str(e),
        }


def inspect_rds_stock_basic(
    timeout: int = 12
):
    start = time.perf_counter()

    if not RDS_API_KEY:
        return {
            "source": "rds",
            "api": "stock-basic",
            "status": "not_configured",
            "message": "RDS_API_KEY is missing"
        }

    try:
        r = requests.get(
            RDS_STOCK_BASIC_URL,
            headers={
                "X-API-Key": RDS_API_KEY
            },
            params={
                "limit": 3
            },
            timeout=timeout,
        )

        elapsed = round(time.perf_counter() - start, 3)

        result = {
            "source": "rds",
            "api": "stock-basic",
            "http_status": r.status_code,
            "elapsed_seconds": elapsed,
        }

        try:
            payload = r.json()
        except Exception:
            result["status"] = "invalid_json"
            result["body_preview"] = r.text[:500]
            return result

        result["code"] = payload.get("code")
        result["msg"] = payload.get("msg")

        data = payload.get("data", {})

        if isinstance(data, dict):
            items = data.get("items", [])
            result["count"] = len(items)

            if items:
                result["first_item"] = items[0]

        if r.status_code == 200 and payload.get("code") == 0:
            result["status"] = "ok"
        else:
            result["status"] = "error"

        return result

    except requests.Timeout:
        elapsed = round(time.perf_counter() - start, 3)

        return {
            "source": "rds",
            "api": "stock-basic",
            "status": "timeout",
            "elapsed_seconds": elapsed,
        }

    except requests.RequestException as e:
        elapsed = round(time.perf_counter() - start, 3)

        return {
            "source": "rds",
            "api": "stock-basic",
            "status": "request_error",
            "elapsed_seconds": elapsed,
            "error": str(e),
        }


# =========================
# Basic routes
# =========================

@app.get("/")
def home():
    return {
        "status": "ok",
        "service": "tushare-gateway",
        "routes": {
            "query": "/query/{api_name}",
            "diagnose": "/diagnose",
            "mcp": "/mcp",
            "routes": "/routes",
        }
    }


@app.get("/routes")
def routes():
    return [
        {
            "path": route.path,
            "name": route.name,
            "methods": list(route.methods or [])
        }
        for route in app.routes
    ]


# =========================
# Generic ProMax query
# =========================

@app.get("/query/{api_name}")
def query_api(
    api_name: str,
    ts_code: str | None = None,
    trade_date: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    freq: str | None = None,
    asset: str | None = None,
    limit: int | None = None,
):
    return call_promax(
        api_name,
        {
            "ts_code": ts_code,
            "trade_date": trade_date,
            "start_date": start_date,
            "end_date": end_date,
            "freq": freq,
            "asset": asset,
            "limit": limit,
        }
    )


# =========================
# One-click diagnostics
# =========================

@app.get("/diagnose")
def diagnose(
    ts_code: str = "603330.SH",
    trade_date: str = "20260825",
):
    """
    Test the main interfaces we care about in one request.
    """

    promax_tests = [
        (
            "daily",
            {
                "ts_code": ts_code,
                "start_date": trade_date,
                "end_date": trade_date,
            }
        ),
        (
            "daily_basic",
            {
                "ts_code": ts_code,
                "trade_date": trade_date,
            }
        ),
        (
            "moneyflow",
            {
                "ts_code": ts_code,
                "trade_date": trade_date,
            }
        ),
        (
            "stk_auction_o",
            {
                "ts_code": ts_code,
                "trade_date": trade_date,
            }
        ),
        (
            "stk_auction_c",
            {
                "ts_code": ts_code,
                "trade_date": trade_date,
            }
        ),
        (
            "rt_min_daily",
            {
                "ts_code": ts_code,
            }
        ),
        (
            "rt_min",
            {
                "ts_code": ts_code,
                "freq": "1MIN",
            }
        ),
        (
            "top_list",
            {
                "trade_date": trade_date,
            }
        ),
        (
            "top_inst",
            {
                "trade_date": trade_date,
            }
        ),
        (
            "limit_list_d",
            {
                "trade_date": trade_date,
            }
        ),
        (
            "limit_step",
            {
                "trade_date": trade_date,
            }
        ),
        (
            "stock_basic",
            {
                "ts_code": ts_code,
            }
        ),
    ]

    results = []

    for api_name, params in promax_tests:
        result = inspect_promax(
            api_name,
            params,
            timeout=12
        )
        results.append(result)

    rds_result = inspect_rds_stock_basic(
        timeout=12
    )

    results.append(rds_result)

    summary = {
        "ok": 0,
        "empty": 0,
        "timeout": 0,
        "error": 0,
        "not_configured": 0,
    }

    for item in results:
        status = item.get("status")

        if status == "ok":
            summary["ok"] += 1
        elif status == "empty":
            summary["empty"] += 1
        elif status == "timeout":
            summary["timeout"] += 1
        elif status == "not_configured":
            summary["not_configured"] += 1
        else:
            summary["error"] += 1

    return {
        "tested_stock": ts_code,
        "trade_date": trade_date,
        "summary": summary,
        "results": results,
    }


# =========================
# MCP
# =========================

TOOLS = [
    {
        "name": "tushare_query",
        "description": (
            "Query Chinese A-share market data through "
            "a Tushare-compatible gateway."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "api_name": {
                    "type": "string",
                    "enum": sorted(ALLOWED_APIS)
                },
                "ts_code": {
                    "type": "string"
                },
                "trade_date": {
                    "type": "string"
                },
                "start_date": {
                    "type": "string"
                },
                "end_date": {
                    "type": "string"
                },
                "freq": {
                    "type": "string"
                },
                "asset": {
                    "type": "string"
                },
                "limit": {
                    "type": "integer"
                },
            },
            "required": ["api_name"]
        }
    }
]


def rpc_result(rpc_id, result):
    return {
        "jsonrpc": "2.0",
        "id": rpc_id,
        "result": result
    }


@app.post("/mcp")
async def mcp(request: Request):
    body = await request.json()

    method = body.get("method")
    rpc_id = body.get("id")
    params = body.get("params", {})

    if method == "initialize":
        return JSONResponse(
            rpc_result(
                rpc_id,
                {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {
                        "tools": {}
                    },
                    "serverInfo": {
                        "name": "tushare-market-data",
                        "version": "1.1.0"
                    }
                }
            )
        )

    if method == "notifications/initialized":
        return JSONResponse(content={})

    if method == "tools/list":
        return JSONResponse(
            rpc_result(
                rpc_id,
                {
                    "tools": TOOLS
                }
            )
        )

    if method == "tools/call":
        tool_name = params.get("name")
        arguments = params.get("arguments", {}).copy()

        if tool_name != "tushare_query":
            return JSONResponse(
                {
                    "jsonrpc": "2.0",
                    "id": rpc_id,
                    "error": {
                        "code": -32601,
                        "message": "Unknown tool"
                    }
                }
            )

        api_name = arguments.pop("api_name", None)

        if not api_name:
            return JSONResponse(
                {
                    "jsonrpc": "2.0",
                    "id": rpc_id,
                    "error": {
                        "code": -32602,
                        "message": "api_name is required"
                    }
                }
            )

        try:
            data = call_promax(
                api_name,
                arguments
            )

            return JSONResponse(
                rpc_result(
                    rpc_id,
                    {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(
                                    data,
                                    ensure_ascii=False
                                )
                            }
                        ]
                    }
                )
            )

        except HTTPException as e:
            return JSONResponse(
                {
                    "jsonrpc": "2.0",
                    "id": rpc_id,
                    "error": {
                        "code": -32000,
                        "message": str(e.detail)
                    }
                }
            )

    return JSONResponse(
        {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "error": {
                "code": -32601,
                "message": f"Unsupported method: {method}"
            }
        }
    )
