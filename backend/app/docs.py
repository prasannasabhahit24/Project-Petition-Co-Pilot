"""Document types, fields, follow-up questions and spoken messages (en / hi / kn).

Everything the citizen hears or sees in their own language is a fixed, reviewed string here.
The LLM only extracts and re-words facts; it never writes questions or legal boilerplate.
NOTE: Hindi and Kannada wording should be reviewed by a native speaker / petition writer.
"""

LANGS = {"en": "English", "hi": "हिन्दी", "kn": "ಕನ್ನಡ"}
SPEECH_LANG = {"en": "en-IN", "hi": "hi-IN", "kn": "kn-IN"}
LANG_NAME_FOR_LLM = {"en": "English", "hi": "Hindi (Devanagari script)", "kn": "Kannada (Kannada script)"}

# type: name | text | longtext | address | number | phone | choice
# digits: read digit-by-digit during read-back
FIELDS = {
    "full_name": dict(
        type="name", digits=False,
        label=dict(en="Full name", hi="पूरा नाम", kn="ಪೂರ್ಣ ಹೆಸರು"),
        q=dict(en="May I know your full name?", hi="कृपया अपना पूरा नाम बताइए।", kn="ದಯವಿಟ್ಟು ನಿಮ್ಮ ಪೂರ್ಣ ಹೆಸರನ್ನು ತಿಳಿಸಿ."),
        desc="Full name of the person making the document",
    ),
    "name_variant_a": dict(
        type="name", digits=False,
        label=dict(en="Name in first document", hi="पहले दस्तावेज़ में नाम", kn="ಮೊದಲ ದಾಖಲೆಯಲ್ಲಿ ಹೆಸರು"),
        q=dict(
            en="How is your name written in the first document?",
            hi="पहले दस्तावेज़ में आपका नाम कैसे लिखा है?",
            kn="ಮೊದಲ ದಾಖಲೆಯಲ್ಲಿ ನಿಮ್ಮ ಹೆಸರು ಹೇಗೆ ಬರೆದಿದೆ?",
        ),
        desc="The spelling/form of the name exactly as written in the FIRST document mentioned",
    ),
    "document_a": dict(
        type="text", digits=False,
        label=dict(en="First document", hi="पहला दस्तावेज़", kn="ಮೊದಲ ದಾಖಲೆ"),
        q=dict(
            en="Which document is that? For example Aadhaar card, PAN card or school certificate.",
            hi="वह कौन सा दस्तावेज़ है? जैसे आधार कार्ड, पैन कार्ड या स्कूल प्रमाणपत्र।",
            kn="ಅದು ಯಾವ ದಾಖಲೆ? ಉದಾಹರಣೆಗೆ ಆಧಾರ್ ಕಾರ್ಡ್, ಪ್ಯಾನ್ ಕಾರ್ಡ್ ಅಥವಾ ಶಾಲಾ ಪ್ರಮಾಣಪತ್ರ.",
        ),
        desc="Name of the FIRST document (e.g. Aadhaar card)",
    ),
    "name_variant_b": dict(
        type="name", digits=False,
        label=dict(en="Name in second document", hi="दूसरे दस्तावेज़ में नाम", kn="ಎರಡನೇ ದಾಖಲೆಯಲ್ಲಿ ಹೆಸರು"),
        q=dict(
            en="How is your name written in the second document?",
            hi="दूसरे दस्तावेज़ में आपका नाम कैसे लिखा है?",
            kn="ಎರಡನೇ ದಾಖಲೆಯಲ್ಲಿ ನಿಮ್ಮ ಹೆಸರು ಹೇಗೆ ಬರೆದಿದೆ?",
        ),
        desc="The spelling/form of the name exactly as written in the SECOND document mentioned",
    ),
    "document_b": dict(
        type="text", digits=False,
        label=dict(en="Second document", hi="दूसरा दस्तावेज़", kn="ಎರಡನೇ ದಾಖಲೆ"),
        q=dict(
            en="Which document is the second one?",
            hi="दूसरा दस्तावेज़ कौन सा है?",
            kn="ಎರಡನೇ ದಾಖಲೆ ಯಾವುದು?",
        ),
        desc="Name of the SECOND document",
    ),
    "father_or_spouse_name": dict(
        type="name", digits=False,
        label=dict(en="Father's / husband's name", hi="पिता / पति का नाम", kn="ತಂದೆ / ಪತಿಯ ಹೆಸರು"),
        q=dict(
            en="Whose son, daughter or wife are you? Please say that person's name.",
            hi="आप किसके पुत्र, पुत्री या पत्नी हैं? कृपया उनका नाम बताइए।",
            kn="ನೀವು ಯಾರ ಮಗ, ಮಗಳು ಅಥವಾ ಪತ್ನಿ? ಅವರ ಹೆಸರು ಹೇಳಿ.",
        ),
        desc="Name of the speaker's father (or husband, if the speaker is a wife)",
    ),
    "relation": dict(
        type="choice", digits=False, options=["S/o", "D/o", "W/o"],
        label=dict(en="Relation (S/o, D/o, W/o)", hi="संबंध (पुत्र/पुत्री/पत्नी)", kn="ಸಂಬಂಧ (ಮಗ/ಮಗಳು/ಪತ್ನಿ)"),
        q=dict(
            en="Are you their son, daughter or wife?",
            hi="क्या आप उनके पुत्र, पुत्री या पत्नी हैं?",
            kn="ನೀವು ಅವರ ಮಗ, ಮಗಳು ಅಥವಾ ಪತ್ನಿಯೇ?",
        ),
        desc="'S/o' if the speaker says they are the SON of the named person, 'D/o' if DAUGHTER, 'W/o' if WIFE. "
             "null if the speaker's relation is not stated",
    ),
    "age": dict(
        type="number", digits=False,
        label=dict(en="Age", hi="उम्र", kn="ವಯಸ್ಸು"),
        q=dict(en="May I know your age?", hi="कृपया अपनी उम्र बताइए।", kn="ದಯವಿಟ್ಟು ನಿಮ್ಮ ವಯಸ್ಸನ್ನು ತಿಳಿಸಿ."),
        desc="Age in years, digits only",
    ),
    "address": dict(
        type="address", digits=True,
        label=dict(en="Address", hi="पता", kn="ವಿಳಾಸ"),
        q=dict(
            en="Where do you live? Please tell me the full address, with village or area, taluk, district and PIN code.",
            hi="आप कहाँ रहते हैं? कृपया पूरा पता बताइए: गांव या इलाका, तहसील, ज़िला और पिन कोड।",
            kn="ನೀವು ಎಲ್ಲಿ ವಾಸವಾಗಿದ್ದೀರಿ? ದಯವಿಟ್ಟು ಪೂರ್ಣ ವಿಳಾಸ ಹೇಳಿ: ಗ್ರಾಮ ಅಥವಾ ಬಡಾವಣೆ, ತಾಲ್ಲೂಕು, ಜಿಲ್ಲೆ ಮತ್ತು ಪಿನ್ ಕೋಡ್.",
        ),
        desc="Current residential address exactly as spoken (house no., village/area, taluk, district, PIN)",
    ),
    "previous_address": dict(
        type="address", digits=True,
        label=dict(en="Previous address", hi="पिछला पता", kn="ಹಿಂದಿನ ವಿಳಾಸ"),
        q=dict(
            en="What was your previous address?",
            hi="आपका पिछला पता क्या था?",
            kn="ನಿಮ್ಮ ಹಿಂದಿನ ವಿಳಾಸ ಯಾವುದು?",
        ),
        desc="Previous address, only if the speaker mentions one",
    ),
    "residing_since": dict(
        type="text", digits=False,
        label=dict(en="Living here since", hi="इस पते पर कब से", kn="ಈ ವಿಳಾಸದಲ್ಲಿ ಯಾವಾಗಿನಿಂದ"),
        q=dict(
            en="Since when have you lived at this address?",
            hi="आप इस पते पर कब से रह रहे हैं?",
            kn="ನೀವು ಈ ವಿಳಾಸದಲ್ಲಿ ಯಾವಾಗಿನಿಂದ ವಾಸವಾಗಿದ್ದೀರಿ?",
        ),
        desc="Since when the speaker has lived at the current address (date, month-year or duration, as spoken)",
    ),
    "purpose": dict(
        type="longtext", digits=False,
        label=dict(en="Purpose", hi="उद्देश्य", kn="ಉದ್ದೇಶ"),
        q=dict(
            en="What do you need this document for?",
            hi="आपको यह दस्तावेज़ किस काम के लिए चाहिए?",
            kn="ಈ ದಾಖಲೆ ನಿಮಗೆ ಯಾವ ಕೆಲಸಕ್ಕಾಗಿ ಬೇಕು?",
        ),
        desc="What the document is needed for, short phrase, as stated",
    ),
    "phone": dict(
        type="phone", digits=True,
        label=dict(en="Mobile number", hi="मोबाइल नंबर", kn="ಮೊಬೈಲ್ ಸಂಖ್ಯೆ"),
        q=dict(en="Which mobile number can the office contact you on?", hi="कार्यालय आपसे किस मोबाइल नंबर पर संपर्क कर सकता है?",
               kn="ಕಚೇರಿಯವರು ನಿಮ್ಮನ್ನು ಯಾವ ಮೊಬೈಲ್ ಸಂಖ್ಯೆಯಲ್ಲಿ ಸಂಪರ್ಕಿಸಬಹುದು?"),
        desc="10-digit mobile number, digits only",
    ),
    "subject": dict(
        type="text", digits=False,
        label=dict(en="Subject", hi="विषय", kn="ವಿಷಯ"),
        q=dict(
            en="In one line, what is this about?",
            hi="एक पंक्ति में बताइए, यह किस बारे में है?",
            kn="ಒಂದು ವಾಕ್ಯದಲ್ಲಿ ಹೇಳಿ, ಇದು ಯಾವ ವಿಷಯದ ಬಗ್ಗೆ?",
        ),
        desc="One-line subject of the application, using only what the speaker said",
    ),
    "request_details": dict(
        type="longtext", digits=False,
        label=dict(en="Problem and request", hi="समस्या और मांग", kn="ಸಮಸ್ಯೆ ಮತ್ತು ಕೋರಿಕೆ"),
        q=dict(
            en="What is the problem, and what would you like the office to do about it?",
            hi="समस्या क्या है, और आप कार्यालय से क्या करवाना चाहते हैं?",
            kn="ಸಮಸ್ಯೆ ಏನು, ಮತ್ತು ಕಚೇರಿಯವರು ಅದರ ಬಗ್ಗೆ ಏನು ಮಾಡಬೇಕೆಂದು ನೀವು ಬಯಸುತ್ತೀರಿ?",
        ),
        desc="The problem and what is being requested, in the speaker's own facts, first person",
    ),
    "enclosures": dict(
        type="text", digits=False,
        label=dict(en="Enclosures", hi="संलग्नक", kn="ಲಗತ್ತುಗಳು"),
        q=dict(
            en="Which documents are you attaching?",
            hi="आप कौन से दस्तावेज़ संलग्न कर रहे हैं?",
            kn="ನೀವು ಯಾವ ದಾಖಲೆಗಳನ್ನು ಲಗತ್ತಿಸುತ್ತಿದ್ದೀರಿ?",
        ),
        desc="Documents attached, only if the speaker mentions them",
    ),
}

