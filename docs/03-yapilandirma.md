# DevDesk Yapılandırma

DevDesk ayarları iki dosyada ve ortam değişkenlerinde tutulabilir:

- Genel yapılandırma: `~/.devdesk/config.toml`
- Proje yapılandırması: proje kökündeki `.devdesk.toml`

## Öncelik Sırası

Aynı ayar birden fazla yerde tanımlıysa şu sıra geçerlidir (üstteki kazanır):

1. Komut satırı bayrakları (`--api-url`, `--output`)
2. Ortam değişkenleri
3. Proje dosyası (`.devdesk.toml`)
4. Genel yapılandırma (`~/.devdesk/config.toml`)
5. Yerleşik varsayılanlar

## Ayarlar

| Anahtar | Ortam değişkeni | Varsayılan | Açıklama |
| --- | --- | --- | --- |
| `api_url` | `DEV_DESK_API_URL` | `http://127.0.0.1:8080` | API servisinin adresi. |
| `api_token` | `DEV_DESK_API_TOKEN` | (boş) | Kimlik doğrulama belirteci. |
| `workspace` | `DEV_DESK_WORKSPACE` | `default` | Çalışma alanı adı. |
| `output_format` | `DEV_DESK_OUTPUT_FORMAT` | `table` | CLI çıktısı: `table` veya `json`. |
| `log_level` | `DEV_DESK_LOG_LEVEL` | `info` | `debug`, `info`, `warning` veya `error`. |
| `default_priority` | `DEV_DESK_DEFAULT_PRIORITY` | `normal` | Yeni talepler için varsayılan öncelik. |

## Genel Yapılandırma Dosyası

`~/.devdesk/config.toml` örneği:

```toml
api_url = "http://127.0.0.1:8080"
workspace = "default"
output_format = "table"
log_level = "info"
```

Belirteci yapılandırma dosyasına yazmak yerine `DEV_DESK_API_TOKEN` ortam
değişkenini kullanmanız önerilir. Belirteci komut geçmişine veya paylaşılan
dosyalara eklemeyin.

## Proje Yapılandırma Dosyası

`devdesk init` komutu proje kökünde `.devdesk.toml` oluşturur:

```toml
project_id = "prj_123"
default_priority = "high"
```

`project_id`, talep oluştururken varsayılan proje olarak kullanılır.
`default_priority` değeri `DEV_DESK_DEFAULT_PRIORITY` ortam değişkeniyle
geçersiz kılınabilir.

## Yapılandırma Komutları

Etkin ayarları listeleyin:

```bash
devdesk config list
```

Tek bir ayarı okuyun:

```bash
devdesk config get api_url
```

Bir ayarı değiştirin:

```bash
devdesk config set api_url http://127.0.0.1:8080
devdesk config set output_format json
```

`devdesk config set` genel yapılandırma dosyasını günceller. Proje dosyasını
elle düzenleyebilirsiniz.

## Günlük Kaydı

`log_level` ayarı günlük ayrıntısını belirler. CLI günlükleri varsayılan olarak
`~/.devdesk/logs/devdesk.log` dosyasına yazılır. `devdesk serve` komutu ayrıca
konsola çıktı verir.

Sorun giderirken:

```bash
devdesk config set log_level debug
devdesk serve --host 127.0.0.1 --port 8080
```

## İlgili Belgeler

- [Kurulum](02-kurulum.md)
- [API Referansı](04-api-referansi.md)
- [CLI Referansı](05-cli-referansi.md)
- [Sorun Giderme](06-sorun-giderme.md)
