# 07 · FloemDAX / FDX işlev envanteri

**4 Aralık 2026 · Geliştirme başlamadan yapılan yerel keşif.** Editörün önerdiği **61 adın tamamı** dahil 84 farklı ad için sözdizimi ayrıştırıldı, sorgu derlendi ve sentetik satırlarda sonucu denetlendi. **84/84 örnek beklenen değeri verdi**. Ayrıca dört ifade destek sınırını gösteren derleme hatası üretti. Ölçüm Floem’in DuckDB yolunda yapıldı. Microsoft Analysis Services/Power BI aynı veriyle karşılaştırılmadı. Bu nedenle her satır için kapsamı belirtilmiş bir *Passed* örnek vardır; tam DAX uyumu ve ürün olgunluğu açıktır.

## Yürütme yolunun keşfi

- Editörün ipucu listesi [fdx.ts](../../packages/designer/src/code/fdx.ts) içinde. Ayrıştırma [parser.py](../../src/floem_bi/dax/parser.py), skaler bağlama `MeasureCompiler` [measures.py](../../src/floem_bi/compiler/measures.py), ara temsil [ir.py](../../src/floem_bi/compiler/ir.py) içindedir. `SqlGenerator.compile`, ölçüler, grup ve filtreler için sorguyu üretir. `DuckDBEngine.execute` gerekli takvim eşlemelerini kurup sorguyu çalıştırır. [SQL üretimi](../../src/floem_bi/compiler/sqlgen.py) · [Yürütme motoru](../../src/floem_bi/engine/duckdb_engine.py)
- Sanal tablo gerektiğinde DuckDB için `table_query.advanced` ve tablo derleyicisi kullanılır. Temel derleyicinin `UNSUPPORTED_V1` kümesinde bulunan `RANKX`, `TOPN`, `SUMMARIZE`, `ADDCOLUMNS` örnekleri bu yolda sonuç verdi. Kaynak içinde “desteklenmiyor” sözcüğünü saymak bu dört özelliği yanlış sınıflandırır. Tersine, editör listesinden alınan bir ad tüm bileşimlerin çalıştığını göstermez. [Sanal tablo derleyicisi](../../src/floem_bi/compiler/table_query.py)
- Ölçü sonucu skaler olabilir. Tablo döndüren ifadeler aşağıda onları tüketen bir `COUNTROWS`, `SUMX` veya filtreli hesap içinde sınandı. RLS rolünde `USERATTRIBUTE` yalnız izinli değeri bıraktı. `USERELATIONSHIP` için ilaveten pasif ilişkiyi etkinleştiren kalıcı test geçti. `TRUE()` ve `FALSE()` ayrıştırıcıda Boolean düğümüne dönüştü.
- Tekrarlama modeli `T(Pk:int64,N:int64,S:string,Dt:date)` ve tarih boyutu `D(Dt:date,Y:int64,M:int64,DayNo:int64)`. `T[Dt] → D[Dt]`, tarih tablosunun anahtarı `D[Dt]`. DuckDB takvimi 01.01.2023–02.01.2024 arasında her gün bir satır. Temel satırlar `(1,2,"x",2024-01-01)`, `(2,3,"y",2024-01-02)`. Kullanıcı `demo`, `Scope=["x"]`. Dönem işlevleri için ayrıca `(3,7,"old",2023-01-02)`, `(4,20,"old2",2023-12-31)` eklendi. Her ifade ayrı bir `QueryRequest(expressions=[("probe", ifade)])` ile çalıştırıldı. Görülen ve beklenen sonuçlar karşılaştırıldı. Tarih alanında günlük tarih takvimi, sayılar için ondalık eşitliği kullanıldı.
- Yerel yorumlayıcı Python 3.13.15, DuckDB 2.0.1, SQLGlot 30.35.0. `Editör` sütunu ortak ipucu listesini ifade eder. `Motor` işaretli adlarda bu editör listesinde ipucu bulunmadı. Örneklerdeki parametreler sınanmış imzaları ve sonuç tipini gösterir; olası tüm aşırı yüklemelerin listesi değildir.

## Toplama ve satır yineleme

