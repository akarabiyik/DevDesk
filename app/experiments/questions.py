from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Question:
    id: int
    text: str


QUESTIONS: tuple[Question, ...] = (
    Question(1, "Uygulama hangi Python sürümünü kullanıyor?"),
    Question(2, "Başlatma komutu ve varsayılan port nedir?"),
    Question(3, "Güncel talep oluşturma adresi nedir?"),
    Question(4, "Güncel sürümde zorunlu alanlar nelerdir?"),
    Question(5, "Hangi priority değerleri geçerlidir?"),
    Question(6, "Üye başkasının talebini görebilir mi?"),
    Question(7, "Üye talep kapatmaya çalışıp 403 aldı; neden?"),
    Question(8, "Dakikada 70 istek atınca 429 aldım; ne yapmalıyım?"),
    Question(9, "Eski POST /api/tickets adresini kullanabilir miyim?"),
    Question(10, "Redis hangi portta çalışıyor?"),
    Question(11, "Mobil uygulama desteği var mı?"),
    Question(12, "Yedekler kaç gün saklanıyor?"),
)
