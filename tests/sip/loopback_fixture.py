"""Opt in with VOICE_TOOLS_SIP_LOOPBACK=1. All sockets and calls use 127.0.0.1."""
import json
import os
import random
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from voice_tools.core.files import write_json
from voice_tools.tools.sip.scenario import template
from tests.sip.fixtures import tone


class LoopbackFixture:
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def call(self, mode="answer", early=False, steps=None, interrupt=False, interrupt_signal=signal.SIGINT, audio_seconds=.4, assertions=None, benchmark=None):
        peer_dir = self.root / "peer"
        log = (self.root / "peer.log").open("w"); self.addCleanup(log.close)
        peer = subprocess.Popen([sys.executable, "-m", "tests.sip.loopback_peer", "--out", str(peer_dir), "--mode", mode, "--duration", "8"], stdout=log, stderr=log)
        def cleanup():
            if peer.poll() is None: peer.terminate(); peer.wait(timeout=5)
        self.addCleanup(cleanup)
        until = time.monotonic() + 4
        while not (peer_dir / "ready.json").exists() and time.monotonic() < until and peer.poll() is None:
            time.sleep(.02)
        self.assertTrue((peer_dir / "ready.json").exists(), (self.root / "peer.log").read_text())
        info = json.loads((peer_dir / "ready.json").read_text())
        spec = template(); spec["target_uri"] = f"sip:peer@127.0.0.1:{info['sip_port']}"
        if benchmark is not None:
            spec.update(schema_version="1.1", benchmark=benchmark)
        for attempt in range(100):
            free_port = random.randrange(20000, 45000, 2)
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as a, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as b:
                try:
                    a.bind(("127.0.0.1", free_port)); b.bind(("127.0.0.1", free_port + 1))
                    break
                except OSError:
                    continue
        else:
            self.fail("no free localhost RTP pair")
        spec["network"] = {"bind_address": "127.0.0.1", "sip_port": 0, "rtp_port": free_port}
        spec["connect_timeout_s"] = 2; spec["max_call_s"] = 5; spec["record_early"] = early
        spec["steps"] = steps or [{"action": "play", "file": "audio.wav"}, {"action": "dtmf", "digits": "1#"},
                                  {"action": "dtmf", "digits": "2", "method": "sip_info"}, {"action": "wait", "seconds": .2}, {"action": "hangup"}]
        if assertions is not None: spec["assertions"] = assertions
        env = dict(os.environ)
        if mode in ("auth", "register_auth"):
            spec["account"]["auth"] = {"username": "tester", "realm": "local-test", "password_env": "VOICE_TOOLS_TEST_SECRET"}
            env["VOICE_TOOLS_TEST_SECRET"] = "fixture-secret"
        if mode in ("register", "register_auth"):
            spec["account"]["registrar_uri"] = f"sip:127.0.0.1:{info['sip_port']}"
        tone(self.root / "audio.wav", audio_seconds); write_json(self.root / "scenario.json", spec)
        command = [sys.executable, "-m", "voice_tools", "--json", "sip", "run", str(self.root / "scenario.json"), "--out", str(self.root / "run")]
        if interrupt:
            child = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
            try:
                deadline = time.monotonic() + 5
                events = self.root / "run/events.jsonl"
                while child.poll() is None and time.monotonic() < deadline:
                    if events.exists() and '"strategy_start"' in events.read_text(): break
                    time.sleep(.02)
                child.send_signal(interrupt_signal)
                stdout, stderr = child.communicate(timeout=15)
                proc = subprocess.CompletedProcess(command, child.returncode, stdout, stderr)
            finally:
                if child.poll() is None: child.kill(); child.wait()
        else:
            proc = subprocess.run(command, capture_output=True, text=True, env=env, timeout=20)
        envelope = json.loads(proc.stdout)
        self.assertNotIn("fixture-secret", proc.stdout)
        self.assertTrue((self.root / "run/result.json").exists(), proc.stdout + proc.stderr)
        result = json.loads((self.root / "run/result.json").read_text())
        peer.wait(timeout=10)
        report = json.loads((peer_dir / "report.json").read_text())
        return proc, result, report
