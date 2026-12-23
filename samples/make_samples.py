"""Build the made-up sample files used for test runs. Needs pandoc and pdflatex."""
import math
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.util import Inches
from lxml import etree

HERE = Path(__file__).parent


def plot(path):
    im = Image.new("RGB", (640, 400), "white")
    d = ImageDraw.Draw(im)
    d.line([(50, 20), (50, 350), (620, 350)], fill="black", width=3)
    pts = [(50 + i, 350 - 300 * math.exp(-((i - 285) / 90) ** 2)) for i in range(570)]
    d.line(pts, fill=(15, 118, 110), width=4)
    im.save(path)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp, "bell.png")
        plot(png)

        deck = Presentation()
        s = deck.slides.add_slide(deck.slide_layouts[1])
        s.shapes.title.text = "K-Means Clustering"
        tf = s.placeholders[1].text_frame
        tf.text = "Groups points into k clusters"
        for level, text in [(1, "Each point joins its nearest centre"), (0, "Cost: 100% unsupervised & needs no labels")]:
            p = tf.add_paragraph()
            p.text, p.level = text, level
        s.notes_slide.notes_text_frame.text = "PRIVATE-REMARK: Batch B struggled here last year."
        s = deck.slides.add_slide(deck.slide_layouts[5])
        s.shapes.title.text = "Worked data"
        t = s.shapes.add_table(3, 3, Inches(1), Inches(1.6), Inches(6), Inches(1.5)).table
        for r, row in enumerate([["Point", "x_1", "Cluster"], ["A", "1.0", "1"], ["B", "8.5", "2"]]):
            for c, v in enumerate(row):
                t.cell(r, c).text = v
        s.shapes.add_picture(str(png), Inches(1), Inches(3.5), Inches(4))._element.xpath(".//p:cNvPr")[0].set("descr", "Bell-shaped curve")
        s = deck.slides.add_slide(deck.slide_layouts[1])
        s.shapes.title.text = "Objective"
        p = s.placeholders[1].text_frame.paragraphs[0]
        p.text = "Minimise "
        p._p.append(etree.fromstring(
            '<a14:m xmlns:a14="http://schemas.microsoft.com/office/drawing/2010/main" xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
            '<m:oMath><m:r><m:t>J=</m:t></m:r><m:nary><m:naryPr><m:chr m:val="∑"/></m:naryPr><m:sub><m:r><m:t>i=1</m:t></m:r></m:sub><m:sup><m:r><m:t>n</m:t></m:r></m:sup>'
            '<m:e><m:sSub><m:e><m:r><m:t>d</m:t></m:r></m:e><m:sub><m:r><m:t>i</m:t></m:r></m:sub></m:sSub></m:e></m:nary></m:oMath></a14:m>'))
        deck.save(HERE / "kmeans.pptx")

        md = Path(HERE, "regression.md").read_text()
        Path(tmp, "r.md").write_text(md + f"\n\n## Errors\n\nErrors often follow a bell curve.\n\n![Bell-shaped curve]({png.name})\n")
        subprocess.run(["pandoc", str(Path(tmp, "r.md")), "-o", str(HERE / "regression.docx")], check=True, cwd=tmp)
        subprocess.run(["pandoc", str(Path(tmp, "r.md")), "-o", str(HERE / "regression.pdf"), "--pdf-engine=pdflatex"], check=True, cwd=tmp)


if __name__ == "__main__":
    main()
