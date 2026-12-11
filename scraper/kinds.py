"""The record kinds Argos fetches from e-nabavki, and the requests each one takes.

Every list request is the one the portal's own grid posts: DataTables 1.10 paging,
the grid's columns in its order, newest first by the grid's own date column, and a
search model whose field names come from the portal's js/app/models.js (as read in
December 2026). An empty filter means "all". Only the period is ever set.

A kind's detail rule says which list rows need a detail record and how to ask for
it. Kinds without one are fetched from their list alone, because the rows already
carry what Argos needs: award decisions, completed procedures, cancellations, appeals
and negative references. Direct Purchases too, except the framework agreements
reported among them as evidence: the portal links those to a Contract detail record.

Beneficial Owners have no kind of their own. Every Contract detail record carries
them (`Information.BeneficialOwners`, with `Information.BeneficialOwnerStage`). In
December 2026 these were the same owners the portal's `Public/GetBeneficialOwners`
returned for the same Contract, so asking for them separately would double the
Contract requests for nothing.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

from scraper.portal import BASE_URL, FORM, JSON, DateWindow, Request, compact_json

Row = dict[str, Any]
SearchModel = Callable[[DateWindow | None], dict[str, object]]


@dataclass(frozen=True)
class Detail:
    """How to ask for a list row's detail record."""

    url: str
    key: str  # The key of the id in the request body; it differs between endpoints
    field: str  # The list row's field holding that id
    applies: Callable[[Row], bool] = lambda row: True

    def request(self, record_id: str) -> Request:
        return Request(self.url, compact_json({self.key: record_id}), JSON)

    def for_row(self, row: Row) -> Request | None:
        """The detail request for the row, or None when the row has no detail record."""
        record_id = row.get(self.field)
        if not record_id or not self.applies(row):
            return None
        return self.request(str(record_id))


@dataclass(frozen=True)
class RecordKind:
    name: str
    list_url: str
    columns: tuple[str, ...]  # The grid's columns, in its order
    sort_column: int  # The grid's newest-first column
    search_model: SearchModel
    detail: Detail | None = None
    dated: bool = True  # False for a list the portal cannot filter by date

    def list_request(self, window: DateWindow | None, start: int, length: int) -> Request:
        """A page of the list: `length` rows from row `start`, of the records in the window."""
        fields: list[tuple[str, str]] = [("draw", "1")]
        for index, column in enumerate(self.columns):
            fields += [
                (f"columns[{index}][data]", column),
                (f"columns[{index}][name]", ""),
                (f"columns[{index}][searchable]", "true"),
                (f"columns[{index}][orderable]", "true"),
                (f"columns[{index}][search][value]", ""),
                (f"columns[{index}][search][regex]", "false"),
            ]
        fields += [
            ("order[0][column]", str(self.sort_column)),
            ("order[0][dir]", "desc"),
            ("start", str(start)),
            ("length", str(length)),
            ("search[value]", ""),
            ("search[regex]", "false"),
            ("Discriminator", compact_json(self.search_model(window))),
        ]
        return Request(self.list_url, urlencode(fields), FORM)


def _period(window: DateWindow | None) -> dict[str, str]:
    if window is None:
        return {"PeriodFrom": "", "PeriodTo": ""}
    return {
        "PeriodFrom": window.first.strftime("%d.%m.%Y"),
        "PeriodTo": window.last.strftime("%d.%m.%Y"),
    }


def _no_institution() -> dict[str, object]:
    return {"id": 0, "text": ""}


# The models below keep the field order of the portal's models.js, which
# JSON.stringify follows. Where models.js assigns a field twice, the first
# assignment fixes its place and the second its value.


def _notices_model(window: DateWindow | None) -> dict[str, object]:
    """models.NoticesSearchModel."""
    period = _period(window)
    return {
        "ContractingInstitution": "",
        "EauctionOnly": False,
        "TypeOfPublicContract": "",
        "Status": "",
        "OngoingComplitedStatus": "",
        "TypeOfProcedure": 0,
        "ProcessNumber": "",
        "IsSmallPublicProcurement": False,
        "EprocurementOnly": False,
        "PrivatePartnershipOnly": False,
        "ContractingInstitutionName": "",
        "Subject": "",
        "PeriodFrom": period["PeriodFrom"],
        "PeriodTo": period["PeriodTo"],
        "SmallOnly": False,
        "BigOnly": False,
        "LotSubject": "",
        "OfferType": "",
    }


