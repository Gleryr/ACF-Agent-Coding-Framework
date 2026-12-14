"""为独立验收生成本地证据包。"""
import hashlib
import json
from pathlib import Path

from .design import unique_keys
from .workflow import Blocked, digest


_OPTIONAL_EVIDENCE = ("build.log", "ctest.log", "tests.xml", "acceptance.md")

_REVIEW_GUIDE = """# Independent review guide

Approved digest: `{approved}`

1. Verify the manifest hashes against the received files and the digest against the external approval record.
2. Review frozen.json and candidate.diff independently. Check scope, lifecycle, failure paths and redundant guards. Request any missing source or test context.
3. Check each acceptance criterion against the build log, test log and JUnit assertions. Mark missing evidence explicitly.
4. Only then compare your findings with the automated verdict. Record evidence and outstanding risks for each criterion.

This package may include local paths or confidential data. Inspect and redact a separate copy before sharing. External transmission requires authorization.
"""


def _evidence_bytes(path: Path) -> bytes:
    if path.is_symlink():
        raise Blocked(f"验收证据不能使用文件链接 {path.name}")
    return path.read_bytes()


def export_handoff(frozen: Path, approved: str, evidence: Path, diff: Path, output: Path) -> str:
    files = {"frozen.json": frozen.read_bytes()}
    snapshot = json.loads(files["frozen.json"].decode("utf-8"), object_pairs_hook=unique_keys)
    if not isinstance(snapshot, dict) or snapshot.pop("sha256", None) != approved or digest(snapshot) != approved:
        raise Blocked("冻结记录与批准摘要不一致")

    report_name = "evidence/evidence.json"
    files[report_name] = _evidence_bytes(evidence / "evidence.json")
    report = json.loads(files[report_name].decode("utf-8"), object_pairs_hook=unique_keys)
    if not isinstance(report, dict) or report.get("approved_sha256") != approved:
        raise Blocked("验证证据与批准摘要不一致")

    files["candidate.diff"] = diff.read_bytes()
    for name in _OPTIONAL_EVIDENCE:
        path = evidence / name
        try:
            files[f"evidence/{name}"] = _evidence_bytes(path)
        except FileNotFoundError:
            # 构建或测试中断时只交接已有证据。
            continue

    guide = "review-guide.md"
    files[guide] = _REVIEW_GUIDE.format(approved=approved).encode("utf-8")
    manifest = dict(approved_sha256=approved,
                    files={name: hashlib.sha256(data).hexdigest() for name, data in files.items()})
    files["manifest.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")

    output.mkdir(parents=True)
    (output / "evidence").mkdir()
    for name, data in files.items():
        with (output / name).open("xb") as stream:
            stream.write(data)
    return str(output / guide)