| İşlev | Giriş | Sınanan çağrı | Beklenen ve görülen sonuç |
|---|---|---|---|
| `SUM` | Editör | `SUM(T[N])` | `5` |
| `AVERAGE` | Editör | `AVERAGE(T[N])` | `2.5` |
| `MIN` | Editör | `MIN(T[N])` | `2` |
| `MAX` | Editör | `MAX(T[N])` | `3` |
| `COUNT` | Editör | `COUNT(T[N])` | `2` |
| `COUNTA` | Editör | `COUNTA(T[N])` | `2` |
| `COUNTROWS` | Editör | `COUNTROWS(T)` | `2` |
| `DISTINCTCOUNT` | Editör | `DISTINCTCOUNT(T[N])` | `2` |
| `DISTINCTCOUNTNOBLANK` | Motor | `DISTINCTCOUNTNOBLANK(T[N])` | `2` |
| `SUMX` | Editör | `SUMX(T, T[N]*2)` | `10` |
| `AVERAGEX` | Editör | `AVERAGEX(T, T[N]*2)` | `5.0` |
| `MINX` | Editör | `MINX(T, T[N]*2)` | `4` |
| `MAXX` | Editör | `MAXX(T, T[N]*2)` | `6` |
| `COUNTX` | Editör | `COUNTX(T, T[N]*2)` | `2` |

## Bağlam, ilişki ve kimlik

| İşlev | Giriş | Sınanan çağrı | Beklenen ve görülen sonuç |
|---|---|---|---|
| `CALCULATE` | Editör | `CALCULATE(SUM(T[N]),T[N]=2)` | `2` |
| `FILTER` | Editör | `COUNTROWS(FILTER(T,T[N]>2))` | `1` |
| `ALL` | Editör | `CALCULATE(SUM(T[N]),ALL(T))` | `5` |
| `ALLEXCEPT` | Editör | `CALCULATE(SUM(T[N]),ALLEXCEPT(T,T[S]))` | `5` |
| `ALLSELECTED` | Editör | `CALCULATE(SUM(T[N]),ALLSELECTED(T[S]))` | `5` |
| `REMOVEFILTERS` | Editör | `CALCULATE(SUM(T[N]),REMOVEFILTERS(T))` | `5` |
| `KEEPFILTERS` | Editör | `CALCULATE(SUM(T[N]),KEEPFILTERS(T[N]>2))` | `3` |
| `VALUES` | Editör | `COUNTROWS(VALUES(T[S]))` | `2` |
| `SELECTEDVALUE` | Editör | `SELECTEDVALUE(T[S],"mix")` | `mix` |
| `HASONEVALUE` | Editör | `HASONEVALUE(T[S])` | `False` |
| `USERELATIONSHIP` | Editör | `CALCULATE(SUM(T[N]),USERELATIONSHIP(T[Dt],D[Dt]))` | `5` |
| `RELATED` | Editör | `SUMX(T,RELATED(D[DayNo]))` | `3` |
| `USERNAME` | Editör | `USERNAME()` | `demo` |
| `USERPRINCIPALNAME` | Editör | `USERPRINCIPALNAME()` | `demo` |
| `USERATTRIBUTE` | Motor | `RLS: [S] IN USERATTRIBUTE("Scope"); SUM(T[N])` | `2` |

## Mantık, boş değer ve sayı

| İşlev | Giriş | Sınanan çağrı | Beklenen ve görülen sonuç |
|---|---|---|---|
| `DIVIDE` | Editör | `DIVIDE(2,0,17)` | `17.0` |
| `IF` | Editör | `IF(1=1,3,4)` | `3` |
| `SWITCH` | Editör | `SWITCH(2,1,10,2,20,30)` | `20` |
| `AND` | Editör | `AND(1=1,1=2)` | `False` |
| `OR` | Editör | `OR(1=1,1=2)` | `True` |
| `NOT` | Editör | `NOT(1=2)` | `True` |
| `ISBLANK` | Editör | `ISBLANK(BLANK())` | `True` |
| `COALESCE` | Editör | `COALESCE(BLANK(),7)` | `7` |
| `BLANK` | Editör | `ISBLANK(BLANK())` | `True` |
| `ABS` | Editör | `ABS(-3)` | `3` |
| `ROUND` | Editör | `ROUND(2.37,1)` | `2.4` |
| `INT` | Editör | `INT(-2.2)` | `-3` |
| `MOD` | Editör | `MOD(5,2)` | `1` |
| `TRUE` | Ayrıştırıcı | `TRUE()` | `True` |
| `FALSE` | Ayrıştırıcı | `FALSE()` | `False` |

