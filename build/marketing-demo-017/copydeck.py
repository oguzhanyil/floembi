from pathlib import Path
import sys

from campaign import OUT
from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.enum.text import WD_ALIGN_PARAGRAPH

doc=Document(); sec=doc.sections[0]; sec.page_height=Cm(29.7);sec.page_width=Cm(21)
sec.left_margin=sec.right_margin=Cm(2.35);sec.top_margin=Cm(2);sec.bottom_margin=Cm(2)
styles=doc.styles
def col(s):return RGBColor.from_string(s)
def sty(n,size,color,bold=False):
    st=styles[n];st.font.name='Calibri';st.font.size=Pt(size);st.font.color.rgb=col(color);st.font.bold=bold
    return st
normal=sty('Normal',12,'182C41'); normal.paragraph_format.space_after=Pt(7);normal.paragraph_format.line_spacing=1.13
for n,size,c in [('Title',36,'102C48'),('Heading 1',26,'102C48'),('Heading 2',16,'006F83')]:
    s=sty(n,size,c,True);s.paragraph_format.space_before=Pt(10);s.paragraph_format.space_after=Pt(5)
def cap(s):
    p=doc.add_paragraph();p.paragraph_format.space_after=Pt(2)
    r=p.add_run(s);r.bold=True;r.font.size=Pt(10);r.font.color.rgb=col('30668C')
def text(s):return doc.add_paragraph(s)
def heading(s):return doc.add_heading(s,2)
def source(p,name,url):
    key=p.part.relate_to(url,RT.HYPERLINK,is_external=True)
    link=OxmlElement('w:hyperlink');link.set(qn('r:id'),key)
    run=OxmlElement('w:r'); style=OxmlElement('w:rPr');clr=OxmlElement('w:color');clr.set(qn('w:val'),'005E91')
    u=OxmlElement('w:u');u.set(qn('w:val'),'single');style.extend([clr,u]);run.append(style)
    txt=OxmlElement('w:t');txt.text=name;run.append(txt);link.append(run);p._p.append(link)
hdr=sec.header.paragraphs[0];h=hdr.add_run('FloemData   /   Floem BI');h.bold=True;h.font.color.rgb=col('007984');h.font.size=Pt(11)
foot=sec.footer.paragraphs[0];foot.alignment=WD_ALIGN_PARAGRAPH.RIGHT
foot.add_run('Floem BI   ·   Ürün pazarlama     /     ');f=OxmlElement('w:fldSimple');f.set(qn('w:instr'),'PAGE');foot._p.append(f)
doc.core_properties.title='Floem BI | Reklam metinleri ve satış konumlandırması';doc.core_properties.author='FloemData'

cap('WEB SİTESİ VE ÜRÜN TANITIMI')
doc.add_heading('Raporunuzdaki rakam nereden geliyor?',0)
cap('KISA ÜRÜN TANIMI')
text('Floem BI, FloemData’nın veri ambarı (DWH), veri hazırlama (ETL), görselleştirme ve AI asistanını kapsayan analitik ürünüdür. Amacı, farklı sistemlere dağılmış kayıtları ortak tanımlarla bir araya getirmek ve ekiplerin bir iş sorusunu aynı veriden yanıtlamasını sağlamaktır.')
heading('Ürün sayfası')
text('Bir müşteri “Siparişim ne durumda?” diye sorduğunda satış ekibi siparişi, depo sevkiyatı, finans ise faturayı görür. FloemData, desteklenen sistemlerden bu kayıtları okur. ETL süreci tarihleri ve veri tiplerini düzenler, yinelenen kayıtları ayıklar ve rapor tablolarını ambara yükler. Sipariş, sevkiyat ve fatura kayıtları eşleştirildiğinde aynı siparişi baştan sona izleyebilirsiniz.')
text('Floem BI’da sevk edilen ama henüz faturalanmamış tutarı bir kartta gösterin. Grafikte aya göre değişimi inceleyin. İlgili ayı seçerek hangi müşterilerin ve belgelerin bu tutarı oluşturduğunu görün. Finans da operasyon da “faturalanmamış tutar” için aynı hesabı kullanır.')
heading('AI asistanı ne sağlayacak?')
text('“Geçen ay hangi müşterilerde sevk edilmiş ama faturalanmamış sipariş kaldı?” Asistanın amacı, bu soruyu modelde tanımlı ölçü, dönem ve müşteri filtresiyle yanıtlamaktır. Böylece yanıtı aynı kapsamı seçerek panoda kontrol edebilirsiniz. Veri ve ölçü tanımları hazırdır. Sohbet arayüzü ürün yol haritasındadır.')
heading('Demo çağrısı')
text('İki ayrı sistemden veri gerektiren bir soru seçin. Görüşmede kayıtların nerede buluştuğunu, hesabın nasıl yapıldığını ve sonucu hangi belgelerin oluşturduğunu birlikte inceleyelim.')
text('Düğme metni  ·  Demo talep edin')

