import re

from lib.types import (
    AccessRequest,
    Classification,
    Decision,
    GatewayConnection,
    PiiSpan,
    PiiType,
    Principal,
)
from lib.vn_codes import PROVINCE_CODES

# Mẫu email cấp sẵn. Mẫu điện thoại và CCCD viết theo bảng trong docs/POLICY.md.
_EMAIL = r"[A-Za-z0-9!#$%&'*+/=?^_\x60{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_\x60{|}~-]+)*@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)*\.[A-Za-z]{2,63}"
_PHONE = r"(?:\+84|0)(?:[ .-]?[35789])(?:[ .-]?[0-9]){8}"
_NATIONAL_ID = r"[0-9]{12}"

_EMAIL_RE = re.compile(rf"^{_EMAIL}$")
_PHONE_RE = re.compile(rf"^{_PHONE}$")
_NATIONAL_ID_RE = re.compile(rf"^{_NATIONAL_ID}$")

_SPAN_RE = re.compile(
    rf"(?<![\w.@])(?P<EMAIL>{_EMAIL})(?![\w@-])"
    rf"|(?<![\w.+-])(?P<PHONE>{_PHONE})(?![\w])(?![ .-][0-9])"
    rf"|(?<![\w.-])(?P<NATIONAL_ID>{_NATIONAL_ID})(?![\w])(?![ .-][0-9])"
)

# Câu lệnh cố định của PEP. Tham số duy nhất là vùng lấy từ Decision.
_QUERY = (
    "SELECT order_id, region, order_status, amount_vnd, masked_email, delivery_note "
    "FROM serving.orders_agent WHERE region = ? ORDER BY order_id"
)

# Đối chiếu lại 3 tập này với docs/POLICY.md hoặc policy/orders_authz.rego
_ALLOWED_ROLES = {"agent"}
_ALLOWED_ACTIONS = {"read"}
_ALLOWED_RESOURCES = {"orders_agent"}


def detect_pii(value: str | None) -> PiiType | None:
    """Nhận một giá trị chuỗi hoặc None.
    Trả EMAIL, PHONE, NATIONAL_ID khi toàn giá trị khớp, ngược lại trả None.
    """
    if not isinstance(value, str):
        return None
    s = value.strip()
    if not s:
        return None

    if _EMAIL_RE.fullmatch(s):
        return "EMAIL"
    if _PHONE_RE.fullmatch(s):
        return "PHONE"
    if _NATIONAL_ID_RE.fullmatch(s) and s[:3] in PROVINCE_CODES:
        return "NATIONAL_ID"
    return None


def find_pii_spans(text: str) -> list[PiiSpan]:
    """Nhận văn bản tự do, ví dụ ghi chú giao hàng.
    Trả danh sách PiiSpan theo thứ tự vị trí, offset đầu bao gồm và cuối loại trừ.
    """
    if not text:
        return []

    spans: list[PiiSpan] = []
    for match in _SPAN_RE.finditer(text):
        kind = match.lastgroup
        matched_text = match.group(0)
        if kind == "NATIONAL_ID" and matched_text[:3] not in PROVINCE_CODES:
            continue
        spans.append(PiiSpan(start=match.start(), end=match.end(), type=kind))
    return spans


def classify_columns(
    samples: dict[str, list[str | None]],
    threshold: float = 0.8,
) -> dict[str, Classification]:
    """Nhận ánh xạ tên cột sang danh sách mẫu và ngưỡng từ 0 đến 1.
    Trả ánh xạ tên cột sang nhãn Classification.
    """
    result: dict[str, Classification] = {}
    for col, values in samples.items():
        usable = [v for v in values if isinstance(v, str) and v.strip()]
        if not usable:
            result[col] = "restricted"
            continue
        hits = sum(1 for v in usable if detect_pii(v) is not None)
        result[col] = "restricted" if (hits / len(usable)) >= threshold else "internal"
    return result


def decide(principal: Principal | None, request: AccessRequest) -> Decision:
    """Nhận principal từ registry hoặc None và một AccessRequest.
    Trả Decision gồm allow, mã nguyên nhân và vùng tin cậy khi cho phép.
    """
    if principal is None or principal.principal_id != request.principal_id:
        return Decision(False, "UNKNOWN_PRINCIPAL", None)
    if principal.role not in _ALLOWED_ROLES:
        return Decision(False, "ROLE_DENIED", None)
    if request.action not in _ALLOWED_ACTIONS:
        return Decision(False, "ACTION_DENIED", None)
    if request.resource not in _ALLOWED_RESOURCES:
        return Decision(False, "RESOURCE_DENIED", None)
    if not principal.region or request.region != principal.region:
        return Decision(False, "REGION_DENIED", None)
    return Decision(True, "ALLOW_REGION", principal.region)


def read_orders(con: GatewayConnection, decision: Decision) -> list[dict]:
    """Nhận kết nối gateway và Decision từ PDP.
    Trả hàng của view agent dưới dạng danh sách dict.
    """
    if not decision.allow or not decision.region:
        return []
    cur = con.execute(_QUERY, [decision.region])
    columns = [desc[0] for desc in cur.description]
    return [dict(zip(columns, row)) for row in cur.fetchall()]