## Tarih ve dönem

| İşlev | Giriş | Sınanan çağrı | Beklenen ve görülen sonuç |
|---|---|---|---|
| `DATE` | Editör | `DATE(2024,2,29)` | `2024-02-29` |
| `TODAY` | Editör | `TODAY()` | DuckDB’nin oturum tarihi |
| `YEAR` | Editör | `YEAR(DATE(2024,2,29))` | `2024` |
| `MONTH` | Editör | `MONTH(DATE(2024,2,29))` | `2` |
| `DAY` | Editör | `DAY(DATE(2024,2,29))` | `29` |
| `DATEADD` | Editör | `CALCULATE(CALCULATE(SUM(T[N]),DATEADD(D[Dt],-1,YEAR)),D[Dt]=DATE(2024,1,2))` | `7` |
| `SAMEPERIODLASTYEAR` | Editör | `CALCULATE(CALCULATE(SUM(T[N]),SAMEPERIODLASTYEAR(D[Dt])),D[Dt]=DATE(2024,1,2))` | `7` |
| `DATESYTD` | Editör | `CALCULATE(CALCULATE(SUM(T[N]),DATESYTD(D[Dt])),D[Dt]=DATE(2024,1,2))` | `5` |
| `DATESQTD` | Editör | `CALCULATE(CALCULATE(SUM(T[N]),DATESQTD(D[Dt])),D[Dt]=DATE(2024,1,2))` | `5` |
| `DATESMTD` | Editör | `CALCULATE(CALCULATE(SUM(T[N]),DATESMTD(D[Dt])),D[Dt]=DATE(2024,1,2))` | `5` |
| `TOTALYTD` | Editör | `CALCULATE(TOTALYTD(SUM(T[N]),D[Dt]),D[Dt]=DATE(2024,1,2))` | `5` |
| `TOTALQTD` | Editör | `CALCULATE(TOTALQTD(SUM(T[N]),D[Dt]),D[Dt]=DATE(2024,1,2))` | `5` |
| `TOTALMTD` | Editör | `CALCULATE(TOTALMTD(SUM(T[N]),D[Dt]),D[Dt]=DATE(2024,1,2))` | `5` |
| `DATEDIFF` | Motor | `DATEDIFF(MIN(T[Dt]),MAX(T[Dt]),DAY)` | `1` |

## Metin ve biçim

| İşlev | Giriş | Sınanan çağrı | Beklenen ve görülen sonuç |
|---|---|---|---|
| `LEN` | Editör | `LEN("XYZ")` | `3` |
| `LEFT` | Editör | `LEFT("XYZ",2)` | `XY` |
| `RIGHT` | Editör | `RIGHT("XYZ",2)` | `YZ` |
| `MID` | Editör | `MID("XYZ",2,1)` | `Y` |
| `TRIM` | Editör | `TRIM(" X ")` | `X` |
| `UPPER` | Editör | `UPPER("a")` | `A` |
| `LOWER` | Editör | `LOWER("Z")` | `z` |
| `CONCATENATE` | Editör | `CONCATENATE("a","b")` | `ab` |
| `CONCATENATEX` | Motor | `CONCATENATEX(FILTER(T,T[N]=2),T[S],",")` | `x` |
| `FORMAT` | Motor | `FORMAT(0.5,"0%")` | `50%` |
| `SEARCH` | Motor | `SEARCH("em","Demo")` | `2` |
| `CONTAINSSTRING` | Motor | `CONTAINSSTRING("Demo","em")` | `True` |
| `VALUE` | Motor | `VALUE("2.5")` | `2.5` |

## Sanal tablo, sıralama ve üyelik

