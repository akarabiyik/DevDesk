# DevDesk Kurulum

Bu belge DevDesk 2.4.0'ı yerel bir makinede kurmayı ve ilk talebi oluşturmayı
anlatır.

## Gereksinimler

- Python 3.10 veya üzeri
- `pip` ya da `pipx`
- DevDesk API servisine erişim (yerel kurulumda `http://127.0.0.1:8080`)

## Kurulum

DevDesk paketini kurun:

```bash
pip install devdesk
```

Kurulumu doğrulayın:

```bash
devdesk --version
```

Beklenen çıktı:

```text
devdesk 2.4.0
```

## API Servisini Başlatma

Yerel geliştirme için API servisini başlatın:

```bash
devdesk serve --host 127.0.0.1 --port 8080
```

Servis varsayılan olarak `http://127.0.0.1:8080` adresinde çalışır. Sağlık
kontrolü:

```bash
curl http://127.0.0.1:8080/v1/health
```

Beklenen yanıt:

```json
{"status": "ok", "version": "2.4.0"}
```

`/v1/health` uç noktası kimlik doğrulama gerektirmez. Diğer uç noktalar için
`Authorization: Bearer <token>` başlığı gerekir.

## Giriş ve Proje Kurulumu

API servisi çalışırken belirtecinizle giriş yapın:

```bash
devdesk login
```

Komut belirteci etkileşimli olarak sorar. Belirteci yapılandırma dosyasına
yazmak istemiyorsanız `DEV_DESK_API_TOKEN` ortam değişkenini kullanın.

Ardından çalışma dizinini bir projeye bağlayın:

```bash
devdesk init --project prj_123
```

Bu komut proje kökünde `.devdesk.toml` dosyasını oluşturur. Proje kimliğini
`devdesk projects list` çıktısından alabilirsiniz.

## İlk Talebi Oluşturma

```bash
devdesk tickets create \
  --title "Giriş ekranında 401" \
  --description "Doğru belirteçle de 401 dönüyor." \
  --priority high
```

Talebi listeleyin:

```bash
devdesk tickets list --status open
```

Tek bir talebin ayrıntılarını görüntüleyin:

```bash
devdesk tickets show tkt_456
```

## Yapılandırmayı Kontrol Etme

Etkin ayarları görmek için:

```bash
devdesk config list
```

API adresini değiştirmek için:

```bash
devdesk config set api_url http://127.0.0.1:8080
```

Ayarların öncelik sırası ve tüm anahtarlar için
[Yapılandırma](03-yapilandirma.md) belgesine bakın.

## Sonraki Adımlar

- [API Referansı](04-api-referansi.md) ile uç noktaları inceleyin.
- [CLI Referansı](05-cli-referansi.md) ile komutları keşfedin.
- Kurulum sırasında hata alırsanız [Sorun Giderme](06-sorun-giderme.md)
  belgesine bakın.
