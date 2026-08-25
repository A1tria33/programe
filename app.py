import os
import json
import requests
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

app = FastAPI(title="Tushare MCP Gateway")

BASE_URL = os.environ.get("TUSHARE_BASE_URL", "").rstrip("/")
API_KEY = os.environ.get("TUSHARE_API_KEY", "")

# 先开放我们研究股票最有价值的一组接口
ALLOWED_APIS = {
    "daily",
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
    "daily_basic",
}

def call_tushare(api_name: str, params: dict[str, Any]):
    if api_name not in ALLOWED_APIS:
        raise HTTPException(
            status_code=403,
            detail=f"API '{api_name}' is not allowed"
        )

    if not BASE_URL or not API_KEY:
        raise HTTPException(
            status_code=500,
            detail="Tushare upstream configuration missing"
        )

    clean_params = {
        k: v for k, v in params.items()
        if v is not None and v != ""
    }

    try:
        r = requests.get(
            f"{BASE_URL}/{api_name}",
            params=clean_params,
            headers={"X-API-Key": API_KEY},
            timeout=30,
            verify=False,
        )
        r.raise_for_status()
        return r.json()

    except requests.RequestException as e:
        raise HTTPException(
            status_code=502,
            detail=f"Upstream error: {str(e)}"
        )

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
@app.get("/")
def home():
    return {
        "status": "ok",
        "service": "tushare-mcp-gateway",
        "mcp": "/mcp"
    }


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
    return call_tushare(
        api_name,
        {
            "ts_code": ts_code,
            "trade_date": trade_date,
            "start_date": start_date,
            "end_date": end_date,
            "freq": freq,
            "asset": asset,
            "limit": limit,
        },
    )


TOOLS = [
    {
        "name": "tushare_query",
        "description": (
            "Query Chinese stock-market data from Tushare-compatible APIs. "
            "Use for daily bars, minute data, auctions, money flow, "
            "daily basics, limit-up lists and Dragon-Tiger list data."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "api_name": {
                    "type": "string",
                    "enum": sorted(ALLOWED_APIS),
                    "description": "Tushare API name"
                },
                "ts_code": {
                    "type": "string",
                    "description": "Stock code such as 603330.SH"
                },
                "trade_date": {
                    "type": "string",
                    "description": "YYYYMMDD"
                },
                "start_date": {
                    "type": "string",
                    "description": "YYYYMMDD"
                },
                "end_date": {
                    "type": "string",
                    "description": "YYYYMMDD"
                },
                "freq": {
                    "type": "string",
                    "description": "Minute frequency when supported"
                },
                "asset": {
                    "type": "string"
                },
                "limit": {
                    "type": "integer"
                }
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
                        "version": "1.0.0"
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
        arguments = params.get("arguments", {})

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
            data = call_tushare(api_name, arguments)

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
