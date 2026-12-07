# DevDesk Genel Bakış

DevDesk 2.4.0, yazılım ekiplerinin destek taleplerini projeler altında
topladığı, REST API ve komut satırı arayüzüyle yönetebildiği bir geliştirici
destek masasıdır. Ekipler bir talebi açar, bir projeye atar, yorumlarla
tartışır ve çözüldüğünde kapatır.

> Bu belgeler kurgusal bir ürün için hazırlanmış örnek dokümantasyondur.
> DevDesk 2.4.0 sürümünü esas alır.

## Temel Kavramlar

| Kavram | Tanım |
| --- | --- |
| Workspace | Tek bir DevDesk kurulumundaki projeleri, kullanıcıları ve ayarları kapsayan en üst düzey kapsam. |
| Project | Talep ve yorumların gruplandığı çalışma alanı. Kimliği `project_id` alanında `prj_` önekiyle tutulur. |
| Ticket | Bir destek talebi. Kimliği `ticket_id` alanında `tkt_` önekiyle tutulur. |
| Comment | Bir talebe eklenen yorum. Kimliği `comment_id` alanında `cmt_` önekiyle tutulur. |
| Webhook | Belirli olaylarda dış adrese bildirim gönderen yapılandırma. Kimliği `webhook_id` alanında `whk_` önekiyle tutulur. |

## Bileşenler

DevDesk üç bileşenden oluşur:

1. **API servisi** - `devdesk serve` komutuyla başlatılır. Varsayılan olarak
   `http://127.0.0.1:8080` adresinde dinler ve `/v1` altında REST uç noktaları
   sunar.
2. **Web paneli** - API servisi çalışırken tarayıcıdan projelere ve taleplere
   erişim sağlar.
3. **CLI** - `devdesk` komutu; giriş, yapılandırma, talep ve webhook işlemlerini
   terminalden yürütür.

## Hızlı Başlangıç

DevDesk'i kurun ve yerel API servisini başlatın:

```bash
pip install devdesk
devdesk serve --host 127.0.0.1 --port 8080
```

Başka bir terminalde giriş yapıp bir projeye bağlanın:

```bash
devdesk login
devdesk init --project prj_123
```

İlk talebi oluşturun ve listeleyin:

```bash
devdesk tickets create \
  --title "Giriş ekranında 401" \
  --description "Doğru belirteçle de 401 dönüyor." \
  --priority high

devdesk tickets list --status open
```

## Talep Yaşam Döngüsü

Bir talep şu durumlardan geçer:

```text
open -> in_progress -> resolved -> closed
```

- `open`: Talep oluşturuldu, henüz ele alınmadı.
- `in_progress`: Üzerinde çalışılıyor.
- `resolved`: Çözüm uygulandı, doğrulama bekleniyor.
- `closed`: Talep kapandı. `PATCH /v1/tickets/{ticket_id}` ile yeniden `open`
  durumuna alınabilir.

## Belge Haritası

- [Kurulum](02-kurulum.md)
- [Yapılandırma](03-yapilandirma.md)
- [API Referansı](04-api-referansi.md)
- [CLI Referansı](05-cli-referansi.md)
- [Sorun Giderme](06-sorun-giderme.md)