# (field key, required). List order is the fixed order of follow-up questions.
DOC_TYPES = {
    "name_mismatch": dict(
        kind="affidavit",
        title=dict(en="Name mismatch affidavit", hi="नाम में अंतर का शपथ-पत्र", kn="ಹೆಸರಿನ ವ್ಯತ್ಯಾಸ ಪ್ರಮಾಣಪತ್ರ"),
        summary=dict(
            en="One person, two spellings of a name on two documents.",
            hi="दो दस्तावेज़ों में नाम की अलग वर्तनी।",
            kn="ಎರಡು ದಾಖಲೆಗಳಲ್ಲಿ ಹೆಸರಿನ ಬೇರೆ ಬೇರೆ ಬರವಣಿಗೆ.",
        ),
        fields=[
            ("full_name", True), ("name_variant_a", True), ("document_a", True),
            ("name_variant_b", True), ("document_b", True),
            ("father_or_spouse_name", True), ("relation", True), ("age", True),
            ("address", True), ("purpose", True),
        ],
    ),
    "address_declaration": dict(
        kind="affidavit",
        title=dict(en="Address declaration", hi="पते की घोषणा", kn="ವಿಳಾಸ ಘೋಷಣೆ"),
        summary=dict(
            en="Declaration of where a person lives and since when.",
            hi="कोई व्यक्ति कहाँ और कब से रहता है, इसकी घोषणा।",
            kn="ವ್ಯಕ್ತಿ ಎಲ್ಲಿ ಮತ್ತು ಯಾವಾಗಿನಿಂದ ವಾಸವಾಗಿದ್ದಾರೆ ಎಂಬ ಘೋಷಣೆ.",
        ),
        fields=[
            ("full_name", True), ("father_or_spouse_name", True), ("relation", True), ("age", True),
            ("address", True), ("residing_since", True), ("purpose", True), ("previous_address", False),
        ],
    ),
    "govt_application": dict(
        kind="application",
        title=dict(en="Government application", hi="सरकारी आवेदन", kn="ಸರ್ಕಾರಿ ಅರ್ಜಿ"),
        summary=dict(
            en="A formal request letter to an office.",
            hi="किसी कार्यालय को औपचारिक आवेदन पत्र।",
            kn="ಕಚೇರಿಗೆ ಔಪಚಾರಿಕ ಅರ್ಜಿ ಪತ್ರ.",
        ),
        fields=[
            ("full_name", True), ("address", True), ("phone", True),
            ("subject", True), ("request_details", True), ("enclosures", False),
        ],
    ),
}

