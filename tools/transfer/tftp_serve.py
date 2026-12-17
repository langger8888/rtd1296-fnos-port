#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TFTP 服务器：给 u-boot 提供内核和 DTB 下载"""
import tftpy
import os
import sys

LISTEN_IP = "0.0.0.0"
PORT = 69
SAVE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tftp_root")

def main():
    os.makedirs(SAVE_DIR, exist_ok=True)
    print(f"[TFTP Server] listening on {LISTEN_IP}:{PORT}", flush=True)
    print(f"[TFTP Server] serving files from: {SAVE_DIR}", flush=True)
    for f in os.listdir(SAVE_DIR):
        print(f"  - {f} ({os.path.getsize(os.path.join(SAVE_DIR, f))} bytes)", flush=True)
    print("[TFTP Server] press Ctrl+C to stop", flush=True)
    server = tftpy.TftpServer(SAVE_DIR)
    try:
        server.listen(LISTEN_IP, PORT)
    except KeyboardInterrupt:
        print("\n[TFTP Server] stopped.", flush=True)
        sys.exit(0)

if __name__ == "__main__":
    main()
