"""Deterministic document engine: fixed, human-written legal wording + confirmed field values -> HTML -> A4 PDF.

The AI never writes this boilerplate. It is reviewed text; replace it with your office's approved wording as needed.
NOTE: Hindi and Kannada wording should be checked by a native-speaking petition writer or advocate before real use.
"""
import hashlib
import html
import json
from datetime import date as _date
from typing import Optional

from jinja2 import Environment

from . import config
from .docs import DOC_TYPES, OFFICES, RELATION_TEXT

# ----------------------------------------------------------------------------- wording
COMMON = {
    "en": dict(
        before="BEFORE THE {office}",
        intro=("I, {full_name}, {relation_text} {father_or_spouse_name}, aged about {age} years, residing at "
               "{address}, do hereby solemnly affirm and state on oath as follows:"),
        purpose="That this affidavit is being made for the following purpose: {purpose}.",
        truth=("That the contents of this affidavit are true and correct to the best of my knowledge and belief, "
               "and nothing material has been concealed therefrom."),
        verification=("VERIFICATION: I, the above-named deponent, do hereby verify that the contents of the above "
                      "affidavit are true and correct to the best of my knowledge and belief and that nothing "
                      "material has been concealed therefrom."),
        place="Place", date="Date", sign="Signature / Thumb impression", deponent="DEPONENT",
        doc_id="Document ID",
        footer="Prepared with AI assistance and reviewed by the petition writer",
        to="To,", to_office="The {office}", subject="Subject", salutation="Sir / Madam,",
        app_intro="I, {full_name}, residing at {address} (Mobile: {phone}), respectfully submit as follows:",
        app_closing="I therefore request you to kindly consider my application and do the needful. Thanking you.",
        valediction="Yours faithfully,", enclosures="Enclosures", mobile="Mobile",
    ),
    "hi": dict(
        before="{office} के समक्ष",
        intro=("मैं, {full_name}, {relation_text} {father_or_spouse_name}, आयु लगभग {age} वर्ष, निवासी {address}, "
               "शपथपूर्वक यह कथन करता/करती हूँ कि:"),
        purpose="यह कि यह शपथ-पत्र निम्नलिखित प्रयोजन के लिए प्रस्तुत किया जा रहा है: {purpose}।",
        truth=("यह कि इस शपथ-पत्र की सभी बातें मेरी जानकारी एवं विश्वास के अनुसार सत्य एवं सही हैं तथा इसमें कोई "
               "तथ्य छिपाया नहीं गया है।"),
        verification=("सत्यापन: मैं, उपर्युक्त शपथकर्ता, सत्यापित करता/करती हूँ कि उपर्युक्त शपथ-पत्र की सभी बातें "
                      "मेरी जानकारी एवं विश्वास के अनुसार सत्य एवं सही हैं तथा इसमें कुछ भी छिपाया नहीं गया है।"),
        place="स्थान", date="दिनांक", sign="हस्ताक्षर / अंगूठे का निशान", deponent="शपथकर्ता",
        doc_id="दस्तावेज़ क्रमांक",
        footer="एआई की सहायता से तैयार, याचिका लेखक द्वारा समीक्षित",
        to="सेवा में,", to_office="{office}", subject="विषय", salutation="महोदय/महोदया,",
        app_intro="मैं, {full_name}, निवासी {address} (मोबाइल: {phone}), सविनय निवेदन करता/करती हूँ कि:",
        app_closing="अतः आपसे विनम्र प्रार्थना है कि मेरे आवेदन पर कृपया विचार कर आवश्यक कार्यवाही करें। धन्यवाद।",
        valediction="भवदीय,", enclosures="संलग्नक", mobile="मोबाइल",
    ),
    "kn": dict(
        before="{office} ಇವರ ಮುಂದೆ",
        intro=("{address} ಇಲ್ಲಿ ವಾಸವಾಗಿರುವ, {father_or_spouse_name} ಅವರ {relation_text}, ಸುಮಾರು {age} ವರ್ಷ "
               "ವಯಸ್ಸಿನ {full_name} ಆದ ನಾನು ಈ ಮೂಲಕ ಪ್ರಮಾಣಪೂರ್ವಕವಾಗಿ ಈ ಕೆಳಗಿನಂತೆ ಹೇಳಿಕೆ ನೀಡುತ್ತೇನೆ:"),
        purpose="ಈ ಪ್ರಮಾಣಪತ್ರವನ್ನು ಈ ಕೆಳಗಿನ ಉದ್ದೇಶಕ್ಕಾಗಿ ಸಲ್ಲಿಸಲಾಗುತ್ತಿದೆ: {purpose}.",
        truth=("ಈ ಪ್ರಮಾಣಪತ್ರದಲ್ಲಿನ ಎಲ್ಲಾ ವಿಷಯಗಳು ನನ್ನ ತಿಳುವಳಿಕೆ ಮತ್ತು ನಂಬಿಕೆಯ ಪ್ರಕಾರ ಸತ್ಯ ಮತ್ತು ಸರಿಯಾಗಿವೆ "
               "ಹಾಗೂ ಯಾವುದೇ ವಿಷಯವನ್ನು ಮರೆಮಾಚಿಲ್ಲ."),
        verification=("ಪರಿಶೀಲನೆ: ಮೇಲ್ಕಂಡ ಪ್ರಮಾಣಕರ್ತನಾದ ನಾನು, ಮೇಲಿನ ಪ್ರಮಾಣಪತ್ರದ ವಿಷಯಗಳು ನನ್ನ ತಿಳುವಳಿಕೆ ಮತ್ತು ನಂಬಿಕೆಯ "
                      "ಪ್ರಕಾರ ಸತ್ಯ ಮತ್ತು ಸರಿಯಾಗಿವೆ ಹಾಗೂ ಯಾವುದೇ ವಿಷಯವನ್ನು ಮರೆಮಾಚಿಲ್ಲ ಎಂದು ಈ ಮೂಲಕ ಪರಿಶೀಲಿಸುತ್ತೇನೆ."),
        place="ಸ್ಥಳ", date="ದಿನಾಂಕ", sign="ಸಹಿ / ಹೆಬ್ಬೆರಳಿನ ಗುರುತು", deponent="ಪ್ರಮಾಣಕರ್ತ",
        doc_id="ದಾಖಲೆ ಸಂಖ್ಯೆ",
        footer="ಎಐ ಸಹಾಯದಿಂದ ಸಿದ್ಧಪಡಿಸಲಾಗಿದೆ, ಅರ್ಜಿ ಬರಹಗಾರರಿಂದ ಪರಿಶೀಲಿಸಲಾಗಿದೆ",
        to="ಇವರಿಗೆ,", to_office="{office}", subject="ವಿಷಯ", salutation="ಮಾನ್ಯರೇ,",
        app_intro=("{address} ಇಲ್ಲಿ ವಾಸವಾಗಿರುವ ನಾನು {full_name} (ಮೊಬೈಲ್: {phone}) ಗೌರವಪೂರ್ವಕವಾಗಿ ಈ ಕೆಳಗಿನಂತೆ "
                   "ಸಲ್ಲಿಸುತ್ತೇನೆ:"),
        app_closing=("ಆದ್ದರಿಂದ ತಾವು ದಯವಿಟ್ಟು ನನ್ನ ಅರ್ಜಿಯನ್ನು ಪರಿಗಣಿಸಿ ಅಗತ್ಯ ಕ್ರಮ ಕೈಗೊಳ್ಳಬೇಕಾಗಿ ಕೋರುತ್ತೇನೆ. "
                     "ಧನ್ಯವಾದಗಳು."),
        valediction="ತಮ್ಮ ವಿಶ್ವಾಸಿ,", enclosures="ಲಗತ್ತುಗಳು", mobile="ಮೊಬೈಲ್",
    ),
}

