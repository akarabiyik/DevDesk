# DevDesk API Referansı

DevDesk REST API'si 2.4.0 sürümünde `/v1` taban yolunu kullanır.

## Temel Adres

| Ortam | Adres |
| --- | --- |
| Yerel | `http://127.0.0.1:8080/v1` |
| Workspace | Workspace ayarlarında tanımlı adres + `/v1` |

## Kimlik Doğrulama

`GET /v1/health` dışındaki tüm uç noktalar Bearer belirteci ister:

```http
Authorization: Bearer <token>
```

Eksik veya geçersiz belirteç `401` ve `unauthorized` hata kodunu döndürür.

## İstek ve Yanıt Biçimi

- Gövde ve yanıtlar JSON'dur; isteklerde `Content-Type: application/json`
  gönderin.
- Tarihler ISO 8601 UTC biçimindedir: `2026-03-14T09:30:00Z`.

## Hata Yanıtı

Tüm hatalar aynı zarfı kullanır:

```json
{
  "error": {
    "code": "not_found",
    "message": "tkt_999 bulunamadı.",
    "details": {"ticket_id": "tkt_999"}
  }
}
```

| HTTP | `error.code` | Açıklama |
| --- | --- | --- |
| 400 | `invalid_request` | Eksik veya geçersiz alan. |
| 401 | `unauthorized` | Belirteç yok ya da geçersiz. |
| 404 | `not_found` | İstenen kaynak bulunamadı. |
| 409 | `conflict` | Aynı adla proje gibi çakışan bir kaynak. |
| 429 | `rate_limited` | Hız sınırı aşıldı. |
| 500 | `internal_error` | Sunucu tarafında beklenmeyen hata. |

## Sayfalama

Liste uç noktaları `page` ve `page_size` sorgu parametrelerini kabul eder.
`page` varsayılanı `1`, `page_size` varsayılanı `20` ve en büyük değeri
`100`'dür.

```json
{
  "items": [],
  "page": 1,
  "page_size": 20,
  "total": 0
}
```

## Hız Sınırı

Belirteç başına dakikada 120 istek sınırı vardır. Her yanıt şu başlıkları taşır:

- `X-RateLimit-Limit`
- `X-RateLimit-Remaining`
- `X-RateLimit-Reset` (Unix zaman damgası, saniye)

Sınır aşıldığında `429` ve `rate_limited` döner; `Retry-After` başlığı kaç
saniye beklenmesi gerektiğini bildirir.

## Sağlık

### `GET /v1/health`

Kimlik doğrulama gerektirmez.

```json
{"status": "ok", "version": "2.4.0"}
```

## Projeler

### `GET /v1/projects`

Sayfalanmış proje listesi.

### `POST /v1/projects`

İstek gövdesi:

```json
{"name": "Ödeme Servisi", "description": "Ödeme ekibi destek projesi."}
```

`name` zorunludur. Başarılı yanıt `201`:

```json
{
  "project_id": "prj_123",
  "name": "Ödeme Servisi",
  "description": "Ödeme ekibi destek projesi.",
  "created_at": "2026-03-14T09:30:00Z",
  "updated_at": "2026-03-14T09:30:00Z"
}
```

### `GET /v1/projects/{project_id}`

Tek proje döndürür; yoksa `404` ve `not_found`.

## Talepler

### `GET /v1/tickets`

Sorgu parametreleri:

| Parametre | Açıklama |
| --- | --- |
| `project_id` | Projeye göre filtreler. |
| `status` | `open`, `in_progress`, `resolved`, `closed`. |
| `priority` | `low`, `normal`, `high`, `urgent`. |
| `assignee` | Atanan kullanıcı adı. |
| `label` | Etikete göre filtreler. |
| `sort` | `created_at`, `updated_at`, `-created_at`, `-updated_at`. Varsayılan `-created_at`. |
| `page`, `page_size` | Sayfalama. |

### `POST /v1/tickets`

İstek gövdesi:

