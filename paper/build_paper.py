"""Build the IEEE conference paper (paper/EIR_IEEE_paper.docx) as WordprocessingML.

  python paper/make_figures.py && python paper/build_paper.py

Layout follows the team's draft (single-column title and author block, then two
columns; Roman-numeral small-caps section headings; Abstract/Index Terms lead-ins;
numbered references) with IEEE conference typography: Times New Roman 10 pt,
US Letter, 0.75 in top / 1 in bottom / 0.625 in side margins, 3.5 in columns.

Every number in the tables comes from results/*.json, and the derived design values
(theta*, h, q*, r*, labels to kill) are computed with eir.core, so the paper cannot
drift from the code.
"""
import datetime
import json
import os
import re
import sys
import zipfile
from xml.sax.saxutils import escape

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from eir.core.eir import (attack_drift, labels_to_stop_always_flagged, q_star, r_star,  # noqa: E402
                          theta_star, threshold)
from eir.core.params import REAL_EIR, REAL_VALKYRIE, SIM_EIR  # noqa: E402

FIGS = os.path.join(HERE, "figs")
OUT = os.path.join(HERE, "EIR_IEEE_paper.docx")
REAL = os.path.join(ROOT, "results", "real")
SIMD = os.path.join(ROOT, "results", "sim")


def load(d, n):
    with open(os.path.join(d, n + ".json")) as f:
        return json.load(f)


# ============================================================ derived design values
SIM_W1 = SIM_EIR.with_(w=1.0)
D = {
    "sim_theta": theta_star(SIM_EIR), "sim_h": threshold(SIM_EIR),
    "sim_hmu": threshold(SIM_EIR) / attack_drift(SIM_EIR),
    "sim_q": q_star(SIM_EIR), "sim_q1": q_star(SIM_W1),
    "sim_r": r_star(SIM_EIR), "sim_r1": r_star(SIM_W1),
    "real_theta": theta_star(REAL_EIR), "real_h": threshold(REAL_EIR), "real_q": q_star(REAL_EIR),
    "real_r": r_star(REAL_EIR), "real_labels": labels_to_stop_always_flagged(REAL_EIR),
}
D["real_cpu"] = D["real_labels"] * REAL_EIR.omega

# ============================================================ low-level XML helpers
TW = 1440                 # twips per inch
EMU = 914400              # EMU per inch
PAGE_W, PAGE_H = 12240, 15840
MAR_T, MAR_B, MAR_LR = 1080, 1440, 900
COL_GAP = 360
TEXT_W = PAGE_W - 2 * MAR_LR            # 10440 = 7.25 in
COL_W = (TEXT_W - COL_GAP) // 2         # 5040 = 3.5 in
FONT = "Times New Roman"


