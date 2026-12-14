from dataclasses import dataclass
from hashlib import md5

from ..crawlers.elsevier import status_label
from ..i18n import EN

PROGRESS_FIELDS = {
    "status_title": "稿件状态",
    "current_stage": "当前阶段",
    "step_description": "官方进度说明",
    "reviewers_invited": "邀请审稿人数",
    "reviewers_accepted": "接受审稿人数",
    "reports_received": "收到审稿报告数",
}
METADATA_FIELDS = ("title", "journal_title", "journal_id", "version", "detail_url")


def fingerprint(text, date):
    return md5(f"{text}::{date}".encode(), usedforsecurity=False).hexdigest()


@dataclass
class Difference:
    baseline: bool
    values: dict
    changes: list
    histories: list
    event_count_increase: int

    @property
    def progress_changed(self):
        return not self.baseline and bool(self.changes or self.histories or self.event_count_increase)

    @property
    def summary(self):
        return self.render("zh-CN")

    def render(self, language):
        if language == "en":
            if self.baseline:
                return "Initial snapshot saved."
            parts = [f"{EN[label]}: {before or '—'} → {after}" for label, before, after in self.changes]
            parts.extend(f"New event: {text} ({date})" if date else f"New event: {text}"
                         for _, text, date in self.histories)
            if self.event_count_increase and not self.histories:
                parts.append(f"New timeline events: {self.event_count_increase}")
            return "; ".join(parts) or ("Submission information updated." if self.values else "No status changes.")
        if self.baseline:
            return "同步成功，建立基线快照"
        parts = [f"{label}：{before or '—'} → {after}" for label, before, after in self.changes]
        parts.extend(f"新增时间线：{text}（{date}）" if date else f"新增时间线：{text}"
                     for _, text, date in self.histories)
        if self.event_count_increase and not self.histories:
            parts.append(f"时间线事件新增 {self.event_count_increase} 条")
        return "；".join(parts) or ("稿件信息已更新" if self.values else "状态无变化")


def compare(submission, snapshot, known_fingerprints):
    values = {}
    changes = []
    for field in (*PROGRESS_FIELDS, *METADATA_FIELDS):
        value = snapshot.get(field)
        old = getattr(submission, field)
        if value not in (None, "") and value != old:
            values[field] = value
            before = status_label(old) if submission.platform == "elsevier" and field == "status_title" else old
            if field in PROGRESS_FIELDS and before != value:
                changes.append((PROGRESS_FIELDS[field], before, value))
    count = snapshot.get("events_count")
    increase = 0
    if submission.platform == "elsevier" and count is not None and count != submission.last_events_count:
        increase = max(0, count - submission.last_events_count)
        values["last_events_count"] = count
    histories = []
    seen = set(known_fingerprints)
    for text, date in snapshot.get("histories", []):
        key = fingerprint(text, date)
        if key not in seen:
            histories.append((key, text, date))
            seen.add(key)
    return Difference(submission.raw_snapshot_json is None, values, changes, histories, increase)