# Document-specific numbered paragraphs: (text, [fields that must be present])
FACTS = {
    "name_mismatch": {
        "en": dict(
            title="AFFIDAVIT", subtitle="(Regarding the difference in the spelling of my name)",
            paras=[
                ("That my name is recorded as {name_variant_a} in my {document_a}.", ["name_variant_a", "document_a"]),
                ("That my name is recorded as {name_variant_b} in my {document_b}.", ["name_variant_b", "document_b"]),
                ("That {name_variant_a} and {name_variant_b} refer to one and the same person, namely myself.",
                 ["name_variant_a", "name_variant_b"]),
            ]),
        "hi": dict(
            title="शपथ-पत्र", subtitle="(मेरे नाम की वर्तनी में अंतर के संबंध में)",
            paras=[
                ("यह कि मेरा नाम मेरे {document_a} में {name_variant_a} दर्ज है।", ["name_variant_a", "document_a"]),
                ("यह कि मेरा नाम मेरे {document_b} में {name_variant_b} दर्ज है।", ["name_variant_b", "document_b"]),
                ("यह कि {name_variant_a} तथा {name_variant_b} एक ही व्यक्ति अर्थात् मैं स्वयं हूँ।",
                 ["name_variant_a", "name_variant_b"]),
            ]),
        "kn": dict(
            title="ಪ್ರಮಾಣಪತ್ರ (ಅಫಿಡವಿಟ್)", subtitle="(ನನ್ನ ಹೆಸರಿನ ಬರವಣಿಗೆಯ ವ್ಯತ್ಯಾಸದ ಬಗ್ಗೆ)",
            paras=[
                ("{document_a} ದಾಖಲೆಯಲ್ಲಿ ನನ್ನ ಹೆಸರನ್ನು {name_variant_a} ಎಂದು ದಾಖಲಿಸಲಾಗಿದೆ.",
                 ["name_variant_a", "document_a"]),
                ("{document_b} ದಾಖಲೆಯಲ್ಲಿ ನನ್ನ ಹೆಸರನ್ನು {name_variant_b} ಎಂದು ದಾಖಲಿಸಲಾಗಿದೆ.",
                 ["name_variant_b", "document_b"]),
                ("{name_variant_a} ಮತ್ತು {name_variant_b} ಎರಡೂ ಒಬ್ಬರೇ ವ್ಯಕ್ತಿಯನ್ನು, ಅಂದರೆ ನನ್ನನ್ನೇ ಸೂಚಿಸುತ್ತವೆ.",
                 ["name_variant_a", "name_variant_b"]),
            ]),
    },
    "address_declaration": {
        "en": dict(
            title="DECLARATION OF ADDRESS", subtitle="(Affidavit regarding place of residence)",
            paras=[
                ("That I am presently residing at the above-mentioned address.", []),
                ("That I have been residing at the above-mentioned address (period of residence: {residing_since}).",
                 ["residing_since"]),
                ("That my previous address was {previous_address}.", ["previous_address"]),
            ]),
        "hi": dict(
            title="पते की घोषणा", subtitle="(निवास स्थान के संबंध में शपथ-पत्र)",
            paras=[
                ("यह कि मैं वर्तमान में उपर्युक्त पते पर निवास कर रहा/रही हूँ।", []),
                ("यह कि मैं उपर्युक्त पते पर निवास कर रहा/रही हूँ (निवास की अवधि: {residing_since})।",
                 ["residing_since"]),
                ("यह कि मेरा पूर्व पता {previous_address} था।", ["previous_address"]),
            ]),
        "kn": dict(
            title="ವಿಳಾಸ ಘೋಷಣೆ", subtitle="(ವಾಸಸ್ಥಳದ ಬಗ್ಗೆ ಪ್ರಮಾಣಪತ್ರ)",
            paras=[
                ("ನಾನು ಪ್ರಸ್ತುತ ಮೇಲ್ಕಂಡ ವಿಳಾಸದಲ್ಲಿ ವಾಸವಾಗಿದ್ದೇನೆ.", []),
                ("ನಾನು ಮೇಲ್ಕಂಡ ವಿಳಾಸದಲ್ಲಿ ವಾಸವಾಗಿದ್ದೇನೆ (ವಾಸದ ಅವಧಿ: {residing_since}).", ["residing_since"]),
                ("ನನ್ನ ಹಿಂದಿನ ವಿಳಾಸ {previous_address} ಆಗಿತ್ತು.", ["previous_address"]),
            ]),
    },
    "govt_application": {
        "en": dict(title=None, subtitle=None, paras=[]),
        "hi": dict(title=None, subtitle=None, paras=[]),
        "kn": dict(title=None, subtitle=None, paras=[]),
    },
}

