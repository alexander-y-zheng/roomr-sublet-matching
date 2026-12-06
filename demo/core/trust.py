"""The chain of trust (web/CLAUDE.md 3.2): owner verified -> tenant confirmed by owner -> student
verified, as the windows show it wherever a listing or a person appears.

Pure functions over rows the caller already read: no database access, no event. Each step is
`pass` (green), `fail` (red, with the reason) or `pending` (grey: not passed yet). Every step is a
simulated check (R-TRUST-04, R-TRUST-05, R-TRUST-02); `caption` says so.
"""

from dataclasses import dataclass
from datetime import datetime

from core import config
from core.models import CheckOutcome, Landlord, Listing, ListingStatus, OwnershipDocKind, OwnershipDocument, User, VerificationStatus

PASS, FAIL, PENDING = CheckOutcome.PASS.value, CheckOutcome.FAIL.value, CheckOutcome.PENDING.value
NOT_A_TENANT = "Not a current tenant of this unit"  # one of config.LANDLORD_REJECT_REASONS


@dataclass(frozen=True)
class TrustStep:
    key: str  # "owner", "tenant" or "student"
    label: str  # config.TRUST_STEP_LABELS
    status: str  # "pass", "fail" or "pending"
    detail: str  # what passed, why it failed, or what it is waiting for


@dataclass(frozen=True)
class TrustChain:
    steps: tuple[TrustStep, ...]
    caption: str = config.SIMULATED_TRUST_CAPTION

    @property
    def passed(self) -> bool:
        return all(s.status == PASS for s in self.steps)


def _step(key: str, status: str, detail: str) -> TrustStep:
    return TrustStep(key, config.TRUST_STEP_LABELS[key], status, detail)


def _day(when: datetime) -> str:
    return f"{when:%b} {when.day}, {when.year}"


def owner_step(landlord: Landlord | None, document: OwnershipDocument | None) -> TrustStep:
    """R-TRUST-04. `document` is the landlord's latest ownership document, if any."""
    if landlord is None:
        return _step("owner", PENDING, "No landlord on this listing yet.")
    if landlord.account_verified:
        if landlord.verified_via == OwnershipDocKind.DEED.value:
            detail = f"{landlord.company}: deed matched to city property records."
        elif landlord.verified_via == OwnershipDocKind.MANAGEMENT_AGREEMENT.value:
            detail = f"{landlord.company}: management agreement signed by the record owner, matched to city records."
            return TrustStep("owner", config.TRUST_OWNER_AGREEMENT_LABEL, PASS, detail)
        else:
            detail = f"{landlord.company}: account verified."
        return _step("owner", PASS, detail)
    if document is not None and document.status == FAIL:
        return _step("owner", FAIL, document.reason)
    if document is not None and document.status == PENDING:
        return _step("owner", PENDING, f"{landlord.company}: {document.reason} Staff will review it.")
    return _step("owner", PENDING, f"{landlord.company} hasn't verified ownership yet.")


def tenant_step(listing: Listing, landlord: Landlord | None, rejected_reason: str | None = None) -> TrustStep:
    """R-TRUST-05: the landlord's listing approval confirms the sublessor is the current tenant.
    `rejected_reason` is the landlord's reason when the listing was rejected."""
    company = landlord.company if landlord is not None else "The owner"
    if listing.tenant_confirmed_at is not None:
        return _step("tenant", PASS, f"Confirmed by {company} on {_day(listing.tenant_confirmed_at)}.")
    if listing.status == ListingStatus.REJECTED.value and rejected_reason == NOT_A_TENANT:
        return _step("tenant", FAIL, f"{company} says this person is not a current tenant of the unit.")
    if listing.status == ListingStatus.REJECTED.value:
        return _step("tenant", PENDING, f"Not confirmed: {company} rejected the listing.")
    if listing.status == ListingStatus.LANDLORD_NO_RESPONSE.value:
        return _step("tenant", PENDING, f"Not confirmed: {company} didn't answer in time.")
    if not listing.lease_on_file:
        return _step("tenant", PENDING, "No lease on file.")
    return _step("tenant", PENDING, f"Lease on file; waiting for {company} to confirm the tenant.")


def student_step(user: User | None) -> TrustStep:
    """R-TRUST-02: the simulated school-email check."""
    if user is None:
        return _step("student", PENDING, "No profile yet.")
    if user.verification_status == VerificationStatus.VERIFIED.value:
        school = f" ({user.school})" if user.school else ""
        return _step("student", PASS, f"School email confirmed{school}.")
    if user.verification_status in (VerificationStatus.FAILED.value, VerificationStatus.LOCKED.value):
        return _step("student", FAIL, "The school-email check failed.")
    return _step("student", PENDING, "School email not checked yet.")


def listing_chain(listing: Listing, landlord: Landlord | None, document: OwnershipDocument | None,
                  sublessor: User | None, rejected_reason: str | None = None) -> TrustChain:
    """All three steps (the landlord's queue, the sublessor's status card)."""
    return TrustChain((owner_step(landlord, document), tenant_step(listing, landlord, rejected_reason),
                       student_step(sublessor)))


def room_chain(listing: Listing, landlord: Landlord | None, document: OwnershipDocument | None) -> TrustChain:
    """A room card on the subletter's deck: the landlord and tenant steps (the sublessor's student
    check is implied by the listing existing)."""
    return TrustChain((owner_step(landlord, document), tenant_step(listing, landlord)))


def person_chain(user: User | None) -> TrustChain:
    """A subletter card on the sublessor's deck: the student step."""
    return TrustChain((student_step(user),))
