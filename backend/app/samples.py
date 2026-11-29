"""Sample citizen stories, one per (document, language).

They serve two purposes:
  1. "Try a sample story" buttons, so the flow can be shown without a microphone.
  2. Demo mode (no OPENAI_API_KEY): the canned `fields` below stand in for the LLM so that
     `docker compose up` shows the whole flow with zero configuration. Free speech outside these
     samples can only be analysed when an API key is set.
Each sample deliberately leaves one or more required fields out, so the follow-up questions run.
"""

Z = "‌"  # zero-width non-joiner, needed for correct Kannada conjuncts

SAMPLES = {
    # ---------------- name mismatch ----------------
    "name_mismatch:en": dict(
        transcript=(
            "My name is Ramesh Kumar. In my Aadhaar card it is written Ramesh Kumar, but in my school "
            "certificate it is written Ramesha K. I live at 12, Gandhi Nagar, Tumakuru, 572101. "
            "I need this affidavit for my passport application."
        ),
        fields={
            "full_name": "Ramesh Kumar", "name_variant_a": "Ramesh Kumar", "document_a": "Aadhaar card",
            "name_variant_b": "Ramesha K", "document_b": "school certificate",
            "address": "12, Gandhi Nagar, Tumakuru, 572101", "purpose": "passport application",
        },
    ),
    "name_mismatch:hi": dict(
        transcript=(
            "मेरा नाम सुनीता देवी है। मेरे आधार कार्ड में सुनीता देवी लिखा है, लेकिन राशन कार्ड में सुनिता कुमारी "
            "लिखा है। मैं गांधी नगर, जयपुर में रहती हूँ। मुझे यह शपथ पत्र बैंक खाता खोलने के लिए चाहिए।"
        ),
        fields={
            "full_name": "सुनीता देवी", "name_variant_a": "सुनीता देवी", "document_a": "आधार कार्ड",
            "name_variant_b": "सुनिता कुमारी", "document_b": "राशन कार्ड",
            "address": "गांधी नगर, जयपुर", "purpose": "बैंक खाता खोलने के लिए",
        },
    ),
    "name_mismatch:kn": dict(
        transcript=(
            f"ನನ್ನ ಹೆಸರು ರಮೇಶ್ ಕುಮಾರ್. ನನ್ನ ಆಧಾರ್ ಕಾರ್ಡ್{Z}ನಲ್ಲಿ ರಮೇಶ್ ಕುಮಾರ್ ಎಂದು ಇದೆ, ಆದರೆ ಶಾಲಾ "
            "ಪ್ರಮಾಣಪತ್ರದಲ್ಲಿ ರಮೇಶ ಕೆ ಎಂದು ಇದೆ. ನಾನು ತುಮಕೂರಿನ ಗಾಂಧಿ ನಗರದಲ್ಲಿ ವಾಸವಾಗಿದ್ದೇನೆ. "
            f"ಪಾಸ್{Z}ಪೋರ್ಟ್{Z}ಗಾಗಿ ಈ ಪ್ರಮಾಣಪತ್ರ ಬೇಕು."
        ),
        fields={
            "full_name": "ರಮೇಶ್ ಕುಮಾರ್", "name_variant_a": "ರಮೇಶ್ ಕುಮಾರ್", "document_a": "ಆಧಾರ್ ಕಾರ್ಡ್",
            "name_variant_b": "ರಮೇಶ ಕೆ", "document_b": "ಶಾಲಾ ಪ್ರಮಾಣಪತ್ರ",
            "address": "ತುಮಕೂರಿನ ಗಾಂಧಿ ನಗರ", "purpose": f"ಪಾಸ್{Z}ಪೋರ್ಟ್",
        },
    ),
    # ---------------- address declaration ----------------
    "address_declaration:en": dict(
        transcript=(
            "I am Lakshmi Devi, daughter of Mr Venkatappa. I live at house number 45, Ward 3, Hosakote, "
            "Bengaluru Rural, 562114. I have been living here since January 2019 and I need this "
            "declaration for my gas connection."
        ),
        fields={
            "full_name": "Lakshmi Devi", "father_or_spouse_name": "Venkatappa", "relation": "D/o",
            "address": "House number 45, Ward 3, Hosakote, Bengaluru Rural, 562114",
            "residing_since": "January 2019", "purpose": "gas connection",
        },
    ),
    "address_declaration:hi": dict(
        transcript=(
            "मैं लक्ष्मी देवी हूँ, वेंकटप्पा की पुत्री। मैं होसकोटे, बेंगलुरु ग्रामीण में मकान नंबर 45 में रहती हूँ। "
            "मैं जनवरी 2019 से यहाँ रह रही हूँ और मुझे यह घोषणा गैस कनेक्शन के लिए चाहिए।"
        ),
        fields={
            "full_name": "लक्ष्मी देवी", "father_or_spouse_name": "वेंकटप्पा", "relation": "D/o",
            "address": "मकान नंबर 45, होसकोटे, बेंगलुरु ग्रामीण",
            "residing_since": "जनवरी 2019", "purpose": "गैस कनेक्शन",
        },
    ),
    "address_declaration:kn": dict(
        transcript=(
            "ನಾನು ಲಕ್ಷ್ಮಿ ದೇವಿ, ವೆಂಕಟಪ್ಪ ಅವರ ಮಗಳು. ನಾನು ಹೊಸಕೋಟೆ, ಬೆಂಗಳೂರು ಗ್ರಾಮಾಂತರದ ಮನೆ ಸಂಖ್ಯೆ 45 ರಲ್ಲಿ "
            "ವಾಸವಾಗಿದ್ದೇನೆ. 2019 ರ ಜನವರಿಯಿಂದ ಇಲ್ಲಿ ವಾಸವಾಗಿದ್ದೇನೆ. ಗ್ಯಾಸ್ ಸಂಪರ್ಕಕ್ಕಾಗಿ ಈ ಘೋಷಣೆ ಬೇಕು."
        ),
        fields={
            "full_name": "ಲಕ್ಷ್ಮಿ ದೇವಿ", "father_or_spouse_name": "ವೆಂಕಟಪ್ಪ", "relation": "D/o",
            "address": "ಮನೆ ಸಂಖ್ಯೆ 45, ಹೊಸಕೋಟೆ, ಬೆಂಗಳೂರು ಗ್ರಾಮಾಂತರ",
            "residing_since": "2019 ರ ಜನವರಿ", "purpose": "ಗ್ಯಾಸ್ ಸಂಪರ್ಕ",
        },
    ),
    # ---------------- government application ----------------
    "govt_application:en": dict(
        transcript=(
            "My name is Mahesh Gowda. I live at Kodihalli village, Channapatna taluk, Ramanagara district, "
            "562160. There has been no street light on our village road for three months and it is dangerous "
            "at night. I request the officer to get it fixed."
        ),
        fields={
            "full_name": "Mahesh Gowda",
            "address": "Kodihalli village, Channapatna taluk, Ramanagara district, 562160",
            "subject": "Request to repair the street light on the village road",
            "request_details": (
                "There has been no street light on our village road for three months and it is dangerous at "
                "night. I request that it be fixed."
            ),
        },
    ),
    "govt_application:hi": dict(
        transcript=(
            "मेरा नाम महेश गौड़ा है, मैं कोडिहल्ली गाँव, चन्नपटना तहसील, रामनगर ज़िला में रहता हूँ। हमारे गाँव की "
            "सड़क पर तीन महीने से स्ट्रीट लाइट बंद है और रात में खतरा रहता है। कृपया इसे ठीक करवाइए।"
        ),
        fields={
            "full_name": "महेश गौड़ा",
            "address": "कोडिहल्ली गाँव, चन्नपटना तहसील, रामनगर ज़िला",
            "subject": "गाँव की सड़क पर स्ट्रीट लाइट ठीक करवाने हेतु",
            "request_details": (
                "हमारे गाँव की सड़क पर तीन महीने से स्ट्रीट लाइट बंद है और रात में खतरा रहता है। "
                "कृपया इसे ठीक करवाइए।"
            ),
        },
    ),
    "govt_application:kn": dict(
        transcript=(
            "ನನ್ನ ಹೆಸರು ಮಹೇಶ್ ಗೌಡ, ನಾನು ರಾಮನಗರ ಜಿಲ್ಲೆ, ಚನ್ನಪಟ್ಟಣ ತಾಲ್ಲೂಕು, ಕೋಡಿಹಳ್ಳಿ ಗ್ರಾಮದಲ್ಲಿ ವಾಸವಾಗಿದ್ದೇನೆ. "
            "ನಮ್ಮ ಗ್ರಾಮದ ರಸ್ತೆಯಲ್ಲಿ ಮೂರು ತಿಂಗಳಿಂದ ಬೀದಿ ದೀಪ ಇಲ್ಲ, ರಾತ್ರಿ ಅಪಾಯವಾಗುತ್ತದೆ. ದಯವಿಟ್ಟು ಇದನ್ನು ಸರಿಪಡಿಸಿ."
        ),
        fields={
            "full_name": "ಮಹೇಶ್ ಗೌಡ",
            "address": "ಕೋಡಿಹಳ್ಳಿ ಗ್ರಾಮ, ಚನ್ನಪಟ್ಟಣ ತಾಲ್ಲೂಕು, ರಾಮನಗರ ಜಿಲ್ಲೆ",
            "subject": "ಗ್ರಾಮದ ರಸ್ತೆಯ ಬೀದಿ ದೀಪ ಸರಿಪಡಿಸುವ ಬಗ್ಗೆ",
            "request_details": (
                "ನಮ್ಮ ಗ್ರಾಮದ ರಸ್ತೆಯಲ್ಲಿ ಮೂರು ತಿಂಗಳಿಂದ ಬೀದಿ ದೀಪ ಇಲ್ಲ, ರಾತ್ರಿ ಅಪಾಯವಾಗುತ್ತದೆ. "
                "ದಯವಿಟ್ಟು ಇದನ್ನು ಸರಿಪಡಿಸಿ."
            ),
        },
    ),
}


def sample_id(doc_type: str, lang: str) -> str:
    return f"{doc_type}:{lang}"


def _quote(transcript: str, value: str) -> str:
    return value if value in transcript else ""


def canned_extraction(sample_id_: str) -> list[dict]:
    s = SAMPLES.get(sample_id_)
    if not s:
        return []
    return [
        {"key": k, "value": v, "confidence": 0.9, "source_quote": _quote(s["transcript"], v) or None}
        for k, v in s["fields"].items()
    ]
