"""复核工作台、报告导出与复核导入共用的字段和标签。"""

LABELS = {
    "NO_OUTPUT_CANDIDATE": "无输出候选", "LATE_OUTPUT_CANDIDATE": "延迟输出候选",
    "OUTPUT_NEEDS_REVIEW": "有活动，需试听", "CENSORED": "观察时长不足",
    "EXCLUDED": "不计入应答", "INSUFFICIENT_EVIDENCE": "证据不足",
    "NO_OPPORTUNITIES": "无应答机会", "ERROR": "处理失败",
}
EVIDENCE = {"event_aligned": "已对齐会话事件", "acoustic_only": "仅声学证据"}
REASONS = {
    "outside_response_window": "处于排除阶段或无需回复",
    "duplicate_channels": "双声道相同，无法确认双方角色",
    "activity_after_deadline": "超时后才出现系统轨活动，需确认是否为有效回答",
    "activity_is_not_semantic_response": "检测到活动，请试听排除噪声、提示音和无关语音",
    "no_detected_output_before_deadline": "应答窗口达到阈值，未检测到系统轨活动",
    "observation_shorter_than_timeout": "挂机、打断或窗口结束发生在超时之前",
}
REVIEW_FIELDS = ["sample_id", "audio_sha256", "opportunity_id", "at_s", "observed_until_s",
                 "status", "decision", "reviewer", "reviewed_at", "notes"]
EXTRA_REVIEW_FIELDS = ["first_audible_s", "expected_response", "deadline_s", "policy_id", "scenario", "line_id", "group_id", "split"]
