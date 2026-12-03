"""Connect one fixed read-only knowledge MCP process to a Xiaozhi access point.

The configured access point initiates MCP requests. No HTTP port is opened and
no arbitrary command, plugin config, calculator or filesystem tool is executed.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import ipaddress
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import urlsplit

from knowledge_mcp import ConfigurationError, MAX_MESSAGE_BYTES, load_settings, runtime_config

SERVER_SCRIPT = Path(__file__).resolve().with_name('knowledge_mcp.py')


class BridgeError(Exception):
    pass


def validate_endpoint(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 8192 or any(ch.isspace() or ord(ch) < 32 for ch in value):
        raise ConfigurationError('请在本机配置有效的知识库 MCP 接入点。')
    try:
        endpoint = urlsplit(value)
        hostname = endpoint.hostname
        port = endpoint.port
        if not hostname or endpoint.username or endpoint.password or endpoint.fragment or endpoint.scheme not in ('ws', 'wss'):
            raise ValueError()
        if port is not None and not 1 <= port <= 65535:
            raise ValueError()
        try:
            loopback = ipaddress.ip_address(hostname).is_loopback
        except ValueError:
            loopback = hostname.lower() == 'localhost'
        if endpoint.scheme == 'ws' and not loopback:
            raise ValueError()
    except (ValueError, UnicodeError):
        raise ConfigurationError('MCP 接入点格式无效；非本机连接必须使用 WSS，且不能包含用户密码或片段。') from None
    return value


def load_connection():
    config = runtime_config()
    endpoint = validate_endpoint(os.environ.get('KNOWLEDGE_MCP_ENDPOINT', config.get('endpoint')))
    return endpoint, load_settings(config)


def canonical_message(value):
    """Reframe a WebSocket JSON object as exactly one stdio JSON line."""
    if isinstance(value, bytes):
        if len(value) > MAX_MESSAGE_BYTES:
            raise BridgeError('Invalid MCP message')
        try:
            value = value.decode('utf-8')
        except UnicodeError:
            raise BridgeError('Invalid MCP message') from None
    if not isinstance(value, str) or len(value.encode('utf-8')) > MAX_MESSAGE_BYTES:
        raise BridgeError('Invalid MCP message')
    try:
        obj = json.loads(value)
    except (ValueError, RecursionError):
        raise BridgeError('Invalid MCP message') from None
    if not isinstance(obj, dict) or obj.get('jsonrpc') != '2.0':
        raise BridgeError('Invalid MCP message')
    encoded = json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    if len(encoded) > MAX_MESSAGE_BYTES-1:
        raise BridgeError('Invalid MCP message')
    return encoded


def child_environment(settings):
    env = os.environ.copy()
    env.pop('KNOWLEDGE_MCP_ENDPOINT', None)
    env['PYTHONIOENCODING'] = 'utf-8'
    env['PYTHONUNBUFFERED'] = '1'
    env['KNOWLEDGE_DB_PATH'] = str(settings.database_path)
    env['KNOWLEDGE_MCP_ALLOWED_SCOPES'] = ','.join(settings.allowed_scopes)
    env['KNOWLEDGE_MCP_DEFAULT_SCOPE'] = settings.default_scope
    return env


async def stop_child(process):
    if process.returncode is not None:
        return
    if process.stdin is not None:
        process.stdin.close()
    try:
        await asyncio.wait_for(process.wait(), timeout=2)
        return
    except asyncio.TimeoutError:
        pass
    with contextlib.suppress(ProcessLookupError):
        process.terminate()
    try:
        await asyncio.wait_for(process.wait(), timeout=3)
    except asyncio.TimeoutError:
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        await process.wait()


async def pipe_session(websocket, process):
    async def upstream_to_child():
        async for message in websocket:
            process.stdin.write(canonical_message(message) + b'\n')
            await process.stdin.drain()
        raise BridgeError('MCP connection ended')

    async def child_to_upstream():
        while True:
            raw = await process.stdout.readline()
            if not raw:
                raise BridgeError('MCP process ended')
            await websocket.send(canonical_message(raw).decode('utf-8'))

    tasks = [asyncio.create_task(upstream_to_child()), asyncio.create_task(child_to_upstream())]
    try:
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def connection_once(endpoint, settings, websocket_connect=None):
    if websocket_connect is None:
        from websockets.asyncio.client import connect as websocket_connect
    # Disable library debug logs; the endpoint URL can contain a bearer secret.
    logging.getLogger('websockets').setLevel(logging.CRITICAL)
    async with websocket_connect(endpoint, proxy=None, open_timeout=15, close_timeout=5,
                                  ping_interval=20, ping_timeout=20, max_size=MAX_MESSAGE_BYTES) as websocket:
        options = {'creationflags': subprocess.CREATE_NO_WINDOW} if sys.platform == 'win32' else {}
        process = await asyncio.create_subprocess_exec(
            sys.executable, str(SERVER_SCRIPT), stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            env=child_environment(settings), limit=MAX_MESSAGE_BYTES+1, **options,
        )
        try:
            print('知识库 MCP 已连接，正在等待语音平台调用。', file=sys.stderr, flush=True)
            await pipe_session(websocket, process)
        finally:
            await stop_child(process)


async def run_connector(endpoint, settings):
    delay = 2
    while True:
        started = time.monotonic()
        try:
            await connection_once(endpoint, settings)
        except asyncio.CancelledError:
            raise
        except Exception:
            # No exception text, endpoint, token, question or source text is logged.
            if time.monotonic()-started >= 30:
                delay = 2
            print(f'知识库 MCP 连接中断，将在 {delay} 秒后重试。', file=sys.stderr, flush=True)
            await asyncio.sleep(delay)
            delay = min(delay*2, 60)


def main(argv=None):
    parser = argparse.ArgumentParser(description='将只读工程知识工具连接到小智 MCP 接入点，不打开公网服务。')
    parser.add_argument('--check', action='store_true', help='仅校验本机配置，不连接语音平台或设备')
    args = parser.parse_args(argv)
    try:
        endpoint, settings = load_connection()
        if args.check:
            print('配置已校验；未连接语音平台或设备。')
            return 0
        try:
            import websockets.asyncio.client
        except ImportError:
            print('缺少接入依赖，请安装此目录的 requirements.txt。', file=sys.stderr)
            return 2
        asyncio.run(run_connector(endpoint, settings))
    except ConfigurationError as exc:
        print(str(exc) or '知识库 MCP 接入配置无效。', file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print('知识库 MCP 接入已停止。', file=sys.stderr)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
