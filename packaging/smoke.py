#!/usr/bin/env python3
"""Smoke-test a built onedir: start-up, rule fallback, node-down message, and
(optionally) one model reply.

    python packaging/smoke.py path/to/QBot[.exe] [--model GGUF] [--rpc-port N]
"""
import argparse
import os
import subprocess
import sys


def run(cmd, timeout=600):
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
    print("$", " ".join(cmd), "-> rc", r.returncode)
    print(r.stdout.strip()[:800])
    print(r.stderr.strip()[:800])
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("exe")
    ap.add_argument("--model")
    ap.add_argument("--rpc-port", default="1")
    a = ap.parse_args()
    errors = []
    r = run([a.exe, "--version"])
    if r.returncode or "QBot" not in r.stdout:
        errors.append("--version")
    r = run([a.exe, "--check", "--rpc-port", a.rpc_port])
    if r.returncode or "Hardware:" not in r.stderr:
        errors.append("--check")
    r = run([a.exe, "--rules-only", "-v", "--rpc-port", a.rpc_port, "-p",
             "what is the capital of france"])
    if r.returncode or "Paris" not in r.stdout:
        errors.append("rule fallback")
    r = run([a.exe, "--rules-only", "--rpc-port", "1", "-p", "is my node synced"])
    if "not running" not in r.stdout:
        errors.append("node-down message")
    if a.model:
        r = run([a.exe, "--model", a.model, "-v", "--rpc-port", a.rpc_port, "-p",
                 "Is my node synced? Answer in one sentence."], timeout=900)
        if r.returncode or "[model |" not in r.stderr or "\"name\"" in r.stdout:
            errors.append("model reply")
    print("FAILED: " + ", ".join(errors) if errors else "ALL SMOKE CHECKS PASSED")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
