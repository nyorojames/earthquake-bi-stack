# Türkiye Depremleri İçin AWS Üzerinde Bulut Tabanlı Veri Ambarı ve Raporlama Panosu

**James Nyoro** · Öğrenci numarası 9231118121<br>
Bulut Bilişim dersi, dönem projesi, Aralık 2026<br>
Proje 27: Bulut Veri Ambarı ve Rapor Panosu

Bu belge projenin Türkçe raporudur; İngilizce sürümü [`README.md`](README.md),
PDF kopyası [`docs/rapor.pdf`](docs/rapor.pdf) dosyasındadır.

**Özet.** Bu çalışmada, Türkiye ve yakın çevresinde meydana gelen depremlere
ilişkin iki bağımsız kataloğu, ABD Jeoloji Araştırmaları Kurumu (USGS) ve Afet
ve Acil Durum Yönetimi Başkanlığı (AFAD) kataloglarını, tek bir veri ambarında
bütünleştiren bulut tabanlı bir veri hattı tasarlanmış ve uygulanmıştır. Veriler
Python ile çekilmiş, Amazon S3 üzerinde ham ve işlenmiş olmak üzere iki katmanda
saklanmış, Amazon Athena ile SQL sorgularına açılmış ve Power BI ile
görselleştirilmiştir. 2000–2026 dönemini kapsayan veri kümesi, AFAD'dan 428.637
ve USGS'ten 9.580 deprem kaydı içermektedir. Bulgular, Şubat 2023
Kahramanmaraş depremlerinin kayıt üzerindeki baskın etkisini, depremlerin büyük
çoğunluğunun 30 km'den sığ olduğunu ve iki kurumun aynı depremler için
bildirdiği büyüklüklerin ortalama 0,13 birim farkla tutarlı olduğunu
göstermektedir. Sistemin toplam maliyeti 0,27 $ olmuş ve bu tutarın tamamı
ücretsiz plan kredilerinden karşılanmıştır.

**Anahtar kelimeler:** bulut bilişim, veri ambarı, Amazon S3, Amazon Athena,
ETL, Parquet, Power BI, deprem kataloğu

## 1. Amaç

Türkiye, dünyanın sismik açıdan en aktif ülkelerinden biridir. 6 Şubat 2023
tarihinde Kahramanmaraş bölgesinde dokuz saat arayla 7,8 ve 7,5 büyüklüğünde iki
deprem meydana gelmiştir. Bölgedeki depremler iki kurum tarafından
kataloglanmaktadır: küresel ölçekte çalışan **USGS** (United States Geological
Survey) ve çok daha yoğun bir yerel istasyon ağına sahip ulusal kurum **AFAD**.

Bu projede aşağıdaki sorulara yanıt verebilecek küçük ölçekli bir veri ambarı
geliştirilmiştir: Türkiye'de depremler nerede ve hangi sıklıkta meydana
gelmektedir ve odak derinlikleri nedir? Şubat 2023 deprem dizisi genel tabloyu
nasıl değiştirmiştir? En fazla deprem kaydedilen iller hangileridir? İki kurum
aynı depremi kaydettiğinde, büyüklük değerlerinde uzlaşmakta mıdır?

Proje gereksinimleri; verilerin Python ile alınması, S3'te saklanması, Athena
ile sorgulanması ve en az beş grafik içeren bir Power BI panosunda
sunulmasıdır. Geliştirilen pano, iki sayfada sekiz grafik ve beş KPI kartı
içermektedir.

## 2. Sistem mimarisi

Sistemin genel yapısı Şekil 1'de gösterilmiştir. Veriler üç katmandan
geçmektedir:

| Katman | Konum | Biçim | Kural |
|--------|-------|-------|-------|
| Ham (raw) | `s3://earthquakes-bi-james/raw/` | İndirildiği haliyle CSV ve JSON | Hiçbir zaman değiştirilmez. Her yükleme yeni bir `ingest_date=YYYY-MM-DD/` klasörüne yazılır |
| İşlenmiş (curated) | `s3://earthquakes-bi-james/curated/` | Parquet; ay başına bir dosya, `year=`/`month=` bölümlemesi | Ham veriden her an yeniden üretilebilir. Bir ayın yeniden işlenmesi yalnızca o ayın dosyasının üzerine yazar |
| Sunum (serving) | Athena görünümleri `turkey_events`, `event_matches` | SQL görünümleri; veri saklanmaz | Power BI yalnızca bu görünümleri okur |

```
s3://earthquakes-bi-james/
├── raw/usgs/ingest_date=2026-12-05/events_2023-02.csv
├── raw/afad/ingest_date=2026-12-07/export_2020-01-01_2026-12-06.csv
├── raw/afad/ingest_date=2026-12-07/events_2026-12.json
├── curated/usgs_events/year=2023/month=02/part-0.parquet
├── curated/afad_events/year=2023/month=02/part-0.parquet
└── athena-results/
```

![Sistem mimarisi](docs/architecture_tr.png)

*Şekil 1. Sistem mimarisi. Numaralar, adımların çalıştırılma sırasını
göstermektedir. Kaynak dosya: [`docs/architecture_tr.svg`](docs/architecture_tr.svg).*

Bucket ve katmanları Şekil A1–A3'te gösterilmiştir. Python betikleri yerel bir
bilgisayarda çalıştırılmaktadır; günde bir kez güncellenen bir katalog için bu
yaklaşım yeterlidir. Betiklerin AWS içinde nasıl çalıştırılabileceği 12.
bölümde ele alınmıştır.

## 3. Kullanılan AWS servisleri