def run(text, b=False, i=False, sz=None, sc=False, vert=None, color=None, font=None):
    rpr = []
    if font:
        rpr.append(f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:cs="{font}"/>')
    if b:
        rpr.append("<w:b/><w:bCs/>")
    if i:
        rpr.append("<w:i/><w:iCs/>")
    if sc:
        rpr.append("<w:smallCaps/>")
    if color:
        rpr.append(f'<w:color w:val="{color}"/>')
    if sz:
        rpr.append(f'<w:sz w:val="{int(sz * 2)}"/><w:szCs w:val="{int(sz * 2)}"/>')
    if vert:
        rpr.append(f'<w:vertAlign w:val="{vert}"/>')
    rp = f"<w:rPr>{''.join(rpr)}</w:rPr>" if rpr else ""
    out = []
    for k, part in enumerate(text.split("\t")):
        if k:
            out.append(f"<w:r>{rp}<w:tab/></w:r>")
        if part:
            out.append(f'<w:r>{rp}<w:t xml:space="preserve">{escape(part).replace(STAR, "*")}</w:t></w:r>')
    return "".join(out)


STAR = "\ue000"  # placeholder for a literal '*' (see rich)
TOKEN = re.compile(r"(\*\*|\*|_\{|\^\{|\})")


def rich(text, sz=None, b=False, i=False, sc=False):
    """Mini markup: *italic*, **bold**, _{sub}, ^{sup}. Nested braces are not supported.
    A literal star (q*, theta*) is written as ^{*} or after theta; it is held as STAR during
    parsing and written as a plain ASCII '*', which every font has (U+2217 is missing from
    Times New Roman and some viewers substitute a wrong glyph for it)."""
    text = text.replace("^{*}", "^{" + STAR + "}").replace("θ*", "θ" + STAR)
    out, bold, ital, vert = [], b, i, None
    pos = 0
    for m in TOKEN.finditer(text):
        if m.start() > pos:
            out.append(run(text[pos:m.start()], b=bold, i=ital, sz=sz, sc=sc, vert=vert))
        tok = m.group(1)
        if tok == "**":
            bold = not bold
        elif tok == "*":
            ital = not ital
        elif tok == "_{":
            vert = "subscript"
        elif tok == "^{":
            vert = "superscript"
        elif tok == "}":
            vert = None
        pos = m.end()
    if pos < len(text):
        out.append(run(text[pos:], b=bold, i=ital, sz=sz, sc=sc, vert=vert))
    return "".join(out)


def para(content, style="BodyText", align=None, keep=False, before=None, after=None, ind=None,
         tabs=None, border=None, sect=None, page_break_before=False, keep_lines=False):
    ppr = [f'<w:pStyle w:val="{style}"/>']
    if keep:
        ppr.append("<w:keepNext/>")
    if keep_lines:
        ppr.append("<w:keepLines/>")
    if page_break_before:
        ppr.append("<w:pageBreakBefore/>")
    if border:
        ppr.append(f"<w:pBdr>{border}</w:pBdr>")
    if tabs:
        ppr.append("<w:tabs>" + "".join(f'<w:tab w:val="{v}" w:pos="{p}"/>' for v, p in tabs) + "</w:tabs>")
    if before is not None or after is not None:
        attrs = ""
        if before is not None:
            attrs += f' w:before="{before}"'
        if after is not None:
            attrs += f' w:after="{after}"'
        ppr.append(f"<w:spacing{attrs}/>")
    if ind:
        ppr.append(f"<w:ind {ind}/>")
    if align:
        ppr.append(f'<w:jc w:val="{align}"/>')
    if sect:
        ppr.append(sect)
    return f"<w:p><w:pPr>{''.join(ppr)}</w:pPr>{content}</w:p>"


def sect_pr(cols, cont=True, last=False):
    c = (f'<w:cols w:num="2" w:space="{COL_GAP}"/>' if cols == 2 else '<w:cols w:space="720"/>')
    return (f'<w:sectPr>{"<w:type w:val=\"continuous\"/>" if cont else ""}'
            f'<w:pgSz w:w="{PAGE_W}" w:h="{PAGE_H}"/>'
            f'<w:pgMar w:top="{MAR_T}" w:right="{MAR_LR}" w:bottom="{MAR_B}" w:left="{MAR_LR}" '
            f'w:header="720" w:footer="720" w:gutter="0"/>{c}<w:docGrid w:linePitch="360"/></w:sectPr>')


# ------------------------------------------------------------ math (OMML)
M_RPR = f'<w:rPr><w:rFonts w:ascii="Cambria Math" w:hAnsi="Cambria Math"/><w:sz w:val="20"/></w:rPr>'


def mr(text, plain=False):
    sty = '<m:rPr><m:sty m:val="p"/></m:rPr>' if plain else ""
    return f'<m:r>{sty}{M_RPR}<m:t xml:space="preserve">{escape(text)}</m:t></m:r>'


def mt(text):
    """Plain (upright) text run inside math: function names, words, digits."""
    return mr(text, plain=True)


def msub(base, sub):
    return f"<m:sSub><m:e>{base}</m:e><m:sub>{sub}</m:sub></m:sSub>"


def msup(base, sup):
    return f"<m:sSup><m:e>{base}</m:e><m:sup>{sup}</m:sup></m:sSup>"


def msubsup(base, sub, sup):
    return f"<m:sSubSup><m:e>{base}</m:e><m:sub>{sub}</m:sub><m:sup>{sup}</m:sup></m:sSubSup>"


def mfrac(num, den):
    return f"<m:f><m:num>{num}</m:num><m:den>{den}</m:den></m:f>"


def mpar(inner, beg="(", end=")"):
    return (f'<m:d><m:dPr><m:begChr m:val="{escape(beg)}"/><m:endChr m:val="{escape(end)}"/></m:dPr>'
            f"<m:e>{inner}</m:e></m:d>")


def mnary(chr_, sub, sup, body):
    s = f"<m:sub>{sub}</m:sub>" if sub else "<m:sub/>"
    p = f"<m:sup>{sup}</m:sup>" if sup else "<m:sup/>"
    hide = "" if sup else '<m:supHide m:val="1"/>'
    return (f'<m:nary><m:naryPr><m:chr m:val="{chr_}"/><m:limLoc m:val="undOvr"/>{hide}</m:naryPr>'
            f"{s}{p}<m:e>{body}</m:e></m:nary>")


def omath(*parts):
    return "<m:oMath>" + "".join(parts) + "</m:oMath>"


def equation(math_xml, number):
    """Display equation: centred in the column with a right-aligned number."""
    content = run("\t") + math_xml + run(f"\t({number})")
    return para(content, style="Equation", tabs=[("center", COL_W // 2), ("right", COL_W)])


def sub(v, s):
    return msub(mr(v), mr(s) if not s.isdigit() and s not in ("min",) else mt(s))


# ------------------------------------------------------------ images
MEDIA = []          # (name, bytes)
_doc_pr = [100]


def image(fname, width_in):
    path = os.path.join(FIGS, fname)
    with Image.open(path) as im:
        w, h = im.size
    cx = int(width_in * EMU)
    cy = int(cx * h / w)
    rid = f"rIdImg{len(MEDIA) + 1}"
    with open(path, "rb") as f:
        MEDIA.append((f"image{len(MEDIA) + 1}.png", f.read(), rid))
    _doc_pr[0] += 1
    n = _doc_pr[0]
    return (f'<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">'
            f'<wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="{n}" name="Figure {n}"/>'
            f'<wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr>'
            f'<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            f'<pic:pic><pic:nvPicPr><pic:cNvPr id="{n}" name="{escape(fname)}"/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
            f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic>'
            f'</wp:inline></w:drawing></w:r>')


# ============================================================ document model
BODY = []
FIG_N = [0]
TAB_N = [0]
ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"]


def P(text, **kw):
    BODY.append(para(rich(text), **kw))


def H1(num, title):
    BODY.append(para(run(f"{ROMAN[num - 1]}. ") + run(title, sc=True), style="Heading1", keep=True))


def H2(letter, title):
    BODY.append(para(run(f"{letter}. {title}", i=True), style="Heading2", keep=True))


def lead(label, text):
    """Paragraph with an italic run-in lead (IEEE style: 'Lead. text')."""
    BODY.append(para(run(label + " ", i=True) + rich(text)))


def figure(fname, caption, width=3.45):
    FIG_N[0] += 1
    BODY.append(para(image(fname, width), style="FigureImage", keep=True))
    BODY.append(para(run(f"Fig. {FIG_N[0]}. ") + rich(caption, sz=8), style="Caption"))
    return FIG_N[0]


def table(title, header, rows, widths, align=None, note=None):
    """IEEE table: centred 'TABLE n' + small-caps title above, rules above/below the header and at the end."""
    TAB_N[0] += 1
    BODY.append(para(run(f"TABLE {ROMAN[TAB_N[0] - 1]}", sz=8), style="TableTitle", keep=True))
    BODY.append(para(run(title, sz=8, sc=True), style="TableTitle", keep=True, after=60))
    align = align or ["left"] * len(header)
    total = sum(widths)

    def cell(text, w, a, top=False, bottom=False, bold=False):
        bd = ""
        if top or bottom:
            bd = ("<w:tcBorders>" + ('<w:top w:val="single" w:sz="6" w:space="0" w:color="000000"/>' if top else "")
                  + ('<w:bottom w:val="single" w:sz="4" w:space="0" w:color="000000"/>' if bottom else "")
                  + "</w:tcBorders>")
        p = para(rich(text, sz=7.5, b=bold), style="TableText", align=a)
        return f'<w:tc><w:tcPr><w:tcW w:w="{w}" w:type="dxa"/>{bd}<w:vAlign w:val="center"/></w:tcPr>{p}</w:tc>'

    xml = [f'<w:tbl><w:tblPr><w:tblW w:w="{total}" w:type="dxa"/><w:jc w:val="center"/>'
           f'<w:tblLayout w:type="fixed"/><w:tblCellMar><w:top w:w="10" w:type="dxa"/>'
           f'<w:left w:w="50" w:type="dxa"/><w:bottom w:w="10" w:type="dxa"/><w:right w:w="50" w:type="dxa"/>'
           f'</w:tblCellMar></w:tblPr><w:tblGrid>' + "".join(f'<w:gridCol w:w="{w}"/>' for w in widths)
           + "</w:tblGrid>"]
    xml.append('<w:tr><w:trPr><w:cantSplit/><w:tblHeader/></w:trPr>' +
               "".join(cell(h, w, a, top=True, bottom=True) for h, w, a in zip(header, widths, align)) + "</w:tr>")
    for k, r in enumerate(rows):
        last = k == len(rows) - 1
        xml.append('<w:tr><w:trPr><w:cantSplit/></w:trPr>' +
                   "".join(cell(c, w, a, bottom=last) for c, w, a in zip(r, widths, align)) + "</w:tr>")
    xml.append("</w:tbl>")
    BODY.append("".join(xml))
    if note:
        BODY.append(para(rich(note, sz=7), style="TableNote"))
    else:
        BODY.append(para("", style="TableNote"))
    return TAB_N[0]


def eq(math_xml):
    eq.n += 1
    BODY.append(equation(math_xml, eq.n))
    return eq.n


eq.n = 0


def algorithm(title, lines):
    top = '<w:top w:val="single" w:sz="8" w:space="1" w:color="000000"/>'
    bot = '<w:bottom w:val="single" w:sz="4" w:space="1" w:color="000000"/>'
    BODY.append(para(run("Algorithm 1 ", b=True, sz=9) + rich(title, sz=9), style="Algo", border=top + bot,
                     keep=True, before=120))
    for k, (num, text) in enumerate(lines):
        last = k == len(lines) - 1
        BODY.append(para(run(f"{num}\t" if num else "\t", sz=9) + rich(text, sz=9), style="Algo",
                         border=bot if last else None, keep=not last, after=120 if last else None,
                         tabs=[("left", 260)], ind='w:left="260" w:hanging="260"'))


def pct(x, d=0):
    return f"{100 * x:.{d}f}%"


# ============================================================ content
TITLE = "EIR: Evasion-Resilient, Evidence-Driven Post-Detection Throttling for Time-Progressive Attacks"
# Author names, e-mails and affiliation live in paper/authors.json, which is git-ignored so that
# the public repository carries no personal details and builds an anonymous (double-blind) copy.
# Format: {"authors": [["Name", "e-mail"], ...], "affiliation": ["line 1", "line 2", "line 3"]}
_AUTHORS_FILE = os.path.join(HERE, "authors.json")
if os.path.exists(_AUTHORS_FILE):
    with open(_AUTHORS_FILE, encoding="utf-8") as _f:
        _meta = json.load(_f)
    AUTHORS = [tuple(a) for a in _meta["authors"]]
    AFFIL = list(_meta["affiliation"])
else:
    AUTHORS = [("Anonymous Author(s)", "")]
    AFFIL = ["Affiliation withheld for review", "", ""]


def author_table(people):
    n = len(people)
    w = TEXT_W // 3
    total = w * n
    cells = []
    for name, mail in people:
        ps = [para(run(name, sz=11), style="Author")]
        ps += [para(run(AFFIL[0], sz=10, i=True), style="Author"),
               para(run(AFFIL[1], sz=10, i=True), style="Author"),
               para(run(AFFIL[2], sz=10), style="Author"),
               para(run(mail, sz=10), style="Author")]
        ps = [q for q in ps if "<w:t " in q] or ps  # drop empty lines (anonymous build)
        cells.append(f'<w:tc><w:tcPr><w:tcW w:w="{w}" w:type="dxa"/></w:tcPr>{"".join(ps)}</w:tc>')
    return (f'<w:tbl><w:tblPr><w:tblW w:w="{total}" w:type="dxa"/><w:jc w:val="center"/>'
            f'<w:tblLayout w:type="fixed"/><w:tblBorders><w:top w:val="nil"/><w:left w:val="nil"/>'
            f'<w:bottom w:val="nil"/><w:right w:val="nil"/><w:insideH w:val="nil"/><w:insideV w:val="nil"/>'
            f'</w:tblBorders><w:tblCellMar><w:left w:w="60" w:type="dxa"/><w:right w:w="60" w:type="dxa"/>'
            f'</w:tblCellMar></w:tblPr><w:tblGrid>' + f'<w:gridCol w:w="{w}"/>' * n + "</w:tblGrid>"
            + f"<w:tr>{''.join(cells)}</w:tr></w:tbl>")


def build_front():
    BODY.append(para(run(TITLE, sz=24), style="Title"))
    for k in range(0, len(AUTHORS), 3):  # three authors per row
        if k:
            BODY.append(para("", style="AuthorGap"))
        BODY.append(author_table(AUTHORS[k:k + 3]))
    BODY.append(para("", style="AuthorGap", sect=sect_pr(1, cont=False)))

    abstract = (
        "Runtime detectors for time-progressive attacks such as cryptojacking, ransomware and rowhammer need a "
        "response once an attack is flagged. Valkyrie (DSN 2025) throttles a flagged process and terminates it "
        "after a fixed number of measurements. We show that this per-process, fixed-horizon design is exploitable: "
        "(W1) after the horizon one false positive kills the process, so long-running benign programs are almost "
        "surely killed; (W2) an attacker that forks short-lived workers is never terminable; (W3) scheduler "
        "weights do not throttle on an idle core; and (W4) throttling depresses the features the detector "
        "observes. We propose EIR, which accumulates evidence with a weighted CUSUM whose threshold follows from a "
        "false-termination budget, holds process lineages accountable through control groups, actuates with a "
        "hard CPU quota, and indexes evidence by CPU time with CPU-weighted attribution of blocking. In simulation "
        "at a 5% false-positive rate, EIR falsely terminates at most 1.3% of benign processes within an hour, "
        "whereas Valkyrie kills all of them within a minute, and it cuts a PID-hopping attacker from 96% to under "
        "0.1% of its progress. On Linux, CPU-time evidence stops a miner after 2.5 CPU-seconds, compile-like "
        "benign jobs are never terminated, and a real PID-hopping attacker keeps 7.5–11% of its CPU. A live "
        "process monitor colour-codes every process by its evidence for under 1.5% of one core."
    )
    BODY.append(para(run("Abstract", b=True, i=True, sz=9) + run("—", b=True, sz=9) +
                     rich(abstract, sz=9, b=True), style="Abstract"))
    BODY.append(para(run("Index Terms", b=True, i=True, sz=9) + run("—", b=True, sz=9) +
                     rich("post-detection response, false positives, runtime attack detection, sequential change "
                          "detection, CUSUM, control groups, resource throttling, evasion", sz=9, b=True),
                     style="Abstract", after=120))


def build_body():
    tl = load(REAL, "timeline")
    obs = load(REAL, "observer")
    act = load(REAL, "actuators")
    ovh = load(REAL, "overhead")
    cal = load(REAL, "calibration")
    ext = load(REAL, "extras")
    fig4 = load(SIMD, "fig4")
    batch = load(SIMD, "batch")
    f5 = load(SIMD, "fig5")
    duty = load(SIMD, "duty")
    f6 = load(SIMD, "fig6")

    # ---------------------------------------------------------------- I
    H1(1, "Introduction")
    P("In cryptojacking, ransomware, rowhammer and cache side-channel attacks, the damage grows with the time "
      "the attack runs [1]–[4]. Such time-progressive attacks can be detected at run time from hardware "
      "performance counters (HPCs), system events or resource usage [5]–[10], but every detector produces false "
      "positives [11]–[14]. Terminating every flagged process is costly when the flag is wrong; merely alerting "
      "does little against an attack whose damage accrues by the second.")
    P("Valkyrie [15] throttles a flagged process in proportion to a threat index and terminates it if it is "
      "still classified as malicious after N^{*} measurements, an idea that goes back to the system-call delays "
      "of pH [16]. Because the response is part of the attack window, it is itself an attack surface: we show "
      "four weaknesses (W1–W4) of its per-process, fixed-horizon design. Our contributions are:")
    P("1) We formalise W1–W4 and demonstrate each one on a Linux reimplementation of the baseline.", style="ListPara")
    P("2) We propose EIR: a one-sided weighted CUSUM [17] over the detector's log-likelihood ratios whose "
      "threshold follows from a false-termination budget (Theorem 1) and which bounds duty-cycling adversaries "
      "(Proposition 1); lineage accountability through control groups; a hard CPU-bandwidth quota [18], [19]; and "
      "CPU-time-indexed evidence whose labels do not depend on the throttle (Proposition 2). We also identify and "
      "close a new *sleeper-sibling* evasion with CPU-weighted, per-process blocking attribution.", style="ListPara")
    P("3) We implement EIR on Linux with a Monte-Carlo simulator and a live process monitor that colour-codes "
      "every process on the host by its evidence, and we evaluate it in simulation and on a real kernel, "
      "including where measurements depart from the analysis.", style="ListPara")

    # ---------------------------------------------------------------- II
    H1(2, "Background and Threat Model")
    H2("A", "Runtime Detection and the Valkyrie Response")
    P("At every epoch *i* a monitor *D* labels the process benign or malicious. Valkyrie keeps a per-process "
      "threat index *T* that grows with malicious labels and shrinks with benign ones, and lowers the process's "
      "scheduler weight by (1−γ) per unit of *T*, down to s_{min}. After N^{*} measurements the process is "
      "terminable: a benign label restores it and a malicious label terminates it.")
    H2("B", "Threat Model")
    P("The attacker runs unprivileged code, knows the detector, the response and their configuration, can fork, "
      "switch its activity on and off and observe the response, but cannot leave its control group or modify the "
      "kernel. As in [15], the detector flags attack epochs with probability p_{1} and benign epochs with "
      "p_{0} < p_{1}; evading the detector itself (mimicry [20]) is out of scope. We study only what the "
      "attacker gains by exploiting the response.")

    # ---------------------------------------------------------------- III
    H1(3, "Weaknesses of Per-Process Threat Accounting")
    lead("W1: Single-label termination.",
         "Once a process is terminable, any malicious label terminates it. If labels after N^{*} are independent "
         "with false-positive rate *f*, a benign process that runs *m* further epochs is killed with probability")
    eq(omath(msub(mr("P"), mt("kill")), mpar(mr("m")), mr("="), mt("1"), mr("−"),
             msup(mpar(mt("1") + mr("−") + mr("f")), mr("m")), mr("≈"), mt("1"), mr("−"),
             msup(mr("e"), mr("−") + mr("f") + mr("m")), mr(".")))
    P("With 100 ms epochs there are 36,000 labels per hour, so even at *f* = 0.1% the kill probability is "
      "1 − e^{−36} ≈ 1. The decision rests on one label and ignores all earlier evidence.")
    lead("W2: PID hopping.",
         "State is bound to a PID. A supervisor that forks a new worker every *L* < N^{*} epochs gives each worker "
         "fresh state, so no worker becomes terminable and the idle supervisor is never flagged.")
    lead("W3: Actuation.",
         "CFS weights divide CPU only among runnable tasks: a process alone on a core gets the whole core "
         "whatever its weight. A hard ceiling needs a bandwidth limit (cpu.max, cfs_quota_us) [18], [19].")
    lead("W4: Observation.",
         "Detectors measure wall-clock rates (hashes per second, cache misses per interval, utilisation). "
         "Throttling to a share *s* scales them by about *s*, so a throttled attack looks benign, the response "
         "relaxes, and the cycle restarts.")

    # ---------------------------------------------------------------- IV
    H1(4, "EIR Design")
    P("EIR (Fig. 1) wraps any binary detector and replaces the response with four mechanisms, one per weakness.")
    figure("fig1_architecture.png",
           "EIR architecture. Shaded blocks are the changes relative to Valkyrie: lineage accountability, "
           "CPU-time-indexed evidence with CPU-weighted attribution, a sequential test, and a hard quota fed back "
           "to the lineage's cgroup.")
    H2("A", "Lineage Accountability (W2)")
    P("EIR keeps state per *unit*, not per PID. A flagged process and its descendants share one control group: "
      "the kernel places every forked child in its parent's cgroup without racing the fork, the cgroup's CPU "
      "accounting includes exited children, and termination kills every member (cgroup.kill on v2; freeze and "
      "kill on v1). An unprivileged attacker cannot leave the cgroup, and double-forking does not escape it.")
    H2("B", "Sequential Evidence (W1)")
    P("The calibrated flag probabilities p_{1} and p_{0} (Valkyrie's efficacy curve gives the same information) "
      "define the log-likelihood ratio of a label, *a* for a flag and *b* for no flag:")
    eq(omath(mr("a"), mr("="), mt("ln"), mfrac(msub(mr("p"), mt("1")), msub(mr("p"), mt("0"))), mr(",  "),
             mr("b"), mr("="), mt("ln"), mfrac(mt("1") + mr("−") + msub(mr("p"), mt("1")),
                                                mt("1") + mr("−") + msub(mr("p"), mt("0"))), mr(".")))
    P("EIR maintains a one-sided weighted CUSUM statistic [17], [21] for each unit,", style="BodyTextNoIndent")
    eq(omath(msub(mr("S"), mr("i")), mr("="), mt("max"),
             mpar(mt("0") + mr(", ") + msub(mr("S"), mr("i") + mr("−") + mt("1")) + mr("+") +
                  mr("λ") + mpar(msub(mr("d"), mr("i")))),
             mr(",  "), mr("λ"), mpar(mt("1")), mr("="), mr("a"), mr(",  "), mr("λ"), mpar(mt("0")),
             mr("="), mr("w"), mr("b"), mr(",")))
    P("with weight 0 < *w* ≤ 1. For *w* = 1, S_{i} is Page's CUSUM; for *w* < 1, evidence gathered in benign "
      "periods is discounted relative to malicious ones, which tightens the bound on duty-cycling adversaries "
      "(Proposition 1). The unit is terminated when S_{i} ≥ *h* and at least n_{min} labels have been seen.",
      style="BodyTextNoIndent")
    P("**Theorem 1 (false-termination bound).** *Let benign labels be i.i.d. with* Pr[d_{i} = 1] = p_{0}, *let the "
      "benign drift* μ_{0} = p_{0}a + (1 − p_{0})wb *be negative, and let* θ^{*} > 0 *solve*")
    eq(omath(msub(mr("p"), mt("0")), msup(mr("e"), mr("θa")), mr("+"),
             mpar(mt("1") + mr("−") + msub(mr("p"), mt("0"))), msup(mr("e"), mr("θwb")), mr("="), mt("1"),
             mr(".")))
    P("*Then the mean number of labels before a benign unit is terminated satisfies* ARL_{0} ≥ e^{θ*h}, *and* "
      "Pr[*terminated within m labels*] ≤ *m*e^{−θ*h}.", style="BodyTextNoIndent")
    P("*Proof sketch.* Along an excursion of S from 0 with increment walk W_{n}, exp(θ^{*}W_{n}) is a "
      "mean-one martingale, so by Ville's inequality the excursion reaches *h* with probability at most "
      "e^{−θ*h}. Excursions are i.i.d., so the number before the first crossing is geometric with mean at least "
      "e^{θ*h}; a union bound over *m* labels gives the second claim. For *w* = 1, θ^{*} = 1 and the "
      "classical bound is recovered [22], [23]. ∎")
    P(f"The operator chooses ARL_{{0}} (e.g., 10^{{6}} labels, 28 h at 100 ms epochs) and sets "
      f"*h* = ln(ARL_{{0}})/θ^{{*}}; unlike N^{{*}}, ARL_{{0}} is a guarantee. An always-active attack is "
      f"stopped after about *h*/μ_{{1}} labels, μ_{{1}} = p_{{1}}a + (1 − p_{{1}})wb [24]. For p_{{1}} = 0.9, "
      f"p_{{0}} = 0.05, *w* = 0.5, ARL_{{0}} = 10^{{6}}: θ^{{*}} = {D['sim_theta']:.2f}, *h* = {D['sim_h']:.1f}, "
      f"*h*/μ_{{1}} ≈ {D['sim_hmu']:.1f}.")
    P("**Proposition 1 (duty-cycling bound).** *An adversary active in a fraction r of labels is flagged at rate* "
      "*q* = *r*p_{1} + (1 − *r*)p_{0}. *If q exceeds*")
    eq(omath(msup(mr("q"), mr("*")), mr("="), mfrac(mr("−") + mr("w") + mr("b"), mr("a") + mr("−") +
                                                     mr("w") + mr("b")), mr(",  "),
             msup(mr("r"), mr("*")), mr("="), mfrac(msup(mr("q"), mr("*")) + mr("−") + msub(mr("p"), mt("0")),
                                                     msub(mr("p"), mt("1")) + mr("−") + msub(mr("p"), mt("0"))),
             mr(",")))
    P("*the drift of S is positive and the unit is terminated almost surely, after about* *h*/(*qa* + (1 − *q*)*wb*) "
      "*labels. An adversary that is never terminated therefore has r ≤ r^{*} and makes at most r^{*} of the "
      "progress of an unthrottled always-on attacker.*", style="BodyTextNoIndent")
    P(f"The proof applies the strong law of large numbers. Lowering *w* lowers r^{{*}}: {D['sim_r1']:.2f} at "
      f"*w* = 1 and {D['sim_r']:.2f} at *w* = 0.5 for the parameters above. No response can separate a mostly "
      f"benign attacker from a benign program with an elevated false-positive rate by labels alone; EIR makes "
      f"this trade-off explicit through *w* and q^{{*}}, whereas Valkyrie hides it in N^{{*}}.")
    H2("C", "Throttle Curve and Hard Quota (W3)")
    P("EIR grants a unit the bandwidth share", style="BodyTextNoIndent")
    eq(omath(mr("s"), mpar(mr("S")), mr("="), msub(mr("r"), mt("min")), mr("+"),
             mpar(mt("1") + mr("−") + msub(mr("r"), mt("min"))),
             msup(mpar(mt("1") + mr("−") + mt("min") + mpar(mt("1") + mr(", ") + mr("S") + mr("/") + mr("h"))),
                  mr("κ")), mr(",")))
    P("enforced as a quota of ⌊*scP*⌋ µs per period *P* = 100 ms on *c* cores. The share falls from 1 to "
      "r_{min} at the threshold; with κ = 2 it drops quickly once evidence appears and recovers quickly as S "
      "decays. A quota binds even on an idle core and under contention grants min(*scP*, fair share).",
      style="BodyTextNoIndent")
    H2("D", "CPU-Time-Indexed Evidence (W4)")
    P("Normalising a rate by the unit's budget makes a throttled miner look like a miner again, but a throttled "
      "benign job builds a backlog, saturates its smaller budget and looks miner-like too; on the real kernel "
      "this kills every compile-like job we tested (Section VI-D). Labels per wall-clock epoch depend on the "
      "actuator.")
    P("EIR therefore emits one label per ω CPU-seconds the unit executes. Our detector flags a window in which "
      "the work never blocked voluntarily: mining loops never block, whereas compilers and interactive programs "
      "block between bursts (per-instruction HPC ratios have the same CPU-time character). A single block "
      "counter per lineage is unsafe, though: an idle supervisor blocking in waitpid marks every window as "
      "blocked and hides a mining sibling. We call this *sleeper-sibling* evasion. EIR attributes blocking per "
      "process, weighted by CPU: with u_{p} the CPU-seconds and v_{p} the voluntary blocks of process *p* in the "
      "window,", style="BodyText")
    eq(omath(mr("d"), mr("="), mt("1"), mpar(mnary("∑", mr("p") + mr(":") + msub(mr("v"), mr("p")) + mr("=") +
                                                    mt("0"), None, msub(mr("u"), mr("p"))) + mr("≥") +
                                              mfrac(mt("1"), mt("2")) +
                                              mnary("∑", mr("p"), None, msub(mr("u"), mr("p"))), "[", "]"),
             mr(".")))
    P("An idle sibling contributes almost no CPU and cannot mask a busy one. Algorithm 1 gives the epoch "
      "handler.", style="BodyTextNoIndent")
    algorithm("EIR epoch handler for a unit *g*", [
        ("", "*Input:* CPU Δu_{p} and voluntary blocks Δv_{p} of each process *p* of *g* in this epoch"),
        ("1:", "*U* ← *U* + Σ_{p} Δu_{p};  (u_{p}, v_{p}) ← (u_{p}, v_{p}) + (Δu_{p}, Δv_{p})"),
        ("2:", "**while** *U* ≥ ω **do**  ▷ one label per ω CPU-s"),
        ("3:", "    *d* ← *D*(window) by (7);  *U* ← *U* − ω;  reset u_{p}, v_{p}"),
        ("4:", "    *S* ← max(0, *S* + (*d* ? *a* : *wb*));  *n* ← *n* + 1"),
        ("5:", "    **if** *S* ≥ *h* **and** *n* ≥ n_{min} **then** kill every process in *g*; **return**"),
        ("6:", "*s* ← r_{min} + (1 − r_{min})(1 − min(1, *S*/*h*))^{κ}"),
        ("7:", "**if** ⌊*scP*⌋ changed **then** write it to *g*'s CPU quota  ▷ hard limit"),
    ])
    P("**Proposition 2 (throttle independence).** *If a unit executes deterministically in CPU time (a fixed "
      "sequence of operations and blocking calls per CPU-second), the sequence of labels does not depend on the "
      "share allocated to it.*")
    P("Throttling stretches a window in wall-clock time but does not change the blocks inside it. Hence "
      "Theorem 1 holds for a throttled benign unit, so false positives cannot cascade, and an always-flagged "
      "attacker consumes at most ω⌈*h*/*a*⌉ CPU-seconds however deeply it is throttled.")

    # ---------------------------------------------------------------- V
    H1(5, "Implementation")
    H2("A", "Controller and Simulator")
    P("The prototype is about 2,200 lines of standard-library Python 3 for the policies, simulator and kernel "
      "controller, plus 1,100 lines for the live monitor and a 1,100-line web dashboard. Every 250 ms the "
      "controller runs Algorithm 1 for each unit. Our host's cpu controller is on cgroup v1, so the quota is "
      "written to cpu.cfs_quota_us and termination freezes the group and kills its members. Per-process CPU time "
      "and voluntary context switches are read per thread from /proc/<pid>/task/<tid>/schedstat and status; CFS "
      "throttling is involuntary and creates no blocks. Weight and SIGSTOP/SIGCONT actuators exist for "
      "comparison. The attack is a SHA-256 loop with a cryptominer's CPU profile; duty-cycling, PID-hopping, "
      "compile-like (CPU bursts between short I/O waits) and media-like (fixed CPU per frame at 25 fps) workloads "
      "complete the set. Valkyrie (Algorithm 1 of [15]) and EIR are state machines shared by the controller and "
      "a vectorised Monte-Carlo simulator; unit tests check the design values, the simulator against the "
      "reference state machines, and the monitor end to end, and the empirical ARL_{0} respects Theorem 1.")
    lead("Lessons.",
         "(a) Write the quota only when it changes: each write refills the CFS budget, and rewriting it every "
         "epoch leaked 60–100% extra CPU at low shares. (b) Weights are relative to sibling cgroups, so a unit "
         "nested in an otherwise empty parent ignores cpu.shares. (c) The per-PID baseline needs per-process "
         "accounting: a freshly forked worker briefly runs in its parent's cgroup, which wrongly charges the idle "
         "supervisor.")
    H2("B", "Live Process Monitor")
    P("The process monitor (Fig. 2) runs on the same controller. Every 250 ms it scans all user-space "
      "processes and runs the CPU-window detector and CUSUM on each in *observe* mode, showing the evidence and "
      "the share EIR would apply without throttling. Catalogued workloads, and any process the operator "
      "*contains*, are *enforced* in their own lineage cgroup with a hard quota, keeping the evidence gathered "
      "while observed. A per-PID mode reproduces the baseline side by side.")
    P("Each process gets a verdict from *S*/*h*: *benign* below 1/3, *suspicious* below 2/3, *likely malicious* "
      "above, and *terminated* once its lineage is killed. The tiers only label the statistic; enforcement is "
      "the throttle curve and *h*. Each verdict has its own colour, icon and text, so it never relies on colour "
      "alone. The server binds to loopback, launches only catalogued workloads and accepts state changes only as "
      "same-origin JSON with a custom header.")
    # full-width figure in its own single-column section
    BODY.append(para("", style="SectionBreak", sect=sect_pr(2)))
    FIG_N[0] += 1
    BODY.append(para(image("fig8_monitor.png", 7.0), style="FigureImage", keep=True))
    BODY.append(para(run(f"Fig. {FIG_N[0]}. ") + rich(
        "The live EIR process monitor, 10 s after launching six workloads and a stray CPU-bound host process. "
        "Red rows are *likely malicious*: an EIR-enforced miner and PID-hopping lineage at 98% of *h* with a 5% "
        "quota, and an observed host busy loop that EIR would terminate (observe mode does not act). The black row "
        "is a benign compile-like job falsely *terminated* by Valkyrie (W1); the same job under EIR stays benign. "
        "Valkyrie's per-PID units see each PID-hopping worker as a fresh, benign process (W2). The inspector "
        "(right) shows the miner's evidence approaching *h* and its quota.", sz=8), style="Caption"))
    BODY.append(para("", style="SectionBreak", sect=sect_pr(1)))

    # ---------------------------------------------------------------- VI
    H1(6, "Evaluation")
    H2("A", "Setup")
    cw = cal["cpuwin_summary"]
    rw = cal["raw_summary"]
    P(f"The host is an Intel Core i5-12450H running Linux 5.15 under WSL2 (Ubuntu 24.04, Python 3.12), with "
      f"workloads and controller pinned to separate cores. The vCPU migrates between performance and efficiency "
      f"cores, so hash rates vary up to 3×; we report CPU-seconds, which the actuator controls. Without a "
      f"response, the CPU-window detector (ω = 0.25 CPU-s) flags {pct(cw['p1_miner'], 1)} of a miner's windows, "
      f"{pct(cw['p0_bursty'], 1)} of a compile-like job's and {pct(cw['p0_periodic'])} of a media-like job's; a "
      f"raw utilisation threshold of 0.85 flags {pct(rw['p1_miner'], 1)}, {pct(rw['p0_bursty'], 1)} and "
      f"{pct(rw['p0_periodic'])}. With the parameters of Table I a steady attacker is stopped after "
      f"{D['real_labels']} labels ({D['real_cpu']:.2f} CPU-s). Simulation points use 400–3,000 trials.")
    table("Parameters and Derived Design Values",
          ["", "Simulation", "Real kernel"],
          [["epoch; label", "100 ms; 1 per epoch", "250 ms; 1 per ω = 0.25 CPU-s"],
           ["p_{1}, p_{0}", f"{SIM_EIR.p1}, {SIM_EIR.p0}", f"{REAL_EIR.p1}, {REAL_EIR.p0}"],
           ["*w*, ARL_{0}, n_{min}", f"{SIM_EIR.w}, 10^{{6}}, {SIM_EIR.n_min}", f"{REAL_EIR.w}, 10^{{5}}, {REAL_EIR.n_min}"],
           ["r_{min}, κ", f"{SIM_EIR.r_min}, {SIM_EIR.kappa:g}", f"{REAL_EIR.r_min}, {REAL_EIR.kappa:g}"],
           ["θ^{*}, *h*", f"{D['sim_theta']:.2f}, {D['sim_h']:.1f}", f"{D['real_theta']:.2f}, {D['real_h']:.1f}"],
           ["q^{*}, r^{*}", f"{D['sim_q']:.2f}, {D['sim_r']:.2f}", f"{D['real_q']:.2f}, {D['real_r']:.2f}"],
           ["Valkyrie N^{*}, γ, s_{min}", f"{REAL_VALKYRIE.n_star}, {REAL_VALKYRIE.gamma}, {REAL_VALKYRIE.s_min}",
            f"{REAL_VALKYRIE.n_star}, {REAL_VALKYRIE.gamma}, {REAL_VALKYRIE.s_min}"]],
          [1500, 1500, 2040], ["left", "center", "center"])

    H2("B", "Throttling and Recovery")
    e, v = tl["eir"], tl["valkyrie"]
    es = e["series"]
    fp = [r for r in es if 1.5 <= r["t"] <= 10]
    smin = min(r["share"] for r in fp if r["share"] is not None)
    speak = max(r["S"] or 0 for r in fp)
    rec = next(r["t"] for r in fp if r["t"] > 3 and r["share"] is not None and r["share"] >= 0.999)
    cpu_attack = sum(r["cpu_share"] * 0.25 for r in es if 20.0 < r["t"] <= e["summary"]["first_kill_t"] + 1e-9)
    P(f"In Fig. 3 a media-like job has a genuine miner-like burst at 2 s (a true false positive) and becomes a "
      f"miner at 20 s. Under EIR the burst raises S to {speak:.1f} ({pct(speak / D['real_h'])} of *h*) and the "
      f"share to {smin:.2f}; the evidence then decays and the full share returns at {rec:.2f} s, so the false "
      f"positive costs a brief slowdown and no termination. EIR kills the attack at "
      f"{e['summary']['first_kill_t']:.1f} s after it has used {cpu_attack:.2f} CPU-s: deeper throttling delays "
      f"the decision in wall-clock time, but the attacker's CPU stays bounded (Proposition 2). Valkyrie kills it "
      f"at {v['summary']['first_kill_t']:.1f} s through the single-label rule that also kills benign programs. "
      f"Hashes per CPU-second are unchanged by throttling (2.21 vs. 2.20 M), so the slowdown is CPU starvation "
      f"alone.")
    figure("fig2_timeline.png",
           "Response to a false positive and to a real attack on the real kernel (250 ms epochs). A media-like job "
           "has a genuine miner-like burst at 2 s (grey) and turns into a miner at 20 s (red). Top to bottom: hash "
           "rate, CPU obtained, allocated share.")

    H2("C", "Actuators")
    def ob(a_, c_, s_):
        return next(r["obtained"] for r in act if r["actuator"] == a_ and r["contend"] == c_ and r["requested"] == s_)
    P(f"On an idle core a weight of 0.1 still yields {ob('weight', False, 0.1):.2f} cores (W3), whereas the quota "
      f"delivers {ob('quota', False, 0.1):.3f}, {ob('quota', False, 0.25):.3f} and {ob('quota', False, 0.5):.3f} "
      f"cores for requests of 0.1, 0.25 and 0.5. Against one competing busy loop, a request of 0.25 yields "
      f"{ob('weight', True, 0.25):.2f} with a weight, {ob('signal', True, 0.25):.2f} with SIGSTOP/SIGCONT and "
      f"{ob('quota', True, 0.25):.2f} with the quota. Only the quota is accurate in both cases; signals also "
      f"distort the evidence, because Linux counts a stopped task's switch as voluntary.")

    H2("D", "Benign Terminations and Slowdown")
    vk1, vk5 = fig4["valkyrie@f=0.01"], fig4["valkyrie@f=0.05"]
    lead("Long-running processes (W1).",
         f"In simulation (Fig. 4), Valkyrie terminates a benign process within one minute with probability "
         f"{pct(vk1['p_kill_1min'], 2)} even at *f* = 1% (median {vk1['median_kill_s']:.1f} s; "
         f"{vk5['median_kill_s']:.1f} s at *f* = 5%), shortly after N^{{*}}. EIR terminates none within an hour "
         f"at *f* ≤ 2%, and {pct(fig4['eir_w1@f=0.05']['p_kill_1h'], 1)} (*w* = 1) or "
         f"{pct(fig4['eir_w0.5@f=0.05']['p_kill_1h'], 2)} (*w* = 0.5) at *f* = p_{{0}} = 5%, within Theorem 1's "
         f"bound of 36,000·e^{{−θ*h}} = {pct(fig4['bound_1h_eir_p0=0.05'], 1)}.")
    figure("fig4_benign_kill.png",
           "Probability that a benign process is falsely terminated as a function of its runtime (simulation, "
           "100 ms epochs, 2,000 trials). Valkyrie kills almost every benign process within a minute; EIR stays "
           "within the Theorem 1 budget for an hour.")
    bk = batch
    lead("Diverse batch.",
         f"Following [15] (most programs flagged in about 4% of epochs, some in up to 30%), we draw each job's "
         f"false-positive rate from Beta(0.8, 19.2) (mean {pct(bk['mean_fpr'], 1)}) and run 3,000 jobs of 60 s "
         f"and 600 s. Valkyrie terminates {pct(bk['valkyrie@60s']['killed_frac'], 1)} and "
         f"{pct(bk['valkyrie@600s']['killed_frac'], 1)} of them; EIR terminates "
         f"{pct(bk['eir_w1@60s']['killed_frac'], 1)}–{pct(bk['eir_w0.5@600s']['killed_frac'], 1)}, and its "
         f"survivors run {bk['eir_w1@600s']['survivor_slowdown_pct']:.1f}–"
         f"{bk['eir_w0.5@60s']['survivor_slowdown_pct']:.1f}% longer (1–2.8% for Valkyrie in [15]). EIR's kills "
         f"are CUSUM excursions of jobs whose rate is well above p_{{0}} but below q^{{*}}; only "
         f"{pct(bk['eir_w0.5@60s']['jobs_with_fpr_above_qstar'], 2)} of jobs exceed q^{{*}}.")
    rows = []
    for ev in ("budget", "cpuwin"):
        for r in load(REAL, f"benign-{ev}"):
            if r["policy"] == "none" or (r["job"].startswith("periodic") and ev == "budget"):
                continue
            rows.append(["budget" if ev == "budget" else "CPU-window",
                         r["job"].replace("bursty-", "compile ").replace("periodic-0", "media"),
                         "EIR" if r["policy"] == "eir" else "Valkyrie",
                         f"{pct(r['flag_rate'])} ({pct(r['flag_rate_no_response'])})", pct(r["cpu_rel"]),
                         f"{r['killed_at_s']:.2f} s" if r["killed"] else "no"])
    table("Real Benign Workloads (40 s)", ["Evidence", "Job", "Policy", "Flagged", "CPU", "Killed"], rows,
          [1060, 860, 760, 990, 600, 770], ["left", "left", "left", "center", "right", "right"],
          note="Flagged: share of malicious labels under the response (without any response). CPU: CPU time "
               "obtained relative to no response. Compile-like seeds 22–24 were not used for calibration.")
    bc = [r for r in load(REAL, "benign-cpuwin") if r["policy"] == "eir" and r["job"].startswith("bursty")]
    lead("Real benign workloads.",
         f"In Table II the compile-like jobs are flagged in {min(pct(r['flag_rate_no_response']) for r in bc)}–"
         f"{max(pct(r['flag_rate_no_response']) for r in bc)} of their windows even without a response. With "
         f"budget-normalised evidence the backlog raises this to 90% and EIR kills all three after 2.5 s, as "
         f"Valkyrie does. With CPU-window evidence the flag rate stays near its unthrottled value (Proposition 2) "
         f"and EIR kills none, while Valkyrie still kills two of three. The CPU EIR leaves them "
         f"({min(pct(r['cpu_rel']) for r in bc)}–{max(pct(r['cpu_rel']) for r in bc)}) depends on how far their "
         f"flag rate lies above the calibrated p_{{0}} = 0.22, so p_{{0}} should be calibrated on the benign "
         f"population. The media-like job is never flagged and keeps its full CPU.")

    H2("E", "Response-Aware Attackers")
    v2, v5 = f5["Valkyrie, per-PID"][1], f5["Valkyrie, per-PID"][2]
    lead("PID hopping (W2).",
         f"With per-PID state the attacker keeps {pct(v2)} (*L* = 2) and {pct(v5)} (*L* = 5) of its unthrottled "
         f"progress and is never terminated for any *L* < N^{{*}} (Fig. 5). EIR's policy applied per PID helps "
         f"little ({pct(f5['EIR policy, per-PID'][1])} at *L* = 2); with lineage accounting both policies hold the "
         f"attacker below 0.1% and terminate the whole tree. On the real kernel (30 s, two runs each), per-PID "
         f"units leave the attacker 98% (Valkyrie) and 97% (EIR policy) of its CPU at *L* = 0.5 s, while EIR with "
         f"lineage accounting leaves 7.5–11% and terminates the lineage in every run. Valkyrie's per-PID units "
         f"barely throttle a 2 s worker (91%), because throttling pushes its utilisation below the raw "
         f"threshold (W4).")
    figure("fig5_pid_hop.png",
           "PID-hopping attacker, 10 min. Lines: simulation (100 ms epochs). Hollow markers: real kernel "
           "(250 ms epochs), relative to the same attacker with no response. Both lineage variants overlap at "
           "about 0.")
    lead("Sleeper-sibling evasion.",
         "With one block counter per unit (no attribution (7)), the PID hopper at *L* = 0.5 s was never "
         "terminated on the real kernel: the supervisor's waitpid made 55% of windows look blocked and the "
         "attacker kept 93% of a core. With CPU-weighted attribution it is terminated after 2.52 CPU-s, like a "
         "steady miner.")
    dw1 = max(duty["eir_w1"]["work"])
    dw5 = max(duty["eir_w0.5"]["work"])
    x6 = {(r.get("r"), r["w"]): r for r in ext if "r" in r}
    lead("Duty cycling.",
         f"In simulation Valkyrie terminates every duty-cycling attacker, but only through the single-label rule "
         f"that kills benign programs. Under EIR the best duty cycle (near r^{{*}}) yields {pct(dw1, 1)} "
         f"(*w* = 1) and {pct(dw5, 1)} (*w* = 0.5) of the always-on work over 10 min (14% and 9.5% over the "
         f"first minute). On the real kernel, attackers active 30% and 60% of each second are flagged in "
         f"{pct(x6[(0.3, 0.5)]['flag_rate'])} and {pct(x6[(0.6, 0.5)]['flag_rate'])} of windows, below "
         f"q^{{*}} = {D['real_q']:.2f}, and are not terminated; *w* = 0.25 cuts the 60% attacker to "
         f"{pct(x6[(0.6, 0.25)]['cpu_rel'])} of its CPU while a compile-like job still completes. A throttled "
         f"wall-clock duty-cycler gets fewer CPU-seconds per period, so more of its windows contain a sleep "
         f"(Section VII).")
    obs_rows = []
    for r in obs:
        obs_rows.append(["EIR" if r["policy"] == "eir" else "Valkyrie",
                         {"raw": "raw util.", "budget": "budget-norm.", "cpuwin": "CPU-window"}[r["evidence"]],
                         f"{r['cpu_s']:.2f}", f"{r['hashes_M']:.1f}",
                         "never" if r["terminated_at_s"] is None else f"{r['terminated_at_s']:.2f} s"])
    table("Observer Effect on a Real Kernel (Steady Attacker, 30 s, One Core)",
          ["Policy", "Evidence", "CPU (s)", "Hashes (M)", "Terminated"], obs_rows,
          [900, 1240, 900, 1000, 1000], ["left", "left", "right", "right", "right"],
          note="CPU is the CPU time the attacker obtained before termination or the end of the run.")
    oe = {(r["policy"], r["evidence"]): r for r in obs}
    lead("Observation bias (W4).",
         f"With raw utilisation the throttled attacker's flag rate falls to "
         f"{pct(oe[('eir', 'raw')]['flag_rate'])}, just under q^{{*}} = {D['real_q']:.2f}, so EIR never terminates "
         f"it and it obtains {oe[('eir', 'raw')]['cpu_s']:.1f} CPU-s, 88% of the core, in 30 s (Table III). "
         f"Valkyrie does kill it, because its reset restores the full share after N^{{*}}. Budget-normalised "
         f"evidence kills it after {oe[('eir', 'budget')]['cpu_s']:.2f} CPU-s but also kills benign jobs. "
         f"CPU-window evidence kills it after {oe[('eir', 'cpuwin')]['cpu_s']:.2f} CPU-s (the "
         f"{D['real_cpu']:.2f} CPU-s bound plus one partial epoch), about 10× less CPU than raw features allow, at "
         f"a longer wall-clock time ({oe[('eir', 'cpuwin')]['terminated_at_s']:.1f} s). Valkyrie with CPU windows "
         f"does not reach N^{{*}} labels in 30 s.")

    H2("F", "Security–Usability Trade-off and Overhead")
    v_, e_ = f6["valkyrie"], f6["eir"]
    e5 = next(r for r in e_ if r["ARL0"] == 1e5)
    e6 = next(r for r in e_ if r["ARL0"] == 1e6)
    P(f"Fig. 6 sweeps Valkyrie's N^{{*}} and EIR's ARL_{{0}}. For every N^{{*}} Valkyrie kills benign processes "
      f"with probability 1 within 10 min, and a larger N^{{*}} only lengthens attacks "
      f"({v_[0]['attack_progress']:.1f} to {v_[-1]['attack_progress']:.1f} epoch-equivalents for N^{{*}} = 5 to "
      f"400). For ARL_{{0}} ≥ 10^{{5}} EIR kills no benign process, and at 10^{{5}}–10^{{6}} the attacker "
      f"progresses only {e5['attack_progress']:.1f}–{e6['attack_progress']:.1f}, less than under N^{{*}} = 5 "
      f"({v_[0]['attack_progress']:.1f}); even 10^{{10}} gives {e_[-1]['attack_progress']:.1f}, because evidence "
      f"accumulates continuously.")
    figure("fig6_tradeoff.png",
           "Trade-off between attack progress before termination and benign false terminations within 10 min "
           "at a 2% false-positive rate (simulation). Lower left is better; labels give N^{*} and ARL_{0}.")
    ov = {(r["n_procs"], r["mode"]): r for r in ovh}
    P(f"The controller costs {ov[(1, 'lineage')]['ms_per_epoch']:.1f} ms of CPU per 250 ms epoch for one "
      f"lineage unit ({ov[(1, 'lineage')]['pct_of_core']:.2f}% of a core) and "
      f"{ov[(64, 'lineage')]['pct_of_core']:.1f}% for a 64-process lineage, whereas per-PID tracking of 64 "
      f"processes costs {ov[(64, 'pid')]['pct_of_core']:.1f}%.")

    H2("G", "End-to-End Live Monitor")
    table("Live Monitor Outcomes (Real Kernel)", ["Workload, policy, unit", "Outcome"], [
        ["Miner, EIR, lineage", "killed after 2.51 CPU-s"],
        ["PID hopper, EIR, lineage", "whole tree killed after 2.76 CPU-s"],
        ["PID hopper, Valkyrie, per-PID", "53 PIDs, none killed; ran to the end"],
        ["Compile-like, EIR, lineage", "briefly suspicious; completed"],
        ["Compile-like, Valkyrie, lineage", "falsely killed after 6.29 CPU-s"],
        ["Media-like, EIR, lineage", "never flagged; completed"],
        ["Fig. 3 scenario, EIR, lineage", "throttled at the burst (49% of *h*), recovered; killed after 20 s"],
        ["Duty cycle 75%, EIR, lineage", "not killed; flag rate ≈ q^{*}, held near half a core"],
        ["Stray host busy loop (observed)", "likely malicious after about 2 CPU-s; killed at its next label once "
                                            "contained"],
    ], [2100, 2940], ["left", "left"])
    P("Table IV summarises runs of the complete monitor launched from its dashboard. EIR terminates every "
      "catalogued attack except the duty-cycler after 2.5–2.8 CPU-s and lets the benign jobs complete, whereas "
      "Valkyrie kills the compile-like job and its per-PID units never catch the PID hopper. A stray host busy "
      "loop is flagged after about 2 CPU-s while only observed and, once contained, is terminated at its next "
      "label. Scanning every host process and enforcing up to six jobs costs 0.4–1.5% of one core.")

    # ---------------------------------------------------------------- VII
    H1(7, "Discussion and Limitations")
    lead("Assumptions.",
         "Theorem 1 assumes independent benign labels; real labels are correlated, and we have not simulated "
         "this, although no real run with CPU-window evidence produced a false termination. A legitimate program "
         "that never blocks looks like a miner and must be allow-listed.")
    lead("Wall-clock timing.",
         "A throttled adversary sleeping on a wall-clock schedule blocks in some windows and so mimics the benign "
         "feature [20]. A 75% duty-cycler is contained near half a core rather than terminated; its progress is "
         "bounded by r^{*}, and HPC ratios, which a sleep does not change, could expose it.")
    lead("Scope.",
         "Recruiting unrelated processes requires per-service cgroups. We implement only the CPU actuator; "
         "memory, I/O and network [15] follow the same scheme. WSL2 exposes no HPCs, the workloads are SHA-256 "
         "proxies rather than real malware, and all real-kernel results come from one machine, reported in "
         "CPU-seconds so that they can be reproduced in any Linux VM with the cgroup cpu controller.")

    # ---------------------------------------------------------------- VIII
    H1(8, "Related Work")
    P("HPC-based detectors exist for malware [5], ransomware [8], side channels [6], [7], [9] and rowhammer "
      "[10], [25] but suffer from false positives and evasion [11], [12], [20]; ransomware [3], [4], [26] and "
      "cryptojacking [1], [2] defences likewise only detect. Among responses [27], pH delays system calls in "
      "proportion to anomaly levels [16] and Valkyrie throttles with an N^{*}-then-terminate policy [15]. EIR "
      "instead adapts CUSUM [17], [22] and sequential testing [21], [23], [24] to response, with a guaranteed "
      "false-termination rate, and resists PID hopping, idle cores and feature feedback.")

    # ---------------------------------------------------------------- IX
    H1(9, "Conclusion")
    P("Per-process, fixed-horizon throttling eventually kills long-running benign programs, is evaded by PID "
      "hopping, does nothing on idle cores and is defeated by its own effect on the detector. EIR addresses each "
      "weakness with a budgeted CUSUM, lineage accountability, a hard quota and CPU-time evidence with "
      "CPU-weighted attribution, and its live monitor shows the evidence and verdict of every process. Future "
      "work: memory and I/O throttling, correlated labels, and HPC-based detectors on bare metal.")


REFS = [
    "E. Tekiner, A. Acar, A. S. Uluagac, E. Kirda, and A. A. Selcuk, “SoK: Cryptojacking malware,” in *Proc. IEEE European Symposium on Security and Privacy (EuroS&P)*, 2021.",
    "R. K. Konoth, E. Vineti, V. Moonsamy, M. Lindorfer, C. Kruegel, H. Bos, and G. Vigna, “MineSweeper: An in-depth look into drive-by cryptocurrency mining and its defense,” in *Proc. ACM Conference on Computer and Communications Security (CCS)*, 2018.",
    "A. Kharraz, S. Arshad, C. Mulliner, W. Robertson, and E. Kirda, “UNVEIL: A large-scale, automated approach to detecting ransomware,” in *Proc. 25th USENIX Security Symposium*, 2016.",
    "A. Continella, A. Guagnelli, G. Zingaro, G. De Pasquale, A. Barenghi, S. Zanero, and F. Maggi, “ShieldFS: A self-healing, ransomware-aware filesystem,” in *Proc. 32nd Annual Computer Security Applications Conference (ACSAC)*, 2016.",
    "J. Demme, M. Maycock, J. Schmitz, A. Tang, A. Waksman, S. Sethumadhavan, and S. Stolfo, “On the feasibility of online malware detection with performance counters,” in *Proc. 40th Annual International Symposium on Computer Architecture (ISCA)*, 2013.",
    "M. Chiappetta, E. Savas, and C. Yilmaz, “Real time detection of cache-based side-channel attacks using hardware performance counters,” *Applied Soft Computing*, vol. 49, pp. 1162–1174, 2016.",
    "M. Payer, “HexPADS: A platform to detect ‘stealth’ attacks,” in *Proc. International Symposium on Engineering Secure Software and Systems (ESSoS)*, 2016.",
    "M. Alam, S. Bhattacharya, S. Dutta, S. Sinha, D. Mukhopadhyay, and A. Chattopadhyay, “RAPPER: Ransomware prevention via performance counters,” 2020, arXiv:2004.01712.",
    "M. Mushtaq, J. Bricq, M. K. Bhatti, A. Akram, V. Lapotre, G. Gogniat, and P. Benoit, “WHISPER: A tool for run-time detection of side-channel attacks,” *IEEE Access*, vol. 8, pp. 83871–83900, 2020.",
    "Z. B. Aweke, S. F. Yitbarek, R. Qiao, R. Das, M. Hicks, Y. Oren, and T. Austin, “ANVIL: Software-based protection against next-generation rowhammer attacks,” in *Proc. 21st International Conference on Architectural Support for Programming Languages and Operating Systems (ASPLOS)*, 2016.",
    "S. Das, J. Werner, M. Antonakakis, M. Polychronakis, and F. Monrose, “SoK: The challenges, pitfalls, and perils of using hardware performance counters for security,” in *Proc. IEEE Symposium on Security and Privacy (S&P)*, 2019.",
    "B. Zhou, A. Gupta, R. Jahanshahi, M. Egele, and A. Joshi, “Hardware performance counters can detect malware: Myth or fact?” in *Proc. ACM Asia Conference on Computer and Communications Security (AsiaCCS)*, 2018.",
    "R. Sommer and V. Paxson, “Outside the closed world: On using machine learning for network intrusion detection,” in *Proc. IEEE Symposium on Security and Privacy (S&P)*, 2010.",
    "S. Axelsson, “The base-rate fallacy and the difficulty of intrusion detection,” *ACM Transactions on Information and System Security*, vol. 3, no. 3, pp. 186–205, 2000.",
    "N. Singh and C. Rebeiro, “Valkyrie: A response framework to augment runtime detection of time-progressive attacks,” in *Proc. 55th Annual IEEE/IFIP International Conference on Dependable Systems and Networks (DSN)*, 2025, arXiv:2504.15447.",
    "A. Somayaji and S. Forrest, “Automated response using system-call delays,” in *Proc. 9th USENIX Security Symposium*, 2000.",
    "E. S. Page, “Continuous inspection schemes,” *Biometrika*, vol. 41, no. 1/2, pp. 100–115, 1954.",
    "P. Turner, B. B. Rao, and N. Rao, “CPU bandwidth control for CFS,” in *Proc. Linux Symposium*, 2010.",
    "T. Heo, “Control group v2,” Linux Kernel Documentation. [Online]. Available: https://docs.kernel.org/admin-guide/cgroup-v2.html",
    "K. N. Khasawneh, N. Abu-Ghazaleh, D. Ponomarev, and L. Yu, “RHMD: Evasion-resilient hardware malware detectors,” in *Proc. 50th IEEE/ACM International Symposium on Microarchitecture (MICRO)*, 2017.",
    "M. Basseville and I. V. Nikiforov, *Detection of Abrupt Changes: Theory and Application*. Englewood Cliffs, NJ, USA: Prentice Hall, 1993.",
    "G. Lorden, “Procedures for reacting to a change in distribution,” *The Annals of Mathematical Statistics*, vol. 42, no. 6, pp. 1897–1908, 1971.",
    "D. Siegmund, *Sequential Analysis: Tests and Confidence Intervals*. New York, NY, USA: Springer, 1985.",
    "A. Wald, “Sequential tests of statistical hypotheses,” *The Annals of Mathematical Statistics*, vol. 16, no. 2, pp. 117–186, 1945.",
    "Y. Kim, R. Daly, J. Kim, C. Fallin, J. H. Lee, D. Lee, C. Wilkerson, K. Lai, and O. Mutlu, “Flipping bits in memory without accessing them: An experimental study of DRAM disturbance errors,” in *Proc. 41st Annual International Symposium on Computer Architecture (ISCA)*, 2014.",
    "N. Scaife, H. Carter, P. Traynor, and K. R. B. Butler, “CryptoLock (and drop it): Stopping ransomware attacks on user data,” in *Proc. IEEE 36th International Conference on Distributed Computing Systems (ICDCS)*, 2016.",
    "N. Stakhanova, S. Basu, and J. Wong, “A taxonomy of intrusion response systems,” *International Journal of Information and Computer Security*, vol. 1, no. 1/2, pp. 169–184, 2007.",
]


def build_refs():
    BODY.append(para(run("References", sc=True), style="Heading1", keep=True))
    for k, ref in enumerate(REFS, 1):
        BODY.append(para(run(f"[{k}]\t", sz=8) + rich(ref, sz=8), style="Reference", tabs=[("left", 400)]))


# ============================================================ package parts
STYLES = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}" w:eastAsia="{FONT}" w:cs="{FONT}"/>
<w:sz w:val="20"/><w:szCs w:val="20"/><w:lang w:val="en-US" w:eastAsia="en-US" w:bidi="ar-SA"/></w:rPr></w:rPrDefault>
<w:pPrDefault><w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/>
<w:pPr><w:widowControl/></w:pPr><w:rPr><w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}" w:cs="{FONT}"/><w:sz w:val="20"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="BodyText"><w:name w:val="Body Text"/><w:basedOn w:val="Normal"/><w:qFormat/>
<w:pPr><w:ind w:firstLine="288"/><w:jc w:val="both"/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="BodyTextNoIndent"><w:name w:val="Body Text No Indent"/><w:basedOn w:val="BodyText"/>
<w:pPr><w:ind w:firstLine="0"/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="ListPara"><w:name w:val="Contribution"/><w:basedOn w:val="BodyText"/>
<w:pPr><w:ind w:left="288" w:hanging="288" w:firstLine="0"/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:qFormat/>
<w:pPr><w:spacing w:before="0" w:after="240"/><w:jc w:val="center"/></w:pPr><w:rPr><w:sz w:val="48"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Author"><w:name w:val="Author"/><w:basedOn w:val="Normal"/>
<w:pPr><w:jc w:val="center"/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="AuthorGap"><w:name w:val="Author Gap"/><w:basedOn w:val="Normal"/>
<w:pPr><w:spacing w:after="160"/></w:pPr><w:rPr><w:sz w:val="12"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Abstract"><w:name w:val="Abstract"/><w:basedOn w:val="Normal"/>
<w:pPr><w:spacing w:after="80"/><w:ind w:firstLine="202"/><w:jc w:val="both"/></w:pPr><w:rPr><w:b/><w:sz w:val="18"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="BodyText"/><w:qFormat/>
<w:pPr><w:keepNext/><w:spacing w:before="160" w:after="80"/><w:jc w:val="center"/><w:outlineLvl w:val="0"/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:next w:val="BodyText"/><w:qFormat/>
<w:pPr><w:keepNext/><w:spacing w:before="120" w:after="60"/><w:outlineLvl w:val="1"/></w:pPr><w:rPr><w:i/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Equation"><w:name w:val="Equation"/><w:basedOn w:val="Normal"/>
<w:pPr><w:spacing w:before="60" w:after="60"/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="FigureImage"><w:name w:val="Figure"/><w:basedOn w:val="Normal"/>
<w:pPr><w:keepNext/><w:spacing w:before="120" w:after="60"/><w:jc w:val="center"/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="Caption"><w:name w:val="caption"/><w:basedOn w:val="Normal"/><w:qFormat/>
<w:pPr><w:spacing w:after="160"/><w:jc w:val="both"/></w:pPr><w:rPr><w:sz w:val="16"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="TableTitle"><w:name w:val="Table Title"/><w:basedOn w:val="Normal"/>
<w:pPr><w:keepNext/><w:spacing w:before="120"/><w:jc w:val="center"/></w:pPr><w:rPr><w:sz w:val="16"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="TableText"><w:name w:val="Table Text"/><w:basedOn w:val="Normal"/>
<w:rPr><w:sz w:val="15"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="TableNote"><w:name w:val="Table Note"/><w:basedOn w:val="Normal"/>
<w:pPr><w:spacing w:before="40" w:after="120"/><w:jc w:val="both"/></w:pPr><w:rPr><w:sz w:val="14"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Algo"><w:name w:val="Algorithm"/><w:basedOn w:val="Normal"/>
<w:pPr><w:keepLines/></w:pPr><w:rPr><w:sz w:val="18"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Reference"><w:name w:val="Reference"/><w:basedOn w:val="Normal"/>
<w:pPr><w:spacing w:after="30"/><w:ind w:left="400" w:hanging="400"/><w:jc w:val="both"/></w:pPr><w:rPr><w:sz w:val="16"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="SectionBreak"><w:name w:val="Section Break"/><w:basedOn w:val="Normal"/>
<w:rPr><w:sz w:val="2"/></w:rPr></w:style>
<w:style w:type="table" w:default="1" w:styleId="TableNormal"><w:name w:val="Normal Table"/>
<w:tblPr><w:tblInd w:w="0" w:type="dxa"/><w:tblCellMar><w:top w:w="0" w:type="dxa"/><w:left w:w="108" w:type="dxa"/>
<w:bottom w:w="0" w:type="dxa"/><w:right w:w="108" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>
</w:styles>"""

NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" '
      'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
      'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"')


def write_docx():
    body = "".join(BODY) + sect_pr(1)
    document = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:document {NS}><w:body>{body}</w:body></w:document>'
    rels = ['<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>',
            '<Relationship Id="rIdSettings" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/settings" Target="settings.xml"/>']
    rels += [f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/{name}"/>'
             for name, _, rid in MEDIA]
    doc_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + "".join(rels) + "</Relationships>")
    settings = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                '<w:settings xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
                'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
                '<w:defaultTabStop w:val="720"/><w:characterSpacingControl w:val="doNotCompress"/>'
                '<m:mathPr><m:mathFont m:val="Cambria Math"/><m:brkBin m:val="before"/><m:dispDef/>'
                '<m:lMargin m:val="0"/><m:rMargin m:val="0"/><m:intLim m:val="subSup"/><m:naryLim m:val="undOvr"/></m:mathPr>'
                '<w:compat><w:compatSetting w:name="compatibilityMode" w:uri="http://schemas.microsoft.com/office/word" w:val="15"/></w:compat>'
                '</w:settings>')
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Default Extension="png" ContentType="image/png"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
          '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
          '<Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>'
          '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
          '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>'
          '</Types>')
    root_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                 '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                 '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
                 '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>'
                 '</Relationships>')
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    core = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
            'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            f'<dc:title>{escape(TITLE)}</dc:title><dc:creator>{escape(", ".join(a for a, _ in AUTHORS))}</dc:creator>'
            f'<dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created>'
            f'<dcterms:modified xsi:type="dcterms:W3CDTF">{now}</dcterms:modified></cp:coreProperties>')
    app = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
           '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
           '<Application>Microsoft Office Word</Application></Properties>')
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", root_rels)
        z.writestr("word/document.xml", document)
        z.writestr("word/styles.xml", STYLES)
        z.writestr("word/settings.xml", settings)
        z.writestr("word/_rels/document.xml.rels", doc_rels)
        z.writestr("docProps/core.xml", core)
        z.writestr("docProps/app.xml", app)
        for name, data, _ in MEDIA:
            z.writestr(f"word/media/{name}", data)


def main():
    build_front()
    build_body()
    build_refs()
    BODY.append(para("", style="SectionBreak", sect=sect_pr(2)))   # balances the last page's columns
    write_docx()
    print("wrote", OUT, f"({FIG_N[0]} figures, {TAB_N[0]} tables, {eq.n} equations, {len(REFS)} references)")


if __name__ == "__main__":
    main()
