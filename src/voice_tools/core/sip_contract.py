"""SIP 拨测和中文时序基准共用的离线场景格式与模板。"""

VERSION = "1.0"
MAX_SECONDS = 900


def template(media=None):
    return {"schema_version": VERSION, "target_uri": "sip:test@example.invalid:5060", "account": {"id_uri": "sip:tester@127.0.0.1"},
            "network": {"sip_port": 0, "rtp_port": 4000}, "codec": "PCMA", "connect_timeout_s": 30,
            "max_call_s": MAX_SECONDS if media else 120, "record_early": False,
            "steps": ([{"action": "play_media", "file": media}] if media else [{"action": "wait", "seconds": 1}, {"action": "dtmf", "digits": "1", "duration_ms": 160, "gap_ms": 100}])
            + [{"action": "wait", "seconds": 2}, {"action": "hangup"}]}