| Servis | Projedeki görevi | Seçilme gerekçesi |
|--------|------------------|-------------------|
| **Amazon S3** | Ham indirmeleri, işlenmiş Parquet dosyalarını ve Athena sonuçlarını tek bir özel bucket'ta (`earthquakes-bi-james`) saklar | Düşük maliyetli ve dayanıklı nesne depolama. Athena doğrudan S3'ten okuduğu için ayrı bir veritabanı sunucusuna gerek kalmaz |
| **AWS Glue Data Catalog** | Tablo tanımlarını tutar: `quakes` veritabanı, `usgs_events` ve `afad_events` tabloları, iki görünüm | Athena'nın meta veri deposudur. Yalnızca şemalar saklanır; veriler S3'te kalır |
| **Amazon Athena** | S3'teki Parquet dosyaları üzerinde SQL çalıştırır ve Power BI'ın okuduğu görünümleri sunar | Sunucusuzdur (serverless): başlatılacak, durdurulacak ya da boşta ücretlendirilecek bir kaynak yoktur. Yalnızca taranan veri miktarı üzerinden ücretlendirilir |
| **AWS IAM** | Kök (root) hesap yerine tüm işlemlerde kullanılan `quakes-dev` kullanıcısı; AWS yönetimli `AmazonAthenaFullAccess`, `AmazonS3FullAccess` ve `AWSGlueConsoleFullAccess` politikaları | Kök hesabın günlük kullanımını engeller. Politikalar gerekenden geniştir (bkz. 12. bölüm) |
| **AWS Budgets** | "My Zero-Spend Budget": herhangi bir harcama oluştuğu anda e-posta uyarısı gönderir | Örneğin yanlışlıkla çalıştırılan çok büyük bir sorgu gibi hatalara karşı erken uyarı sağlar |

Tüm kaynaklar **`eu-north-1` (Stockholm)** bölgesinde bulunmaktadır. Athena
çalışma grubu `earthquakes-wg`, maliyeti denetleyen iki ayara sahiptir
(Şekil A6):
- **Sorgu başına 1 GB tarama sınırı.** Daha fazla veri tarayacak bir sorgu
  iptal edilir. İşlenmiş veri kümesinin tamamı yaklaşık 21 MB'tır.
- **Sonuçların `s3://earthquakes-bi-james/athena-results/` konumuna
  yazılması.** Power BI'ın ODBC bağlantısı sonuçlarını bu konuma yazar. Athena
  konsolu ise bucket kökünü gösteren kendi sorgu ayarlarını kullandığından,
  konsol sonuçları `Unsaved/` klasörüne yazılmaktadır.

## 4. Veri kaynakları

**USGS deprem kataloğu.** FDSN olay web servisi
(`https://earthquake.usgs.gov/fdsnws/event/1/query`) API anahtarı gerektirmez ve
kamu malı (public domain) veri sunar. Kapsam, Türkiye'yi çevreleyen bir
dikdörtgen (enlem 35,5–42,5; boylam 25,5–45,0) ve Ocak 2000–Aralık 2026
dönemidir. Sonuç: büyüklükleri 2,1 ile 7,8 arasında değişen **9.580 deprem**.
Servis, 20.000'den fazla olay döndürecek sorguları reddettiği için veriler ay ay
indirilmekte; sınırı aşan bir ay ise iki yarıya bölünmektedir.

**AFAD.** AFAD, kataloğunu `https://deprem.afad.gov.tr/` adresinde
yayımlamaktadır. Kullanım koşulları, verinin gösterildiği her yerde kaynak
belirtilmesini gerektirdiğinden panonun her iki sayfasında kaynak satırı yer
almaktadır.
- Proje tanımında belirtilen eski uç nokta (`EventData/GetEventsByFilter`)
  artık oturum açılmış bir tarayıcı oturumu gerektirmektedir (HTTP 401); bu
  nedenle kullanılmamıştır.
- Güncel genel API (`servisnet.afad.gov.tr/.../apiv2/event/filter`)
  çalışmakla birlikte yalnızca son yaklaşık 10 günün verisini döndürmektedir.
- Bu nedenle geçmiş veriler **AFAD web sitesinin CSV dışa aktarma** özelliğinden
  alınmıştır: UTC seçeneği açık olarak dışa aktarılan ve 04.01.2000–07.12.2026
  dönemini kapsayan dört dosya.
- Sonuç: büyüklükleri 0,3 ile 7,7 arasında değişen **433.609 olay**; bunların
  **428.637'si** Türkiye dikdörtgeni içindedir.

**İki kaynağın birlikte kullanılma gerekçesi.** AFAD, yoğun yerel ağı sayesinde
küresel bir ağın kaçırdığı küçük depremleri de algıladığından USGS'e göre
yaklaşık 45 kat fazla olay kaydetmektedir (medyan büyüklük AFAD'da 1,7, USGS'te
3,7). Her iki kurumun da kaydettiği büyük depremler ise doğrudan
karşılaştırılabilmektedir (bkz. 8. bölüm).

*Veri kaynakları: USGS Earthquake Catalog; AFAD – Türkiye Deprem Veri Merkezi Sistemi.*

## 5. ETL süreci

Tüm kod `etl/` klasöründedir. Yapılandırma, depoya hiçbir zaman eklenmeyen
yerel `.env` dosyasındaki ortam değişkenlerinden (`AWS_REGION`, `S3_BUCKET`,
`ATHENA_WORKGROUP`, `ATHENA_DATABASE`) okunur; `.env.example` dosyası bu
değişkenlerin adlarını ve projenin kaynak adlarını içerir.

### Çıkarma (Extract)

| Betik | Kaynak | Çıktı |
|-------|--------|-------|
| `extract.py` | USGS API | `data/raw/usgs/events_YYYY-MM.csv`, ay başına bir dosya |
| `extract_afad.py` | AFAD API, varsayılan olarak son 14 gün | `data/raw/afad/ingest_date=…/events_YYYY-MM.json` |
| `import_afad_export.py` | AFAD web sitesi CSV dışa aktarımları | Sütunlar ve tarih biçimi doğrulandıktan sonra `data/raw/afad/ingest_date=…/export_<ilk>_<son>.csv` |

- **Üstel geri çekilmeli yeniden deneme.** Ağ hataları, HTTP 429 ve 5xx
  yanıtları, her seferinde daha uzun beklenerek en fazla 5 kez yeniden
  denenir. Diğer 4xx hatalarında ise işlem hemen durdurulur; çünkü hatalı bir
  isteğin tekrarlanması sonucu değiştirmez.
- **Atomik yazma.** Her dosya önce `.part` uzantısıyla yazılır ve ancak
  tamamlandığında yeniden adlandırılır; böylece bir çökme, tamamlanmış gibi
  görünen yarım bir dosya bırakmaz.
- **Kaldığı yerden devam edebilme.** Daha önce indirilmiş aylar atlanır; hâlâ
  büyümekte olan içinde bulunulan ay ise her çalıştırmada yeniden indirilir.
  Ücretsiz genel API'ye yük bindirmemek için istekler arasında bir saniye
  beklenir.