| İşlev | Giriş | Sınanan çağrı | Beklenen ve görülen sonuç |
|---|---|---|---|
| `DISTINCT` | Motor | `COUNTROWS(DISTINCT(T[S]))` | `2` |
| `ISEMPTY` | Motor | `ISEMPTY(FILTER(T,T[N]>8))` | `True` |
| `ISINSCOPE` | Motor | `ISINSCOPE(T[S])` | `False` |
| `ISFILTERED` | Motor | `ISFILTERED(T[S])` | `False` |
| `SUMMARIZE` | Motor | `COUNTROWS(SUMMARIZE(T,T[S]))` | `2` |
| `SELECTCOLUMNS` | Motor | `SUMX(SELECTCOLUMNS(T,"@val",T[N]),[@val])` | `5` |
| `ADDCOLUMNS` | Motor | `SUMX(ADDCOLUMNS(T,"@k",T[N]*2),[@k])` | `10` |
| `CALCULATETABLE` | Motor | `COUNTROWS(CALCULATETABLE(T,T[N]=2))` | `1` |
| `TOPN` | Motor | `SUMX(TOPN(1,T,T[N],DESC),T[N])` | `3` |
| `LOOKUPVALUE` | Motor | `LOOKUPVALUE(T[N],T[S],"y")` | `3` |
| `TREATAS` | Motor | `CALCULATE(SUM(T[N]),TREATAS(VALUES(T[N]),T[N]))` | `5` |
| `RANKX` | Motor | `RANKX(ALL(T[S]),CALCULATE(SUM(T[N])),2,DESC,DENSE)` | `2` |
| `CONTAINS` | Motor | `CONTAINS(T,T[S],"x")` | `True` |

## Bilinen sınırlar ve regresyon kanıtı

| Sorgu veya sözleşme | Fiilî gözlem | Sınıflandırma |
|---|---|---|
| `SUMX(T, T[N]*2)` | İki satırdan 10. Ölçülü iterator, seçili kategori ve satır bağlamı ayrı regresyonlarla çalıştı. | Örnek Floem davranışı doğrulandı. DAX eşdeğerliği bilinmiyor. |
| `CONCATENATEX(T,T[S],",",T[Pk],ASC)` | Derleyici sıralama desteği gerektiğini bildirdi. Tek satırlık, sabit ayraçlı biçim yukarıda geçti. | Partially Implemented |
| `DATEDIFF(DATE(2024,1,1),DATE(2024,1,3),DAY)` | Sanal-plan derleyicisi içteki DATE çağrısını reddetti. Gerçek tarih sütunlarının MIN/MAX değerleriyle aynı birim çalıştı. | Partially Implemented |
| `EARLIER(T[N])`, `CALCULATE(SUM(T[N]),CROSSFILTER(T[Dt],D[Dt],BOTH))` | İki çağrı da desteklenmediğini belirten `CompileError` döndürdü. | Unsupported, örnekte teyit edildi |
| SQL Server sözdizimi ve en büyük müşteri modellerindeki süre | T-SQL metni üreten birim testleri var. Bu koşuda SQL Server ile değer eşitliği, süre ve bellek kıyaslaması yapılmadı. | Unknown |
| Editörde ilan edilen, örneği hiç çalışmayan ad | 61 önerilen ad için yukarıdaki küçük örneklerde bu durum görülmedi. Farklı bağlamlar için aynı hüküm çıkarılamaz. | İlgili kapsam dışında doğrulama açık |

Yerleşik testler bu çalışmada **65 geçti, 1 atlandı**. Dış bağımlılığı seçilmeyen test Electron düzenleyicisiydi. Bunlar yukarıdaki 84 ek bellek içi işlev örneğinden ayrı sayımlardır. Derleyiciden bağımsız toplamlar, rol filtreleri, filtre bağlamı ve geçişleri, sanal tablolar, sıralama eşitlikleri, artık gün/ay sonu, hata konumu ve ölçü yaşam döngüsü kapsandı. [Derleyici](../../tests/test_compiler.py) · [Sözdizimi](../../tests/test_parser.py) · [Ölçü yaşam döngüsü](../../tests/test_measures.py) · [Bağlam ve iterator](../../tests/test_dax_ext.py) · [Sanal ölçüler](../../tests/test_virtual_measures.py) · [Takvim](../../tests/test_timeintel.py)

`python -m pytest -p no:cacheprovider -q -rs tests/test_compiler.py tests/test_parser.py tests/test_measures.py tests/test_dax_ext.py tests/test_virtual_measures.py tests/test_timeintel.py`
