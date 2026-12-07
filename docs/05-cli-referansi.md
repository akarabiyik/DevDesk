# DevDesk CLI Referansı

`devdesk` komutu DevDesk API'sini terminalden kullanmayı sağlar.

## Kullanım

```text
devdesk [GLOBAL BAYRAKLAR] <komut> [alt komut] [seçenekler]
```

## Global Bayraklar

| Bayrak | Açıklama |
| --- | --- |
| `--api-url URL` | API adresini geçici olarak değiştirir. |
| `--output table\|json` | Çıktı biçimini seçer. |
| `--help` | Komut yardımını gösterir. |
| `--version` | Sürümü yazar. |

## Kimlik ve Yapılandırma

### `devdesk login`

Belirteci etkileşimli olarak sorar ve yapılandırmaya kaydeder. Belirteci
dosyaya yazmak istemiyorsanız `DEV_DESK_API_TOKEN` ortam değişkenini kullanın.

### `devdesk init --project prj_123`

Proje kökünde `.devdesk.toml` dosyasını oluşturur.

### `devdesk config list`

Etkin ayarları gösterir.

### `devdesk config get <anahtar>`

Tek ayarı yazar. Örnek: `devdesk config get api_url`.

### `devdesk config set <anahtar> <değer>`

Genel yapılandırmayı günceller. Örnek:

```bash
devdesk config set output_format json
```

## Projeler

```bash
devdesk projects list
devdesk projects show prj_123
```

## Talepler

### Listeleme

```bash
devdesk tickets list
devdesk tickets list --status open --priority high
devdesk tickets list --project prj_123 --page 2 --page-size 50
```

Seçenekler: `--status`, `--priority`, `--assignee`, `--label`, `--project`,
`--page`, `--page-size`.

### Oluşturma

```bash
devdesk tickets create \
  --title "Giriş ekranında 401" \
  --description "Doğru belirteçle de 401 dönüyor." \
  --priority high \
  --assignee ayse \
  --label auth
```

`--title` zorunludur. `--priority` verilmezse proje veya genel
yapılandırmadaki `default_priority` kullanılır.

### Görüntüleme

```bash
devdesk tickets show tkt_456
```

### Güncelleme

```bash
devdesk tickets update tkt_456 --status resolved
devdesk tickets update tkt_456 --priority urgent --assignee mehmet
```

Güncellenebilir alanlar: `--title`, `--description`, `--status`, `--priority`,
`--assignee`, `--label`.

### Yorum ekleme

```bash
devdesk tickets comment tkt_456 --body "Belirteç süresi dolmuş görünüyor."
```

## Webhook'lar

```bash
devdesk webhooks list
devdesk webhooks create \
  --url https://example.com/devdesk-hook \
  --event ticket.created \
  --event comment.created
devdesk webhooks delete whk_321
```

`--event` birden fazla kez verilebilir. Geçerli olaylar: `ticket.created`,
`ticket.updated`, `comment.created`.

## Sunucu

Yerel API servisini başlatır:

```bash
devdesk serve --host 127.0.0.1 --port 8080
```

Varsayılan adres `http://127.0.0.1:8080` şeklindedir.

## Çıktı Biçimleri

`--output table` insan tarafından okunabilir tablo üretir:

```text
TICKET_ID   STATUS  PRIORITY  TITLE
tkt_456     open    high      Giriş ekranında 401
```

`--output json` makine tarafından işlenebilir JSON üretir:

```json
[{"ticket_id": "tkt_456", "status": "open", "priority": "high", "title": "Giriş ekranında 401"}]
```

## Çıkış Kodları

| Kod | Anlamı |
| --- | --- |
| `0` | Başarılı. |
| `1` | Genel hata. |
| `2` | Kullanım hatası (geçersiz bayrak veya eksik argüman). |
| `3` | Kimlik doğrulama hatası (`401`). |
| `4` | Kaynak bulunamadı (`404`). |

## Örnek İş Akışı

```bash
devdesk login
devdesk init --project prj_123
devdesk tickets create --title "Ödeme hatası" --priority high
devdesk tickets list --status open
devdesk tickets comment tkt_456 --body "Kayıtlar inceleniyor."
devdesk tickets update tkt_456 --status resolved
```

## İlgili Belgeler

- [Yapılandırma](03-yapilandirma.md)
- [API Referansı](04-api-referansi.md)
- [Sorun Giderme](06-sorun-giderme.md)