```json
{
  "project_id": "prj_123",
  "title": "Giriş ekranında 401",
  "description": "Doğru belirteçle de 401 dönüyor.",
  "priority": "high",
  "assignee": "ayse",
  "labels": ["auth", "giriş"]
}
```

`project_id` ve `title` zorunludur. `priority` verilmezse `normal`, `status`
başlangıçta `open` olur. Başarılı yanıt `201`:

```json
{
  "ticket_id": "tkt_456",
  "project_id": "prj_123",
  "title": "Giriş ekranında 401",
  "description": "Doğru belirteçle de 401 dönüyor.",
  "status": "open",
  "priority": "high",
  "assignee": "ayse",
  "labels": ["auth", "giriş"],
  "created_at": "2026-03-14T09:30:00Z",
  "updated_at": "2026-03-14T09:30:00Z"
}
```

### `GET /v1/tickets/{ticket_id}`

Tek talep döndürür; yoksa `404` ve `not_found`.

### `PATCH /v1/tickets/{ticket_id}`

Şu alanlar güncellenebilir: `title`, `description`, `status`, `priority`,
`assignee`, `labels`.

```json
{"status": "resolved", "priority": "urgent"}
```

Yanıt `200` ve güncel taleptir. Geçersiz `status` değeri `400` ve
`invalid_request` döndürür.

## Yorumlar

### `GET /v1/tickets/{ticket_id}/comments`

Talebin yorumlarını sayfalanmış olarak döndürür.

### `POST /v1/tickets/{ticket_id}/comments`

İstek gövdesi:

```json
{"body": "Belirtecin süresi dolmuş görünüyor, yeniden giriş yapıldı mı?"}
```

`body` zorunludur. `author` verilmezse belirteç sahibi kullanılır. Başarılı
yanıt `201`:

```json
{
  "comment_id": "cmt_789",
  "ticket_id": "tkt_456",
  "author": "mehmet",
  "body": "Belirtecin süresi dolmuş görünüyor, yeniden giriş yapıldı mı?",
  "created_at": "2026-03-14T10:05:00Z"
}
```

## Webhook'lar

### `GET /v1/webhooks`

Tanımlı webhook'ları listeler.

### `POST /v1/webhooks`

İstek gövdesi:

```json
{
  "webhook_url": "https://example.com/devdesk-hook",
  "event_types": ["ticket.created", "comment.created"]
}
```

`webhook_url` ve `event_types` zorunludur. `active` verilmezse `true` olur.
Başarılı yanıt `201`:

```json
{
  "webhook_id": "whk_321",
  "webhook_url": "https://example.com/devdesk-hook",
  "event_types": ["ticket.created", "comment.created"],
  "active": true,
  "created_at": "2026-03-14T10:10:00Z"
}
```

### `DELETE /v1/webhooks/{webhook_id}`

Webhook'u siler ve `204` döndürür.

## Numaralandırmalar

### Talep durumu (`status`)

| Değer | Anlamı |
| --- | --- |
| `open` | Talep açıldı. |
| `in_progress` | Üzerinde çalışılıyor. |
| `resolved` | Çözüm uygulandı. |
| `closed` | Talep kapandı; yeniden `open` yapılabilir. |

### Öncelik (`priority`)

| Değer | Anlamı |
| --- | --- |
| `low` | Düşük öncelik. |
| `normal` | Varsayılan öncelik. |
| `high` | Yüksek öncelik. |
| `urgent` | Acil müdahale gerekir. |

## Webhook Olayları

| `event_type` | Ne zaman gönderilir |
| --- | --- |
| `ticket.created` | Yeni talep oluşturulduğunda. |
| `ticket.updated` | Talep `PATCH` ile güncellendiğinde. |
| `comment.created` | Talebe yorum eklendiğinde. |

Olay gövdesi:

```json
{
  "event_type": "ticket.created",
  "created_at": "2026-03-14T09:30:00Z",
  "data": {
    "ticket_id": "tkt_456",
    "project_id": "prj_123",
    "status": "open"
  }
}
```

Olay türü `X-DevDesk-Event` başlığında da gönderilir. Webhook adresi `2xx`
yanıt verirse teslim başarılı sayılır.