doc.add_page_break()
cap('SOSYAL MEDYA VE E-POSTA')
doc.add_heading('Yayıma hazır metinler',1)
heading('LinkedIn gönderisi')
text('Kalite sınırını aşan ürünler aynı partiden mi çıktı? Üretim kaydı bir sistemde, ölçüm sonuçları başka bir sistemdeyse ilk iş ikisini eşleştirmektir.')
text('FloemData’nın veri ambarında üretim ve kalite kayıtlarını parti numarasıyla bir araya getirin. Floem BI’da tolerans dışı ölçümleri ürün ve vardiyaya göre inceleyin. Bir vardiyayı seçtiğinizde hangi partilerin yeniden kontrol edilmesi gerektiğini görebilirsiniz.')
text('Sizin ekibiniz hangi soruyu yanıtlamak için iki ayrı dosya açıyor? Bir sonraki Floem BI demosunu o soruyla başlatalım.')
heading('Müşteriye e-posta')
text('Konu  ·  Ay kapanışında iki sistem arasında kontrol ettiğiniz bir rakam seçelim')
text('Merhaba,\n\nAy kapanışında hangi rakamı doğrulamak için başka bir ekibe dosya soruyorsunuz? Örneğin sevk edilen tutarla faturalanan tutar arasındaki farkı ele alabiliriz. Kısa bir Floem BI görüşmesinde iki kaydın nasıl eşleştiğini ve farkı oluşturan belgeleri ekibinizin tek bir panoda nasıl inceleyebileceğini gösterelim.\n\nKullandığınız sistemlerin adlarını ve takip ettiğiniz bir ölçüyü paylaşmanız yeterli. Görüşmeyi hangi gün yapalım?\n\nHitsoft ekibi')
heading('Mevcut reklam görselleri için açıklamalar')
for n,t in [('Marka','FloemData, farklı kaynaklardan gelen kayıtları analize hazırlar. Floem BI ile ekibinizin sorusunu kendi panonuza taşıyın.'),
 ('Satış','Satış arttı. Marj da arttı mı? Fatura, iade ve maliyet kayıtlarına aynı dönem için bakın.'),
 ('Müşteri','Kimi önce arayacaksınız? Müşterinin satıştaki payını son fatura tarihiyle birlikte görün.'),
 ('Teklif','SAP Business One örneğinde teklif numarasını seçin. Kalemleri ve tutarları kendi belge tasarımınızda baskıya hazırlayın.')]:
    p=doc.add_paragraph();p.add_run(n+'  ·  ').bold=True;p.add_run(t)

doc.add_page_break()
cap('SATIŞ EKİBİ İÇİN')
doc.add_heading('Floem BI hangi ihtiyaca karşılık verir?',1)
heading('Tercih gerekçeleri')
for n,t in [('Farklı sistemler aynı işe ait kayıtları tutuyorsa','FloemData bağlayıcısının desteklediği kaynaklar arasında SQL Server ve PostgreSQL de vardır. Örneğin sipariş ve sevkiyat satırlarını ortak sipariş numarası ve satır anahtarıyla eşleştirin. Floemway ile yayımlanan modelin yenilemesini ekibin çalışma saatine göre zamanlayın.'),
 ('İki ekip bir ölçüyü farklı hesaplıyorsa','Net satış hesabında iadenin, iskontonun ve verginin nasıl ele alındığını birlikte belirleyin. Bir dönemi kaynak raporla karşılaştırın. Ardından aynı ölçüyü yönetim kartında ve müşteri kırılımında kullanın.'),
 ('Aynı ekip analiz ve müşteri belgesi hazırlıyorsa','Analizi ve sayfalı belge tasarımını aynı .floem projesinde teslim edin. Örneğin satış ekibi müşteri raporunu tarayıcıdan açabilir ve seçtiği teklifi kendi antetiyle PDF olarak hazırlayabilir.')]:
    p=doc.add_paragraph();p.add_run(n+'. ').bold=True;p.add_run(t)
heading('Rakip değerlendirmesinde ne gösterilmeli?')
p=text('Microsoft Fabric ve Power BI veri hazırlama, ambar ve raporlama sunar. Bu araçları değerlendiren ekibe Floem BI’da kendi iş akışını gösterin. Aynı satış ölçüsünü kartta ve detayda açıp aynı projeden müşteriye gönderilen belgeyi üretin. ');source(p,'Microsoft Fabric ürün kapsamı','https://learn.microsoft.com/tr-tr/fabric/fundamentals/microsoft-fabric-overview')
p=text('Tableau Prep görsel akışlarla veriyi temizler ve dönüştürür. Görsel analiz isteyen bir ekip için Floem BI demosunu, iki kaynaktan gelen kayıtların nasıl eşleştiği ve panodaki toplamın hangi satırlardan geldiği üzerine kurun. ');source(p,'Tableau Prep ürün kılavuzu','https://help.tableau.com/current/prep/en-us/prep_about.htm')
p=text('SAP Crystal Reports ayrıntılı baskı düzenleri sunar. Hem belge hem yönetim raporu isteyen ekip için Floem BI’da bir teklifin baskı önizlemesini ve aynı müşteri için etkileşimli satış raporunu birlikte açın. ');source(p,'SAP Crystal Reports ürün sayfası','https://www.sap.com/products/data-cloud/crystal-reports.html')
heading('Ürün kapsamı ve kaynak')
p=text('FloemData’nın sitesi bağlayıcıyı, ETL sürecini, ambarı ve kaynakla mutabakatı anlatır. Floem BI bu verilerle model, görsel rapor ve belge tasarlama deneyimini sunar. Doğal dille soru sorma, sohbet arayüzlü asistan için açıklanan hedeftir. ');source(p,'FloemData ürün ve yol haritası','https://floemdata.com/tr/')
doc.save(Path(sys.argv[1]) if len(sys.argv)>1 else OUT/'Floem-BI-Tanitim-ve-Rekabet-Metinleri.docx')