def _contracts_model(quarterly: str) -> SearchModel:
    """models.RealizedContractsSearchModel, which the concluded-contracts grid uses, plus
    its ShowQuartalEvidenceContracts flag: "0" for Contracts, "1" for Direct Purchases."""

    def model(window: DateWindow | None) -> dict[str, object]:
        period = _period(window)
        return {
            "ContractingInstitutionName": "",
            "VendorMB": "",
            "ProcessNumber": "",
            "PeriodFrom": period["PeriodFrom"],
            "PeriodTo": period["PeriodTo"],
            "DateContractFrom": "",
            "DateContractTo": "",
            "Subject": "",
            "ProcureInChargePerson": "",
            "TypeOfPublicContracts": "",
            "TypeOfProcedure": "",
            "TypeOfQuartalEvidenceContract": "",
            "SpecialServicesCategory": "",
            "OfferType": "",
            "IsTerminated": "",
            "BeneficialOwnerFullName": "",
            "BeneficialOwnerStage": "",
            "ShowQuartalEvidenceContracts": quarterly,
        }

    return model


def _award_decisions_model(window: DateWindow | None) -> dict[str, object]:
    """models.TenderWinnersSearchModel."""
    return {
        "ContractingInstitution": _no_institution(),
        "ContractingInstitutionName": "",
        "Subject": "",
        "ProcessNumber": "",
        "TypeOfProcedure": "",
        **_period(window),
    }


def _completed_procedures_model(window: DateWindow | None) -> dict[str, object]:
    """models.CompletedProcedures."""
    return {
        "ContractingInstitution": _no_institution(),
        "ContractingInstitutionName": "",
        "Subject": "",
        **_period(window),
        "ProcessNumber": "",
        "TypeOfPublicContract": "",
        "TypeOfProcedure": "",
        "Criteria": "",
        "OnlyWithEAuction": False,
    }


def _annexes_model(window: DateWindow | None) -> dict[str, object]:
    """models.AccpChangeContractSearchModel."""
    return {
        "ContractingInstitution": "",
        "ProcureInChargePerson": "",
        "Status": "",
        "MatterOfContract": "",
        "CaOfProcurement": "",
        **_period(window),
        "NumberOfNotice": "",
        "TypeOfPublicContract": "",
        "TypeOfProcedure": "",
        "ContractInstitution": "",
        "DateContractFrom": "",
        "DateContractTo": "",
    }


def _cancellations_model(window: DateWindow | None) -> dict[str, object]:
    """models.CancellationsSearchModel; TypeOfCancellation "0" means every type."""
    return {
        "ContractingInstitution": _no_institution(),
        "ProcessNumber": "",
        "ContractingInstitutionName": "",
        "TypeOfCancellation": "0",
        **_period(window),
        "CancellationInformation": "",
    }


def _realized_contracts_model(window: DateWindow | None) -> dict[str, object]:
    """models.RealizedContractSearchModel."""
    return {
        "ContractingInstitution": _no_institution(),
        "MatterOfContract": "",
        "CaOfProcurement": "",
        **_period(window),
        "NumberOfNotice": "",
        "TypeOfPublicContract": "",
        "TypeOfProcedure": "",
        "ContractInstitution": "",
    }


def _appeals_model(window: DateWindow | None) -> dict[str, object]:
    """models.CompliantsPublicSearchModel."""
    return {
        "ContractingInstitutionName": "",
        "DecisionNumber": "",
        **_period(window),
        "Stage": "",
        "Subject": "",
        "TypeOfPublicContracts": "",
        "TypeOfProcedure": "",
        "CompliantPerson": "",
    }


def _negative_references_model(window: DateWindow | None) -> dict[str, object]:
    """models.NegativeReferenceSearchModel: the active entries, with no period at all."""
    del window
    return {
        "NameOfEconomicOperator": "",
        "PhoneNumber": "",
        "Email": "",
        "Edb": "",
        "RegistryNumber": "",
    }


def _links_to_contract_detail(row: Row) -> bool:
    """Whether the portal's grid links the row to a Contract detail record (dossie-acpp):
    a Contract (type 3), or a framework agreement reported as evidence (item type 4)."""
    return str(row.get("ContractType")) == "3" or str(row.get("EvidenceItemType")) == "4"


NOTICE_DETAIL = Detail(f"{BASE_URL}Dossie/GetDossieForEntity", "entityId", "Id")
CONTRACT_DETAIL = Detail(
    f"{BASE_URL}Dossie/GetNotificationForAcppDetails",
    "entityId",
    "EntityId",
    _links_to_contract_detail,
)
ANNEX_DETAIL = Detail(f"{BASE_URL}Dossie/GetNotificationForAcppChangeDetails", "accpId", "Id")
REALIZED_CONTRACT_DETAIL = Detail(
    f"{BASE_URL}Dossie/GetNotificationRealizedContractDetails", "entityId", "Id"
)

_CONTRACT_COLUMNS = (
    "DecisionNumber",
    "ContractingInstitutionName",
    "Subject",
    "TypeOfContract",
    "TypeOfProcedure",
    "ContractDate",
    "PersonInCharge",
    "ServiceCategoryName",
    "EstimatedPrice",
    "ContractPrice",
    "DatePublished",
    "BeneficialOwners",
    "Documents",
)

