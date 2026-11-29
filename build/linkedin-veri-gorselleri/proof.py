from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from PIL import Image, ImageChops, ImageStat
import pypdfium2 as pdfium

here=Path(__file__).resolve().parent
folder=here.parents[1]/'output'/'Floem-BI-LinkedIn-Gorsellestirme'
images=sorted(folder.glob('*.png'))
assert len(images)==4
pdf=folder/'Floem-BI-Gorsellestirme-Kaydirma.pdf'
document=pdfium.PdfDocument(pdf)
assert len(document)==4
preview=Image.new('RGB',(960,1200))
for i,img in enumerate(images):
    page=document[i]
    assert all(abs(a-b)<.25 for a,b in zip(page.get_size(),(900,1125))),page.get_size()
    text=page.get_textpage().get_text_bounded()
    assert 'Kurgusal' in text and 'Floem BI' in text and 'SAP' not in text
    assert ['115','86','120','5,6'][i] in text
    with Image.open(img) as raw:
        raw.load()
        assert raw.size==(1200,1500),raw.size
        small=raw.convert('RGB').resize((480,600),Image.Resampling.LANCZOS)
        preview.paste(small,((i%2)*480,(i//2)*600))
        rendered=page.render(scale=.5333333333).to_pil().convert('RGB').resize(small.size,Image.Resampling.LANCZOS)
        diff=ImageStat.Stat(ImageChops.difference(small,rendered)).mean
        assert max(diff)<9,(img.name,diff)
        print(img.name,'PNG/PDF pixel delta',round(max(diff),2))
preview.save(here/'proof.jpg',quality=94)
archive=folder.with_suffix('.zip')
with ZipFile(archive,'w',compression=ZIP_DEFLATED,compresslevel=4) as out:
    for file in [*images,pdf]:
        out.write(file,file.name)
with ZipFile(archive) as out:
    assert out.testzip() is None
    for file in [*images,pdf]:assert out.read(file.name)==file.read_bytes()
print('Verified',archive.name,archive.stat().st_size)