USGS'in tüm geçmişi tek bir çalıştırmada indirilmiştir: 324 ay, 0 hata.

### Yükleme (Load)

`load.py`, yerel ham dosyaları `s3://…/raw/<kaynak>/ingest_date=<bugün>/`
konumuna yükler. Her dosyanın MD5 özetini S3'teki en güncel kopyayla karşılaştırır
ve yalnızca yeni ya da değişmiş dosyaları yükler; dolayısıyla betik ikinci kez
çalıştırıldığında hiçbir dosya yüklenmez. Ham dosyaların üzerine hiçbir zaman
yazılmaz ve bu dosyalar silinmez: değişen bir dosya yeni bir `ingest_date`
klasörüne yazılır ve böylece indirilen her sürüm korunur. İşlenmiş katmanın
yeniden üretilebilirliği bu kurala dayanmaktadır.

### Dönüştürme (Transform)

`transform.py`, ham dosyaları S3'ten okur ve her iki kaynak için aynı şemayla
`curated/` altına ay başına bir Parquet dosyası yazar:

| Sütun | Tür | Açıklama |
|-------|-----|----------|
| `event_id`, `source` | string | Kurumun kendi kimliği; `USGS` veya `AFAD` |
| `event_time_utc` | timestamp | Her zaman UTC |
| `latitude`, `longitude`, `depth_km` | double | Derece, km |
| `magnitude`, `magnitude_type` | double, string | Bilinmiyorsa null; `mw`, `ml`, `md`, `mb` vb. |
| `place` | string | Kurumun kendi tanımı, örneğin "14 km NNE of Gökçeada, Turkey" |
| `region` | string | Temizlenmiş etiket: Türkiye'deki il; aksi halde İngilizce ülke ya da deniz adı |

Bölüm sütunları `year` ve `month`, klasör adlarından türetilir.

**Tespit edilen veri kalitesi sorunları ve çözümleri:**

| Sorun | Çözüm |
|-------|-------|
| USGS, aynı olayın güncellenmiş sürümlerini döndürmektedir | En güncel sürüm tutulur. Athena denetimi: her iki tabloda da yinelenen kimlik sayısı 0 |
| 122 USGS ve 151 AFAD olayının büyüklüğü **0**'dır; bu değer "hesaplanmadı" anlamında bir yer tutucudur (Athena denetimiyle bulunmuştur, Şekil A9) | Ortalamaları aşağı çekmemesi için null yapılmıştır |
| 2000–2003 dönemine ait 92 USGS olayında hiç büyüklük bilgisi yoktur | Büyüklüğü null olarak korunmuştur |
| AFAD zamanları Türkiye yerel saatinde (UTC+3) olabilir | UTC seçeneği açık olarak dışa aktarılmış ve ardından **doğrulanmıştır**: her iki katalogda bulunan depremler için zaman farkı 3 saat değil, 0 saniye etrafında toplanmaktadır |
| `region` alanı farklı anlamlar taşımaktadır: USGS'te "Gökçeada, Turkey" (en yakın yerleşim), AFAD'da "Çanakkale" (il), AFAD'da Türkçe deniz ve ülke adları ("Ege Denizi", "Suriye") | Her iki kaynak için tek bir etiket sistemi oluşturulmuştur (aşağıda açıklanmıştır) |
| USGS, yer adlarında ı, ğ, ş yerine `?` yazmaktadır ("Ku?adas?") | Tek bir adın uyduğu durumlarda AFAD'ın yazımıyla düzeltilmiştir ("Kuşadası"): 1.783 satırın 1.366'sı |
| AFAD CSV dosyasında boylam enlemden önce gelir; dosya bir bayt sırası işaretiyle (BOM) başlar ve Windows satır sonları kullanır | Sütunlar konumlarına göre değil adlarına göre eşlenmiş; dosya `utf-8-sig` olarak okunmuştur |

**`region` alanının uyumlaştırılması.** AFAD her olayı bir Türkiye iline;
denizdeki ya da yurt dışındaki olayları ise en yakın ile, bir denize ya da bir
ülkeye atamaktadır. USGS'te il bilgisi bulunmadığından, bir USGS olayına
**25 km içindeki en yakın AFAD olayının** bölgesi atanmıştır; böylece AFAD'ın
430.000 olayı ayrıntılı bir il etiketleri haritası işlevi görmektedir. Her iki
kurumca kaydedilen 5.528 deprem üzerinde yapılan denetimde bu yöntem,
olguların **%92,7'sinde** AFAD ile aynı ili vermiştir. Geri kalan olgular, iki
kurumun episantırı birkaç km farklı konumlandırdığı il sınırlarının
yakınındadır; örneğin USGS, 2023 ana şokunu AFAD'ın konumunun 6 km güneyinde,
sınırın öte yanında Gaziantep'te konumlandırmaktadır. Bu eşleme nedeniyle AFAD
dönüşümü USGS dönüşümünden önce çalıştırılmaktadır.

### ETL başarısız olursa ne olur?

| Hata | Etkisi | Kurtarma |
|------|--------|----------|
| Çıkarma sırasında ağ veya API hatası | 5 kez yeniden denenir; ardından ay başarısız olarak kaydedilir ve diğer aylarla devam edilir | Aynı komut yeniden çalıştırılır; tamamlanan aylar atlanır |
| Dosya yazılırken çökme | Yalnızca göz ardı edilen bir `.part` dosyası kalır | Komut yeniden çalıştırılır |
| Yüklemenin yarıda kesilmesi | Henüz yüklenmemiş dosyalar S3'te eksik kalır | `load.py` yeniden çalıştırılır; zaten yüklenmiş dosyalar özet karşılaştırmasıyla atlanır |
| Bir ayın dönüştürülememesi | Hata kaydedilir; diğer aylar yazılır; betik hata koduyla sonlanır | Sorun giderilir ve o ay `--start`/`--end` ile yeniden işlenir |
| Dönüştürmenin yarıda kesilmesi | Bazı aylar yeni, diğerleri eski haldedir. Her S3 yazımı bir dosyanın tamamını değiştirdiğinden yarım yazılmış dosya oluşmaz | Komut yeniden çalıştırılır: aylar eklenmez, üzerine yazılır; dolayısıyla yineleme oluşmaz |

