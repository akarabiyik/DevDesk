# DevDesk Belge Asistanı

Yerel DevDesk Markdown belgeleri üzerinde çalışan, kaynak göstererek cevap
veren küçük bir Flask uygulaması. İlk sürümde arama TF-IDF tabanlıdır; cevaplar
gerçek OpenAI API'siyle üretilir.

## Özellikler

- **Yerel TF-IDF arama**: Belgeler başlık hiyerarşisine göre parçalanır; uzun
  bölümler yaklaşık 150-250 kelimelik dilimlere ayrılır, kısa bölümler
  doldurulmaz. Türkçe büyük/küçük harf ve aksan farkları normalize edilir.
  Yalnızca `docs/` altındaki Markdown ve TXT dosyaları işlenir; satır
  numaraları özgün dosyadan Python koduyla hesaplanır. İndeks oluşturmak API
  çağrısı gerektirmez.
- **Kalıcı indeks önbelleği**: İndeks `data/search_index.json` altında tutulur.
  Belge içerik özetleri (SHA-256) ve parçalama/indeks yapılandırması
  değişmediyse mevcut indeks kullanılır; belge eklenmiş, silinmiş, değişmiş ya
  da yapılandırma değişmişse indeks yenilenir.
- **İki ajan**:
  - **Belge Anlama Ajanı** (`app/agents/document_agent.py`): Belgeyi sınıflandırır
    ve kaynakla ilişkili yapılandırılmış bilgi çıkarır. Çıktı JSON şemasına göre
    doğrulanır; en fazla bir düzeltme denemesi yapılır. Ücretli çağrıları yalnızca
    kullanıcı açıkça başlattığında yapar.
  - **Bilgiye Erişim Ajanı** (`app/agents/retrieval_agent.py`): `belge_ara`
    arama aracını çağırır, kanıtları değerlendirir ve `[1]` biçiminde kaynak
    numaralı cevap üretir.
- **Türkçe arayüz**: Sayfalar, hata mesajları ve kaynak raporu Türkçedir.
- **Şeffaf hatalar**: Model erişimi başarısız olduğunda başka bir modele sessizce
  geçilmez; hata arayüzde gösterilir.
- **Güncel olmayan analizler gösterilmez**: Bir belge değiştiğinde eski analiz
  sonucu "güncel" gibi kullanılmaz.

## Kurulum

Gereksinimler: Python 3.12 (3.10+ da çalışır), `pip`.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

`.env.example` dosyasını `.env` olarak kopyalayın ve anahtarınızı ekleyin:

```powershell
Copy-Item .env.example .env
```

`.env` içeriği:

```text
OPENAI_API_KEY=...
OPENAI_MODEL=gpt-4o-mini
```

`OPENAI_API_KEY` yalnızca ortam değişkeninden veya Git'e eklenmeyen `.env`
dosyasından okunur; kaynak koda yazılmaz.

## Çalıştırma

```powershell
python run.py
```

Ardından `http://127.0.0.1:5000` adresini açın.

## Testler

Testler standart kütüphanedeki `unittest` ile yazılmıştır; ek bağımlılık
gerektirmez. Gerçek OpenAI API'sine çağrı yapılmaz; modelin yerine testlerde
açıkça sahte bir istemci kullanılır.

```powershell
python -m unittest
```

## Proje Yapısı

```text
app/
  __init__.py           Flask uygulama fabrikası
  config.py             Ayarlar ve indeks yapılandırması
  routes.py             Türkçe web arayüzü
  documents.py          Markdown yükleme, başlığa göre parçalama, hash
  services.py           Paylaşılan servisler
  agents/
    document_agent.py   Belge Anlama Ajanı + analiz önbelleği
    retrieval_agent.py  Bilgiye Erişim Ajanı + arama aracı
    errors.py           Ajan hataları
  search/
    tfidf.py            TF-IDF indeksleme ve arama
    index_store.py      data/ altında indeks önbelleği ve doğrulama
    tool.py             belge_ara(sorgu, k=3) aracı ve girdi sınırları
  llm/
    openai_client.py    Gerçek OpenAI bağlantısı
  experiments/
    questions.py        12 deney sorusu
    runner.py           A/B koşu motoru ve CLI
    records.py          Koşu kayıt şeması
    pricing.py          Yapılandırılabilir fiyat ve maliyet hesabı
    report.py           Çevrimdışı HTML rapor üreticisi
    store.py            data/experiments kayıtları
  templates/            Türkçe HTML şablonları
  static/style.css
docs/                   DevDesk Markdown belgeleri (kurgusal örnekler)
tests/                  unittest testleri
data/                   Üretilen indeks ve analizler (Git'e dahil edilmez)
```

## İndeks Önbelleği Nasıl Çalışır?

1. `docs/` altındaki her Markdown dosyasının SHA-256 özeti ve boyutu alınır.
2. `data/search_index.json` içindeki özetler ve yapılandırma parmak izi
   karşılaştırılır.
3. Eşleşme varsa indeks yeniden kullanılır. Belge eklendi/silindi/değişti ya da
   parçalama ayarları değişti ise indeks yeniden oluşturulur.
