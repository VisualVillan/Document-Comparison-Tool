# -*- coding: utf-8 -*-
"""Build the two sample .docx files shipped with the project.

Run it only if you want to regenerate them:  python make_samples.py
A .docx is just a ZIP with a handful of XML parts, so no library is needed.
"""

import os
import zipfile

CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
</Types>"""

ROOT_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""

DOC_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>"""

STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/></w:style>
<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/></w:style>
</w:styles>"""


def esc(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def paragraph(text, style=None):
    ppr = '<w:pPr><w:pStyle w:val="%s"/></w:pPr>' % style if style else ""
    return '<w:p>%s<w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % (ppr, esc(text))


def build(path, blocks):
    body = "".join(
        paragraph(text, style) for style, text in blocks
    )
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>%s</w:body></w:document>" % body
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", CONTENT_TYPES)
        zf.writestr("_rels/.rels", ROOT_RELS)
        zf.writestr("word/_rels/document.xml.rels", DOC_RELS)
        zf.writestr("word/styles.xml", STYLES)
        zf.writestr("word/document.xml", document)
    print("wrote", path)


V1 = [
    (None, "Effects of Irrigation Scheduling on Maize Yield in Semi-Arid Soils"),
    (None, "Draft submitted for review - March 2026"),
    ("Heading1", "1. Introduction"),
    (None, "Water scarcity is one of the main constraints on cereal production in "
           "semi-arid regions. Irrigation scheduling determines how much water reaches "
           "the crop and when, and therefore has a direct effect on final yield."),
    (None, "This study measures the response of maize to three irrigation schedules "
           "over two growing seasons."),
    (None, "The literature on this topic is extensive but mostly limited to temperate soils."),
    ("Heading1", "2. Objectives"),
    (None, "The general objective is to evaluate irrigation scheduling in maize."),
    (None, "Specific objective 1: measure grain yield under each schedule."),
    (None, "Specific objective 2: estimate water use efficiency for each schedule."),
    ("Heading1", "3. Methodology"),
    (None, "The experiment followed a randomised complete block design with four "
           "replicates per treatment."),
    (None, "The sample was chosen at random among the plots of the experimental station."),
    (None, "Soil moisture was recorded every day at a depth of 30 cm."),
    (None, "Data were analysed with an analysis of variance."),
    ("Heading1", "4. Results"),
    (None, "Treatment | Yield (t/ha) | Water used (mm)"),
    (None, "Deficit | 6.1 | 310"),
    (None, "Standard | 7.8 | 465"),
    (None, "Full | 8.0 | 590"),
    (None, "The standard schedule produced a yield close to the full schedule while "
           "using 21% less water."),
    ("Heading1", "5. Conclusions"),
    (None, "Irrigation scheduling affects maize yield."),
    (None, "The standard schedule is recommended for semi-arid soils."),
]

V2 = [
    (None, "Effects of Irrigation Scheduling on Maize Yield in Semi-Arid Soils"),
    (None, "Second draft with reviewer feedback applied - May 2026"),
    ("Heading1", "1. Introduction"),
    (None, "Water scarcity is one of the main constraints on cereal production in "
           "semi-arid regions. Irrigation scheduling determines how much water reaches "
           "the crop and when, and therefore has a direct effect on final yield."),
    (None, "This study measures the response of maize to three irrigation schedules "
           "over three growing seasons, two of them under below-average rainfall."),
    ("Heading1", "2. Objectives"),
    (None, "The general objective is to evaluate how three irrigation schedules affect "
           "grain yield and water use efficiency in maize grown on semi-arid soils."),
    (None, "Specific objective 1: measure grain yield under each schedule."),
    (None, "Specific objective 2: estimate water use efficiency for each schedule."),
    (None, "Specific objective 3: estimate the economic return of each schedule."),
    ("Heading1", "3. Methodology"),
    (None, "The experiment followed a randomised complete block design with four "
           "replicates per treatment."),
    (None, "The sample was selected randomly among the 48 plots of the experimental "
           "station, stratified by soil texture."),
    (None, "Soil moisture was recorded twice a day at depths of 30 cm and 60 cm."),
    (None, "Data were analysed with an analysis of variance followed by Tukey's test "
           "at a 5% significance level."),
    ("Heading1", "4. Results"),
    (None, "Treatment | Yield (t/ha) | Water used (mm)"),
    (None, "Deficit | 6.1 | 310"),
    (None, "Standard | 7.9 | 465"),
    (None, "Full | 8.0 | 590"),
    (None, "The standard schedule produced a yield statistically indistinguishable from "
           "the full schedule while using 21% less water."),
    ("Heading1", "5. Conclusions"),
    (None, "Irrigation scheduling significantly affects maize yield, and the effect is "
           "larger in seasons with below-average rainfall."),
    (None, "The standard schedule is recommended for semi-arid soils."),
    (None, "Further work should test the same schedules under saline irrigation water."),
]

if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    build(os.path.join(here, "sample_v1_submitted.docx"), V1)
    build(os.path.join(here, "sample_v2_revised.docx"), V2)