Tüm bu davranışların ardındaki tasarım ilkesi şudur: **ham katman yalnızca
eklemeye açıktır, işlenmiş katman ise gözden çıkarılabilir.** İşlenmiş
katmandaki her sorun, dönüşümün ham veriden yeniden çalıştırılmasıyla giderilir.

### Neden Parquet ve neden bölümleme?

- **Sütun tabanlı depolama.** Athena yalnızca sorgunun kullandığı sütunları
  okur. En çok deprem kaydedilen AFAD illerini veren sorgu, 19 MB'lık bir
  tablonun yalnızca `region` sütununu okuduğu için 470 KB taramıştır. Athena
  taranan veri üzerinden ücretlendirdiğinden bu durum maliyeti doğrudan düşürür.
- **Tür bilgisi ve sıkıştırma.** Zamanlar timestamp, büyüklükler sayı olarak
  saklandığından sorgu sırasında ayrıştırma yapılmaz. AFAD'ın ham dosyaları
  40,9 MB iken Parquet karşılığı 19,0 MB'tır. (Ödünleşim: USGS'te ayda yalnızca
  yaklaşık 30 olay bulunduğundan sıkıştırma kazanç sağlamamaktadır; 1,6 MB
  CSV'ye karşılık 2,5 MB Parquet. Sütun budama sayesinde sorgular yine de daha
  az veri tarar.)
- **Bölümleme taranan veriyi azaltır.** `WHERE year = 2023 AND month = 2`
  koşullu bir sorgu yalnızca ilgili klasörü okur: 151 KB yerine 7,3 KB
  (Şekil A10).
- **Bölümleme yeniden çalıştırmaları idempotent kılar.** Dönüşüm, her ay için
  tam olarak bir dosyanın yerine yenisini yazdığından yeniden çalıştırmalar
  yinelenen kayıt üretmez.
- **Bölüm projeksiyonu (partition projection).** Athena, klasör adlarını tablo
  tanımındaki kurallardan (2000–2030 yılları, 01–12 ayları) hesaplar; bu
  sayede yeni aylar, `MSCK REPAIR TABLE` adımına gerek kalmadan hemen
  sorgulanabilir.

## 6. Athena katmanı

Tüm SQL dosyaları `sql/` klasöründe, çalıştırılma sırasına göre numaralandırılmış
olarak bulunmaktadır (Şekil A7, A8, A11).

| Dosya | Oluşturduğu nesne |
|-------|-------------------|
| `01_create_usgs_events.sql` | `quakes` veritabanı; `curated/usgs_events/` üzerinde bölüm projeksiyonlu `usgs_events` harici tablosu |
| `02_check_usgs_events.sql` | Denetimler: toplamlar, yinelenen kayıtlar, yıllara göre olaylar, bölüm budama, büyüklük yer tutucuları |
| `03_create_afad_events.sql` | Aynı yapıda `afad_events` harici tablosu |
| `04_create_turkey_events_view.sql` | `turkey_events` görünümü: Türkiye dikdörtgenine süzülmüş iki kaynak (UNION ALL) |
| `05_create_event_matches_view.sql` | `event_matches` görünümü: her iki katalogdaki aynı deprem |
| `06_check_afad_and_views.sql` | AFAD ve görünümler için denetimler |

"Harici tablo" (external table), Athena'nın yalnızca tablo tanımını sakladığı
anlamına gelir; bir tablonun silinmesi hiçbir veriyi silmez.

**`turkey_events`** görünümü `event_date` (UTC tarih), `event_month` (ayın ilk
günü) ve `event_hour_local` (Türkiye saat dilimindeki saat) alanlarını ekler.
Bu alanların SQL'de hesaplanması, mantığı Power BI dosyası yerine depoda tutar
ve Power BI'ın sütun deposunu hafifletir: zaman damgasında yaklaşık 428.000,
tarih alanında ise yalnızca yaklaşık 9.800 farklı değer bulunur.

**`event_matches`** görünümü, bir USGS olayını en fazla **60 saniye ve 50 km**
uzaklıktaki (`great_circle_distance`) bir AFAD olayıyla eşleştirir ve en yakın
çifti tutar. Yalnızca bir zaman penceresi üzerinden yapılan birleştirme,
Athena'nın her USGS olayını her AFAD olayıyla, yani yaklaşık 4 milyar çifti
karşılaştırmasına yol açardı. Aynı UTC tarihi koşulunun da eklenmesi, sorguyu
Athena'nın gün gün bölebildiği bir eşitlik birleştirmesine dönüştürür; bunun
bedeli, gece yarısının iki farklı yanında kalan çiftlerin (yaklaşık %0,1)
kaçırılmasıdır. Sonuç: **5.528 eşleşen deprem**.

## 7. Gösterge panosu

Power BI Desktop, Athena'ya Amazon Athena ODBC sürücüsü (2.x) ve `quakes-athena`
adlı bir Sistem DSN'i üzerinden bağlanmaktadır. Bu bağlantı, `aws configure`
ile oluşturulan IAM profilini kullanarak kimlik doğrular; bu nedenle Power BI
dosyasında hiçbir anahtar saklanmaz. Pano dosyası
`dashboard/Earthquakes Analysis.pbix`, ölçüler `dashboard/measures.dax`, kurulum
kılavuzu ise `docs/dashboard.md` dosyasındadır. Pano arayüzü İngilizce
hazırlanmıştır.

![Genel bakış sayfası](docs/screenshots/dashboard_overview.png)

*Şekil 2. Sayfa 1, Genel Bakış (`turkey_events`): (1) M3,5+ depremlerin
büyüklüğe göre boyutlandırıldığı kabarcık harita, (2) aylık olay sayısı, (3) 0,5
genişliğinde sınıflarla büyüklük dağılımı, (4) M3,5+ depremler için derinlik ve
büyüklük ilişkisi, (5) en çok olay kaydedilen 10 bölge, (7) toplam olay, en
güçlü deprem ve ortalama büyüklük KPI kartları; kaynak, büyüklük aralığı ve
tarih aralığı dilimleyicileri.*

![USGS ve AFAD karşılaştırma sayfası](docs/screenshots/dashboard_comparison.png)