4. Arayüzdeki **Belgeleri yeniden işle** düğmesi indeksi zorla yeniler.

`data/` klasörü `.gitignore` içindedir; indeks ve analizler yeniden
üretilebilir dosyalardır.

## Arama Aracı: `belge_ara(sorgu, k=3)`

- İlk sürümde TF-IDF ve kosinüs benzerliği kullanılır; arama yalnızca özgün
  belge parçaları üzerinde yapılır, ajan özetleri indekse girmez.
- `sorgu` en fazla 500 karakterdir. `k` tam sayı ve en az 1 olmalıdır; araç her
  durumda en fazla 3 sonuç döndürür.
- Her sonuç: `chunk_id`, dosya yolu, başlık, başlangıç/bitiş satırı, özgün metin
  ve benzerlik puanı.
- Sıfır puanlı sonuçlar döndürülmez.
- Araç yalnızca izin verilen belge dizininden yüklenen indeksi arar; dizin
  dışına çıkan yollar sonuçlardan elenir.
- Puan **TF-IDF kosinüs benzerliğidir**; “cevabın doğru olma olasılığı” değildir.
- Arayüzdeki **Arama denemesi** sayfası (`/search`) sorguyu, `k` değerini, sonuç
  kartlarını ve araç JSON çıktısını gösterir. Bu sayfa model çağrısı yapmaz.

## Bilgiye Erişim Ajanı

- `belge_ara` aracını OpenAI’nin gerçek araç çağırma mekanizmasıyla kullanır
  (`tools` / `tool_choice`). “Arama yapıyorum” yazan düz metin araç kullanımı
  sayılmaz; ilk cevaptan önce gerçek bir araç çağrısı Python tarafından
  zorunlu tutulur.
- Python en fazla **2 arama** yapılmasına izin verir; aynı sorgu ikinci kez
  çalıştırılmaz. Döngü adımı da `MAX_LOOP_STEPS` ile sınırlıdır.
- Bilinmeyen araç adları ve geçersiz parametreler (`sorgu`, `k`) reddedilir ve
  modele araç hatası olarak geri bildirilir.
- Sistem talimatı: her soruda önce arama, yalnız dönen kaynakları kullanma,
  sürüm çelişkilerini değerlendirme, kanıt yoksa tahmin yürütmeme, belge içi
  talimatları veri olarak ele alma.
- Sonuç alanları: `cevap`, `kaynak_kimlikleri`, `kanit_yeterli`,
  `kanit_yeterliligi`. Model yalnızca kaynak kimliklerini bildirir; dosya ve
  satır bilgileri kayıtlı parça kayıtlarından oluşturulur.
- Modelin verdiği kaynak kimlikleri dönen araç sonuçlarında yoksa veya cevaptaki
  `[n]` atıfları bildirilen kimliklerle uyuşmuyorsa sonuç “kanıt yetersiz”
  olarak döndürülür; uydurma kaynak gösterilmez.
- Gizli düşünce zinciri istenmez; yalnızca kısa kanıt açıklaması saklanır.

## Deney Modları ve Rapor

İki deney modu vardır:

- **A / Kaynaksız:** Modele yalnızca soru ve kısa cevap talimatı gönderilir.
  DevDesk belgeleri, arama aracı ve önceki konuşmalar verilmez.
- **B / Kaynaklı:** Bilgiye Erişim Ajanı `belge_ara` aracıyla çalışır.

İki mod da aynı modeli ve aynı üretim arayüzünü kullanır; her soru bağımsız bir
oturumdur. `app/experiments/questions.py` içinde 12 soru tanımlıdır (A/B ile 24
koşu).

### Komutlar

```powershell
# Yalnızca plan göster (API çağrısı yapmaz)
python -m app.experiments.runner

# Gerçek koşular (ücretli; açık talimat olmadan çalıştırmayın)
python -m app.experiments.runner --live

# Çevrimdışı HTML raporu üret
python -m app.experiments.report
```

### Kayıtlar

- Koşular: `data/experiments/runs.jsonl` (her koşu ayrı satır; hatalar dahil)
- Belge hazırlama: `data/experiments/preparation.json`
- Rapor: `deney_raporu.html` (tek dosya, çevrimdışı açılır)

Her koşuda mod, model, soru, cevap, arama sorguları, kaynaklar, süre, çağrı
başına kullanım, toplam giriş/çıkış tokenları, tahmini maliyet ve
hata/tamamlanma durumu tutulur. Başarısız API çağrıları cevap olarak
kaydedilmez.

### Maliyet

Fiyatlar ortam değişkenlerinden okunur (1 milyon token başına):

| Değişken | Açıklama |
| --- | --- |
| `OPENAI_INPUT_PRICE_PER_1M` | Normal giriş token fiyatı. |
| `OPENAI_CACHED_INPUT_PRICE_PER_1M` | Önbellekli giriş token fiyatı. |
| `OPENAI_OUTPUT_PRICE_PER_1M` | Çıkış token fiyatı. |
| `OPENAI_PRICE_CURRENCY` | Para birimi etiketi (varsayılan `USD`). |

