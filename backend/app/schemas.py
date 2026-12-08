"""Request models: every field is validated before any business rule runs."""
import datetime as dt
import re
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

CATEGORY = Literal['ITEW', 'CEEW', 'LSEEW', 'EETW', 'MDW', 'LIW', 'BATTERY']
EVENT = Literal['COLLECTION', 'TRANSPORTATION', 'RECEIVING', 'PROCESSING', 'RECOVERY', 'CERTIFICATION']
FRACTION = Literal['FERROUS', 'ALUMINIUM', 'COPPER', 'PLASTICS', 'GLASS', 'PCB_PRECIOUS_METAL_CONC', 'BLACK_MASS',
                   'CRT_LEADED_GLASS', 'RESIDUE', 'HAZARDOUS_RESIDUE']
OUTCOME = Literal['DATA_ENTRY_ERROR', 'TARE_WEIGHT_ERROR', 'WEIGHBRIDGE_CALIBRATION', 'PARTIAL_UNLOADING',
                  'PROCESS_LOSS_EXPLAINED', 'EVIDENCE_SUBMITTED_LATE', 'LATE_REGISTRATION', 'MATERIAL_DIVERSION_SUSPECTED',
                  'DOCUMENT_TAMPERING_SUSPECTED', 'REFERRED_TO_REGULATOR', 'NO_ISSUE', 'INCONCLUSIVE']
EMAIL = r'^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$'
VEHICLE = re.compile(r'^[A-Z]{2}\d{1,2}[A-Z]{0,3}\d{4}$')
BATCH_ID = r'^EWB-\d{2}-\d{4}$'


def clean_text(v):
    if v is None:
        return v
    v = re.sub(r'<[^>]*>', '', v)                                   # drop HTML tags
    v = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f<>]', '', v).strip()   # and control chars / stray brackets
    return v or None


class LoginIn(BaseModel):
    email: str = Field(min_length=5, max_length=120, pattern=EMAIL)
    password: str = Field(min_length=1, max_length=128)


class BatchIn(BaseModel):
    material_category: CATEGORY
    description: str = Field(min_length=3, max_length=255)
    initial_quantity: float = Field(gt=0, le=100_000)
    unit: Literal['KG', 'UNITS'] = 'KG'
    expected_processing_days: int = Field(30, ge=1, le=365)
    source_organization_id: Optional[int] = Field(None, ge=1)

    @field_validator('description')
    @classmethod
    def clean_description(cls, v):
        v = clean_text(v)
        if not v or len(v) < 3:
            raise ValueError('description must have at least 3 visible characters')
        return v

    @field_validator('initial_quantity')
    @classmethod
    def three_decimals(cls, v):
        if round(v, 3) != v:
            raise ValueError('at most 3 decimal places')
        return v


class EventIn(BaseModel):
    event_type: EVENT
    quantity: float = Field(ge=0, le=100_000)
    unit: Optional[Literal['KG', 'UNITS']] = None
    facility_id: Optional[int] = Field(None, ge=1)
    event_timestamp: dt.datetime
    vehicle_number: Optional[str] = Field(None, max_length=15)
    output_fraction: Optional[FRACTION] = None
    remarks: Optional[str] = Field(None, max_length=500)
    organization_id: Optional[int] = Field(None, ge=1, description='admin only: record on behalf of an organization')
    producer_organization_id: Optional[int] = Field(None, ge=1, description='CERTIFICATION only: issue an EPR certificate')

    @field_validator('remarks')
    @classmethod
    def clean_remarks(cls, v):
        return clean_text(v)

    @field_validator('vehicle_number')
    @classmethod
    def plate(cls, v):
        if v is None or not v.strip():
            return None
        v = re.sub(r'[\s\-]', '', v.upper())
        if not VEHICLE.match(v):
            raise ValueError('vehicle number must look like KA05MN4821')
        return v

    @field_validator('event_timestamp')
    @classmethod
    def naive(cls, v):
        if v.tzinfo is not None:  # browser sends an offset; store server-local time like the rest of the data
            v = v.astimezone().replace(tzinfo=None)
        return v.replace(microsecond=0)

    @model_validator(mode='after')
    def fraction_rule(self):
        if self.event_type == 'RECOVERY' and not self.output_fraction:
            raise ValueError('RECOVERY events need an output_fraction')
        if self.event_type != 'RECOVERY' and self.output_fraction:
            raise ValueError('output_fraction is only allowed on RECOVERY events')
        if self.producer_organization_id and self.event_type != 'CERTIFICATION':
            raise ValueError('producer_organization_id is only allowed on CERTIFICATION events')
        return self