*Şekil 3. Sayfa 2, USGS ve AFAD karşılaştırması (`event_matches`,
`turkey_events`): (6) aynı deprem için AFAD büyüklüğüne karşı USGS büyüklüğü,
AFAD büyüklük türüne göre renklendirilmiş ve eğilim çizgili; (6) büyüklük türü
çiftlerine göre ortalama fark; (7) eşleşen olay sayısı ve ortalama fark KPI
kartları; kaynaklara göre yıllık olay sayısı (logaritmik ölçek).*

Numaralar, proje tanımındaki pano öğelerine karşılık gelmektedir; yedi öğenin
tamamı karşılanmıştır. Tasarım kararları:

- **DirectQuery yerine Import modu.** Power BI veriyi her yenilemede bir kez
  yükler; bu işlem yaklaşık 35 MB tarar ve yaklaşık 0,0002 $ tutar. Sonrasındaki
  her tıklama anında ve ücretsiz gerçekleşir. DirectQuery modunda ise her
  dilimleyici değişikliği, her biri en az 10 MB üzerinden ücretlendirilen ve 1–2
  saniye süren yeni Athena sorguları gönderirdi.
- **Sayfa 1'de tek seferde tek kaynak.** İki kurum aynı depremlerin önemli bir
  kısmını kaydettiğinden, kaynakların toplanması bu depremlerin iki kez
  sayılmasına yol açardı; bu nedenle kaynak dilimleyicisi tek seçimlidir.
- **Harita ve derinlik grafiğinde M3,5+ süzgeci.** Azure Maps en fazla 30.000,
  dağılım grafiği ise en fazla 10.000 nokta çizer. M3,5+ düzeyinde 8.584 AFAD ya
  da 5.692 USGS olayı bulunduğundan hiçbir nokta sessizce örneklemeyle
  dışarıda bırakılmaz.
- **Yıllık olay sayısında logaritmik ölçek**, çünkü AFAD'da yaklaşık 45 kat
  fazla olay bulunmaktadır.

## 8. Bulgular

Tüm sayılar Türkiye dikdörtgeni ve Ocak 2000–Aralık 2026 başı dönemi içindir.

| | AFAD | USGS |
|---|---:|---:|
| Olay sayısı | 428.637 | 9.580 |
| Medyan / ortalama büyüklük | 1,7 / 1,88 | 3,7 / 3,75 |
| Büyüklüğü 5+ / 6+ olanlar | 217 / 16 | 311 / 29 |
| En güçlü deprem | 7,7, Kahramanmaraş, 06.02.2023 | 7,8, Gaziantep, 06.02.2023 |
| En çok olay kaydedilen bölgeler | Muğla, Balıkesir, Malatya, İzmir, Kahramanmaraş | Muğla, İzmir, Çanakkale, Antalya, Ege Denizi |

1. **Şubat 2023 dizisi kayda egemendir.** AFAD, yalnızca Şubat 2023'te yaklaşık
   13.100 olay kaydetmiştir; 2017–2022 döneminde tipik bir ayda bu sayı yaklaşık
   1.400'dür. 2000'den bu yana kaydedilen tüm AFAD olaylarının %16'sı 2023
   yılına aittir. 6 Şubat'ı izleyen üç haftada en aktif iller Kahramanmaraş
   (5.542 olay), Malatya, Adıyaman ve Hatay olmuş ve Doğu Anadolu Fayı'nın
   izini sürmüştür.
2. **Sürekli etkinlik ve deprem dizileri.** Güneybatı Ege kıyısındaki Muğla,
   tüm döneme yayılan etkinliğiyle listenin başındadır: olaylarının yalnızca
   %15'i Şubat 2023 sonrasına aittir. Listedeki diğer illerin çoğu ise
   konumlarını tekil dizilere borçludur: Kahramanmaraş olaylarının %84'ü ve
   Malatya olaylarının %73'ü 6 Şubat 2023 sonrasında meydana gelmiştir;
   Balıkesir olaylarının %75'i ise Sındırgı dizisine aittir (10 Ağustos 2025'te
   M6,1 ve 27 Ekim 2025'te ikinci bir M6,1). AFAD'ın on altı M6+ olayından on
   ikisi 35°D boylamının batısındadır.
3. **Bölgedeki depremler sığdır.** AFAD olaylarının %99'u ve USGS olaylarının
   %85'i 30 km veya daha sığ derinliktedir. Yaklaşık 190 km'ye kadar inen derin
   depremler çoğunlukla Antalya altında ve güneybatı kıyılarının açığında,
   Afrika levhasının Anadolu'nun altına daldığı bölgede yer almaktadır.
4. **Zaman içindeki değişimi jeoloji değil algılama kapasitesi
   belirlemektedir.** AFAD'ın yıllık olay sayısı 2005'teki yaklaşık 8.500'den
   2025'te 47.000'e yükselmiştir (2023 zirvesi hariç); bu artış daha fazla
   deprem olduğunu değil, daha fazla istasyonun daha küçük olayları
   algıladığını yansıtmaktadır. USGS'in sayısı ise 2008'deki 718'den 2009'da
   44'e düşmüştür; bu, USGS'in kendi kataloğundaki bir değişikliktir (büyük
   olasılıkla bölgesel ağlardan gelen küçük olayların kataloğa alınmasına son
   verilmiştir; makul ancak doğrulanmamış bir açıklama). AFAD, M2'nin altındaki
   olayları gece yaklaşık %30 daha sık kaydetmekte, M3+ olaylar ise gün içine
   eşit dağılmaktadır: küçük depremler, trafik ve sanayinin sessizleştiği
   saatlerde daha kolay algılanır. Yerel saatle 12.00'deki küçük olay
   yoğunlaşması büyük olasılıkla taş ocağı patlamalarından kaynaklanmaktadır.