OFFICES = {
    "tahsildar": dict(en="Tahsildar", hi="तहसीलदार", kn="ತಹಶೀಲ್ದಾರರು"),
    "sub_registrar": dict(en="Sub-Registrar", hi="उप-पंजीयक", kn="ಉಪ-ನೋಂದಣಾಧಿಕಾರಿಗಳು"),
    "court": dict(en="Hon'ble Court", hi="माननीय न्यायालय", kn="ಮಾನ್ಯ ನ್ಯಾಯಾಲಯ"),
    "other": dict(en="Other (type it)", hi="अन्य", kn="ಇತರೆ"),
}

RELATION_TEXT = {
    "en": {"S/o": "son of", "D/o": "daughter of", "W/o": "wife of"},
    "hi": {"S/o": "पुत्र श्री", "D/o": "पुत्री श्री", "W/o": "पत्नी श्री"},
    "kn": {"S/o": "ಮಗ", "D/o": "ಮಗಳು", "W/o": "ಪತ್ನಿ"},
}

# Spoken / on-screen messages in the citizen's language
MESSAGES = {
    "intro_readback": dict(
        en="I have prepared a draft based on what you told me. Let me read the important details back to you.",
        hi="आपने जो बताया उसके आधार पर मैंने मसौदा तैयार किया है। मैं मुख्य जानकारी पढ़कर सुनाता हूँ।",
        kn="ನೀವು ಹೇಳಿದ ಆಧಾರದ ಮೇಲೆ ನಾನು ಕರಡು ಸಿದ್ಧಪಡಿಸಿದ್ದೇನೆ. ಮುಖ್ಯ ವಿವರಗಳನ್ನು ಓದಿ ಹೇಳುತ್ತೇನೆ.",
    ),
    "updated_readback": dict(
        en="I have updated this. Let me read the changed details back to you.",
        hi="मैंने इसे बदल दिया है। बदली हुई जानकारी पढ़कर सुनाता हूँ।",
        kn="ನಾನು ಇದನ್ನು ಬದಲಾಯಿಸಿದ್ದೇನೆ. ಬದಲಾದ ವಿವರಗಳನ್ನು ಓದಿ ಹೇಳುತ್ತೇನೆ.",
    ),
    "is_correct": dict(en="Is this correct?", hi="क्या यह सही है?", kn="ಇದು ಸರಿಯೇ?"),
    "repeat": dict(
        en="Sorry, I did not catch that. Please repeat that part.",
        hi="माफ़ कीजिए, मैं सुन नहीं पाया। कृपया वह हिस्सा दोबारा बोलिए।",
        kn="ಕ್ಷಮಿಸಿ, ನನಗೆ ಕೇಳಿಸಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಆ ಭಾಗವನ್ನು ಮತ್ತೊಮ್ಮೆ ಹೇಳಿ.",
    ),
    # the microphone could not tell which language was spoken (the browser cannot detect it by itself)
    "lang_unclear": dict(
        en="Sorry, I could not understand which language you are speaking. Please say it again, or choose your "
           "language on the screen.",
        hi="माफ़ कीजिए, मैं समझ नहीं पाया कि आप कौन-सी भाषा बोल रहे हैं। कृपया फिर से बोलिए, या स्क्रीन पर "
           "अपनी भाषा चुनिए।",
        kn="ಕ್ಷಮಿಸಿ, ನೀವು ಯಾವ ಭಾಷೆಯಲ್ಲಿ ಮಾತನಾಡುತ್ತಿದ್ದೀರಿ ಎಂದು ನನಗೆ ತಿಳಿಯಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಮತ್ತೊಮ್ಮೆ ಹೇಳಿ, ಅಥವಾ "
           "ಪರದೆಯ ಮೇಲೆ ನಿಮ್ಮ ಭಾಷೆಯನ್ನು ಆಯ್ಕೆಮಾಡಿ.",
    ),
    # the language was detected from the voice, but the recording could not be transcribed again
    "lang_switched_repeat": dict(
        en="I will continue in English. Please say that again.",
        hi="मैं हिन्दी में आगे बात करूँगा। कृपया वह फिर से बोलिए।",
        kn="ನಾನು ಕನ್ನಡದಲ್ಲಿ ಮುಂದುವರಿಸುತ್ತೇನೆ. ದಯವಿಟ್ಟು ಅದನ್ನು ಮತ್ತೊಮ್ಮೆ ಹೇಳಿ.",
    ),
    "what_change": dict(
        en="What would you like to change?",
        hi="आप क्या बदलना चाहते हैं?",
        kn="ನೀವು ಏನನ್ನು ಬದಲಾಯಿಸಲು ಬಯಸುತ್ತೀರಿ?",
    ),
    "thanks": dict(
        en="Thank you. The petition writer will now review the document.",
        hi="धन्यवाद। अब याचिका लेखक दस्तावेज़ की समीक्षा करेंगे।",
        kn="ಧನ್ಯವಾದಗಳು. ಈಗ ಅರ್ಜಿ ಬರಹಗಾರರು ದಾಖಲೆಯನ್ನು ಪರಿಶೀಲಿಸುತ್ತಾರೆ.",
    ),
    "consent": dict(
        en="I agree that my voice may be used to prepare this document. My words are processed by speech and AI "
           "services. This app does not save any audio.",
        hi="मैं सहमत हूँ कि इस दस्तावेज़ को तैयार करने के लिए मेरी आवाज़ का उपयोग किया जाए। मेरी बात स्पीच और एआई "
           "सेवाओं द्वारा प्रोसेस की जाएगी। यह ऐप कोई ऑडियो सेव नहीं करता।",
        kn="ಈ ದಾಖಲೆ ಸಿದ್ಧಪಡಿಸಲು ನನ್ನ ಧ್ವನಿಯನ್ನು ಬಳಸಲು ನಾನು ಒಪ್ಪುತ್ತೇನೆ. ನನ್ನ ಮಾತನ್ನು ಸ್ಪೀಚ್ ಮತ್ತು ಎಐ ಸೇವೆಗಳು "
           "ಪ್ರಕ್ರಿಯೆಗೊಳಿಸುತ್ತವೆ. ಈ ಆ್ಯಪ್ ಯಾವುದೇ ಆಡಿಯೋ ಉಳಿಸುವುದಿಲ್ಲ.",
    ),
    "which_doc": dict(
        en="Which document do you need? A name mismatch affidavit, an address declaration, or an application "
           "or complaint to an office?",
        hi="आपको कौन सा दस्तावेज़ चाहिए? नाम में अंतर का शपथ-पत्र, पते की घोषणा, या किसी कार्यालय को आवेदन या शिकायत?",
        kn="ನಿಮಗೆ ಯಾವ ದಾಖಲೆ ಬೇಕು? ಹೆಸರಿನ ವ್ಯತ್ಯಾಸ ಪ್ರಮಾಣಪತ್ರ, ವಿಳಾಸ ಘೋಷಣೆ, ಅಥವಾ ಕಚೇರಿಗೆ ಅರ್ಜಿ ಅಥವಾ ದೂರು?",
    ),
    "doc_lang_switch": dict(
        en="You are now speaking in English. Should the document also be written in English?",
        hi="आप अब हिन्दी में बात कर रहे हैं। क्या दस्तावेज़ भी हिन्दी में लिखा जाए?",
        kn="ನೀವು ಈಗ ಕನ್ನಡದಲ್ಲಿ ಮಾತನಾಡುತ್ತಿದ್ದೀರಿ. ದಾಖಲೆಯನ್ನೂ ಕನ್ನಡದಲ್ಲಿ ಬರೆಯಬೇಕೇ?",
    ),
    "skip_hint": dict(
        en="If this does not apply, say “skip”.",
        hi="अगर यह लागू नहीं होता, तो “छोड़ें” बोलिए।",
        kn="ಇದು ಅನ್ವಯಿಸದಿದ್ದರೆ “ಬಿಡಿ” ಎಂದು ಹೇಳಿ.",
    ),
    "skipped": dict(en="Okay, let us skip that.", hi="ठीक है, इसे छोड़ देते हैं।", kn="ಸರಿ, ಇದನ್ನು ಬಿಡೋಣ."),
    # the answer did not clearly give the asked detail: the same question is asked again, never guessed
    "clarify": dict(
        en="Sorry, I did not understand that clearly. Let me ask again.",
        hi="माफ़ कीजिए, मैं ठीक से समझ नहीं पाया। मैं फिर से पूछता हूँ।",
        kn="ಕ್ಷಮಿಸಿ, ನನಗೆ ಸರಿಯಾಗಿ ಅರ್ಥವಾಗಲಿಲ್ಲ. ಮತ್ತೊಮ್ಮೆ ಕೇಳುತ್ತೇನೆ.",
    ),
    # the same, for a name: say it again slowly, or spell it
    "clarify_name": dict(
        en="Sorry, I did not catch the name clearly. Please say it again slowly, or spell it letter by letter.",
        hi="माफ़ कीजिए, नाम ठीक से समझ नहीं आया। कृपया धीरे-धीरे फिर से बताइए, या अक्षर-अक्षर करके बोलिए।",
        kn="ಕ್ಷಮಿಸಿ, ಹೆಸರು ಸರಿಯಾಗಿ ಕೇಳಿಸಲಿಲ್ಲ. ದಯವಿಟ್ಟು ನಿಧಾನವಾಗಿ ಮತ್ತೊಮ್ಮೆ ಹೇಳಿ, ಅಥವಾ ಒಂದೊಂದೇ ಅಕ್ಷರ ಹೇಳಿ.",
    ),
    # the same, for a number: every digit, one by one (never completed or guessed)
    "clarify_number": dict(
        en="Sorry, I did not get the full number. Please say all the digits again, one by one.",
        hi="माफ़ कीजिए, पूरा नंबर समझ नहीं आया। कृपया सभी अंक फिर से एक-एक करके बोलिए।",
        kn="ಕ್ಷಮಿಸಿ, ಪೂರ್ತಿ ಸಂಖ್ಯೆ ಸಿಗಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಎಲ್ಲಾ ಅಂಕಿಗಳನ್ನು ಒಂದೊಂದಾಗಿ ಮತ್ತೊಮ್ಮೆ ಹೇಳಿ.",
    ),
    "start_prompt": dict(
        en="Please tell me, in your own words, what you need.",
        hi="कृपया अपनी भाषा में बताइए कि आपको क्या चाहिए।",
        kn="ದಯವಿಟ್ಟು ನಿಮ್ಮ ಭಾಷೆಯಲ್ಲಿ ನಿಮಗೆ ಏನು ಬೇಕು ಎಂದು ಹೇಳಿ.",
    ),
}