class SplitChild(BaseModel):
    quantity: float = Field(gt=0, le=100_000)
    description: str = Field(min_length=3, max_length=255)
    material_category: Optional[CATEGORY] = None

    @field_validator('description')
    @classmethod
    def clean_description(cls, v):
        return clean_text(v)


class SplitIn(BaseModel):
    children: List[SplitChild] = Field(min_length=2, max_length=10)
    remarks: Optional[str] = Field(None, max_length=500)


class MergePart(BaseModel):
    batch_id: str = Field(pattern=BATCH_ID)
    quantity: float = Field(gt=0, le=100_000)


class MergeIn(BaseModel):
    parents: List[MergePart] = Field(min_length=2, max_length=10)
    description: str = Field(min_length=3, max_length=255)
    remarks: Optional[str] = Field(None, max_length=500)

    @model_validator(mode='after')
    def distinct(self):
        ids = [p.batch_id for p in self.parents]
        if len(set(ids)) != len(ids):
            raise ValueError('each parent batch can appear only once')
        return self


class ReviewIn(BaseModel):
    fields: Dict[str, str]

    @field_validator('fields')
    @classmethod
    def check(cls, v):
        allowed = {'quantity', 'gross', 'tare', 'vehicle_number', 'date', 'document_number'}
        bad = set(v) - allowed
        if bad:
            raise ValueError(f'unknown fields: {", ".join(sorted(bad))}')
        out = {}
        for k, val in v.items():
            val = (clean_text(val) or '')[:60]
            if not val:
                continue
            if k in ('quantity', 'gross', 'tare'):
                try:
                    if float(val.replace(',', '')) < 0:
                        raise ValueError
                except ValueError:
                    raise ValueError(f'{k} must be a non-negative number')
                val = val.replace(',', '')
            if k == 'vehicle_number':
                val = re.sub(r'[\s\-]', '', val.upper())
                if not VEHICLE.match(val):
                    raise ValueError('vehicle number must look like KA05MN4821')
            out[k] = val
        return out


class ClaimIn(BaseModel):
    certificate_id: int = Field(ge=1)
    batch_id: str = Field(pattern=BATCH_ID)
    claimed_quantity: float = Field(gt=0, le=1_000_000)
    remarks: Optional[str] = Field(None, max_length=500)


class InvestigationIn(BaseModel):
    finding_id: int = Field(ge=1)
    assigned_to: int = Field(ge=1)
    notes: Optional[str] = Field(None, max_length=1000)


class InvestigationUpdate(BaseModel):
    status: Literal['ASSIGNED', 'IN_PROGRESS', 'AWAITING_EVIDENCE', 'CLOSED']
    outcome: Optional[OUTCOME] = None
    root_cause_stage: Optional[EVENT] = None
    notes: Optional[str] = Field(None, max_length=1000)

    @model_validator(mode='after')
    def closing(self):
        if self.status == 'CLOSED' and not self.outcome:
            raise ValueError('closing an investigation requires an outcome')
        if self.status != 'CLOSED' and self.outcome:
            raise ValueError('outcome can only be set when closing')
        return self


class RecommendationUpdate(BaseModel):
    status: Literal['ACCEPTED', 'REJECTED', 'IMPLEMENTED']


class UserIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(max_length=120, pattern=EMAIL)
    role: Literal['ADMIN', 'COLLECTION_AGENCY', 'TRANSPORTER', 'RECYCLER', 'AUDITOR']
    organization_id: Optional[int] = Field(None, ge=1)
    phone: Optional[str] = Field(None, pattern=r'^\+?[0-9 ]{10,16}$')
    password: str = Field(min_length=8, max_length=64)


class UserPatch(BaseModel):
    is_active: bool


class VerificationIn(BaseModel):
    batch_ids: Optional[List[str]] = None
    integrity: bool = False


class ScoreIn(BaseModel):
    batch_ids: Optional[List[str]] = None