5. **Kurumlar genel olarak uzlaşmakta, ancak sistematik bir fark
   bulunmaktadır.** Her iki kurumca kaydedilen 5.528 depremde USGS büyüklüğü
   ortalama **0,13 birim daha yüksektir**. Açığa çıkan enerjiyi ölçen moment
   büyüklükleri (Mw) en iyi uyumu göstermektedir (USGS Mwr ile AFAD Mw arasında
   −0,07; Mww ile Mw arasında +0,04). Hızlı hesaplanan yerel ve süre
   büyüklükleri ise daha fazla farklılık göstermektedir (ml ile md arasında
   +0,19; md ile md arasında +0,16). Eğilim çizgisi, USGS değerlerinin özellikle
   küçük depremlerde yüksek olduğunu göstermektedir. En güçlü depremler:
   Pazarcık 7,8'e karşı 7,7; Elbistan 7,5'e karşı 7,6; Sisam–İzmir (2020) 7,0'a
   karşı 6,6.

## 9. Maliyet

Athena, eu-north-1 bölgesinde **taranan TB başına 5,00 $** ücretlendirir ve
sorgu başına en az 10 MB faturalandırır; DDL komutları ve başarısız sorgular
ücretsizdir. S3 Standard depolamanın maliyeti GB-ay başına 0,023 $ ve düşük
tutarlı istek ücretleridir. Her sorgu, çalışma süresi ve taranan veri miktarıyla
birlikte `docs/cost_log.md` dosyasına kaydedilmiştir; ayrıntılı tablolar Ek B'de
yer almaktadır.

| | Maliyet |
|---|---:|
| Athena: 22 denetim sorgusu ve yaklaşık 5 Power BI yenilemesi | yaklaşık 0,002 $ |
| S3: 65 MB depolama, yaklaşık 8.000 istek | yaklaşık 0,02 $ |
| Glue Data Catalog: birkaç tanım, crawler yok | 0 $ (ücretsiz kullanım kotası) |
| **Toplam, tahmini** | **0,05 $'ın altında** |
| **Toplam, gerçekleşen** | **0,27 $** ücretsiz plan kredisi; **0,00 $** tahsil edilmiştir |

Hesap **AWS Free plan** üzerindedir: kullanım promosyon kredilerinden
karşılanır ve hesaptan hiçbir zaman ücret tahsil edilmez. Cost Explorer
(13 Aralık 2026), hesabın kullandığı 7 servis genelinde **0,00 $** net maliyet
göstermektedir (Şekil B1). Kullanım bedeli olan **0,27 $** kredilerden
karşılanmış ve 119,73 $ kredi kalmıştır (Şekil B2). Tahmin yalnızca veri
hattının kendi sorgularını ve depolamasını liste fiyatlarıyla kapsamaktadır;
aradaki fark hesaptaki diğer kullanımlardan kaynaklanmaktadır.

En büyük sorgu bile bir sentin yüzde birinden az tutmaktadır; veri küçük olduğu
ve Parquet taramayı daralttığı için maliyeti 10 MB'lık asgari ücret belirler. **Daha
büyük ölçekte** de tasarım düşük maliyetli kalır; çünkü maliyet saklanan veriye
değil taranan veriye bağlıdır: 1.000 kat daha fazla veriyle (20 GB Parquet) tüm
tabloyu tarayan bir sorgu yaklaşık 0,10 $ tutar ve 1 GB sınırı, hiçbir sorgunun
yanlışlıkla bundan fazlasını taramasına izin vermez.

## 10. Güvenlik

- **Özel bucket.** Block Public Access (genel erişim engeli) dört ayarıyla
  birlikte açıktır (Şekil A4). Hiçbir nesne herkese açık değildir; Power BI
  verileri IAM kimlik bilgileriyle Athena üzerinden okur.
- **Durağan veride şifreleme**, bucket varsayılanı olan S3 yönetimli anahtarlarla
  (SSE-S3) sağlanmaktadır (Şekil A5). **Aktarım sırasında şifreleme:** tüm AWS
  ve API çağrıları HTTPS kullanır. S3'e giden HTTPS trafiğine müdahale eden bir
  ağda, kimlik bilgilerini açığa çıkaracak olan sertifika denetimlerini kapatmak
  yerine başka bir ağ kullanılmıştır.
- **Kök hesap kullanılmamaktadır.** Tüm işlemler `quakes-dev` IAM kullanıcısıyla
  yapılmaktadır (Şekil A12). Bu kullanıcıya atanan üç AWS yönetimli "tam erişim"
  politikası hızlı kurulum sağlamıştır; ancak `AmazonS3FullAccess` yalnızca bu
  bucket'ı değil, hesaptaki tüm bucket'ları kapsamaktadır. Daha dar kapsamlı
  alternatif 12. bölümde açıklanmıştır.
- **Depoda gizli bilgi bulunmamaktadır.** Kimlik bilgileri yerel AWS profilinde
  (`aws configure`) tutulmaktadır. `.gitignore` dosyası `.env`, `*.pem`,
  `.aws/` ve yerel verileri hariç tutar; ODBC DSN'i IAM profilini kullandığından
  Power BI dosyası da anahtar içermez.
- **Maliyet korumaları.** Free plan, kredilerin ötesinde ücretlendirilemez; buna
  ek olarak sıfır harcama bütçesi herhangi bir harcama oluştuğunda e-posta
  gönderir (Şekil A13) ve çalışma grubunun sorgu başına 1 GB sınırı kontrolden
  çıkan sorguları durdurur.

## 11. Kurulum ve çalıştırma

Gereksinimler: Python 3.11+, 3. bölümde belirtilen bucket, Athena çalışma grubu ve
Glue veritabanına sahip bir AWS hesabı ve `aws configure` ile tanımlanmış AWS
kimlik bilgileri. Komutlar Windows PowerShell içindir (macOS/Linux'ta
`source .venv/bin/activate` ve `cp` kullanılır).

```bash
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
copy .env.example .env                     # projenin kaynak adları

python etl/extract.py                      # USGS, ay ay
python etl/load.py                         # yeni veya değişmiş dosyaları raw/ altına yükler

# AFAD: kataloğu https://deprem.afad.gov.tr/ adresinden CSV olarak dışa aktarın
# (UTC seçeneği açık, Türkiye süzgeci, dosya başına en fazla yaklaşık 10 yıl)
python etl/import_afad_export.py `
    $env:USERPROFILE\Downloads\data.csv $env:USERPROFILE\Downloads\data_1.csv `
    $env:USERPROFILE\Downloads\data_2.csv $env:USERPROFILE\Downloads\data_3.csv
python etl/extract_afad.py                 # API'den son 14 gün
python etl/load.py --source afad

python etl/transform.py --source afad      # önce AFAD: USGS bölgeleri bunu kullanır
python etl/transform.py
```

