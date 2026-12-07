# DevDesk Sorun Giderme

Bu belge DevDesk 2.4.0 kullanırken karşılaşılan yaygın sorunları ve
çözümlerini listeler.

## Hızlı Kontroller

Sorun gidermeye başlamadan önce şunları doğrulayın:

```bash
devdesk --version                 # 2.4.0 mı?
curl http://127.0.0.1:8080/v1/health
devdesk config list               # etkin ayarlar
```

Ayrıntılı günlük için:

```bash
devdesk config set log_level debug
```

Günlük dosyası: `~/.devdesk/logs/devdesk.log`

## `devdesk: command not found`

**Neden:** Paket kurulu değil veya kurulum dizini `PATH` içinde değil.

**Çözüm:**

```bash
pip show devdesk
python -m devdesk --version
```

`python -m devdesk` çalışıyor ama `devdesk` çalışmıyorsa Python betik dizinini
`PATH` içine ekleyin. İzole kurulum için:

```bash
pipx install devdesk
```

## Bağlantı reddedildi (Connection refused)

**Neden:** API servisi çalışmıyor veya adres/port yanlış.

**Çözüm:**

1. Servisi başlatın:

   ```bash
   devdesk serve --host 127.0.0.1 --port 8080
   ```

2. Adresi kontrol edin:

   ```bash
   devdesk config get api_url
   ```

3. Farklı bir port kullanıyorsanız yapılandırmayı güncelleyin:

   ```bash
   devdesk config set api_url http://127.0.0.1:9090
   ```

## `401 unauthorized`

**Neden:** Belirteç yok, geçersiz veya süresi dolmuş.

**Çözüm:**

```bash
devdesk login
```

Ortam değişkeni kullanıyorsanız değeri kontrol edin:

```bash
echo $env:DEV_DESK_API_TOKEN
```

Ortam değişkeni yapılandırma dosyasındaki belirteci geçersiz kılar. Doğrudan
API ile deneyin:

```bash
curl -H "Authorization: Bearer <token>" http://127.0.0.1:8080/v1/projects
```

`/v1/health` belirteç istemediği için 401 yalnızca korumalı uç noktalarda
görülür.

## `404 not_found`

**Neden:** `ticket_id`, `project_id` veya istenen yorum yok.

**Çözüm:**

```bash
devdesk projects list
devdesk tickets list
devdesk tickets show tkt_456
```

Kimliklerin `prj_`, `tkt_`, `cmt_` ve `whk_` önekleriyle doğru yazıldığından
emin olun. Kaynak başka bir projede olabilir; `--project` filtresini kullanın.

## `400 invalid_request`

**Neden:** Zorunlu alan eksik veya numaralandırma değeri geçersiz.

**Çözüm:**

- Talep oluştururken `project_id` ve `title` zorunludur.
- Yorum eklerken `body` zorunludur.
- `status` yalnızca `open`, `in_progress`, `resolved`, `closed` olabilir.
- `priority` yalnızca `low`, `normal`, `high`, `urgent` olabilir.

Yanıttaki `error.message` alanı hangi alanın sorunlu olduğunu genellikle
belirtir.

## `429 rate_limited`

**Neden:** Belirteç başına dakikada 120 istek sınırı aşıldı.

**Çözüm:**

- `Retry-After` başlığının belirttiği kadar bekleyin.
- `page_size` değerini küçültüp daha az istek yapın.
- Döngü içinde toplu istek gönderiyorsanız istekler arasında bekleme ekleyin.

## Webhook Teslim Edilmiyor

**Çözüm:**

1. Webhook tanımını kontrol edin:

   ```bash
   devdesk webhooks list
   ```

2. `webhook_url` adresinin dışarıdan erişilebilir olduğundan emin olun.
   `localhost` adresi yalnızca aynı makineden erişilebilir.
3. `event_types` alanında beklediğiniz olayın tanımlı olduğunu doğrulayın:
   `ticket.created`, `ticket.updated`, `comment.created`.
4. `active` değerinin `true` olduğunu kontrol edin.
5. Adresin `2xx` yanıt verdiğini test edin; teslim başarılı sayılmak için
   `2xx` gerekir.

## Yapılandırma Uygulanmıyor

**Neden:** Aynı ayar birden fazla yerde tanımlı.

**Çözüm:** Öncelik sırasını hatırlayın: komut satırı bayrakları > ortam
değişkenleri > `.devdesk.toml` > `~/.devdesk/config.toml` > varsayılanlar.

```bash
devdesk config list
```

Ortam değişkenini geçici olarak kaldırıp tekrar deneyin.

## Talep Durumu Değişmiyor

**Neden:** Geçersiz `status` değeri veya yetkisiz alan.

**Çözüm:** `PATCH /v1/tickets/{ticket_id}` yalnızca şu alanları kabul eder:
`title`, `description`, `status`, `priority`, `assignee`, `labels`.

```bash
devdesk tickets update tkt_456 --status resolved
```

`closed` durumundaki bir talep yeniden `open` yapılabilir.

## SSS

**Hangi sürümü kullanıyorum?**
`devdesk --version` yazın.

**Yerel mi uzak API'ye mi bağlıyım?**
`devdesk config get api_url` ile adresi kontrol edin.

**Çıktıyı JSON olarak alabilir miyim?**
`--output json` bayrağını veya `DEV_DESK_OUTPUT_FORMAT=json` ortam değişkenini
kullanın.

**Daha ayrıntılı günlük nasıl alırım?**
`devdesk config set log_level debug` çalıştırın ve komutu yeniden deneyin.

## İlgili Belgeler

- [Kurulum](02-kurulum.md)
- [Yapılandırma](03-yapilandirma.md)
- [API Referansı](04-api-referansi.md)
- [CLI Referansı](05-cli-referansi.md)
