from typing import Literal

from lib.contracts import (
    contract_columns,
    contract_primary_key,
    enum,
    fixture_valid,
    logical_type,
    migration_matches,
    valid_contract,
    version,
)
from lib.types import Approval, Change, CiResult, Contract, Migration, Ownership


def classify_changes(base: Contract, proposed: Contract) -> list[Change]:
    """Nhận hợp đồng ODCS base và candidate đã đọc.
    Trả danh sách Change có trường, dạng thay đổi và mức tương thích.
    """
    old, new = contract_columns(base), contract_columns(proposed)
    changes: list[Change] = []

    for field in sorted(old.keys() - new.keys()):
        changes.append(Change(field, "REMOVE", "BREAKING", old[field]))

    for field in sorted(new.keys() - old.keys()):
        classification = "BREAKING" if new[field].get("required") else "COMPATIBLE"
        changes.append(Change(field, "ADD", classification, after=new[field]))

    for field in sorted(old.keys() & new.keys()):
        o, n = old[field], new[field]

        # 1. Kiểu dữ liệu
        old_type, new_type = logical_type(o), logical_type(n)
        if old_type != new_type:
            cls = "COMPATIBLE" if (old_type == "int" and new_type == "bigint") else "BREAKING"
            changes.append(Change(field, "TYPE", cls, old_type, new_type))

        # 2. Thuộc tính required
        old_req, new_req = bool(o.get("required")), bool(n.get("required"))
        if old_req != new_req:
            cls = "BREAKING" if new_req else "COMPATIBLE"
            changes.append(Change(field, "REQUIRED", cls, old_req, new_req))

        # 3. Miền giá trị Enum
        old_enum, new_enum = enum(o), enum(n)
        old_set = set(old_enum) if old_enum is not None else None
        new_set = set(new_enum) if new_enum is not None else None
        if old_set != new_set:
            if new_set is None:
                cls = "COMPATIBLE"
            elif old_set is None:
                cls = "BREAKING"
            else:
                cls = "COMPATIBLE" if old_set.issubset(new_set) else "BREAKING"
            changes.append(Change(field, "ENUM", cls, old_enum, new_enum))

        # 4. Mô tả
        old_desc, new_desc = o.get("description"), n.get("description")
        if old_desc != new_desc:
            changes.append(Change(field, "DESCRIPTION", "COMPATIBLE", old_desc, new_desc))

        # 5. Nhãn classification
        old_cls, new_cls = o.get("classification"), n.get("classification")
        if old_cls != new_cls:
            changes.append(Change(field, "CLASSIFICATION", "COMPATIBLE", old_cls, new_cls))

    # 6. Khóa chính
    old_pk, new_pk = contract_primary_key(base), contract_primary_key(proposed)
    if old_pk != new_pk:
        changes.append(Change("primary_key", "PRIMARY_KEY", "BREAKING", old_pk, new_pk))

    return changes


def required_bump(changes: list[Change]) -> Literal["major", "minor", "patch"]:
    """Nhận danh sách Change từ phép so hợp đồng.
    Trả major, minor hoặc patch tối thiểu theo thay đổi nghiêm trọng nhất.
    """
    if any(c.classification == "BREAKING" for c in changes):
        return "major"
    if any(c.kind != "DESCRIPTION" for c in changes):
        return "minor"
    return "patch"


def contract_gate(
    base: Contract,
    proposed: Contract,
    migration: Migration | None,
    trusted_approvals: list[Approval],
    ownership: Ownership,
    rows: list[dict[str, object]],
) -> CiResult:
    """Kiểm hình dạng, phiên bản, phê duyệt, migration và fixture theo đúng thứ tự."""
    if (
        not valid_contract(base)
        or not valid_contract(proposed)
        or base.document["id"] != proposed.document["id"]
    ):
        return CiResult("BLOCK", "INVALID_CONTRACT")

    changes = classify_changes(base, proposed)
    bump = required_bump(changes)

    old_maj, old_min, old_pat = version(base)
    new_maj, new_min, new_pat = version(proposed)
    major_bumped = new_maj > old_maj

    # 1. Thay đổi breaking nhưng major chưa tăng
    if bump == "major" and not major_bumped:
        return CiResult("BLOCK", "BREAKING_REQUIRES_MAJOR", "SKIPPED", changes)

    # 2. Version tăng chưa đủ mức yêu cầu
    if bump == "minor":
        version_ok = (new_maj > old_maj) or (new_maj == old_maj and new_min > old_min)
    else:  # patch (và major đã được đảm bảo ở bước 1)
        version_ok = (new_maj, new_min, new_pat) > (old_maj, old_min, old_pat)

    if not version_ok:
        return CiResult("BLOCK", "VERSION_BUMP_TOO_SMALL", "SKIPPED", changes)

# 3 & 4. Kiểm phê duyệt và migration khi major tăng
    if major_bumped:
        target_version = proposed.document["version"]
        approved_consumers = {
            a.consumer_id
            for a in trusted_approvals
            if a.to_version == target_version and a.candidate_sha256 == proposed.sha256
        }
        if not ownership.required_consumers.issubset(approved_consumers):
            return CiResult("BLOCK", "MISSING_CONSUMER_APPROVAL", "SKIPPED", changes)

        if not migration_matches(base, proposed, migration):
            return CiResult("BLOCK", "MIGRATION_MISMATCH", "SKIPPED", changes)
        
    # 5, 6, 7. Chạy kiểm fixture (chỉ truyền migration khi major tăng)
    active_migration = migration if major_bumped else None
    if not rows or not fixture_valid(proposed, rows, active_migration):
        return CiResult("BLOCK", "FIXTURE_FAILED", "FAIL", changes)

    reason = "MIGRATION_VERIFIED" if major_bumped else "COMPATIBLE_CHANGE"
    return CiResult("PASS", reason, "PASS", changes)