# Opening line before the first follow-up question, per document (and "complaint" when the citizen said so).
HELP_INTRO = {
    "complaint": dict(en="I can help you prepare the complaint.", hi="मैं आपकी शिकायत तैयार करने में मदद करूँगा।",
                      kn="ನಿಮ್ಮ ದೂರನ್ನು ಸಿದ್ಧಪಡಿಸಲು ಸಹಾಯ ಮಾಡುತ್ತೇನೆ."),
    "govt_application": dict(en="I can help you prepare the application.",
                             hi="मैं आपका आवेदन तैयार करने में मदद करूँगा।",
                             kn="ನಿಮ್ಮ ಅರ್ಜಿಯನ್ನು ಸಿದ್ಧಪಡಿಸಲು ಸಹಾಯ ಮಾಡುತ್ತೇನೆ."),
    "name_mismatch": dict(en="I can help you prepare the name mismatch affidavit.",
                          hi="मैं आपका नाम में अंतर का शपथ-पत्र तैयार करने में मदद करूँगा।",
                          kn="ನಿಮ್ಮ ಹೆಸರಿನ ವ್ಯತ್ಯಾಸ ಪ್ರಮಾಣಪತ್ರವನ್ನು ಸಿದ್ಧಪಡಿಸಲು ಸಹಾಯ ಮಾಡುತ್ತೇನೆ."),
    "address_declaration": dict(en="I can help you prepare the address declaration.",
                                hi="मैं आपकी पते की घोषणा तैयार करने में मदद करूँगा।",
                                kn="ನಿಮ್ಮ ವಿಳಾಸ ಘೋಷಣೆಯನ್ನು ಸಿದ್ಧಪಡಿಸಲು ಸಹಾಯ ಮಾಡುತ್ತೇನೆ."),
}