# ----------------------------------------------------------------------------- helpers


class _Fill(dict):
    def __missing__(self, key):
        return "________"


def office_text(lang: str, office: str, other: Optional[str]) -> str:
    if office == "other":
        return (other or "").strip() or "________"
    return OFFICES.get(office, OFFICES["tahsildar"])[lang]


def fmt_date(iso: Optional[str]) -> str:
    try:
        d = _date.fromisoformat(iso) if iso else _date.today()
    except ValueError:
        d = _date.today()
    return d.strftime("%d-%m-%Y")


def doc_id(doc_type: str, lang: str, parts: dict) -> str:
    blob = json.dumps({"t": doc_type, "l": lang, **parts}, sort_keys=True, ensure_ascii=False)
    return "PC-" + hashlib.sha256(blob.encode("utf-8")).hexdigest()[:8].upper()


def _b(value: str) -> str:
    """Escaped, bold value; newlines kept."""
    return "<b>" + html.escape(value).replace("\n", "<br>") + "</b>"


def _fill(template: str, values: dict) -> str:
    safe = _Fill({k: _b(v) for k, v in values.items() if v})
    return template.format_map(safe)


# ----------------------------------------------------------------------------- build
def build_context(doc_type: str, lang: str, office: str, office_other: Optional[str], place: str,
                  iso_date: Optional[str], fields: dict[str, str]) -> dict:
    c, kind = COMMON[lang], DOC_TYPES[doc_type]["kind"]
    f = {k: (v or "").strip() for k, v in fields.items()}
    o_text = office_text(lang, office, office_other)
    rel_text = RELATION_TEXT[lang].get(f.get("relation", ""), "")
    vals = dict(f, relation_text=rel_text)
    date_s = fmt_date(iso_date)

    ctx: dict = dict(kind=kind, lang=lang, labels=c, place=place.strip(), date=date_s,
                     office=html.escape(o_text), footer_note=config.PDF_FOOTER_NOTE)
    ident = doc_id(doc_type, lang, {"o": o_text, "p": place, "d": date_s, "f": f})
    ctx["doc_id"] = ident
    ctx["footer_text"] = f"{c['doc_id']}: {ident}" + (f"  |  {c['footer']}" if config.PDF_FOOTER_NOTE else "")

    if kind == "affidavit":
        facts = FACTS[doc_type][lang]
        ctx["title"], ctx["subtitle"] = facts["title"], facts["subtitle"]
        ctx["before"] = c["before"].format(office=html.escape(o_text))
        ctx["intro"] = _fill(c["intro"], vals)
        paras = [_fill(t, vals) for t, need in facts["paras"] if all(f.get(n) for n in need)]
        if f.get("purpose"):
            paras.append(_fill(c["purpose"], vals))
        paras.append(html.escape(c["truth"]))
        ctx["paras"] = paras
        ctx["verification"] = html.escape(c["verification"])
        ctx["name_line"] = html.escape(f.get("full_name", ""))
    else:
        ctx["to_lines"] = [html.escape(c["to"]), c["to_office"].format(office=html.escape(o_text))]
        ctx["subject_line"] = _fill("{subject}", vals) if f.get("subject") else ""
        ctx["salutation"] = html.escape(c["salutation"])
        ctx["intro"] = _fill(c["app_intro"], vals)
        ctx["details"] = _fill("{request_details}", vals) if f.get("request_details") else ""
        ctx["enclosures_line"] = _fill(c["enclosures"] + ": {enclosures}", vals) if f.get("enclosures") else ""
        ctx["closing"] = html.escape(c["app_closing"])
        ctx["valediction"] = html.escape(c["valediction"])
        ctx["name_line"] = html.escape(f.get("full_name", ""))
    return ctx


