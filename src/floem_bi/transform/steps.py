"""Veri dönüştürme adımları (Power Query "Uygulanan adımlar" karşılığı).

Adımlar tabloyla birlikte modelde (TabloSorgu.adimlar) saklanır ve her yenilemede ham
veriye sırayla yeniden uygulanır. Her adımın `tur` alanı Türkçe bir anahtardır.
"""

from __future__ import annotations

import hashlib
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

Scalar = str | int | float | bool | None
Tip = Literal["int64", "decimal", "double", "string", "date", "datetime", "bool"]


class _S(BaseModel):
    model_config = ConfigDict(extra="forbid")


class YenidenAdlandir(_S):
    tur: Literal["yeniden_adlandir"]
    sutun: str
    yeni_ad: str = Field(min_length=1, max_length=128)


class SutunKaldir(_S):
    tur: Literal["sutun_kaldir"]
    sutunlar: list[str] = Field(min_length=1)


class SutunSec(_S):
    """Diğer sütunları kaldır (ve sırala)."""
    tur: Literal["sutun_sec"]
    sutunlar: list[str] = Field(min_length=1)


class TipDegistir(_S):
    tur: Literal["tip_degistir"]
    sutun: str
    tip: Tip


FiltreIslem = Literal[
    "esit", "esit_degil", "buyuk", "buyuk_esit", "kucuk", "kucuk_esit", "icinde", "icinde_degil",
    "icerir", "icermez", "ile_baslar", "ile_biter", "bos", "bos_degil", "arasinda",
]


class SatirFiltrele(_S):
    tur: Literal["satir_filtrele"]
    sutun: str
    islem: FiltreIslem
    degerler: list[Scalar] = Field(default_factory=list)


class DegerDegistir(_S):
    """Metin sütununda metin içinde değiştirir; diğer tiplerde değerin tamamını."""
    tur: Literal["deger_degistir"]
    sutun: str
    bul: Scalar
    yerine: Scalar


class Metin(_S):
    tur: Literal["metin"]
    sutun: str
    islem: Literal["kirp", "buyuk", "kucuk"]


class SutunBol(_S):
    tur: Literal["sutun_bol"]
    sutun: str
    ayirici: str = Field(min_length=1)
    adet: int = Field(default=2, ge=2, le=20)


class SutunBirlestir(_S):
    tur: Literal["sutun_birlestir"]
    sutunlar: list[str] = Field(min_length=2)
    ayirici: str = ""
    yeni_ad: str = Field(min_length=1, max_length=128)


class OzelSutun(_S):
    """Özel sütun: DuckDB SQL ifadesi (ör. "Quantity" * "Price"); güvenlik denetiminden geçer."""
    tur: Literal["ozel_sutun"]
    ad: str = Field(min_length=1, max_length=128)
    ifade: str = Field(min_length=1, max_length=4000)


class SqlDonusumu(_S):
    tur: Literal["sql_donusumu"]
    surum: Literal[1] = 1
    sql: str = Field(min_length=1, max_length=16000)


class ArrowField(_S):
    name: str = Field(min_length=1, max_length=200)
    type: str = Field(pattern=r"^(?:bool|string|u?int(?:8|16|32|64)|float|double|date32\[day\]|timestamp\[(?:s|ms|us|ns)\]|decimal128\([1-9][0-9]?, [0-9]{1,2}\))$")


class PythonRuntime(_S):
    image: str = Field(pattern=r"^sha256:[a-f0-9]{64}$")
    python: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    pyarrow: str = Field(pattern=r"^\d+\.\d+\.\d+$")


class PythonDonusumu(_S):
    tur: Literal["python_donusumu"]
    surum: Literal[1]
    code: str = Field(min_length=1, max_length=16000)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    runtime: PythonRuntime
    input_schema: list[ArrowField] = Field(min_length=1, max_length=256)
    output_schema: list[ArrowField] = Field(min_length=1, max_length=256)

    @model_validator(mode="after")
    def validate_contract(self):
        if hashlib.sha256(self.code.encode()).hexdigest() != self.sha256:
            raise ValueError("Python kod özeti uyuşmuyor.")
        for schema in (self.input_schema, self.output_schema):
            names = {f.name.strip().casefold() for f in schema if f.name.strip() and "\x00" not in f.name}
            if len(names) != len(schema):
                raise ValueError("Şemada dolu, benzersiz sütun adları gerekir.")
        return self


class YinelenenleriKaldir(_S):
    tur: Literal["yinelenenleri_kaldir"]
    sutunlar: list[str] = Field(default_factory=list)   # boş: tüm sütunlar


class Toplama(_S):
    sutun: str | None = None
    islem: Literal["toplam", "ortalama", "en_kucuk", "en_buyuk", "say", "farkli_say"]
    ad: str = Field(min_length=1, max_length=128)


class Grupla(_S):
    tur: Literal["grupla"]
    gruplar: list[str] = Field(min_length=1)
    toplamalar: list[Toplama] = Field(min_length=1)


class TersOzet(_S):
    """Unpivot: seçili sütunlar Nitelik/Değer satırlarına dönüşür."""
    tur: Literal["ters_ozet"]
    sutunlar: list[str] = Field(min_length=1)
    nitelik_adi: str = "Nitelik"
    deger_adi: str = "Değer"


class SorguBirlestir(_S):
    """Merge: başka bir model tablosuyla birleştirip seçilen sütunlarını getirir."""
    tur: Literal["sorgu_birlestir"]
    tablo: str
    sol: list[str] = Field(min_length=1)
    sag: list[str] = Field(min_length=1)
    birlesim: Literal["sol", "ic"] = "sol"
    sutunlar: list[str] = Field(min_length=1)
    onek: str = ""


class SorguEkle(_S):
    """Append: başka tabloların satırlarını alt alta ekler (sütunlar ada göre eşlenir)."""
    tur: Literal["sorgu_ekle"]
    tablolar: list[str] = Field(min_length=1)


Adim = Annotated[
    Union[
        YenidenAdlandir, SutunKaldir, SutunSec, TipDegistir, SatirFiltrele, DegerDegistir, Metin, SutunBol,
        SutunBirlestir, OzelSutun, SqlDonusumu, PythonDonusumu, YinelenenleriKaldir, Grupla, TersOzet, SorguBirlestir, SorguEkle,
    ],
    Field(discriminator="tur"),
]


class Adimlar(BaseModel):
    adimlar: list[Adim] = Field(default_factory=list, max_length=200)


ADIM_ADI = {
    "python_donusumu": "Python dönüşümü",
    "sql_donusumu": "SQL dönüşümü",
    "yeniden_adlandir": "Sütunu yeniden adlandır",
    "sutun_kaldir": "Sütunları kaldır",
    "sutun_sec": "Diğer sütunları kaldır",
    "tip_degistir": "Tipi değiştir",
    "satir_filtrele": "Satırları filtrele",
    "deger_degistir": "Değerleri değiştir",
    "metin": "Metin dönüştür",
    "sutun_bol": "Sütunu böl",
    "sutun_birlestir": "Sütunları birleştir",
    "ozel_sutun": "Özel sütun",
    "yinelenenleri_kaldir": "Yinelenenleri kaldır",
    "grupla": "Grupla",
    "ters_ozet": "Ters özet (unpivot)",
    "sorgu_birlestir": "Sorguları birleştir",
    "sorgu_ekle": "Sorgu ekle",
}


def parse_steps(raw: list[dict]) -> list:
    return Adimlar.model_validate({"adimlar": raw}).adimlar
