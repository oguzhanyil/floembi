"""Desktop ve sunucunun ortak semantik yayın sözleşmesi."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..prepared import Name
from .schema import ModelTanimi, TabloKaynak


class ModelTarget(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prepared_id: UUID
    model_name: Name
    report_name: Name
    action: Literal["create", "reuse", "update"] = "create"
    model_id: int | None = Field(None, gt=0)
    expected_version: int | None = Field(None, gt=0)
    expected_report_version: int | None = Field(None, ge=0)
    policy: Literal["latest_compatible", "fixed"] = "latest_compatible"
    fixed_version: int | None = Field(None, gt=0)

    @model_validator(mode="after")
    def check_target(self):
        if (self.action == "create") != (self.model_id is None):
            raise ValueError("Mevcut model işlemi için bir anlam modeli seçin.")
        if self.action != "create" and self.expected_version is None:
            raise ValueError("Seçilen modelin tanım sürümü gerekli.")
        if self.action != "reuse" and (self.policy == "fixed") != (self.fixed_version is not None):
            raise ValueError("Sabit politika için bir veri sürümü seçin.")
        return self


def publication_model(model: ModelTanimi, name: str) -> ModelTanimi:
    """Bağlantı ve özel kaynak sorguları Desktop'ta kalır."""
    result = model.model_copy(deep=True)
    result.model.ad = name
    result.model.varsayilan_mod = "import"
    result.veri_kaynaklari = []
    for table in result.tablolar:
        table.sorgu = None
        table.kaynak = TabloKaynak(katman="veri", tablo=table.ad)
        table.mod = "import"
    return result
