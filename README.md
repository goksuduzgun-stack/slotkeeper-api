# SlotKeeper API

Ortak çalışma odalarını, stüdyoları veya ekipmanları ayırmak için bir REST API. İki istemci aynı kaynağa çakışan istekler gönderdiğinde API yalnızca bir rezervasyonu kabul eder.

*English summary: A Python REST API for shared-resource bookings with transactional overlap checks and UTC normalization.*

## Kurulum ve ilk rezervasyon

Python 3.11 veya üzeri yeterli. Üçüncü taraf paket gerektirmez.

```sh
git clone https://github.com/goksuduzgun-stack/slotkeeper-api.git
cd slotkeeper-api
python3 booking.py --database bookings.sqlite3 --port 8000
```

İkinci bir terminalde bir rezervasyon oluştur, kaynak takvimini getir ve rezervasyonu iptal et.

```sh
curl -i http://127.0.0.1:8000/bookings \
  -H 'Content-Type: application/json' \
  -d '{"resource":"studio","starts_at":"2030-01-01T12:00+03:00","ends_at":"2030-01-01T13:00+03:00"}'
curl -s 'http://127.0.0.1:8000/bookings?resource=studio'
curl -i -X DELETE http://127.0.0.1:8000/bookings/1
```

İlk istek temiz bir veritabanında `201 Created` ve `id: 1` döndürür. Aynı istek iptalden önce tekrarlanırsa `409 Conflict` döner. API yanıtlardaki saatleri UTC olarak verir. İptal isteğinde ilk adımda dönen kimliği kullan.

## API uç noktaları

| İstek | Sonuç |
| --- | --- |
| `GET /health` | Sunucunun çalıştığını bildirir. |
| `POST /bookings` | Rezervasyon oluşturur. Geçersiz veri için 400, zaman çakışması için 409 döner. |
| `GET /bookings?resource=studio` | Kaynağın rezervasyonlarını başlangıç saatine göre sıralar. |
| `DELETE /bookings/{id}` | Rezervasyonu iptal eder. Başarılı iptal 204, bulunamayan kayıt 404 döner. |

## Teknik kararlar

- API saat dilimi içeren ISO 8601 zaman damgalarını kabul eder ve bunları UTC’ye dönüştürür.
- Rezervasyon aralığında başlangıç dahil, bitiş hariçtir. 09.00–10.00 ile 10.00–11.00 aynı kaynağı kullanabilir.
- SQLite üzerindeki `BEGIN IMMEDIATE` işlemi, çakışma sorgusundan önce yazma sırasını alır. Çakışma kontrolü ile kayıt aynı işlem içinde yürütülür. WAL modu, bir yazma sürerken okumaların devam etmesini sağlar.
- `Bookings` veri erişimi ve rezervasyon kurallarını, `make_handler` ise HTTP isteklerini yönetir. Sunucu yerel geliştirme için loopback adresinde çalışır. Kimlik doğrulama bu demonun kapsamı dışındadır.

## Testler

```sh
python3 -m unittest -v
```

Üç test, aynı saat aralığına eşzamanlı isteklerde yalnızca bir kaydın oluşmasını, saat dilimi dönüşümüyle bitişik aralıkların işlenmesini ve HTTP üzerinden oluşturma, listeleme, iptal akışını doğrular.