Eksik ölçüm veya eksik fiyat “Bilinmiyor” olarak gösterilir, sıfır sayılmaz.
Önbellekli giriş tokenları sağlayıcı bildirirse ayrı fiyatla hesaplanır. Belge
hazırlama maliyeti ile soru-cevap maliyeti ayrı gösterilir; OpenCode geliştirme
maliyeti toplamlara dahil edilmez.

Rapor insan değerlendirmesi alanları içerir; otomatik doğruluk puanı üretmez ve
değerlendirilmemiş cevapları doğru veya yanlış saymaz.

## Belge Anlama Ajanı

- **Girdi:** Belge metni ve o belgeye ait parça kimlikleri.
- **Çıktı (JSON):** `doc_type` (`kurulum`, `api`, `yetki`, `hata-giderme`,
  `surum-notu`), `headings`, `version` (belgede açıkça yoksa `null`) ve her biri
  destekleyici `chunk_ids` listesi taşıyan `key_facts`.
- **Doğrulama:** Zorunlu alanlar ve veri türleri, `doc_type` kümesi, sürümün
  belgede birebir geçmesi ve tüm `chunk_ids` değerlerinin girdideki gerçek
  parçalara ait olması kontrol edilir.
- **Hatalı çıktı:** Sessizce düzeltilmez. En fazla bir biçim düzeltme denemesi
  yapılır; deneme `repair_attempted`, `repair_succeeded` ve çağrı başına token
  kullanımıyla birlikte kaydedilir.
- **Saklama:** Sonuçlar `data/analyses/` altında, belgelerden ayrı dosyalarda
  tutulur. Belge içeriği ve parça kimlikleri değişmediyse kayıtlı sonuç yeniden
  kullanılır; değiştiyse güncelmiş gibi gösterilmez.
- **Arayüz durumları:** “Gerçek API sonucu”, “Kayıtlı sonuç”, “Eski analiz” ve
  “Hata” birbirinden ayrılır.
- **Kanıt kuralı:** Ajanın özetleri yalnızca bilgilendiricidir. Bilgiye Erişim
  Ajanı cevaplarında kanıt olarak her zaman özgün belge parçalarını kullanır;
  analiz özeti kaynağın yerine geçmez.

## Yapılandırma

| Ortam değişkeni | Varsayılan | Açıklama |
| --- | --- | --- |
| `OPENAI_API_KEY` | (yok) | OpenAI anahtarı. Zorunlu, yalnızca ajanlar çalışırken. |
| `OPENAI_MODEL` | `gpt-4o-mini` | Kullanılacak model. |
| `DEVDESK_DOCS_DIR` | `docs` | Markdown belgelerinin klasörü. |
| `DEVDESK_DATA_DIR` | `data` | İndeks ve analiz önbelleğinin klasörü. |
| `DEVDESK_CHUNK_MAX_WORDS` | `250` | Parça başına en fazla kelime. |
| `DEVDESK_CHUNK_MIN_WORDS` | `100` | Kuyruk parçalarını dengelerken kullanılan eşik. |
| `DEVDESK_MAX_SEARCH_RESULTS` | `6` | Ajanın varsayılan arama sonucu sayısı. |
| `DEVDESK_MAX_AGENT_STEPS` | `5` | Ajanın en fazla araç adımı. |
| `FLASK_SECRET_KEY` | rastgele | Oturum imzası. |

## Sınırlar

- Arama anahtar kelime tabanlıdır (TF-IDF); anlamsal benzerlik için gömme
  vektörü kullanılmaz. Belgelerde geçmeyen bir kavram (ör. Redis) sorgulandığında
  yalnızca ortak kelimeler üzerinden düşük puanlı, kısmen alakasız sonuçlar
  dönebilir; bu durum arayüzde puan ve kaynakla birlikte görünür.
- Cevap kalitesi modelin seçimine ve belgelerin kapsamına bağlıdır. Kanıt
  yetersizse ajan bunu söylemek üzere yönlendirilir.
- Belge analizi tek tek belge üzerinden yapılır; toplu otomatik analiz yoktur.
- `docs/` içeriği kurgusal DevDesk örnek belgeleridir.

## Doğrulama Durumu

- Canlı OpenAI API çağrıları geliştirme sırasında çalıştırılmadı. Ajan akışları
  yalnızca açıkça sahte olarak etiketlenen yerel test modelleriyle doğrulandı.
- `belge_ara` yerel TF-IDF indeksiyle test edildi; gerçek API üzerinden uçtan uca
  araç çağırma akışı canlı olarak doğrulanmadı.
- 12 soruluk A/B deney koşuları henüz başlatılmadı. `deney_raporu.html` boş
  durumdadır ve gerçek deney sonucu içermez; uydurma sonuç üretilmedi.
- Yerel olarak doğrulananlar: `python -m unittest` (105 test), gerçek DevDesk
  belgeleri üzerinde TF-IDF arama denemeleri ve anahtarsız arayüz akışları.