# Short acknowledgements before the next question, rotated so the dialogue does not sound robotic.
ACKS = {
    "en": ["Thank you.", "Got it.", "Okay, noted."],
    "hi": ["धन्यवाद।", "ठीक है।", "समझ गया।"],
    "kn": ["ಧನ್ಯವಾದಗಳು.", "ಸರಿ.", "ಅರ್ಥವಾಯಿತು."],
}

# Whole-word matches on short utterances (<= 3 words) count as a spoken yes / no.
YES_WORDS = {
    "en": ["yes", "yeah", "yep", "correct", "right", "ok", "okay", "sure", "that's right", "haan", "ha"],
    "hi": ["हाँ", "हां", "जी", "जी हाँ", "जी हां", "सही", "बिलकुल", "ठीक", "ठीक है", "सही है"],
    "kn": ["ಹೌದು", "ಸರಿ", "ಸರಿಯಾಗಿದೆ", "ಹೌದು ಸರಿ", "ಓಕೆ", "ಆಗಲಿ"],
}
NO_WORDS = {
    "en": ["no", "nope", "wrong", "not correct", "incorrect", "nahi"],
    "hi": ["नहीं", "ना", "गलत", "सही नहीं"],
    "kn": ["ಇಲ್ಲ", "ತಪ್ಪು", "ಸರಿಯಿಲ್ಲ", "ಬೇಡ"],
}


def doc_keys(doc_type: str) -> list[str]:
    return [k for k, _ in DOC_TYPES[doc_type]["fields"]]


def required_keys(doc_type: str) -> list[str]:
    return [k for k, req in DOC_TYPES[doc_type]["fields"] if req]
