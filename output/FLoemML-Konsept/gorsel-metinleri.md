# FLoemML konsept görselleri

Aynı görselin sunum, LinkedIn ve mobil PNG dosyalarında aşağıdaki açıklama ve alt metin kullanılabilir.

## Tahminin veri yolculuğu

Sürümlü satış verisi hem deneyin girdisini hem rapordaki gerçekleşen satışları sağlar. Deneyin ürettiği tahminler aynı raporda karşılaştırılır.

**Alt metin** · FLoemML konseptinde aylık mağaza satışları hazırlanmış veri kümesinde birleşir. Bu küme deneyi ve Floem BI raporunu besler, deneyden çıkan tahmin verisi de rapora ulaşır.

[HTML](ekranlar/01-amac.html) · [Sunum](png/sunum/01-amac.png) · [LinkedIn](png/linkedin/01-amac.png) · [Mobil](png/mobil/01-amac.png)

## Veri seçimi

Perakende çalışma alanında kalite kontrollerinden geçmiş bir veri sürümü ve deneye girecek satış tablosu seçilir.

**Alt metin** · Veri seçimi konseptinde Mağaza satışları kümesinin 3. sürümü ve Aylık satışlar tablosu seçili. Kalite kontrolleri, 432 satırlık kapsam ve örnek ürün satışları görünüyor.

[HTML](ekranlar/02-veri-secimi.html) · [Sunum](png/sunum/02-veri-secimi.png) · [LinkedIn](png/linkedin/02-veri-secimi.png) · [Mobil](png/mobil/02-veri-secimi.png)

## Tahmin kurulumu

Aylık satış adedi hedeflenir. Her ürün ve mağaza için ayrı seri kurulur ve altı aylık tahmin ufku belirlenir.

**Alt metin** · FLoemML kurulum konseptinde hedef Satış adedi, tarih alanı Ay ve kırılımlar Ürün ile Mağaza. Eğitim, sınama ve altı aylık tahmin dönemi bir takvimde gösteriliyor.

[HTML](ekranlar/03-tahmin-kurulumu.html) · [Sunum](png/sunum/03-tahmin-kurulumu.png) · [LinkedIn](png/linkedin/03-tahmin-kurulumu.png) · [Mobil](png/mobil/03-tahmin-kurulumu.png)

## Model karşılaştırma

Geçmişte ayrılmış altı ayda mevsimsel referans ve eğilimli aday aynı 72 gözlem üzerinde karşılaştırılır.

**Alt metin** · FLoemML model karşılaştırmasında 3. veri sürümünün son altı ayı sınanıyor. 72 tahminde ortalama mutlak hata referansta 28,0, adayda 10,9 satış adedi.

[HTML](ekranlar/04-model-karsilastirma.html) · [Sunum](png/sunum/04-model-karsilastirma.png) · [LinkedIn](png/linkedin/04-model-karsilastirma.png) · [Mobil](png/mobil/04-model-karsilastirma.png)

## Tahmin sonucu

Tek mağazada tek ürünün gerçekleşen satışları, altı aylık tahmini ve geçmiş sınama hatalarından hesaplanan belirsizlik bandı birlikte okunur.

**Alt metin** · Sahil mağazasında seramik kupa satışı Aralık 2025’te 224 adet. Ocak tahmini 163 adet, hata bandı ±21 adet. Grafikte altı aylık tahmin, son eğitim tarihi ve raporu açma eylemi görünüyor.

[HTML](ekranlar/05-tahmin-sonucu.html) · [Sunum](png/sunum/05-tahmin-sonucu.png) · [LinkedIn](png/linkedin/05-tahmin-sonucu.png) · [Mobil](png/mobil/05-tahmin-sonucu.png)

## Verinin ve hataların hesabı

Ocak 2023 – Aralık 2025 arasında her ay dört ürünün üç mağazadaki adetleri üretilir. Toplam 432 satır vardır. Sınama Temmuz – Aralık 2025 dönemini kapsar. Her iki model Haziran 2025 sonunda eğitilir ve altı ayın tamamını o tarihte bilinen değerlerle tahmin eder.

Referans, bir önceki yılın aynı ayını alır. Aday, eğitimdeki son 12 ayın her birinde gözlenen yıllık farkların medyanını bu değere ekler. MAE ortalama mutlak hata; WAPE mutlak hatalar toplamının gerçekleşen satış toplamına oranıdır. Sonuç grafiğindeki aday model Aralık 2025 sonuna kadar yeniden eğitilir.

Belirsizlik bandı, tüm serilerdeki 72 sınama hatasının mutlak değerlerinin en yakın sıra yöntemiyle hesaplanan 90. yüzdeliğini (±21 adet) kullanır. Gelecek için garanti edilen kapsama olasılığı bildirmez. Aralık 2025 gerçekleşeni ile Ocak 2026 tahmini arasındaki kesikli çizgi iki aylık noktayı birleştirir.

## Düzenleme ve kullanım

Her ekran bağımsız HTML içerir. Metinler, tablo hücreleri ve SVG çizimleri doğrudan düzenlenebilir. Tüm biçimleri birlikte yeniden üretmek için kaynak/stil.css ve kaynak/uret.py dosyalarını düzenleyip Python 3 ile kaynak/uret.py betiğini çalıştırın. Üretilen HTML örnekleri çevrimdışı açılır. Sonuçtaki rapor düğmesi yerel bir kavramsal rapor görünümü açar.

Sunum PNG’leri 1920 × 1080, LinkedIn PNG’leri 2400 × 1256 pikseldir. Dar web sütunlarında mobil PNG kullanın. index.html içindeki picture örneği 600 piksel ve altında bu dosyayı seçer. Fiziksel kırpma yerine görseli kendi en-boy oranıyla yerleştirin.

Web çalışma alanının üst çubuğu, sol menüsü, Segoe UI yazı ailesi ve kart ölçüleri ile FloemData’nın mevcut yatay logosu referans alınmıştır. Grafiklerde mevcut perakende raporunun lacivert tonları ve marka mavisi kullanılmıştır. [Floem BI ürün sayfası](https://floemdata.com/floem-bi/)
