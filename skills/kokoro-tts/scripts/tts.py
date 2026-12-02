#!/usr/bin/env python3
"""Kokoro TTS client (stdlib only).

Subcommands:
  init                      Create .env.tts (empty TTS_HOST / TTS_KEY) if missing.
  voices                    List available voices as JSON.
  speak [--voice ID] [--speed N] [--out PATH] (--text T | --file F | stdin)
                            Convert text to a WAV file and print a JSON result.

.env.tts is looked up in the current working directory (override: --env PATH).
Every subcommand prints exactly one JSON object on stdout; exit code 0 = ok.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_VOICE = "mai_linh"
ENV_TEMPLATE = "TTS_HOST=\nTTS_KEY=\n"
MIN_CHARS, MAX_CHARS = 3, 30000


def out(obj: dict, code: int = 0) -> None:
    print(json.dumps(obj, ensure_ascii=False))
    sys.exit(code)


def fail(status: str, message: str, code: int = 1, **extra) -> None:
    out({"status": status, "message": message, **extra}, code)


def parse_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        values[k.strip()] = v
    return values


def load_config(env_path: Path) -> tuple[str, str]:
    if not env_path.exists():
        env_path.write_text(ENV_TEMPLATE, encoding="utf-8")
        fail(
            "needs_config",
            f"Created {env_path} with empty TTS_HOST and TTS_KEY. "
            "Ask the user to fill them in, then retry.",
            env_file=str(env_path),
        )
    cfg = parse_env(env_path)
    host, key = cfg.get("TTS_HOST", "").rstrip("/"), cfg.get("TTS_KEY", "")
    missing = [n for n, v in (("TTS_HOST", host), ("TTS_KEY", key)) if not v]
    if missing:
        fail(
            "needs_config",
            f"{', '.join(missing)} empty in {env_path}. Ask the user to fill them in, then retry.",
            env_file=str(env_path),
        )
    if not host.startswith(("http://", "https://")):
        fail("needs_config", f"TTS_HOST must start with http:// or https:// (got {host!r}).", env_file=str(env_path))
    return host, key


def request(method: str, url: str, key: str | None, body: bytes | None = None, headers: dict | None = None, timeout: int = 60):
    # `api-key` (hyphen) works both locally and through the public nginx gateway,
    # which drops underscore headers.
    # key=None for the audio link: it is public and on another host, so never send the key there.
    h = {"User-Agent": "kokoro-tts-skill/1.0", **({"api-key": key} if key else {}), **(headers or {})}
    req = urllib.request.Request(url, data=body, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        fail("network_error", f"Cannot reach {url}: {getattr(e, 'reason', e)}")


def api_error(status: int, raw: bytes, what: str) -> None:
    try:
        msg = json.loads(raw.decode("utf-8")).get("message", "")
    except Exception:
        msg = raw[:200].decode("utf-8", "replace")
    hint = " Check TTS_KEY in .env.tts." if status == 401 else ""
    fail("api_error", f"{what} failed: HTTP {status} {msg.rstrip('.')}.{hint}", http_status=status)


def cmd_init(args) -> None:
    p = Path(args.env)
    if p.exists():
        out({"status": "ok", "message": f"{p} already exists.", "env_file": str(p)})
    p.write_text(ENV_TEMPLATE, encoding="utf-8")
    out({"status": "needs_config", "message": f"Created {p}. Ask the user to fill in TTS_HOST and TTS_KEY.", "env_file": str(p)})


def cmd_voices(args) -> None:
    host, key = load_config(Path(args.env))
    status, raw = request("GET", f"{host}/hmi/tts/v5/voices", key)
    if status == 404:
        fail("api_error", "Server has no /hmi/tts/v5/voices endpoint yet (needs a newer kokoro deploy).", http_status=404)
    if status != 200:
        api_error(status, raw, "Listing voices")
    data = json.loads(raw.decode("utf-8"))
    out({"status": "ok", "default_voice": data.get("default_voice"), "voices": data.get("voices", [])})


def read_text(args) -> str:
    if args.text is not None:
        return args.text
    if args.file:
        return Path(args.file).read_text(encoding="utf-8")
    if not sys.stdin.isatty():
        return sys.stdin.read()
    fail("bad_input", "No text given. Use --text, --file, or pipe text on stdin.")


def cmd_speak(args) -> None:
    host, key = load_config(Path(args.env))
    text = read_text(args)
    n = len(text)  # server counts Unicode code points on the raw body
    if n < MIN_CHARS or n > MAX_CHARS:
        fail("bad_input", f"Text has {n} characters; the server accepts {MIN_CHARS}-{MAX_CHARS}. "
                          "Split longer text into several requests.", characters=n)
    if args.speed not in range(-3, 4):
        fail("bad_input", "--speed must be an integer from -3 to 3.")

    status, raw = request(
        "POST", f"{host}/hmi/tts/v5", key, body=text.encode("utf-8"),
        headers={"voice": args.voice, "speed": str(args.speed), "Content-Type": "text/plain; charset=utf-8"},
    )
    if status != 200:
        api_error(status, raw, "TTS request")
    resp = json.loads(raw.decode("utf-8"))
    async_url, rid = resp.get("async"), resp.get("request_id", "audio")
    if resp.get("error") != 0 or not async_url:
        fail("api_error", f"TTS request rejected: {resp.get('message')}")

    # The WAV is rendered asynchronously: poll the async link until it exists.
    deadline = time.time() + args.timeout
    wav = None
    while time.time() < deadline:
        s, body = request("GET", async_url, None, timeout=60)
        if s == 200 and len(body) > 44:
            wav = body
            break
        if s not in (404, 200, 202):
            fail("api_error", f"Fetching audio failed: HTTP {s}", http_status=s, async_url=async_url)
        time.sleep(2)
    if wav is None:
        fail("timeout", f"Audio not ready after {args.timeout}s. It may still finish; retry downloading later.",
             async_url=async_url, request_id=rid)

    dest = Path(args.out) if args.out else Path("tts-output") / f"{rid}.wav"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(wav)
    out({"status": "ok", "file": str(dest.resolve()), "voice": args.voice, "speed": args.speed,
         "characters": n, "bytes": len(wav), "request_id": rid, "async_url": async_url})


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env", default=os.path.join(os.getcwd(), ".env.tts"), help="path to .env.tts (default: ./.env.tts)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    sub.add_parser("voices")
    sp = sub.add_parser("speak")
    sp.add_argument("--voice", default=DEFAULT_VOICE, help=f"voice id (default {DEFAULT_VOICE})")
    sp.add_argument("--speed", type=int, default=0, help="-3 (slowest) .. 3 (fastest), default 0")
    sp.add_argument("--out", help="output .wav path (default ./tts-output/<request_id>.wav)")
    sp.add_argument("--timeout", type=int, default=300, help="seconds to wait for audio (default 300)")
    g = sp.add_mutually_exclusive_group()
    g.add_argument("--text")
    g.add_argument("--file")
    args = ap.parse_args()
    {"init": cmd_init, "voices": cmd_voices, "speak": cmd_speak}[args.cmd](args)


if __name__ == "__main__":
    main()