_TEMPLATE = r"""<!doctype html>
<html lang="{{ lang }}"><head><meta charset="utf-8"><title>{{ doc_id }}</title>
<style>
  @page { size: A4; margin: 22mm 22mm 26mm 25mm;
    @bottom-left { content: {{ footer_css|safe }}; font-family: "Noto Sans","Noto Sans Kannada","Noto Sans Devanagari",sans-serif; font-size: 7.5pt; color: #666; } }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: "Noto Serif","Noto Serif Kannada","Noto Serif Devanagari","FreeSerif",serif;
         font-size: 12pt; line-height: 1.6; color: #111; }
  .letterhead { height: 20mm; }
  .closing { break-inside: avoid; page-break-inside: avoid; }
  h1 { text-align: center; font-size: 16pt; margin: 0 0 2mm; letter-spacing: .5px; text-decoration: underline; }
  .sub { text-align: center; font-size: 10.5pt; margin: 0 0 6mm; color: #333; }
  .before { text-align: center; font-weight: bold; margin: 0 0 6mm; }
  p { margin: 0 0 3.5mm; text-align: left; }
  ol { margin: 0 0 4mm; padding-left: 8mm; } li { margin-bottom: 3mm; padding-left: 1mm; }
  .verify { margin-top: 6mm; }
  .pd { margin-top: 5mm; display: flex; justify-content: space-between; align-items: flex-end; font-size: 11pt; }
  .pd div { line-height: 1.6; }
  .sig { margin-top: 14mm; text-align: right; }
  .sigbox { display: inline-block; text-align: center; min-width: 62mm; }
  .sigline { border-top: 1px solid #111; padding-top: 1.5mm; font-size: 10.5pt; }
  .thumb { display: inline-block; width: 24mm; height: 28mm; border: 1px solid #111; margin-right: 12mm; vertical-align: bottom; }
  .to p { margin: 0; } .subj { margin: 5mm 0 3mm; } .space { height: 3mm; }
  @media screen {
    body { background: #e5e9e9; padding: 10px; font-size: 13px; }
    .page { background: #fff; max-width: 780px; margin: 0 auto; padding: 26px 34px 30px; box-shadow: 0 1px 6px rgba(0,0,0,.18); }
    .letterhead { height: 36px; border: 1px dashed #c4cccc; margin-bottom: 14px; }
    .foot { margin-top: 24px; font: 10px sans-serif; color: #777; border-top: 1px solid #ddd; padding-top: 6px; }
    .sig { margin-top: 36px; }
  }
  @media print { .foot { display: none; } }
</style></head>
<body><div class="page">
<div class="letterhead"></div>
{% if kind == 'affidavit' %}
  <h1>{{ title }}</h1>
  {% if subtitle %}<div class="sub">{{ subtitle }}</div>{% endif %}
  <div class="before">{{ before|safe }}</div>
  <p>{{ intro|safe }}</p>
  <ol>{% for p in paras %}<li>{{ p|safe }}</li>{% endfor %}</ol>
  <div class="closing">
  <p class="verify">{{ verification|safe }}</p>
  <div class="pd">
    <div>{{ labels.place }}: <b>{{ place }}</b><br>{{ labels.date }}: <b>{{ date }}</b></div>
  </div>
  <div class="sig"><span class="thumb"></span><span class="sigbox"><div class="sigline">{{ labels.deponent }}<br>{{ name_line|safe }}<br><span style="font-size:9.5pt">{{ labels.sign }}</span></div></span></div>
  </div>
{% else %}
  <div class="to">{% for l in to_lines %}<p>{{ l|safe }}</p>{% endfor %}</div>
  {% if subject_line %}<p class="subj">{{ labels.subject }}: {{ subject_line|safe }}</p>{% endif %}
  <p>{{ salutation|safe }}</p>
  <p>{{ intro|safe }}</p>
  {% if details %}<p>{{ details|safe }}</p>{% endif %}
  {% if enclosures_line %}<p>{{ enclosures_line|safe }}</p>{% endif %}
  <p>{{ closing|safe }}</p>
  <div class="closing">
  <div class="pd"><div>{{ labels.place }}: <b>{{ place }}</b><br>{{ labels.date }}: <b>{{ date }}</b></div>
    <div style="text-align:right">{{ valediction|safe }}</div></div>
  <div class="sig"><span class="sigbox"><div class="sigline">{{ name_line|safe }}<br><span style="font-size:9.5pt">{{ labels.sign }}</span></div></span></div>
  </div>
{% endif %}
<div class="foot">{{ footer_text }}</div>
</div></body></html>"""

_env = Environment(autoescape=True)
_tpl = _env.from_string(_TEMPLATE)


def _css_string(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ") + '"'


def render_html(doc_type: str, lang: str, office: str, office_other: Optional[str], place: str,
                iso_date: Optional[str], fields: dict[str, str]) -> tuple[str, str]:
    ctx = build_context(doc_type, lang, office, office_other, place, iso_date, fields)
    ctx["footer_css"] = _css_string(ctx["footer_text"])
    return _tpl.render(**ctx), ctx["doc_id"]


def render_pdf(html_str: str) -> bytes:
    from weasyprint import HTML

    return HTML(string=html_str).write_pdf()