Ardından `sql/01`–`sql/06` dosyaları Athena konsolunda (`earthquakes-wg` çalışma
grubunda) çalıştırılır ve pano `docs/dashboard.md` dosyasında açıklandığı gibi
oluşturulur ya da yenilenir.

| Klasör | İçerik |
|--------|--------|
| `etl/` | Çıkarma, yükleme ve dönüştürme betikleri |
| `sql/` | Çalıştırılma sırasıyla Athena tabloları, görünümleri ve denetim sorguları |
| `dashboard/` | Power BI dosyası ve DAX ölçüleri |
| `docs/` | Mimari diyagram, rapor PDF'leri, pano kurulum kılavuzu, maliyet kaydı, ekran görüntüleri |

## 12. Kısıtlar ve gelecek çalışmalar

- **AFAD geçmişinin elle alınması.** AFAD'ın genel API'si yalnızca yaklaşık 10
  günlük veri döndürdüğünden geçmiş veriler web sitesi dışa aktarımlarından
  alınmıştır. `extract_afad.py` en az 10 günde bir çalıştırıldığında katalog,
  yeni dışa aktarıma gerek kalmadan güncel tutulabilir.
- **Dizüstü bilgisayarda çalışma.** Zamanlanmış bir veri hattı için aynı
  betikler, Amazon EventBridge ile günlük tetiklenen AWS Lambda fonksiyonları
  olarak çalıştırılabilir; dönüşüm ise `raw/` altına gelen yeni dosyalarla
  tetiklenebilir.
- **Sınırlara yakın bölge ataması.** USGS olaylarının yaklaşık %7'si komşu ilin
  etiketini almaktadır; il sınırı poligonları kesin sonuç verecektir.
- **Düzeltilemeyen yer adları.** AFAD'ın hiç kullanmadığı adlar olduğundan 417
  USGS yer adı `?` karakterini korumaktadır; GeoNames gibi bir yer adları
  sözlüğü kalanları düzeltebilir.
- **Gece yarısında eşleştirme.** `event_matches`, 00.00 UTC'nin iki yanına düşen
  çiftleri (yaklaşık %0,1) kaçırmaktadır.
- **Küçük dosyalar.** Ayda yaklaşık 30 olay içeren USGS için yıllık bölümleme
  daha verimli olurdu; mevcut düzen ise iki kaynağı özdeş ve kolay açıklanabilir
  tutmaktadır.
- **Geniş IAM yetkileri.** Özel bir politika, `quakes-dev` kullanıcısını
  `earthquakes-bi-james` üzerindeki S3 işlemleriyle, `earthquakes-wg` üzerindeki
  Athena işlemleriyle ve `quakes` veritabanı üzerindeki Glue işlemleriyle
  sınırlayabilir.
- **Athena sonuçlarının birikmesi.** Konsol sonuçlarının da `athena-results/`
  altına yazılması ve bunları 7 gün sonra silen bir S3 yaşam döngüsü kuralı,
  depolama miktarını sabit tutar.

## 13. Sistemin sürdürülmesi

AWS kaynakları, veri hattının gösterilmeye ve geliştirilmeye devam edebilmesi
için proje sonrasında da korunmaktadır. Maliyet neredeyse sıfırdır: S3'te yaklaşık
65 MB (ayda yaklaşık 0,002 $) bulunur ve kendiliğinden çalışan bir bileşen yoktur. Bütçe uyarısı, 1 GB
sorgu sınırı ve Free plan etkin kalmaktadır. Proje kullanılmadığında
`quakes-dev` kullanıcısının erişim anahtarları devre dışı bırakılır;
`athena-results/` ve `Unsaved/` klasörleri ise yeniden üretilebilir olduklarından
istenildiği zaman boşaltılabilir.

**Tüm kaynakların silinmesi** için şu sıra izlenir: (1) Athena'da görünümler,
tablolar ve veritabanı silinir (`DROP VIEW quakes.event_matches`,
`DROP VIEW quakes.turkey_events`, `DROP TABLE quakes.afad_events`,
`DROP TABLE quakes.usgs_events`, `DROP DATABASE quakes`), ardından
`earthquakes-wg` çalışma grubu silinir; (2) `earthquakes-bi-james` bucket'ı
boşaltılıp silinir; (3) `quakes-dev` kullanıcısının erişim anahtarları, ardından
kullanıcının kendisi silinir; (4) son fatura geldikten sonra bütçe silinir;
(5) Windows'ta `quakes-athena` DSN'i ve yerel AWS profili silinir. Sistemin
tamamı, verileri yeniden indiren betikler ve `sql/` dosyalarıyla bu depodan
yeniden kurulabilir.

## 14. Yapay zekâ kullanım beyanı

Bu proje, Anthropic'in geliştirdiği yapay zekâ kodlama asistanı **Claude Code**
yardımıyla, proje boyunca bir sohbet arayüzü üzerinden gerçekleştirilmiştir.

**Yapay zekâ asistanının katkıları:** Proje tanımına uygun olarak Python
betiklerinin, SQL dosyalarının, DAX ölçülerinin, belgelerin ve mimari diyagramın
ilk sürümlerini yazmış ve talep üzerine revize etmiştir. Kodu, benim
çalıştırmamdan önce örnek veriler ve benzetimli bir S3 ortamıyla test etmiştir.
AFAD API'sini incelemiş ve ağımdaki HTTPS müdahalesinden kaynaklanan Power BI
bağlantı hatası gibi sorunların tanılanmasına yardımcı olmuştur. Tasarım seçenekleri (Parquet, bölüm
projeksiyonu, Import modu, bölge eşlemesi) önermiş ve bunların ödünleşimlerini
açıklamıştır. Bu raporun İngilizce taslağını hazırlamış ve Türkçeye çevirmiştir.