NOTICES = RecordKind(
    "notices",
    f"{BASE_URL}Services/Notices.asmx/GetGridData",
    (
        "ProcessNumber",
        "ContractingInstitutionName",
        "Subject",
        "GoodsWorksServices",
        "EntityProcedureType",
        "AnnouncementDate",
        "FinalDay",
        "Documents",
    ),
    5,
    _notices_model,
    NOTICE_DETAIL,
)
AWARD_DECISIONS = RecordKind(
    "award-decisions",
    f"{BASE_URL}Services/TenderWinners.asmx/GetGridData",
    ("DecisionNumber", "CiName", "Procureitem", "Decision", "TypeOfProcedure", "DateOfCreation"),
    5,
    _award_decisions_model,
)
COMPLETED_PROCEDURES = RecordKind(
    "completed-procedures",
    f"{BASE_URL}Services/CompletedProcedures.asmx/GetGridData",
    (
        "DecisionNumber",
        "Name",
        "ProcureItem",
        "TypeOfProcurements",
        "TypeOfProcedure",
        "DateOfPublicAnnouncement",
        "DateOfPublicOpening",
        "Documents",
    ),
    5,
    _completed_procedures_model,
)
CONTRACTS = RecordKind(
    "contracts",
    f"{BASE_URL}Services/Contracts.asmx/GetContractsGridData",
    _CONTRACT_COLUMNS,
    10,
    _contracts_model("0"),
    CONTRACT_DETAIL,
)
DIRECT_PURCHASES = RecordKind(
    "direct-purchases",
    f"{BASE_URL}Services/Contracts.asmx/GetContractsGridData",
    _CONTRACT_COLUMNS,
    10,
    _contracts_model("1"),
    CONTRACT_DETAIL,  # For the framework agreements reported as evidence only
)
ANNEXES = RecordKind(
    "annexes",
    f"{BASE_URL}Notifications/GetNotificationAccpPublicChangeGridData",
    (
        "DecisionNumber",
        "CiName",
        "Subject",
        "ProcurementType",
        "TypeOfProcedureStr",
        "AssignementDate",
        "ProcureInChargePerson",
        "EstimatedValue",
        "AssignedContractValue",
        "AssignedValue",
        "DifferenceInAssignedValue",
        "AnnouncementDate",
        "Documents",
    ),
    11,
    _annexes_model,
    ANNEX_DETAIL,
)
REALIZED_CONTRACTS = RecordKind(
    "realized-contracts",
    f"{BASE_URL}Services/NotificationRealizedContract.asmx/GetGridData",
    (
        "ProcessNumber",
        "Name",
        "Subject",
        "TypeOfProcurement",
        "RelatedProcedureType",
        "ProcureInChargePerson",
        "AssignedPrice",
        "RealizedPrice",
        "RealizedPaidPrice",
        "DeliveryDate",
        "AnnouncementDate",
    ),
    9,
    _realized_contracts_model,
    REALIZED_CONTRACT_DETAIL,
)
CANCELLATIONS = RecordKind(
    "cancellations",
    f"{BASE_URL}Services/Cancelations.asmx/GetGridData",
    (
        "ProcessNumber",
        "SubjectForCancellation",
        "CiName",
        "DateForAnnouncement",
        "TypeOfCancellation",
        "InformationForReasonForCancellation",
        "CancellationOfParts",
    ),
    3,
    _cancellations_model,
)
APPEALS = RecordKind(
    "appeals",
    f"{BASE_URL}Compliant/GetCompliantsPublicGridData",
    (
        "DecisionNumber",
        "Subject",
        "VendorName",
        "ContractingInstitutionName",
        "AnnouncementDate",
        "TypeOfProcedure",
        "SubmittedDate",
        "Stage",
        "Documents",
    ),
    6,
    _appeals_model,
)
NEGATIVE_REFERENCES = RecordKind(
    "negative-references",
    f"{BASE_URL}Services/BlackListVendors.asmx/GetGridData",
    ("Name", "Reason", "CreationTime", "EndDate"),
    2,
    _negative_references_model,
    dated=False,
)

# Every kind, in the order a backfill fetches them within each month.
KINDS: tuple[RecordKind, ...] = (
    NOTICES,
    AWARD_DECISIONS,
    COMPLETED_PROCEDURES,
    CONTRACTS,
    DIRECT_PURCHASES,
    ANNEXES,
    REALIZED_CONTRACTS,
    CANCELLATIONS,
    APPEALS,
    NEGATIVE_REFERENCES,
)
KINDS_BY_NAME = {kind.name: kind for kind in KINDS}
