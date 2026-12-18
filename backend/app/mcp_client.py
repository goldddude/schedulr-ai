"""Call the scheduling MCP server using the Streamable HTTP protocol."""
import asyncio
import json
import os
import httpx
from fastapi import HTTPException
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


from contextlib import asynccontextmanager


@asynccontextmanager
async def connected_session():
    token = os.getenv('MCP_SERVICE_TOKEN', '')
    if not token:
        raise RuntimeError('MCP_SERVICE_TOKEN is required when MCP_URL is configured')
    async with httpx.AsyncClient(headers={'Authorization': f'Bearer {token}'}, timeout=15) as http:
        async with streamable_http_client(os.environ['MCP_URL'], http_client=http) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session


async def probe_tools():
    async with connected_session() as session:
        catalog = await session.list_tools()
        return [tool.name for tool in catalog.tools]


async def _call(name, arguments):
    async with connected_session() as session:
        result = await session.call_tool(name, arguments)
        if result.isError:
            raise RuntimeError('MCP scheduling operation failed')
        if result.structuredContent is not None:
            return result.structuredContent
        if len(result.content) == 1 and result.content[0].type == 'text':
            return json.loads(result.content[0].text)
        raise RuntimeError('MCP server returned an invalid result')


def call_tool(name, arguments):
    try:
        return asyncio.run(_call(name, arguments))
    except Exception as exc:
        raise HTTPException(502, 'Scheduling service is unavailable or rejected the request') from exc