**Benim katkılarım:** AWS hesabını kurdum (IAM kullanıcısı, bütçe uyarısı, S3
bucket'ı, Athena çalışma grubu, Glue veritabanı). Tüm betikleri ve sorguları kendi
bilgisayarımda ve AWS hesabımda çalıştırdım ve sonuçları Athena konsolunda
denetledim. AFAD dışa aktarımlarını indirdim ve veri kapsamını belirledim.
Çıktılardaki sorunları tespit ederek düzeltilmelerini istedim (büyüklüğü 0 olan
yer tutucu değerler, tutarsız `region` etiketleri, yer adlarındaki `?`
karakterleri). Power BI panosunu oluşturdum. Kodu ve raporu gözden geçirdim; her
bölümünü açıklayabilirim.

Rapordaki tüm veriler, sayılar ve ekran görüntüleri kendi AWS hesabımdaki
çalıştırmalardan elde edilmiştir; geliştirme sürecinin tamamı deponun commit
geçmişindedir.

## Ek A: AWS konsol ekran görüntüleri

Tüm ekran görüntüleri projenin kendi AWS hesabından alınmıştır. Görüntüyü tam
boyutta görmek için üzerine tıklayınız.

| | |
|---|---|
| <img src="docs/screenshots/console_s3_bucket.png" width="100%"><br>**A1.** S3 bucket'ının üst düzeyi. `Unsaved/` klasörü, Athena konsolunda çalıştırılan sorguların sonuçlarını içerir | <img src="docs/screenshots/console_s3_raw.png" width="100%"><br>**A2.** Ham katman: ilk USGS yüklemesi, `raw/usgs/ingest_date=2026-12-05/` altında 324 aylık CSV dosyası |
| <img src="docs/screenshots/console_s3_partitions.png" width="100%"><br>**A3.** İşlenmiş katman: `curated/usgs_events/` altında her yıl için bir `year=` klasörü ve her birinin içinde `month=` klasörleri | <img src="docs/screenshots/console_s3_block_public.png" width="100%"><br>**A4.** Block Public Access: dört ayarın tamamı açık |
| <img src="docs/screenshots/console_s3_encryption.png" width="100%"><br>**A5.** Varsayılan şifreleme: SSE-S3 | <img src="docs/screenshots/console_athena_workgroup.png" width="100%"><br>**A6.** `earthquakes-wg` çalışma grubu: taranan veri sınırı 1 GB |
| <img src="docs/screenshots/console_athena_tables.png" height="230"><br>**A7.** `quakes` veritabanı: bölümlenmiş iki tablo ve iki görünüm | <img src="docs/screenshots/console_athena_create_table.png" width="100%"><br>**A8.** `usgs_events` tablosunun oluşturulması. DDL hiç veri taramaz ("Data scanned: -") ve ücretsizdir |
| <img src="docs/screenshots/console_athena_check_magnitude_zero.png" width="100%"><br>**A9.** Düzeltme öncesi USGS 1. denetimi: en küçük büyüklük 0,0; bu sonuç 122 yer tutucu değerin bulunmasını sağlamıştır | <img src="docs/screenshots/console_athena_partition_pruning.png" width="100%"><br>**A10.** Bölüm budama: Şubat 2023'ün en güçlü on depremi, 7,29 KB tarandı. Bölge temizliğinden önce çalıştırıldığı için `region` hâlâ USGS'in kendi metnini gösterir ("Nurda??, Turkey") |
| <img src="docs/screenshots/console_athena_query_stats.png" width="100%"><br>**A11.** USGS 1. denetiminin sorgu istatistikleri: 9.580 girdi satırı, 168 KB okuma, yaklaşık bir saniye; bunun üçte biri planlama | <img src="docs/screenshots/console_iam_user.png" width="100%"><br>**A12.** `quakes-dev` IAM kullanıcısı ve üç yönetimli politikası |
| <img src="docs/screenshots/console_budget.png" width="100%"><br>**A13.** AWS Budgets: "My Zero-Spend Budget" | |

## Ek B: Harcama özeti

| | |
|---|---|
| <img src="docs/screenshots/console_billing.png" width="100%"><br>**B1.** Cost Explorer: net maliyet 0,00 $, 7 servis | <img src="docs/screenshots/console_free_plan.png" width="100%"><br>**B2.** Free plan: kullanım kredilerle karşılanmış, 119,73 $ kredi kalmış |

**Athena sorguları** (tüm sorguların ayrıntılı kaydı `docs/cost_log.md`
dosyasındadır; fiyatlar AWS Price List API'sinden, Aralık 2026):

| Sorgular | Adet | En büyük tarama | Maliyet |
|----------|-----:|----------------:|--------:|
| USGS denetimleri (2. adım) | 6 | 151 KB | 0,0003 $ |
| AFAD ve görünüm denetimleri (3. adım) | 7 | 14,8 MB | 0,0004 $ |
| Temizlik sonrası yeniden denetimler | 9 | 14,8 MB | 0,0005 $ |
| Power BI yenilemeleri | yaklaşık 5 | her biri yaklaşık 35 MB | yaklaşık 0,001 $ |
| **Toplam** | | | **yaklaşık 0,002 $** |

**S3** (GB-ay başına 0,023 $; 1.000 PUT/LIST isteği başına 0,005 $; 1.000 GET
isteği başına 0,0004 $; yayımlanma tarihi 10.12.2026):

| Kalem | Boyut veya adet | Maliyet |
|-------|-----------------|--------:|
| Ham veri (USGS 1,6 MB, AFAD 40,9 MB) | 43 MB | ayda 0,001 $ |
| İşlenmiş Parquet (USGS 2,5 MB, AFAD 19,0 MB) | 22 MB | ayda 0,0005 $ |
| Athena sonuçları | her sorguyla büyür; onlarca MB | ayda yaklaşık 0,001 $ |
| PUT/LIST istekleri (yüklemeler, dönüşüm tekrarları) | yaklaşık 3.000 | bir kez 0,015 $ |
| GET istekleri | yaklaşık 5.000 | bir kez 0,002 $ |

**Glue Data Catalog:** birkaç tablo tanımı bulunmakta, crawler
kullanılmamaktadır; bölüm projeksiyonu nedeniyle hiçbir bölüm saklanmaz. Kullanım,
ücretsiz kotanın (ayda ilk bir milyon nesne ve istek) çok altındadır.

| | Tahmini | Gerçekleşen |
|---|---:|---:|
| Athena | 0,002 $ | |
| S3 | 0,02 $ | |
| Glue | 0 $ | |
| **Toplam** | **0,05 $'ın altında** | **0,27 $** ücretsiz plan kredisi, **0,00 $** tahsil edildi |
